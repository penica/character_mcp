"""Plan and install pinned job results under a bound project directory."""

import fcntl
import json
import os
import re
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import PurePosixPath
from typing import Annotated, Literal

from mcp.server.mcpserver import Image as MCPImage
from mcp.types import CallToolResult, TextContent
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from typing_extensions import NotRequired, TypedDict

from approval_set import PROTECTED, _check_alias, _checked_directory, _name_key, _path_parts
from artifact_io import SnapshotTooLarge, _read_file, _validate_sha256, canonical_json, hash_snapshot, plan_sha256
from bundle_provenance import collect_outputs
from edit_record import BundleRef, Digest, ExportedSetProvenance, FileRef, Identifier, RecordModel, decode_version
from file_inspection import MAX_BYTES as INSPECT_MAX_BYTES
from file_inspection import MAX_PIXELS as INSPECT_MAX_PIXELS
from file_inspection import MAX_TEXT_BYTES
from project_config import PORTABLE_ID, ProjectConfig
from project_governance import PUBLICATION_STATUS_TARGETS
from project_stage import MAX_INPUTS, MAX_MEMBER_BYTES, MAX_PIXELS, MAX_TOTAL_BYTES
from publish_approved_set import _atomic_file, _validate_tree
from review_images import PREVIEW_LIMIT

PROTECTED_NAMES = PROTECTED | {
    "approval", "approvals", "archives", "_archive", "artifact-packets", "published",
    "archive_index.json", "prepare_complete.json",
}
PROTECTED_TOKEN = re.compile(r"(?:^|[_. -])(manifest|approval|approved|archive|archives)(?:$|[_. -])")
PROTECTED_STATUS_PATHS = frozenset(map(_name_key, PUBLICATION_STATUS_TARGETS))
MAX_NAMED_PREVIEWS = 4
BUNDLE_ROLES = {"bundle-index", "edit-record", "edit-summary"}
ARCHIVE_TIMESTAMP = re.compile(r"[0-9]{4}(?:-[0-9]{2}){4}")


class ProjectOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_path: str
    role: str
    destination: str
    group: Identifier | None = None
    expected_sha256: str | None = Field(
        default=None, description="Job file SHA-256. Plan discovers an omitted pin. Write requires the reviewed pin."
    )


class ExportBundle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bundle_id: Identifier
    record_ref: FileRef | None = None
    generate_markdown: bool = False
    automatic: Literal[True] | None = None
    portable: Literal[True] | None = Field(default=None, description="Include exact dependency mappings in the index.")


class BundleCandidateMismatch(ValueError):
    """The selected export candidate differs from the record's candidate pin."""


class ProjectLockBusy(ValueError):
    """Another cooperating operation holds the project-directory lock."""


@contextmanager
def project_directory_lock(project_fd):
    """Hold the nonblocking project lock on a freshly opened bound directory fd."""
    try:
        fcntl.flock(project_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        raise ProjectLockBusy("Another operation holds the project lock. Retry the same arguments.") from exc
    try:
        yield
    finally:
        fcntl.flock(project_fd, fcntl.LOCK_UN)


def _bounded_parts(path):
    parts = _path_parts(path)
    if len(parts) > 64 or len(path.encode("utf-8")) > 4096:
        raise ValueError("Use a relative path of at most 64 components and 4096 bytes.")
    return parts


def _destination_parts(config, path, role, allow_markdown, *, bundle=False, generated_markdown=False):
    parts = _bounded_parts(path)
    keys = list(map(_name_key, parts))
    if any(key in PROTECTED_NAMES or PROTECTED_TOKEN.search(key) or ARCHIVE_TIMESTAMP.fullmatch(key) for key in keys):
        raise ValueError("Choose a destination outside protected manifests, approvals and archives.")
    if "/".join(keys) in PROTECTED_STATUS_PATHS:
        raise ValueError("Protected publication status documents require an exact governance grant.")
    namespace = config.evidence_bundles
    if namespace and not bundle:
        reserved = list(map(_name_key, _bounded_parts(namespace.qc_root)))
        if keys[:len(reserved)] == reserved:
            raise ValueError("Use the configured bundle interface within the reserved QC bundle root.")
    suffix = PurePosixPath(path).suffix.lower()
    if _name_key(role) == "candidate":
        if suffix != ".png":
            raise ValueError("Export the candidate as a PNG.")
        directories = config.candidate_dirs
    elif suffix in {".png", ".json"} or (
        suffix == ".md" and (generated_markdown or (config.allow_markdown and allow_markdown))
    ):
        directories = config.qc_dirs
    else:
        raise ValueError("Export PNG or JSON evidence, or enable Markdown (.md) in both the server configuration and request.")
    if not any(path.startswith(directory + "/") for directory in directories):
        raise ValueError("Choose a configured candidate directory for a candidate PNG or a QC directory for evidence.")
    return parts


def _read_at(root_fd, parts, limit):
    with _checked_directory(root_fd, parts[:-1]) as folder:
        _check_alias(folder, parts[-1])
        return _read_file(folder, parts[-1:], limit)


def _destination_hash(project_fd, parts):
    try:
        return sha256(_read_at(project_fd, parts, MAX_MEMBER_BYTES)).hexdigest()
    except FileNotFoundError:
        return None


def _reject_json_constant(value):
    raise ValueError("JSON numbers must be finite.")


def _decode(data, suffix, preview, *, inspectable):
    if suffix == ".png":
        with Image.open(BytesIO(data), formats=["PNG"]) as image:
            max_pixels = INSPECT_MAX_PIXELS if inspectable else MAX_PIXELS
            if image.width * image.height > max_pixels or image.n_frames != 1:
                raise ValueError("Select a single-frame PNG within the decoded pixel limit.")
            image.load()
            if preview:
                thumbnail = image.convert("RGBA")
                thumbnail.thumbnail((PREVIEW_LIMIT, PREVIEW_LIMIT), Image.Resampling.LANCZOS)
                with BytesIO() as buffer:
                    thumbnail.save(buffer, format="PNG")
                    return buffer.getvalue(), {
                        "width": thumbnail.width, "height": thumbnail.height,
                        "reduced": thumbnail.size != image.size,
                    }
    else:
        decoded = data.decode("utf-8")
        if suffix == ".json":
            document = json.loads(decoded, parse_constant=_reject_json_constant)
            if inspectable:
                canonical_json(document)
    return None


def _block(code, message, **context):
    return {"code": code, "message": message, **context}


def _prepare_request(config, outputs, execution, selected_roles, allow_markdown, bundle):
    if len(outputs) > MAX_INPUTS or (not outputs and not (bundle and bundle.record_ref)):
        raise ValueError(f"Supply 1–{MAX_INPUTS} outputs or a bundle record_ref.")
    roles = [row.role for row in outputs]
    if any(not PORTABLE_ID.fullmatch(role) for role in roles) or len(set(map(_name_key, roles))) != len(roles):
        raise ValueError("Supply unique portable role identifiers of 1–64 characters.")
    if any(not any(
        row.role == role and PurePosixPath(row.destination).suffix.lower() == ".png" for row in outputs
    ) for role in selected_roles):
        raise ValueError("Select the exact role of a PNG output for each preview.")
    namespace = config.evidence_bundles
    bundle_root = None
    if bundle:
        if not namespace:
            raise ValueError("Ask the operator to configure evidence bundles.")
        bundle_root = f"{namespace.qc_root}/{bundle.bundle_id}"
        if bundle.record_ref and bundle.record_ref.root != "job":
            raise ValueError("Supply the job record_ref returned by record_edit.")
        if bundle.generate_markdown and not (namespace.generated_markdown and bundle.record_ref):
            raise ValueError("Generated Markdown requires operator permission and a pinned edit record.")
        if set(map(_name_key, roles)) & BUNDLE_ROLES:
            raise ValueError("Choose roles outside the reserved bundle roles.")
    paths = []
    for row in outputs:
        if execution == "write" or row.expected_sha256 is not None:
            _validate_sha256(row.expected_sha256)
        source = _bounded_parts(row.job_path)
        grouped = bundle is not None and _name_key(row.role) != "candidate"
        if grouped:
            group = namespace.groups.get(row.group)
            if group is None or not row.destination.startswith(f"{bundle_root}/{group}/"):
                raise ValueError("Place each bundle evidence file below its configured group directory.")
        elif row.group is not None:
            raise ValueError("Use group only for bundle QC evidence.")
        destination = _destination_parts(
            config, row.destination, row.role, allow_markdown and not bundle, bundle=grouped,
        )
        if PurePosixPath(row.job_path).suffix.lower() != PurePosixPath(row.destination).suffix.lower():
            raise ValueError(f"Use matching file extensions for role {row.role!r}.")
        paths.append((source, destination))
    generated = {}
    if bundle:
        generated["bundle-index"] = f"{bundle_root}/index.json"
        if bundle.record_ref:
            generated["edit-record"] = f"{bundle_root}/record.json"
        if bundle.generate_markdown:
            generated["edit-summary"] = f"{bundle_root}/record.md"
        for role, destination in generated.items():
            _destination_parts(
                config, destination, role, False, bundle=True, generated_markdown=role == "edit-summary",
            )
    _validate_tree([row.destination for row in outputs] + list(generated.values()))
    _validate_tree(list(dict.fromkeys(row.job_path for row in outputs)))
    return paths, generated


def _generated_row(role, destination, data):
    return {
        "role": role, "destination": destination, "expected_sha256": sha256(data).hexdigest(),
        "bytes": len(data), "state": "unexamined",
    }


def _bundle_snapshots(config, job_fd, bundle, generated, items, remaining, dependencies):
    members = []
    if bundle.record_ref:
        ref = bundle.record_ref
        data = _read_at(job_fd, _bounded_parts(ref.path), min(remaining, MAX_TEXT_BYTES))
        if sha256(data).hexdigest() != ref.sha256:
            raise ValueError("Edit record hash changed.")
        record = decode_version(data, config, ref.path)
        provenance = record.provenance
        candidates = [item for item in items if _name_key(item["role"]) == "candidate"]
        if isinstance(provenance, ExportedSetProvenance):
            exported = {
                (member.candidate.path, member.export.path, member.export.sha256)
                for member in provenance.members if member.candidate.root == "job"
            }
            if any((row["job_path"], row["destination"], row["expected_sha256"]) not in exported for row in candidates):
                raise BundleCandidateMismatch
            summary_status = (
                f"Members: {len(provenance.members)}\n\n"
                f"Aggregate image verification: `{provenance.aggregate_outcome}`\n\n"
                f"Outstanding actions: {len(provenance.outstanding_actions)}\n\n"
                f"See `record.json` (SHA-256 `{ref.sha256}`) for member pins and outstanding actions.\n"
            )
        else:
            if provenance.candidate and any(row["expected_sha256"] != provenance.candidate.sha256 for row in candidates):
                raise BundleCandidateMismatch
            summary_status = (
                f"Technical: `{provenance.technical.state}`\n\n"
                f"Artistic: `{provenance.artistic.state}`\n\n"
                f"Next action: `{provenance.next_action.action}`\n\n"
                f"See `record.json` (SHA-256 `{ref.sha256}`) for provenance and the next action's instructions.\n"
            )
        members.append((_generated_row("edit-record", generated["edit-record"], data), data))
        if bundle.generate_markdown:
            summary = (
                "# Edit record\n\n"
                f"Record: `{record.record_id}` version {record.version}\n\n"
                f"Phase: `{provenance.phase}`\n\n"
                f"{summary_status}"
            ).encode("utf-8")
            members.append((_generated_row("edit-summary", generated["edit-summary"], summary), summary))

    index_document = {
        "contract": "export_job_results/bundle/v1",
        "project_id": config.project_id, "job_id": config.job_id, "bundle_id": bundle.bundle_id,
        "record_ref": bundle.record_ref.model_dump(mode="json") if bundle.record_ref else None,
        "members": [
            {
                "role": item["role"], "group": item.get("group"), "path": item["destination"],
                "sha256": item["expected_sha256"], "bytes": item["bytes"],
            }
            for item in [*items, *(row for row, _ in members)]
        ],
    }
    external_bytes = 0
    if bundle.portable:
        index_document["contract"] = "export_job_results/bundle/v2"
        mappings = {}
        for item in items:
            key = ("job", item["job_path"], item["expected_sha256"])
            mappings.setdefault(key, []).append(item["destination"])
        if bundle.record_ref:
            ref = bundle.record_ref
            mappings.setdefault(("job", ref.path, ref.sha256), []).append(generated["edit-record"])
        index_document["dependencies"] = [
            {
                "source": {"root": root, "path": path, "sha256": digest},
                "project_paths": mappings.get((root, path, digest), [path] if root == "project" else []),
            }
            for root, path, digest in sorted(dependencies.keys() | mappings.keys())
        ]
        external_bytes = sum(size for (root, _, _), size in dependencies.items() if root == "project")
    index = canonical_json(index_document) + b"\n"
    if bundle.portable and (
        len(index) > MAX_TEXT_BYTES or len(index) + sum(len(data) for _, data in members) + external_bytes > remaining
    ):
        raise ValueError("Portable evidence exceeds the bundle readback budget.")
    if bundle.portable:
        index_ref = BundleRef(
            bundle_id=bundle.bundle_id,
            index=FileRef(root="project", path=generated["bundle-index"], sha256=sha256(index).hexdigest()),
        )
        _index_layout(config, index_ref, BundleIndex.model_validate(index_document))
    # Reserve the bundle ID before installing members. Its index specifies expected bytes.
    return [(_generated_row("bundle-index", generated["bundle-index"], index), index), *members]


def _source_snapshot(job_fd, source, item, limit, preview, *, inspectable=False):
    context = {"role": item["role"], "job_path": item["job_path"]}
    expected = item.get("expected_sha256")
    suffix = PurePosixPath(item["job_path"]).suffix.lower()
    if inspectable:
        limit = min(limit, INSPECT_MAX_BYTES if suffix == ".png" else MAX_TEXT_BYTES)
    try:
        data = _read_at(job_fd, source, limit)
    except FileNotFoundError:
        return None, None, _block(
            "stale_source" if expected else "missing_source",
            "Restore the job file or plan with a replacement.", **context,
        )
    except (OSError, ValueError):
        return None, None, _block(
            "invalid_source", "Use a bounded, readable job file without symlinks or name aliases.", **context,
        )
    actual = sha256(data).hexdigest()
    if expected is not None and actual != expected:
        return None, None, _block(
            "stale_source", "Restore the pinned bytes or review a fresh plan.",
            expected_sha256=expected, actual_sha256=actual, **context,
        )
    item["expected_sha256"] = actual
    item["bytes"] = len(data)
    try:
        thumbnail = _decode(data, suffix, preview, inspectable=inspectable)
    except (OSError, ValueError, SyntaxError, RecursionError, Image.DecompressionBombError):
        return None, None, _block("invalid_format", "Supply a readable file of the requested format.", **context)
    return data, thumbnail, None


def _destination_conflict(item, actual):
    return _block(
        "destination_conflict", "Choose a new destination or restore the expected bytes and retry.",
        role=item["role"], destination=item["destination"],
        actual_sha256=actual, expected_sha256=item["expected_sha256"],
    )


def _inspect_destination(project_fd, destination, item):
    try:
        actual = _destination_hash(project_fd, destination)
    except (OSError, ValueError):
        item["state"] = "unverified"
        return _block(
            "invalid_destination", "Choose a readable destination without links, aliases or file size violations.",
            role=item["role"], destination=item["destination"],
        )
    if actual is None:
        item["state"] = "missing"
    elif item.get("expected_sha256") is None:
        item.update(state="present_unverified", actual_sha256=actual)
    elif actual == item["expected_sha256"]:
        item["state"] = "verified"
    else:
        item.update(state="conflict", actual_sha256=actual)
        return _destination_conflict(item, actual)
    return None


def _install_verified(project_fd, destination, item, data):
    with _checked_directory(project_fd, destination[:-1], create=True) as folder:
        name = destination[-1]
        if item["state"] == "missing":
            _atomic_file(folder, name, data)
        else:
            # A prior call may have stopped after rename and before syncing its parent.
            os.fsync(folder)
        actual = _destination_hash(folder, [name])
        if actual != item["expected_sha256"]:
            raise ValueError("Destination did not verify.")
        return actual


def _export_locked(
    config, project_fd, job_fd, paths, request, execution, expected_plan_sha256, result, generated, explicit_count, dependencies,
):
    snapshots = []
    previews = {}
    selected_roles = request.get("preview_roles") or ([request["preview_role"]] if request["preview_role"] else [])
    remaining = MAX_TOTAL_BYTES
    items = result["outputs"]
    blockers = result["blockers"]
    for (source, destination), item in zip(paths, items):
        data, thumbnail, source_blocker = _source_snapshot(
            job_fd, source, item, min(MAX_MEMBER_BYTES, remaining), item["role"] in selected_roles,
            inspectable=bool(generated),
        )
        if source_blocker:
            blockers.append(source_blocker)
        else:
            remaining -= len(data)
        snapshots.append((destination, item, data))
        if thumbnail is not None:
            previews[item["role"]] = thumbnail

    ready = all(data is not None for _, _, data in snapshots)
    bundle_items = []
    if ready and generated:
        try:
            bundle = ExportBundle.model_validate(request["bundle"])
            bundle_items = _bundle_snapshots(config, job_fd, bundle, generated, items, remaining, dependencies)
        except BundleCandidateMismatch:
            ready = False
            blockers.append(_block(
                "bundle_candidate_mismatch", "Use the exact candidate bytes pinned in the edit record.",
            ))
        except (OSError, ValueError) as exc:
            ready = False
            message = str(exc) if isinstance(exc, ValueError) else "Restore the exact readable record and its job pin."
            blockers.append(_block("invalid_bundle_record", message))

    # The index reserves the bundle ID across interrupted or competing writes.
    augmented = [(_bounded_parts(row["destination"]), row, data) for row, data in bundle_items]
    result["outputs"] = items + [row for row, _ in bundle_items]
    snapshots = augmented[:1] + snapshots + augmented[1:]
    for destination, item, _ in snapshots:
        destination_blocker = _inspect_destination(project_fd, destination, item)
        if destination_blocker:
            blockers.append(destination_blocker)

    if ready or (execution == "write" and not generated):
        request["outputs"] = [
            {field: item[field] for field in ("job_path", "destination", "role", "expected_sha256", "group") if field in item}
            for item in items
        ]
        reviewed = {"contract": "export_job_results/v1", **request}
        if bundle_items:
            reviewed["generated"] = [
                [row["role"], row["destination"], row["expected_sha256"]] for row, _ in bundle_items
            ]
        digest = plan_sha256(reviewed)
        if execution == "write" and expected_plan_sha256 != digest:
            blockers.append(_block("plan_mismatch", "Pass the digest and exact write_arguments from the reviewed plan."))
        else:
            write_arguments = {**request, "execution": "write", "expected_plan_sha256": digest}
            write_arguments["outputs"] = request["outputs"][:explicit_count]
            result.update(plan_sha256=digest, write_arguments=write_arguments)
    if blockers:
        if any(item["state"] == "conflict" for item in result["outputs"]):
            result["status"] = "conflict"
        return []
    if bundle_items:
        index = bundle_items[0][0]
        bundle_ref = BundleRef(
            bundle_id=bundle.bundle_id,
            index=FileRef(root="project", path=index["destination"], sha256=index["expected_sha256"]),
        )
        result["bundle_ref"] = bundle_ref.model_dump(mode="json")
    if execution == "plan":
        result["status"] = "planned"
        return []

    for destination, item, data in snapshots:
        try:
            item["destination_sha256"] = _install_verified(project_fd, destination, item, data)
        except (OSError, ValueError):
            failure = _inspect_destination(project_fd, destination, item)
            if item["state"] == "verified":
                item["state"] = "present_unverified"
            blockers.append(failure or _block(
                "install_interrupted", "Check storage access and retry the same write_arguments.",
                role=item["role"], destination=item["destination"],
            ))
            if any(row["state"] in {"verified", "present_unverified", "unverified"} for row in result["outputs"]):
                result["status"] = "partial"
            elif item["state"] == "conflict":
                result["status"] = "conflict"
            return []
        item["state"] = "verified"

    result["status"] = "complete"
    images = []
    metadata = []
    for role in selected_roles:
        preview_bytes, geometry = previews[role]
        selected = next(item for item in items if item["role"] == role)
        metadata.append({
            "role": role, "project_path": selected["destination"], "sha256": selected["destination_sha256"],
            **geometry,
        })
        images.append(preview_bytes)
    if request["preview_role"]:
        result["preview"] = metadata[0]
    if request.get("preview_roles") is not None:
        result["previews"] = metadata
    return images


class IndexedMember(RecordModel):
    role: Identifier
    group: Identifier | None
    path: str
    sha256: Digest
    bytes: Annotated[StrictInt, Field(ge=0, le=MAX_MEMBER_BYTES)]


class DependencyMapping(RecordModel):
    source: FileRef
    project_paths: list[str] = Field(max_length=MAX_INPUTS + 1)


class BundleIndex(RecordModel):
    contract: Literal["export_job_results/bundle/v1", "export_job_results/bundle/v2"]
    project_id: Identifier
    job_id: Identifier
    bundle_id: Identifier
    record_ref: FileRef | None
    members: list[IndexedMember] = Field(max_length=MAX_INPUTS + 2)
    dependencies: list[DependencyMapping] | None = Field(default=None, max_length=2 * MAX_INPUTS + 1)


def _index_layout(config, ref, index):
    namespace = config.evidence_bundles
    root = f"{namespace.qc_root}/{ref.bundle_id}"
    if (index.project_id, index.job_id, index.bundle_id) != (config.project_id, config.job_id, ref.bundle_id):
        raise ValueError("Index identity differs from the binding.")
    if (index.contract.endswith("/v2")) != (index.dependencies is not None):
        raise ValueError("Index dependency contract differs.")
    _validate_tree([ref.index.path, *(member.path for member in index.members)])
    roles = {_name_key(member.role): member for member in index.members}
    if len(roles) != len(index.members) or "bundle-index" in roles:
        raise ValueError("Use unique index roles.")
    for member in index.members:
        role = _name_key(member.role)
        if role in {"edit-record", "edit-summary"}:
            name = "record.json" if role == "edit-record" else "record.md"
            if member.path != f"{root}/{name}" or member.group is not None or not index.record_ref:
                raise ValueError("Invalid generated member destination.")
        elif role == "candidate":
            if member.group is not None:
                raise ValueError("Candidate members cannot have a QC group.")
        else:
            group = namespace.groups.get(member.group)
            if group is None or not member.path.startswith(f"{root}/{group}/"):
                raise ValueError("Index member is outside its configured bundle group.")
        _destination_parts(
            config, member.path, member.role, False, bundle=role != "candidate",
            generated_markdown=role == "edit-summary",
        )
    record = roles.get("edit-record")
    if index.record_ref:
        if index.record_ref.root != "job" or not record or record.sha256 != index.record_ref.sha256:
            raise ValueError("Record copy must match the original job record pin.")

    members = {member.path: member.sha256 for member in index.members}
    sources = set()
    for mapping in index.dependencies or ():
        source, paths = mapping.source, mapping.project_paths
        key = (source.root, source.path)
        if key in sources or len(paths) != len(set(paths)):
            raise ValueError("Use one mapping per exact source.")
        sources.add(key)
        if source.root == "project":
            if paths != [source.path] or source.path == ref.index.path or (
                source.path in members and members[source.path] != source.sha256
            ):
                raise ValueError("Project dependencies must preserve their exact path and pin.")
        elif any(members.get(path) != source.sha256 for path in paths):
            raise ValueError("Job dependencies must map to exact matching bundle members.")


def verify_bundle(config, project_fd, ref, budget=MAX_TOTAL_BYTES):
    """Reconcile a pinned index against bounded project snapshots without opening the job."""
    outputs = []
    blockers = []
    result = {
        "status": "blocked", "project_id": config.project_id, "job_id": config.job_id,
        "bundle_ref": ref.model_dump(mode="json"), "outputs": outputs, "blockers": blockers,
        "bytes_checked": 0,
    }
    namespace = config.evidence_bundles
    if not namespace or ref.index.path != f"{namespace.qc_root}/{ref.bundle_id}/index.json":
        blockers.append(_block("invalid_index_path", "Supply the bundle_ref from a configured bundle export."))
        return result

    def snapshot(path, expected, role, *, document=False, size=None):
        row = {"role": role, "destination": path, "expected_sha256": expected}
        outputs.append(row)
        limit = min(MAX_TEXT_BYTES if document else MAX_MEMBER_BYTES, budget - result["bytes_checked"])
        try:
            parts = _bounded_parts(path)
            if document:
                data = _read_at(project_fd, parts, limit)
                actual, count = sha256(data).hexdigest(), len(data)
            else:
                data = None
                with _checked_directory(project_fd, parts[:-1]) as folder:
                    _check_alias(folder, parts[-1])
                    actual, count, _ = hash_snapshot(folder, parts[-1:], limit)
            result["bytes_checked"] += count
        except FileNotFoundError:
            row["state"] = "missing"
            blockers.append(_block("missing_member", "Restore the exact pinned file.", destination=path))
        except SnapshotTooLarge:
            # A file can grow after the initial size check and consume the read allowance.
            result["bytes_checked"] += limit
            row["state"] = "unverified"
            blockers.append(_block("read_limit", "Check the file size and bundle byte budget.", destination=path))
        except (OSError, ValueError):
            result["bytes_checked"] += limit
            row["state"] = "unverified"
            blockers.append(_block("unreadable_member", "Check storage access and file stability.", destination=path))
        else:
            row.update(actual_sha256=actual, bytes=count)
            if actual != expected or (size is not None and count != size):
                row["state"] = "conflict"
                blockers.append(_destination_conflict(row, actual))
            else:
                row.update(state="verified", destination_sha256=actual)
                return data
        return None

    raw = snapshot(ref.index.path, ref.index.sha256, "bundle-index", document=True)
    if raw is None:
        if outputs[0]["state"] == "conflict":
            result["status"] = "conflict"
        return result
    try:
        index = BundleIndex.model_validate_json(raw)
        if canonical_json(index.model_dump(mode="json", exclude_unset=True)) + b"\n" != raw:
            raise ValueError("Use the exact canonical export index.")
        _index_layout(config, ref, index)
    except (ValueError, RecursionError):
        blockers.append(_block("invalid_index", "Use the pinned index from the original export."))
        return result

    recovery = {
        "index_contract": index.contract,
        "dependencies": [mapping.model_dump(mode="json") for mapping in index.dependencies or ()],
        "unmapped_dependencies": [
            mapping.source.model_dump(mode="json") for mapping in index.dependencies or () if not mapping.project_paths
        ],
    }
    result["recovery"] = recovery
    indexed_paths = {ref.index.path}
    for member in index.members:
        indexed_paths.add(member.path)
        is_record = _name_key(member.role) == "edit-record"
        data = snapshot(member.path, member.sha256, member.role, document=is_record, size=member.bytes)
        if is_record and data is not None:
            try:
                record = decode_version(data, config, index.record_ref.path)
            except (ValueError, RecursionError):
                outputs[-1]["state"] = "unverified"
                blockers.append(_block("invalid_record", "Restore the canonical copied record.", destination=member.path))
            else:
                recovery["record_ref"] = FileRef(root="project", path=member.path, sha256=member.sha256).model_dump()
                recovery["record"] = record.model_dump(mode="json")
    for mapping in index.dependencies or ():
        source = mapping.source
        if source.root == "project" and source.path not in indexed_paths:
            snapshot(source.path, source.sha256, "project-dependency")

    if any(row["state"] == "conflict" for row in outputs):
        result["status"] = "conflict"
    else:
        result["status"] = "partial" if blockers else "complete"
    return result


class ExportPreview(TypedDict):
    role: str
    project_path: str
    sha256: str
    width: int
    height: int
    reduced: bool


class ExportResult(TypedDict):
    status: Literal["blocked", "planned", "conflict", "partial", "complete"]
    outputs: list[dict[str, object]]
    blockers: list[dict[str, str]]
    project_id: NotRequired[str]
    job_id: NotRequired[str]
    plan_sha256: NotRequired[str]
    write_arguments: NotRequired[dict[str, object]]
    preview: NotRequired[dict[str, object]]
    previews: NotRequired[list[ExportPreview]]
    bundle_ref: NotRequired[BundleRef]
    bytes_checked: NotRequired[int]
    recovery: NotRequired[dict[str, object]]


def register_export_job_results(mcp, config: ProjectConfig):
    @mcp.tool(structured_output=True)
    def export_job_results(
        project_id: str,
        job_id: str,
        outputs: list[ProjectOutput] | None = None,
        execution: Literal["plan", "write"] = "plan",
        expected_plan_sha256: str | None = None,
        preview_role: str | None = None,
        allow_markdown: bool = False,
        bundle: ExportBundle | None = None,
        preview_roles: Annotated[list[Identifier], Field(min_length=1, max_length=MAX_NAMED_PREVIEWS)] | None = None,
        bundle_ref: BundleRef | None = None,
    ) -> Annotated[CallToolResult, ExportResult]:
        """Copy job-root outputs to authorized bound-project candidate or QC paths.

        Supply the operator-assigned project_id and job_id. Plan discovers omitted
        source pins. Use its exact write_arguments to write or retry. A complete
        write can include an MCP PNG preview. Use verified candidate pins in prepare_approval_set.
        Pass bundle_ref by itself with the
        binding IDs to verify and recover the evidence using project files only."""
        result = {"status": "blocked", "outputs": [], "blockers": []}
        previews = []
        outputs = outputs or []
        if bundle_ref is not None and (
            outputs or bundle or preview_role is not None or preview_roles is not None
            or allow_markdown or execution != "plan" or expected_plan_sha256 is not None
        ):
            result["blockers"].append(_block("invalid_request", "Use bundle_ref with the binding IDs only."))
        elif project_id != config.project_id or job_id != config.job_id:
            result["blockers"].append(_block("binding_mismatch", "Supply the project_id and job_id assigned to this server."))
        elif bundle_ref is not None:
            try:
                with config.project_root.open() as project_fd, project_directory_lock(project_fd):
                    result = verify_bundle(config, project_fd, bundle_ref)
            except (OSError, ValueError):
                result["blockers"].append(_block("project_unavailable", "Restore project access or retry after locking clears."))
        else:
            result.update(project_id=project_id, job_id=job_id)
            try:
                selected_roles = preview_roles if preview_roles is not None else ([preview_role] if preview_role else [])
                if preview_roles is not None and (preview_role is not None or len(set(preview_roles)) != len(preview_roles)):
                    raise ValueError("Choose distinct preview_roles or a single legacy preview_role.")
                if preview_role == "":
                    raise ValueError("Select the exact role of a PNG output for preview.")
                if not (bundle and bundle.automatic):
                    paths, generated = _prepare_request(
                        config, outputs, execution, selected_roles, allow_markdown, bundle,
                    )
                if execution == "write":
                    _validate_sha256(expected_plan_sha256)
            except ValueError as exc:
                result["blockers"].append(_block("invalid_request", str(exc)))
            else:
                request = {
                    "project_id": project_id, "job_id": job_id, "preview_role": preview_role,
                    "allow_markdown": allow_markdown,
                }
                if bundle is not None:
                    request["bundle"] = bundle.model_dump(mode="json")
                    for field in ("automatic", "portable"):
                        if request["bundle"][field] is None:
                            request["bundle"].pop(field)
                if preview_roles is not None:
                    request["preview_roles"] = preview_roles
                try:
                    with (
                        config.project_root.open() as project_fd, project_directory_lock(project_fd),
                        config.job_root.open() as job_fd,
                    ):
                        explicit_count = len(outputs)
                        dependencies = {} if bundle and bundle.portable else None
                        if bundle and (bundle.automatic or (bundle.portable and bundle.record_ref)):
                            try:
                                if explicit_count > MAX_INPUTS:
                                    raise ValueError(f"Supply at most {MAX_INPUTS} explicit outputs.")
                                collected = collect_outputs(config, job_fd, project_fd, bundle, dependencies)
                                outputs = [*outputs, *(ProjectOutput.model_validate(row) for row in collected)]
                                paths, generated = _prepare_request(
                                    config, outputs, execution, selected_roles, allow_markdown, bundle,
                                )
                            except (OSError, ValueError, RecursionError) as exc:
                                result["blockers"].append(_block("invalid_automatic_bundle", str(exc)))
                        if not result["blockers"]:
                            result["outputs"] = [
                                dict(row.model_dump(exclude_none=True), state="unexamined") for row in outputs
                            ]
                            previews = _export_locked(
                                config, project_fd, job_fd, paths, request, execution, expected_plan_sha256, result,
                                generated, explicit_count, dependencies,
                            )
                except ProjectLockBusy as exc:
                    result["blockers"].append(_block("project_busy", str(exc)))
                except (OSError, ValueError):
                    result["blockers"].append(_block(
                        "root_unavailable", "Ask the operator to restore the project and job roots and check locking support.",
                    ))

        content = [TextContent(type="text", text=json.dumps(result, ensure_ascii=False))]
        content.extend(MCPImage(data=preview, format="png").to_image_content() for preview in previews)
        return CallToolResult(content=content, structured_content=result)

    return export_job_results
