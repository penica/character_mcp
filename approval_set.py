"""Plan and seal an explicitly selected owner-review packet."""

import fcntl
import json
import os
import re
import shutil
import unicodedata
from contextlib import contextmanager, nullcontext
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from PIL import Image, ImageDraw, ImageFont
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from typing_extensions import TypedDict

from artifact_io import (
    _DIRECTORY,
    _directory,
    _packet_entries,
    _parts,
    _read_file,
    _rename_new,
    _validate_sha256,
    _verify_packet,
    canonical_json,
    plan_sha256,
)
from native_overview import (
    MAX_STRIP_BYTES,
    NATIVE_OVERVIEW_NAME,
    assemble_native_overview,
    verify_native_overview,
)
from protected_edit import MAX_PIXELS, ActionableToolError

VERSION = re.compile(r"v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)", re.ASCII)
VERSION_TOKEN = re.compile(
    r"(?<![A-Za-z0-9])v\.?[0-9]+\.[0-9]+(?:\.[0-9]+)*(?![A-Za-z0-9]|\.[0-9])",
    re.ASCII | re.IGNORECASE,
)
OWNER_DECISION_DIR = "_Owner_Approval"
PROTECTED = {"approved", "archive", "_for_approval", OWNER_DECISION_DIR.casefold()}
APPROVED = {
    "approved", "approved_active", "active_approved", "approved_with_limitations",
    "approved_with_limitations_active", "active_approved_with_limitations",
}
CURRENT_MANIFEST = "SET_MANIFEST.json"
REVIEW_MANIFEST = "REVIEW_MANIFEST.json"
OVERVIEW_NAME = "OVERVIEW.png"
MAX_MEMBER_BYTES = 32 * 1024 * 1024
MAX_PACKET_BYTES = 256 * 1024 * 1024
MAX_MEMBERS = 256
MAX_PANELS = 32
PANEL_WIDTH, PANEL_HEIGHT = 256, 288


class SelectionItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    member_id: str
    source_path: str
    source_revision: str
    sha256: str
    published_filename: str
    carry_forward: StrictBool = Field(
        default=False, description="Use the exact active member path and file hash with the current manifest pin."
    )


class OverviewPanel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    member_id: str
    label: str


def _name_key(name):
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", name).casefold())


def _check_alias(fd, name):
    key = _name_key(name)
    if any(entry != name and _name_key(entry) == key for entry in os.listdir(fd)):
        raise ValueError(f"Resolve the case or Unicode name collision for {name!r}.")


@contextmanager
def _checked_directory(root_fd, parts, *, create=False):
    fd = os.dup(root_fd)
    try:
        for part in parts:
            _check_alias(fd, part)
            if create:
                try:
                    os.mkdir(part, mode=0o700, dir_fd=fd)
                except FileExistsError:
                    pass
                os.fsync(fd)
            child = os.open(part, _DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def _path_parts(path):
    parts = _parts(path)
    for part in parts:
        _basename(part)
    return parts


def _basename(name):
    if (
        len(_parts(name)) != 1
        or name.startswith(".")
        or name != name.strip()
        or name.endswith(".")
        or any(char in '<>"|?*' or unicodedata.category(char).startswith("C") for char in name)
        or len(name.encode("utf-8")) > 255
        or re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]", name.split(".")[0], re.I)
    ):
        raise ValueError(f"Use a safe basename in place of {name!r}.")
    return name


def _validate_text(value, field, limit):
    if not value.strip() or len(value) > limit or any(
        unicodedata.category(char).startswith("C") for char in value
    ):
        raise ValueError(f"Supply a nonempty {field} of at most {limit} printable characters.")


def _unique(values, field):
    keys = [_name_key(value) for value in values]
    if len(set(keys)) != len(keys):
        raise ValueError(f"Supply unique {field}, including after case and Unicode normalization.")


def _snapshot(root_fd, parts, expected, limit):
    _validate_sha256(expected)
    path = "/".join(parts)
    try:
        with _checked_directory(root_fd, parts[:-1]) as folder:
            _check_alias(folder, parts[-1])
            data = _read_file(folder, parts[-1:], limit)
    except OSError as exc:
        raise ValueError(f"Select a readable regular file at {path!r} without symbolic links.") from exc
    except ValueError as exc:
        raise ValueError(f"{path!r}: {exc}") from exc
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"SHA-256 mismatch for {path!r}. Pin the intended bytes and plan again.")
    return data


def _json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("The active manifest contains a duplicate JSON key.")
        result[key] = value
    return result


def _active_members(root_fd, release, manifest_sha256):
    path = [*release, CURRENT_MANIFEST]
    try:
        manifest = json.loads(
            _snapshot(root_fd, path, manifest_sha256, 4 * 1024 * 1024),
            object_pairs_hook=_json_object,
        )
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("Supply a valid active SET_MANIFEST.json for carry-forwards.") from exc
    if not isinstance(manifest, dict) or not re.fullmatch(
        r"v\.?[0-9]+\.[0-9]+", str(manifest.get("release_version", ""))
    ):
        raise ValueError("The active manifest must declare a release_version.")
    for record in (manifest, manifest.get("approval", {})):
        if not isinstance(record, dict):
            raise ValueError("The active manifest approval must be an object.")
        if any(
            record.get(field) is not None and str(record[field]).casefold() not in APPROVED
            for field in ("status", "approval_status", "state")
        ) or any(record.get(field) is False for field in ("active", "is_active")):
            raise ValueError("Carry-forward requires an active, approved release manifest.")
    members = manifest.get("members")
    if not isinstance(members, list) or not members or not all(isinstance(row, dict) for row in members):
        raise ValueError("The active manifest must list published member objects.")
    filenames = [_basename(row.get("published_filename")) for row in members]
    _unique(filenames, "active published filenames")
    return members


def _carry_proof(item, source, release, members, manifest_pin):
    # Legacy active manifests use view (Body and Face) or member (wardrobe).
    matches = [
        row for row in members
        if row.get("member_id", row.get("view", row.get("member"))) == item["member_id"]
    ]
    if (
        len(matches) != 1
        or source != [*release, matches[0]["published_filename"]]
        or item["sha256"] != matches[0].get("sha256")
        or _name_key(source[-1]) in {_name_key(CURRENT_MANIFEST), _name_key(REVIEW_MANIFEST)}
    ):
        raise ValueError(
            f"Carry-forward {item['member_id']!r} must match one active member's ID, "
            "exact published path, and SHA-256."
        )
    return {
        "manifest_path": "/".join([*release, CURRENT_MANIFEST]),
        "manifest_sha256": manifest_pin,
        "published_filename": source[-1],
        "sha256": item["sha256"],
    }


def _validate_version_token(name, version, style):
    tokens = VERSION_TOKEN.findall(name)
    dotted = "v." + version[1:]
    allowed = {"legacy": (dotted,), "dotted": (dotted,), "undotted": (version,),
               None: (dotted, version)}[style]
    if len(tokens) != 1 or tokens[0] not in allowed:
        raise ValueError(f"Use one canonical {' or '.join(allowed)} version token in {name!r}.")


def _normalize(release_root, candidates_path, release_version, expected_member_ids, selection,
               expected_current_manifest_sha256, overview, *, version_token="legacy",
               native_overview_member_ids=None):
    release = [] if release_root == "." else _path_parts(release_root)
    working = (
        [*release, "Candidates"] if candidates_path is None else _path_parts(candidates_path)
    )
    release_keys = list(map(_name_key, release))
    working_keys = list(map(_name_key, working))
    if PROTECTED.intersection([*release_keys, *working_keys]) or (
        len(working) <= len(release) and working_keys == release_keys[:len(working)]
    ):
        raise ValueError("Choose distinct release and working roots outside archive and review areas.")
    if not VERSION.fullmatch(release_version):
        raise ValueError("Supply release_version in canonical vX.Y form.")
    if not 1 <= len(selection) <= MAX_MEMBERS or len(expected_member_ids) != len(selection):
        raise ValueError(f"Select 1–{MAX_MEMBERS} members and list exactly their expected IDs.")
    ids = [row.member_id for row in selection]
    for member_id in ids:
        _validate_text(member_id, "member_id", 160)
    _unique(ids, "member IDs")
    if set(expected_member_ids) != set(ids):
        raise ValueError("Selection member IDs must exactly match expected_member_ids.")

    review_names = []
    published_names = []
    for row in selection:
        _validate_text(row.source_revision, "source_revision", 160)
        source = _path_parts(row.source_path)
        published = _basename(row.published_filename)
        # Match across the entire name so a second token cannot hide in the extension.
        _validate_version_token(published, release_version, version_token)
        if not row.carry_forward and (
            source[:len(working)] != working
            or len(source) <= len(working)
            or PROTECTED.intersection(map(_name_key, source[len(working):]))
        ):
            raise ValueError(f"Select candidate {row.source_path!r} from the working area outside archives and reviews.")
        review_names.append(source[-1])
        published_names.append(published)
    _unique(review_names, "review-copy basenames")
    _unique(published_names, "published basenames")
    if expected_current_manifest_sha256 is not None:
        _validate_sha256(expected_current_manifest_sha256)
    if any(row.carry_forward for row in selection) and expected_current_manifest_sha256 is None:
        raise ValueError("Pin expected_current_manifest_sha256 for carry-forwards.")

    panels = [] if overview is None else overview
    if len(panels) > MAX_PANELS:
        raise ValueError(f"An overview supports at most {MAX_PANELS} panels.")
    panel_ids = [panel.member_id for panel in panels]
    if len(set(panel_ids)) != len(panel_ids) or not set(panel_ids).issubset(ids):
        raise ValueError("Use unique selected member IDs in the overview.")
    for panel in panels:
        _validate_text(panel.label, "overview label", 120)

    if native_overview_member_ids is not None and (
        not 1 <= len(native_overview_member_ids) <= MAX_PANELS
        or len(set(native_overview_member_ids)) != len(native_overview_member_ids)
        or not set(native_overview_member_ids).issubset(ids)
    ):
        raise ValueError(f"Use 1–{MAX_PANELS} unique selected member IDs in native_overview_member_ids.")

    spec = {
        "release_root": "/".join(release) or ".",
        "candidates_path": "/".join(working),
        "release_version": release_version,
        "expected_member_ids": sorted(expected_member_ids),
        "selection": [row.model_dump() for row in selection],
        "expected_current_manifest_sha256": expected_current_manifest_sha256,
        "overview": [panel.model_dump() for panel in panels],
    }
    if native_overview_member_ids is not None:
        spec["native_overview_member_ids"] = native_overview_member_ids
    return spec, release, working


def _render_overview(panels, member_files):
    columns = min(4, len(panels))
    rows = (len(panels) + columns - 1) // columns
    canvas = Image.new("RGB", (columns * PANEL_WIDTH, rows * PANEL_HEIGHT), "#e8e8e8")
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default(size=14)
    for index, panel in enumerate(panels):
        member_id, label = panel["member_id"], panel["label"]
        x = index % columns * PANEL_WIDTH
        y = index // columns * PANEL_HEIGHT
        try:
            with Image.open(BytesIO(member_files[member_id]), formats=["PNG"]) as image:
                if image.width * image.height > MAX_PIXELS or image.is_animated:
                    raise ValueError(f"Use a single-frame PNG within {MAX_PIXELS} pixels for {member_id!r}.")
                thumbnail = image.convert("RGBA")
                thumbnail.thumbnail((PANEL_WIDTH - 16, 236), Image.Resampling.LANCZOS)
                canvas.paste(
                    thumbnail,
                    (x + (PANEL_WIDTH - thumbnail.width) // 2, y + 8 + (236 - thumbnail.height) // 2),
                    thumbnail.getchannel("A"),
                )
        except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
            raise ValueError(f"Use a readable PNG for overview member {member_id!r}.") from exc
        lines = [""]
        for char in label:
            if draw.textlength(lines[-1] + char, font=font) > PANEL_WIDTH - 16:
                lines.append("")
            lines[-1] += char
        if len(lines) > 2:
            raise ValueError(f"Shorten the overview label for {member_id!r} to fit two lines.")
        for line_index, line in enumerate(lines):
            draw.text((x + 8, y + 247 + line_index * 17), line, font=font, fill="#191919")
    stream = BytesIO()
    canvas.save(stream, format="PNG")
    return stream.getvalue(), canvas.size


def _build_packet(root_fd, spec, release):
    selection_id = plan_sha256(spec)
    pin = spec["expected_current_manifest_sha256"]
    active_members = _active_members(root_fd, release, pin) if pin is not None else []
    files = {}
    members = []
    member_files = {}
    remaining = MAX_PACKET_BYTES
    for item in spec["selection"]:
        source = item["source_path"].split("/")
        member = dict(item)
        if item["carry_forward"]:
            member["carry_forward_proof"] = _carry_proof(item, source, release, active_members, pin)
        data = _snapshot(root_fd, source, item["sha256"], min(remaining, MAX_MEMBER_BYTES))
        remaining -= len(data)
        review_path = f"members/{source[-1]}"
        member.update(size_bytes=len(data), review_copy_path=review_path)
        files[review_path] = data
        member_files[item["member_id"]] = data
        members.append(member)

    manifest = {
        "schema_version": 1,
        "state": "pending_owner_review",
        "selection_id": selection_id,
        "release_root": spec["release_root"],
        "candidates_path": spec["candidates_path"],
        "release_version": spec["release_version"],
        "expected_member_ids": spec["expected_member_ids"],
        "expected_current_manifest_sha256": pin,
        "members": members,
    }
    if "project_id" in spec:
        manifest["project_id"] = spec["project_id"]
    if spec["overview"]:
        data, (width, height) = _render_overview(spec["overview"], member_files)
        files[OVERVIEW_NAME] = data
        manifest["overview"] = {
            "panels": spec["overview"],
            "path": OVERVIEW_NAME,
            "width": width,
            "height": height,
            "sha256": sha256(data).hexdigest(),
        }
    if "native_overview_member_ids" in spec:
        by_id = {row["member_id"]: row for row in members}
        panels = [(by_id[key], member_files[key]) for key in spec["native_overview_member_ids"]]
        data = assemble_native_overview(panels)
        if sum(map(len, files.values())) + len(data) > MAX_PACKET_BYTES:
            raise ValueError("The native overview would exceed the review packet byte limit.")
        manifest["native_overview"] = verify_native_overview(data, panels)
        files[NATIVE_OVERVIEW_NAME] = data
    files[REVIEW_MANIFEST] = canonical_json(manifest)
    return manifest, files


def _verify_native_packet(packet, manifest, member_ids):
    overview = manifest["native_overview"]
    by_id = {row["member_id"]: row for row in manifest["members"]}
    panels = [
        (by_id[key], _snapshot(packet, _path_parts(by_id[key]["review_copy_path"]),
                               by_id[key]["sha256"], MAX_MEMBER_BYTES))
        for key in member_ids
    ]
    data = _snapshot(packet, [NATIVE_OVERVIEW_NAME], overview["sha256"], MAX_STRIP_BYTES)
    if canonical_json(verify_native_overview(data, panels)) != canonical_json(overview):
        raise ValueError("The stored native overview evidence differs from its reopened panels.")


@contextmanager
def _operation_lock(fd):
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        raise ValueError("Another approval write is running for this working folder. Retry shortly.") from exc
    try:
        yield
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)


def _verify_completed(parent, selection_id, spec, digest):
    # Carry-forward proof repeats source path components. Bound the rest of the
    # manifest overhead per member, while allowing every supported source path.
    manifest_limit = 2 * len(canonical_json(spec)) + 2048 * len(spec["selection"])
    if "native_overview_member_ids" in spec:
        manifest_limit += 1024 * (1 + len(spec["native_overview_member_ids"]))
    try:
        with _directory(parent, [selection_id]) as packet:
            data = _snapshot(packet, [REVIEW_MANIFEST], digest, manifest_limit)
            manifest = json.loads(data)
            if (
                canonical_json(manifest) != data
                or manifest.get("project_id") != spec.get("project_id")
                or manifest["selection_id"] != selection_id
                or manifest["schema_version"] != 1
                or manifest["state"] != "pending_owner_review"
                or any(manifest[key] != spec[key] for key in (
                    "release_root", "candidates_path", "release_version",
                    "expected_member_ids", "expected_current_manifest_sha256",
                ))
            ):
                raise ValueError("The stored manifest does not match the reviewed selection.")

            entries = {REVIEW_MANIFEST, "members/"}
            remaining = MAX_PACKET_BYTES
            for item, member in zip(spec["selection"], manifest["members"], strict=True):
                basename = item["source_path"].rsplit("/", 1)[-1]
                path = f"members/{basename}"
                if member["review_copy_path"] != path or any(
                    member[key] != value for key, value in item.items()
                ):
                    raise ValueError("A stored member does not match the reviewed selection.")
                copy = _snapshot(packet, ["members", basename], item["sha256"],
                                 min(remaining, MAX_MEMBER_BYTES))
                if len(copy) != member["size_bytes"]:
                    raise ValueError("A stored member has a different byte count.")
                remaining -= len(copy)
                entries.add(path)

            if spec["overview"]:
                overview = manifest["overview"]
                if overview["panels"] != spec["overview"] or overview["path"] != OVERVIEW_NAME:
                    raise ValueError("The stored overview does not match the reviewed selection.")
                _snapshot(packet, [OVERVIEW_NAME], overview["sha256"], MAX_MEMBER_BYTES)
                entries.add(OVERVIEW_NAME)
            elif "overview" in manifest:
                raise ValueError("The reviewed selection has no overview.")

            if "native_overview_member_ids" in spec:
                _verify_native_packet(packet, manifest, spec["native_overview_member_ids"])
                entries.add(NATIVE_OVERVIEW_NAME)
            elif "native_overview" in manifest:
                raise ValueError("The reviewed selection has no native overview.")

            if _packet_entries(packet) != entries:
                raise ValueError("The packet entries differ.")
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as exc:
        raise ValueError("The packet conflicts with the reviewed plan. Inspect it before retrying.") from exc
    return manifest


def _completed_retry(work_fd, destination, selection_id, spec, digest):
    try:
        with _checked_directory(work_fd, destination) as parent:
            _check_alias(parent, selection_id)
            if selection_id in os.listdir(parent):
                manifest = _verify_completed(parent, selection_id, spec, digest)
                os.fsync(parent)
                return manifest
    except FileNotFoundError:
        pass
    return None


def _publish(parent, selection_id, files, manifest, native_member_ids):
    entries = {*files, "members/"}
    _check_alias(parent, selection_id)
    if selection_id in os.listdir(parent):
        _verify_packet(parent, selection_id, files, entries)
        os.fsync(parent)
        return
    temporary = f".pending-{uuid4().hex}"
    os.mkdir(temporary, mode=0o700, dir_fd=parent)
    try:
        with _directory(parent, [temporary]) as pending:
            os.mkdir("members", mode=0o700, dir_fd=pending)
            with _directory(pending, ["members"]) as members:
                for path, data in files.items():
                    folder, _, name = path.rpartition("/")
                    target = members if folder else pending
                    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                 0o600, dir_fd=target)
                    with os.fdopen(fd, "wb") as stream:
                        stream.write(data)
                        stream.flush()
                        os.fsync(stream.fileno())
                os.fsync(members)
            if native_member_ids:
                _verify_native_packet(pending, manifest, native_member_ids)
            os.fsync(pending)
        _verify_packet(parent, temporary, files, entries)
        try:
            _rename_new(parent, temporary, selection_id)
        except FileExistsError:
            _verify_packet(parent, selection_id, files, entries)
        os.fsync(parent)
    finally:
        try:
            shutil.rmtree(temporary, dir_fd=parent)
        except FileNotFoundError:
            pass


class ApprovalSetResult(TypedDict):
    state: Literal["planned", "completed"]
    selection_id: str
    plan_sha256: str
    packet_path: str
    review_manifest_path: str
    review_manifest_sha256: str
    manifest: dict[str, Any]
    write_arguments: dict[str, Any]


def register_prepare_approval_set(mcp, root: Path, *, config=None):
    from lifecycle_scope import authorize_working, open_lifecycle_root, project_scope

    @mcp.tool()
    def prepare_approval_set(
        release_root: str,
        release_version: str,
        expected_member_ids: list[str],
        selection: list[SelectionItem],
        candidates_path: str | None = None,
        expected_current_manifest_sha256: str | None = None,
        overview: list[OverviewPanel] | None = None,
        execution: Literal["plan", "write"] = "plan",
        expected_plan_sha256: str | None = None,
        project_id: str | None = None,
        native_overview_member_ids: list[str] | None = None,
    ) -> ApprovalSetResult:
        """Plan or seal the exact ordered candidate selection for owner review.

        Supply project_id to use an operator-authorized project binding.

        Use verified export_job_results member pins for project candidates.
        For a configured project, pass review_manifest_path and review_manifest_sha256
        to plan_publication_intent as part of publication. For standalone work, use
        the sealed manifest pin in a read-only publish_approved_set plan.
        The optional labeled PNG overview is stored in the packet. Supply
        native_overview_member_ids to seal a separate horizontal, native-size
        PNG with exact per-panel readback evidence in the manifest.

        Use the returned write_arguments to write the verified packet. Carry-forwards must
        match a member in the pinned active SET_MANIFEST.json. The packet awaits owner review.
        """
        try:
            if execution == "write":
                _validate_sha256(expected_plan_sha256)
            scope = project_scope(config, project_id, release_root)
            spec, release, working = _normalize(
                release_root, candidates_path, release_version, expected_member_ids, selection,
                expected_current_manifest_sha256, overview, version_token=None,
                native_overview_member_ids=native_overview_member_ids,
            )
            if scope is not None:
                authorize_working(scope, working)
                spec["project_id"] = project_id
            selection_id = plan_sha256(spec)
            destination = ["_For_Approval", release_version]
            with open_lifecycle_root(root, scope, execution) as root_fd:
                with _checked_directory(root_fd, working) as work_fd:
                    with _operation_lock(work_fd) if execution == "write" else nullcontext():
                        manifest = None
                        if execution == "write":
                            manifest = _completed_retry(
                                work_fd, destination, selection_id, spec, expected_plan_sha256,
                            )
                        if manifest is None:
                            for row in selection:
                                _validate_version_token(
                                    row.published_filename, release_version,
                                    scope.publication_version_token if scope else "legacy",
                                )
                            with _checked_directory(root_fd, release):
                                manifest, files = _build_packet(root_fd, spec, release)
                            digest = sha256(files[REVIEW_MANIFEST]).hexdigest()
                            if execution == "write":
                                if expected_plan_sha256 != digest:
                                    raise ValueError("The plan changed. Run a fresh plan before writing.")
                                with _checked_directory(work_fd, destination, create=True) as parent:
                                    _publish(parent, selection_id, files, manifest, native_overview_member_ids)
                            else:
                                try:
                                    with _checked_directory(work_fd, destination) as parent:
                                        _check_alias(parent, selection_id)
                                        if selection_id in os.listdir(parent):
                                            _verify_packet(parent, selection_id, files, {*files, "members/"})
                                except FileNotFoundError:
                                    pass
                        else:
                            digest = expected_plan_sha256
            packet_path = "/".join([*working, *destination, selection_id])
            return {
                "state": "completed" if execution == "write" else "planned",
                "selection_id": selection_id,
                "plan_sha256": digest,
                "packet_path": packet_path,
                "review_manifest_path": f"{packet_path}/{REVIEW_MANIFEST}",
                "review_manifest_sha256": digest,
                "manifest": manifest,
                "write_arguments": {**spec, "execution": "write", "expected_plan_sha256": digest},
            }
        except ValueError as exc:
            raise ActionableToolError(str(exc)) from exc
        except OSError as exc:
            raise ActionableToolError(
                "Check release and working folder access, symbolic links, free space, "
                "and atomic rename support in the project root."
            ) from exc
