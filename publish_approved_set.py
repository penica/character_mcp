"""Publish an owner-reviewed set with a recoverable, atomic manifest switch."""

import fcntl
import json
import os
import re
import shutil
from contextlib import contextmanager, nullcontext
from datetime import date
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field
from typing_extensions import NotRequired

from approval_set import (
    APPROVED,
    CURRENT_MANIFEST,
    MAX_MEMBER_BYTES,
    MAX_PACKET_BYTES,
    OVERVIEW_NAME,
    OWNER_DECISION_DIR,
    PROTECTED,
    REVIEW_MANIFEST,
    VERSION,
    OverviewPanel,
    SelectionItem,
    _basename,
    _carry_proof,
    _check_alias,
    _checked_directory,
    _json_object,
    _name_key,
    _normalize,
    _path_parts,
    _snapshot,
    _unique,
    _validate_text,
    _validate_version_token,
)
from artifact_io import (
    _packet_entries,
    _parts,
    _read_file,
    _rename_new,
    _validate_sha256,
    canonical_json,
    plan_sha256,
)
from guide_ack import GuideBlockerFields, GuideToken, write_blocker
from native_overview import MAX_STRIP_BYTES, NATIVE_OVERVIEW_NAME, verify_native_overview
from png_snapshot import SIGNATURE, png_header
from project_governance import MAX_DOCUMENT
from protected_edit import ActionableToolError
from publication_identity import (
    identity_policy,
    logical_member_id,
    manifest_policy,
    predecessor_grant,
    predecessor_record,
    registry_rows,
    registry_state,
    release_grants,
    release_registry_mapping,
    require_asset_id,
    require_configured_identity_policy,
    verify_predecessor,
    verify_registry_companions,
)

CONTROL = ".publication"
ARCHIVE_INDEX = "PUBLICATION_ARCHIVE.json"
EXTERNAL = "_project_relative"
MANIFEST_LIMIT = 4 * 1024 * 1024
JOURNAL_LIMIT = 4 * MANIFEST_LIMIT
FILE_LIMIT = MAX_PACKET_BYTES


class OwnerApproval(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["caller_attested"]
    review_manifest_sha256: str
    release_version: str
    date: date
    scope: str
    intended_use: str
    limitations: list[str]
    evidence_reference: str
    publication_review_sha256: str | None = None


RequestId = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")]


class DecisionRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: RequestId
    sha256: str


class DerivedFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    published_path: str
    sha256: str
    role: str
    review_path: str | None = None
    project_path: str | None = None


class PriorDerivedPin(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str
    sha256: str


def _digest(data):
    return sha256(data).hexdigest()


def _object(raw):
    try:
        value = json.loads(raw, object_pairs_hook=_json_object)
        if isinstance(value, dict):
            return value
    except (ValueError, RecursionError):
        pass
    raise ValueError("Supply a valid JSON object with unique keys.")


def _optional(root, parts, limit):
    try:
        with _checked_directory(root, parts[:-1]) as folder:
            _check_alias(folder, parts[-1])
            return _read_file(folder, parts[-1:], limit)
    except FileNotFoundError:
        return None


def _manifest_pin(raw):
    return None if raw is None else _digest(raw)


def _is_under(parts, parent):
    return list(map(_name_key, parts[:len(parent)])) == list(map(_name_key, parent))


def _publication_path_parts(path):
    for part in _parts(path):
        key = _name_key(part)
        if key in {CONTROL, OWNER_DECISION_DIR.casefold()} or key.startswith(f"{CONTROL}-"):
            raise ValueError(f"Publication path {path!r} uses reserved transaction state.")
    return _path_parts(path)


def _validate_tree(paths):
    """Check normalized aliases at every level and reject file/directory overlaps."""
    entries = {}
    files = set()
    directories = set()
    for path in paths:
        parts = _path_parts(path)
        key = tuple(map(_name_key, parts))
        if key in files:
            raise ValueError(f"Conflicting destination or file alias at {path!r}.")
        files.add(key)
        for size in range(1, len(parts) + 1):
            prefix = key[:size]
            spelling = parts[:size]
            if entries.setdefault(prefix, spelling) != spelling:
                raise ValueError(f"Conflicting destination or directory alias at {path!r}.")
            if size < len(parts):
                directories.add(prefix)
    if directories & files:
        raise ValueError("A publication path is both a file and a directory.")


def _review_packet(root, spec, release):
    parts = _path_parts(spec["review_manifest_path"])
    raw = _snapshot(root, parts, spec["review_manifest_sha256"], MANIFEST_LIMIT)
    review = _object(raw)
    members = review.get("members")
    if (
        type(review.get("schema_version")) is not int
        or review["schema_version"] != 1
        or review.get("state") != "pending_owner_review"
        or review.get("release_root") != spec["release_root"]
        or review.get("release_version") != spec["release_version"]
        or not isinstance(members, list)
        or not all(isinstance(row, dict) for row in members)
    ):
        raise ValueError("Supply a matching review manifest v1 from prepare_approval_set.")
    review_prior = review.get("expected_current_manifest_sha256")
    if review_prior is not None and review_prior != spec["expected_current_manifest_sha256"]:
        raise ValueError("The review packet pins a different prior active manifest.")
    ids = review.get("expected_member_ids")
    working = review.get("candidates_path")
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids) or not isinstance(working, str):
        raise ValueError("The review manifest must declare expected member IDs and a working path.")
    overview = review.get("overview")
    if "overview" in review and (
        not isinstance(overview, dict) or overview.get("path") != OVERVIEW_NAME
        or not isinstance(overview.get("panels"), list) or not overview["panels"]
    ):
        raise ValueError("The review manifest has an invalid overview.")
    native = review.get("native_overview")
    native_ids = None
    if "native_overview" in review:
        if (
            not isinstance(native, dict) or native.get("path") != NATIVE_OVERVIEW_NAME
            or not isinstance(native.get("panels"), list) or not native["panels"]
            or not all(isinstance(panel, dict) and isinstance(panel.get("member_id"), str)
                       for panel in native["panels"])
        ):
            raise ValueError("The review manifest has an invalid native overview.")
        native_ids = [panel["member_id"] for panel in native["panels"]]
    fields = SelectionItem.model_fields
    selection = [SelectionItem.model_validate({k: row[k] for k in fields if k in row}) for row in members]
    normalized, _, working_parts = _normalize(
        spec["release_root"], working, spec["release_version"], ids, selection, review_prior,
        [OverviewPanel.model_validate(panel) for panel in overview["panels"]] if overview else [], version_token=None,
        native_overview_member_ids=native_ids,
    )
    if review.get("project_id") != spec.get("project_id"):
        raise ValueError("The review packet belongs to a different lifecycle route.")
    if "project_id" in spec:
        normalized["project_id"] = spec["project_id"]
    selection_id = plan_sha256(normalized)
    if review.get("selection_id") != selection_id or parts != [
        *working_parts, "_For_Approval", spec["release_version"], selection_id, REVIEW_MANIFEST,
    ]:
        raise ValueError("The review manifest path or selection identity is invalid.")
    snapshots = {}
    records = {}
    remaining = MAX_PACKET_BYTES
    for row, item in zip(members, selection, strict=True):
        review_path = f"members/{_path_parts(item.source_path)[-1]}"
        if (row.get("review_copy_path") != review_path or type(row.get("size_bytes")) is not int
                or type(row.get("carry_forward")) is not bool):
            raise ValueError("The review manifest has an invalid member copy path or size.")
        data = _snapshot(root, [*parts[:-1], *_path_parts(review_path)], item.sha256,
                         min(remaining, MAX_MEMBER_BYTES))
        if len(data) != row["size_bytes"]:
            raise ValueError("A review copy size differs from the review manifest.")
        remaining -= len(data)
        snapshots[review_path] = data
        records["/".join([*release, item.published_filename])] = item.sha256
    if overview:
        snapshots[OVERVIEW_NAME] = _snapshot(root, [*parts[:-1], OVERVIEW_NAME],
                                            overview.get("sha256"), min(remaining, MAX_MEMBER_BYTES))
        remaining -= len(snapshots[OVERVIEW_NAME])
    if native_ids is not None:
        data = _snapshot(root, [*parts[:-1], NATIVE_OVERVIEW_NAME], native.get("sha256"),
                         min(remaining, MAX_STRIP_BYTES))
        by_id = {row["member_id"]: row for row in members}
        panels = [(by_id[key], snapshots[by_id[key]["review_copy_path"]]) for key in native_ids]
        if canonical_json(verify_native_overview(data, panels)) != canonical_json(native):
            raise ValueError("The sealed native overview evidence differs from its reopened pixels.")
        snapshots[NATIVE_OVERVIEW_NAME] = data
        remaining -= len(data)
    derived_data = {}
    for row in spec["derived_files"]:
        if "review_path" in row:
            path = row["review_path"]
            if path not in snapshots:
                raise ValueError("A review-relative derivative must name a file sealed by the review manifest.")
            data = snapshots[path]
        else:
            source = _path_parts(row["project_path"])
            if _is_under(source, parts[:-1]):
                raise ValueError("Use a review-relative source for files inside the review packet.")
            data = _snapshot(root, source, row["sha256"], remaining)
            remaining -= len(data)
        if _digest(data) != row["sha256"]:
            raise ValueError("The derived source pin differs from its reviewed bytes.")
        if row["published_path"] in records:
            raise ValueError("A derivative collides with a member or another derivative.")
        derived_data[row["published_path"]] = data
        records[row["published_path"]] = row["sha256"]

    _validate_tree([*snapshots, REVIEW_MANIFEST])
    entries = {*snapshots, REVIEW_MANIFEST}
    for path in snapshots:
        source = _path_parts(path)
        entries.update("/".join(source[:i]) + "/" for i in range(1, len(source)))
    with _checked_directory(root, parts[:-1]) as folder:
        if _packet_entries(folder) != entries:
            raise ValueError("Review packet contains files outside its manifest.")
    files = {
        "/".join([*release, row["published_filename"]]): snapshots[row["review_copy_path"]]
        for row in members
    }
    files.update(derived_data)
    _validate_tree(records)
    return review, records, files, working_parts


def _verify_original_sources(root, members):
    for row in members:
        _snapshot(root, _path_parts(row["source_path"]), row["sha256"], MAX_MEMBER_BYTES)


def _prior_files(prior, release, pins):
    version = prior.get("release_version")
    if not isinstance(version, str) or not re.fullmatch(r"v\.?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", version):
        raise ValueError("The active manifest must declare a prior release version.")
    for record in (prior, prior.get("approval", {})):
        if not isinstance(record, dict) or any(
            record.get(key) is not None and str(record[key]).casefold() not in APPROVED
            for key in ("status", "state", "approval_status")
        ) or any(record.get(key) is False for key in ("active", "is_active")):
            raise ValueError("Supersession requires an active approved manifest.")
    rows = prior.get("members")
    if not isinstance(rows, list) or not rows or not all(isinstance(row, dict) for row in rows):
        raise ValueError("The active manifest must list published member objects.")
    declared = [("/".join([*release, _basename(row.get("published_filename"))]), row.get("sha256"), False)
                for row in rows]
    derived = prior.get("derived_files", [])
    if not isinstance(derived, list):
        raise ValueError("The active manifest's derived_files must be a list.")
    for row in derived:
        if not isinstance(row, dict):
            raise ValueError("The active manifest has an invalid derivative entry.")
        declared.append((row.get("published_path"), row.get("sha256"), True))
    for key in ("overview", "derived_overview", "package"):
        row = prior.get(key)
        if row is None:
            continue
        if not isinstance(row, dict):
            raise ValueError(f"The active manifest has an invalid {key} entry.")
        path = row.get("path")
        if row.get("published_filename") is not None:
            local = "/".join([*release, _basename(row["published_filename"])])
            if path is not None and path != local:
                raise ValueError(f"The active manifest has ambiguous {key} paths.")
            path = local
        declared.append((path, row.get("sha256"), True))
    supplied = {row["path"]: row["sha256"] for row in pins}
    _unique([row["path"] for row in pins], "prior derivative paths")
    old = {}
    for path, digest, derivative in declared:
        parts = _publication_path_parts(path)
        keys = set(map(_name_key, parts))
        if keys.intersection({"approved", "archive", _name_key(CURRENT_MANIFEST), _name_key(REVIEW_MANIFEST)}):
            raise ValueError(f"Prior file {path!r} uses a reserved path.")
        if "_for_approval" in keys and any(re.fullmatch(r"[0-9a-f]{64}", part) for part in parts):
            raise ValueError("An active derivative cannot retire an immutable review packet file.")
        if derivative and digest is None:
            digest = supplied.pop(path, None)
            if digest is None:
                raise ValueError(f"Supply a prior_derived_pins entry for {path!r}.")
        _validate_sha256(digest)
        old[path] = digest
    _validate_tree([path for path, _, _ in declared])
    if supplied:
        raise ValueError("Prior derivative pins must match declared legacy derivatives missing a hash.")
    return version.replace("v.", "v"), rows, old


def _new_manifest(spec, review, prior, prior_members, archive, policy, files):
    # Only logical descriptors transfer to a new release. Evidence belongs to the reviewed selection.
    manifest = {key: prior[key] for key in ("set", "set_id", "set_name", "character", "character_id", "backdrop")
                if key in prior}
    by_id = {}
    for previous in prior_members:
        member_id = logical_member_id(previous)
        if member_id is None:
            continue
        if not isinstance(member_id, str) or _name_key(member_id) in by_id:
            raise ValueError("Resolve ambiguous logical member IDs in the prior manifest.")
        by_id[_name_key(member_id)] = previous
    members = []
    used_ids = set()
    for row in review["members"]:
        old = by_id.get(_name_key(row["member_id"]), {})
        if old and logical_member_id(old) != row["member_id"]:
            raise ValueError(f"Use the exact logical member ID {row['member_id']!r} from the prior manifest.")
        member = {key: old[key] for key in ("view", "member", "angle", "angle_degrees") if key in old}
        member.update(
            member_id=row["member_id"], published_filename=row["published_filename"],
            release_version=spec["release_version"], sha256=row["sha256"], size_bytes=row["size_bytes"],
            source_revision=row["source_revision"], review_copy_path=row["review_copy_path"],
            carry_forward=row["carry_forward"],
        )
        data = files[f"{spec['release_root']}/{row['published_filename']}"]
        if row["published_filename"].lower().endswith(".png") and (policy or data.startswith(SIGNATURE)):
            header = png_header(data)
            member.update(width=header["width"], height=header["height"])
        if row["carry_forward"]:
            member["carry_forward_proof"] = row["carry_forward_proof"]
        else:
            member.update(source_candidate_path=row["source_path"], source_candidate_revision=row["source_revision"])
        if policy:
            asset_id = policy.asset_id(row["sha256"])
            if asset_id in used_ids:
                raise ValueError(f"Ambiguous duplicate encoded content for {asset_id!r} in the selected members.")
            used_ids.add(asset_id)
            member["asset_id"] = asset_id
            if old:
                member["prior_member"] = predecessor_record(spec["release_root"], old, archive)
        elif old.get("sha256") == row["sha256"] and "asset_id" in old:
            member["asset_id"] = old["asset_id"]
        members.append(member)
    if policy:
        manifest["asset_id_policy"] = policy.model_dump()
    approval = spec["owner_approval"]
    if approval is not None:
        manifest.update(
            release_date=approval["date"], scope=approval["scope"], approval=approval,
            limitations=approval["limitations"], intended_applications=[approval["intended_use"]],
        )
    derived = spec["derived_files"]
    if native := review.get("native_overview"):
        derived = [
            {**row, "width": native["width"], "height": native["height"], "panels": [
                {"member_id": panel["member_id"], "sha256": panel["source_sha256"], "box_xyxy": panel["box"]}
                for panel in native["panels"]
            ]} if row.get("review_path") == native["path"] else row
            for row in derived
        ]
    manifest.update(
        schema_version=1, release_root=spec["release_root"], release_version=spec["release_version"],
        status="approved_active",
        members=members, derived_files=derived, supersedes=archive,
        review_packet={"path": spec["review_manifest_path"], "sha256": spec["review_manifest_sha256"],
                       "selection_id": review["selection_id"]},
    )
    return manifest


def _archive_spec(release, version, old, prior_pin):
    parent = [*release, "Approved", version]
    manifest_path = "/".join([*parent, CURRENT_MANIFEST])
    files = {}
    for path, digest in old.items():
        parts = _path_parts(path)
        relative = parts[len(release):] if _is_under(parts, release) else [EXTERNAL, *parts]
        if _name_key(relative[0]) in {_name_key(ARCHIVE_INDEX), _name_key(CURRENT_MANIFEST)} or (
            _is_under(parts, release) and _name_key(relative[0]) == _name_key(EXTERNAL)
        ):
            raise ValueError("An active file collides with reserved publication archive metadata.")
        files[path] = {"archived_path": "/".join([*parent, *relative]), "sha256": digest}
    _validate_tree([manifest_path, *(row["archived_path"] for row in files.values())])
    return {"release_version": version, "archive_path": "/".join(parent),
            "archived_manifest_path": manifest_path, "archived_manifest_sha256": prior_pin,
            "archived_files": files}


def _identity_grants(intent, scope, *, root=None):
    """Bind the applicable exact grants, optionally checking pre-publication registry state."""
    policy = identity_policy(scope)
    manifest = intent["manifest"]
    if policy is None or manifest.get("asset_id_policy") != policy.model_dump():
        raise ValueError("The publication asset ID policy changed. Reconcile the pending intent with the operator.")
    release = intent["arguments"]["release_root"]
    evidence = {}
    for target, grant in release_grants(scope, release).items():
        rows = None
        if root is not None:
            try:
                rows = registry_rows(_read_file(root, _path_parts(target), MAX_DOCUMENT))
            except (OSError, ValueError) as exc:
                raise ValueError(f"Restore a readable release registry JSON array at {target!r}.") from exc
        mappings = {}
        for member in manifest["members"]:
            path = f"{release}/{member['published_filename']}"
            mapping = release_registry_mapping(grant, target, manifest, member, path, policy)
            if "manifest_new_row" in mapping and intent["arguments"]["owner_approval"] is not None:
                raise ValueError("Use a pinned project owner decision for manifest-backed registry destinations.")
            if rows is not None:
                registry_state(rows, target, grant, member, path)
                if "manifest_new_row" in mapping:
                    verify_registry_companions(root, mapping["manifest_new_row"]["companion_documentation"])
            previous = member.get("prior_member")
            if previous and previous["sha256"] != member["sha256"]:
                predecessor = predecessor_grant(grant, target, previous)
                mapping["predecessor"] = predecessor
                if rows is not None:
                    verify_predecessor(rows, target, member, path, previous, predecessor, registered=False)
            mappings[path] = mapping
        if manifest["release_version"] == grant.manifest_release_version and not grant.manifest_new_rows.keys() <= mappings.keys():
            raise ValueError(f"Use member PNGs for every configured manifest-backed registry destination in {target!r}.")
        evidence[target] = mappings
    return evidence


def _plan(root, release, spec, active, scope, root_binding):
    from lifecycle_scope import authorize_publication_file

    pin = spec["expected_current_manifest_sha256"]
    if _manifest_pin(active) != pin:
        raise ValueError("The active manifest changed or already exists. Reconcile the current release.")
    review, new, files, working = _review_packet(root, spec, release)
    if scope is not None:
        _verify_original_sources(root, review["members"])
    style = scope.publication_version_token if scope else "legacy"
    for row in review["members"]:
        _validate_version_token(row["published_filename"], spec["release_version"], style)
    prior = _object(active) if active is not None else {}
    archive = None
    prior_members = []
    old = {}
    if active is not None:
        version, prior_members, old = _prior_files(prior, release, spec["prior_derived_pins"])
        if tuple(map(int, spec["release_version"][1:].split("."))) <= tuple(map(int, version[1:].split("."))):
            raise ValueError("A supersession must publish a newer release version.")
        if scope is not None:
            for path, digest in old.items():
                authorize_publication_file(scope, release, path, digest)
        archive = _archive_spec(release, version, old, pin)
    elif spec["prior_derived_pins"]:
        raise ValueError("First publication has no prior derived pins.")
    if style != "legacy":
        for row in spec["derived_files"]:
            if old.get(row["published_path"]) != row["sha256"]:
                _validate_version_token(_path_parts(row["published_path"])[-1], spec["release_version"], style)
    for row in review["members"]:
        if row["carry_forward"]:
            proof = _carry_proof(row, _path_parts(row["source_path"]), release, prior_members, pin)
            if proof != row.get("carry_forward_proof"):
                raise ValueError("The carry-forward proof differs from the pinned active manifest.")
    for path, digest in new.items():
        if scope is not None:
            authorize_publication_file(scope, release, path, digest)
        parts = _publication_path_parts(path)
        if set(map(_name_key, parts)).intersection(
            PROTECTED | {_name_key(CURRENT_MANIFEST), _name_key(REVIEW_MANIFEST), "artifact-packets"}
        ) or _is_under(parts, working):
            raise ValueError(f"Publication destination {path!r} is reserved or inside the working area.")
    _validate_tree(set(old) | set(new) | {"/".join([*release, CURRENT_MANIFEST])})
    for path, digest in new.items():
        if path in old and old[path] != digest:
            raise ValueError(f"Destination {path!r} would overwrite different active bytes.")
        existing = _optional(root, _path_parts(path), FILE_LIMIT)
        if existing is not None and path not in old:
            raise ValueError(f"Unpinned collision at {path!r}, even if its bytes match.")
    for path, digest in old.items():
        _snapshot(root, _path_parts(path), digest, FILE_LIMIT)
    if archive:
        _check_archive_absent(root, archive)
    require_configured_identity_policy(scope, spec["release_root"], prior_members, review["members"])
    policy = identity_policy(scope)
    prior_policy = manifest_policy(prior, scope)
    if prior_policy:
        for member in prior_members:
            require_asset_id(prior_policy, member.get("asset_id"), member["sha256"], member["published_filename"])
    manifest = _new_manifest(spec, review, prior, prior_members, archive, policy, files)
    if len(canonical_json(manifest)) > MANIFEST_LIMIT:
        raise ValueError("The new release manifest exceeds the size limit.")
    intent = {"arguments": spec, "manifest": manifest, "files": new, "archive": archive}
    intent["publication_review"] = _publication_review(intent, scope, root_binding, root=root)
    return intent, files


def _publication_review(intent, scope, root_binding, *, legacy_recovery=False, root=None):
    spec = intent["arguments"]
    archived = _records(intent["archive"])
    policy = {
        "path_rules_version": 1,
        "path_base": "project_root" if scope else "lifecycle_root",
        "root_binding_sha256": root_binding,
        "version_token": scope.publication_version_token if scope else "legacy",
    }
    if scope is not None:
        grants = scope.external_release_derivatives.get(spec["release_root"], {})
        policy.update(
            candidate_dirs=sorted(scope.candidate_dirs),
            qc_dirs=sorted(scope.qc_dirs),
            revision_roots=sorted(scope.revision_roots),
            external_release_derivatives={
                path: grants[path] for path in intent["files"].keys() | archived.keys() if path in grants
            },
        )
    if identity_policy(scope) is not None or "asset_id_policy" in intent["manifest"]:
        policy["registry_grants"] = _identity_grants(intent, scope, root=root)
        policy["asset_id_policy"] = identity_policy(scope).model_dump()
    if legacy_recovery:
        policy["legacy_recovery"] = True
    return {
        "schema_version": 1,
        "inputs": {key: value for key, value in spec.items() if key not in {"owner_approval", "decision_ref"}},
        "members": intent["manifest"]["members"],
        "destinations": intent["files"],
        "manifest_path": "/".join([*_release_parts(spec), CURRENT_MANIFEST]),
        "archive": intent["archive"],
        "retire": {path: archived[path]["sha256"] for path in archived.keys() - intent["files"].keys()},
        "policy": policy,
    }


def _release_parts(spec):
    return [] if spec["release_root"] == "." else _path_parts(spec["release_root"])


def _check_archive_absent(root, archive):
    parts = _path_parts(archive["archive_path"])
    try:
        with _checked_directory(root, parts[:-1]) as parent:
            _check_alias(parent, parts[-1])
            os.stat(parts[-1], dir_fd=parent, follow_symlinks=False)
    except FileNotFoundError:
        return
    raise ValueError(f"Archive {archive['archive_path']!r} is already occupied.")


def _new_fd(folder, name):
    return os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=folder)


def _write_synced(fd, data):
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def _write_new(folder, name, data):
    _write_synced(_new_fd(folder, name), data)


def _atomic_file(folder, name, data, *, replace=False):
    _check_alias(folder, name)
    temporary = f".publication-tmp-{uuid4().hex}"
    fd = _new_fd(folder, temporary)
    try:
        _write_synced(fd, data)
        if replace:
            os.replace(temporary, name, src_dir_fd=folder, dst_dir_fd=folder)
        else:
            _rename_new(folder, temporary, name)
        os.fsync(folder)
    finally:
        try:
            os.unlink(temporary, dir_fd=folder)
        except FileNotFoundError:
            pass


@contextmanager
def _release_lock(release_fd):
    try:
        fcntl.flock(release_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        raise ValueError("Another publication write holds the release lock. Retry shortly.") from exc
    try:
        yield
    finally:
        fcntl.flock(release_fd, fcntl.LOCK_UN)


def _records(archive):
    return archive["archived_files"] if archive else {}


def _archive_layout(archive, transaction):
    base = _path_parts(archive["archive_path"])
    paths = {CURRENT_MANIFEST: archive["archived_manifest_sha256"]}
    for row in _records(archive).values():
        paths["/".join(_path_parts(row["archived_path"])[len(base):])] = row["sha256"]
    index = canonical_json({"plan_sha256": transaction, **archive})
    paths[ARCHIVE_INDEX] = _digest(index)
    return base, paths, index


def _verify_archive(root, archive, transaction):
    base, pins, _ = _archive_layout(archive, transaction)
    expected = set(pins)
    for path in pins:
        parts = _path_parts(path)
        expected.update("/".join(parts[:i]) + "/" for i in range(1, len(parts)))
    with _checked_directory(root, base) as folder:
        if _packet_entries(folder) != expected:
            raise ValueError("The archive contains unexpected or missing entries.")
        for path, digest in pins.items():
            _snapshot(folder, _path_parts(path), digest, FILE_LIMIT)
        os.fsync(folder)
    with _checked_directory(root, base[:-1]) as parent:
        os.fsync(parent)


def _ensure_archive(root, archive, transaction, active):
    base, _, index = _archive_layout(archive, transaction)
    with _checked_directory(root, base[:-1], create=True) as parent:
        destination = base[-1]
        _check_alias(parent, destination)
        if destination not in os.listdir(parent):
            pending = f".publication-archive-{uuid4().hex}"
            os.mkdir(pending, mode=0o700, dir_fd=parent)
            try:
                with _checked_directory(parent, [pending]) as folder:
                    _write_new(folder, CURRENT_MANIFEST, active)
                    _write_new(folder, ARCHIVE_INDEX, index)
                    for path, row in _records(archive).items():
                        relative = _path_parts(row["archived_path"])[len(base):]
                        data = _snapshot(root, _path_parts(path), row["sha256"], FILE_LIMIT)
                        with _checked_directory(folder, relative[:-1], create=True) as child:
                            _write_new(child, relative[-1], data)
                            os.fsync(child)
                    os.fsync(folder)
                _rename_new(parent, pending, destination)
                os.fsync(parent)
            finally:
                try:
                    shutil.rmtree(pending, dir_fd=parent)
                except FileNotFoundError:
                    pass
    _verify_archive(root, archive, transaction)


def _stage_name(transaction, path):
    return f".publication-stage-{plan_sha256([transaction, path])}"


def _install(root, path, data, transaction):
    parts = _path_parts(path)
    with _checked_directory(root, parts[:-1], create=True) as folder:
        name = parts[-1]
        staging = _stage_name(transaction, path)
        _check_alias(folder, name)
        staged = _optional(folder, [staging], FILE_LIMIT)
        current = _optional(folder, [name], FILE_LIMIT)
        if staged is None:
            if current is not None:
                raise ValueError(f"Unpinned collision at {path!r}.")
            _atomic_file(folder, staging, data)
        elif staged != data:
            raise ValueError(f"Staged file for {path!r} has different bytes.")
        if current is None:
            try:
                os.link(staging, name, src_dir_fd=folder, dst_dir_fd=folder, follow_symlinks=False)
            except FileExistsError as exc:
                raise ValueError(f"Unpinned collision at {path!r}.") from exc
        else:
            staged_info = os.stat(staging, dir_fd=folder, follow_symlinks=False)
            current_info = os.stat(name, dir_fd=folder, follow_symlinks=False)
            if not os.path.samestat(staged_info, current_info) or current != data:
                raise ValueError(f"Unpinned collision at {path!r}.")
        os.fsync(folder)


def _retire(root, path, digest):
    parts = _path_parts(path)
    with _checked_directory(root, parts[:-1]) as folder:
        data = _optional(folder, parts[-1:], FILE_LIMIT)
        if data is not None:
            if _digest(data) != digest:
                raise ValueError(f"Retirement conflict at {path!r}. Restore the archived bytes before retrying.")
            os.unlink(parts[-1], dir_fd=folder)
        os.fsync(folder)


def _remove_stage(root, path, transaction):
    parts = _path_parts(path)
    with _checked_directory(root, parts[:-1]) as folder:
        name = _stage_name(transaction, path)
        _check_alias(folder, name)
        try:
            staged = os.stat(name, dir_fd=folder, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            current = os.stat(parts[-1], dir_fd=folder, follow_symlinks=False)
            if not os.path.samestat(staged, current):
                raise ValueError(f"Staged file for {path!r} is no longer linked to its destination.")
            os.unlink(name, dir_fd=folder)
        os.fsync(folder)


def _result(intent, transaction, state, *, review=None, approval=None):
    spec = intent["arguments"]
    if review is None:
        review = intent.get("publication_review")
    if approval is None:
        approval = spec["owner_approval"]
    review_pin = plan_sha256(review) if review is not None else None
    decision_ref = spec.get("decision_ref")
    authorized = decision_ref is not None or (
        approval is not None and approval.get("publication_review_sha256") == review_pin
    )
    write_spec = {**spec, "owner_approval": approval}
    if decision_ref is not None:
        del write_spec["owner_approval"]
    result = {
        "state": state,
        "plan_sha256": transaction if authorized or review is None else None,
        "write_arguments": (
            {**write_spec, "execution": "write", "expected_plan_sha256": transaction}
            if authorized or review is None else None
        ),
        "manifest_path": "/".join([*_release_parts(spec), CURRENT_MANIFEST]),
        "previous_manifest_sha256": spec["expected_current_manifest_sha256"],
        "new_manifest_sha256": plan_sha256(intent["manifest"]) if authorized or review is None else None,
        "members": intent["manifest"]["members"],
        "derived_files": intent["manifest"]["derived_files"],
        "archive": intent["archive"],
        "review_packet": intent["manifest"]["review_packet"],
        "owner_approval": approval,
        "verification": ({"active_files": True, "prior_archive": True if intent["archive"] else None,
                          "retirement": True} if state == "completed" else None),
        "project_record_updates": ["registry", "decision log", "changelog", "project status"],
    }

    if decision_ref is not None:
        result.update(decision_ref=decision_ref, decision_attestation=intent["manifest"]["approval"])
    if review is not None:
        result.update(publication_review=review, publication_review_sha256=review_pin)
    return result


def read_completed_publication(root, config, manifest, transaction, *, receipt_pin=None):
    """Reopen an exact active project commit and its durable completion receipt."""
    _validate_sha256(transaction)
    *release, name = _path_parts(manifest.path)
    if not release or name != CURRENT_MANIFEST:
        raise ValueError("Use the exact project release manifest path.")
    release_root = "/".join(release)
    with _checked_directory(root, release) as release_fd:
        active = _optional(release_fd, [CURRENT_MANIFEST], MANIFEST_LIMIT)
        if _manifest_pin(active) != manifest.sha256:
            raise ValueError("The exact active publication manifest changed. Review the current release.")
        raw = _optional(release_fd, [CONTROL, f"{transaction}.intent.json"], JOURNAL_LIMIT)
        receipt_parts = [CONTROL, f"{transaction}.receipt.json"]
        receipt = _optional(release_fd, receipt_parts, JOURNAL_LIMIT)
        if raw is None or receipt is None:
            raise ValueError("Use the plan SHA-256 from a completed publication receipt.")
        if receipt_pin is not None and (
            receipt_pin.path != "/".join([*release, *receipt_parts]) or receipt_pin.sha256 != _digest(receipt)
        ):
            raise ValueError("Use the exact completed publication receipt path and SHA-256.")
        intent = _object(raw)
        try:
            spec = intent["arguments"]
            review = intent["publication_review"]
            completed = _result(intent, transaction, "completed")
            if (plan_sha256(intent) != transaction
                    or spec["release_root"] != release_root or spec["project_id"] != config.project_id
                    or review["policy"]["root_binding_sha256"] != _root_binding(root, config.project_root.path)
                    or active != canonical_json(intent["manifest"])
                    or intent["manifest"]["schema_version"] != 1
                    or intent["manifest"]["status"] != "approved_active"
                    or completed["new_manifest_sha256"] != manifest.sha256
                    or receipt != canonical_json(completed)):
                raise ValueError("The completed publication does not match the exact active manifest and binding.")
        except (KeyError, TypeError, AttributeError) as exc:
            raise ValueError("The completed publication evidence is malformed.") from exc
        return intent


def _complete(root, release_fd, control, transaction, intent, active, files, *, require_receipt=False):
    result = _result(intent, transaction, "completed")
    previous = result["previous_manifest_sha256"]
    current = result["new_manifest_sha256"]
    receipt_name = f"{transaction}.receipt.json"
    receipt = canonical_json(result)
    archived = _records(intent["archive"])
    actual = _manifest_pin(active)
    if actual not in (previous, current):
        raise ValueError("A different active manifest conflicts with this publication transaction.")
    existing_receipt = _optional(control, [receipt_name], JOURNAL_LIMIT)
    if require_receipt and existing_receipt is None:
        raise ValueError("The completed publication receipt disappeared. Retry the same arguments.")
    if existing_receipt is not None and (existing_receipt != receipt or actual != current):
        raise ValueError("The publication receipt conflicts with the active release or durable intent.")
    # Re-sync a previously switched manifest before it can authorize retirement.
    if actual == previous:
        if intent["archive"]:
            _ensure_archive(root, intent["archive"], transaction, active)
        for path, digest in intent["files"].items():
            if path not in archived:
                _install(root, path, files[path], transaction)
            _snapshot(root, _path_parts(path), digest, FILE_LIMIT)
        # A resumed pre-commit write may have reused an already verified archive.
        # Recheck external files before switching away from the manifest that names them.
        release = _path_parts(result["manifest_path"])[:-1]
        for path, row in archived.items():
            parts = _path_parts(path)
            if not _is_under(parts, release):
                _snapshot(root, parts, row["sha256"], FILE_LIMIT)
        if _manifest_pin(_optional(release_fd, [CURRENT_MANIFEST], MANIFEST_LIMIT)) != previous:
            raise ValueError("The active manifest changed before the switch.")
        if previous is None:
            _atomic_file(release_fd, CURRENT_MANIFEST, canonical_json(intent["manifest"]))
        else:
            _atomic_file(release_fd, CURRENT_MANIFEST, canonical_json(intent["manifest"]), replace=True)
    os.fsync(release_fd)
    _snapshot(release_fd, [CURRENT_MANIFEST], current, MANIFEST_LIMIT)
    for path, digest in intent["files"].items():
        _snapshot(root, _path_parts(path), digest, FILE_LIMIT)
    if intent["archive"]:
        _verify_archive(root, intent["archive"], transaction)
    for path, row in archived.items():
        if path not in intent["files"]:
            if existing_receipt is None:
                _retire(root, path, row["sha256"])
            elif _optional(root, _path_parts(path), FILE_LIMIT) is not None:
                raise ValueError(f"Retired path {path!r} was reoccupied after publication.")
    if existing_receipt is None:
        for path in intent["files"].keys() - archived.keys():
            _remove_stage(root, path, transaction)
        _atomic_file(control, receipt_name, receipt)
    else:
        os.fsync(control)
    return {
        **result,
        "receipt_path": "/".join([*_path_parts(result["manifest_path"])[:-1], CONTROL, receipt_name]),
        "receipt_sha256": _digest(receipt),
    }


def _check_pending(control, transaction):
    for name in os.listdir(control):
        if not re.fullmatch(r"[0-9a-f]{64}\.intent\.json", name):
            continue
        pending = name.split(".", 1)[0]
        if pending != transaction and _optional(control, [f"{pending}.receipt.json"], JOURNAL_LIMIT) is None:
            raise ValueError(
                f"An unfinished publication {pending} holds durable intent. Retry its exact write. "
                "For a legacy intent, obtain a recovery plan using its saved arguments and transaction pin."
            )


def _spec(release_root, review_manifest_path, review_manifest_sha256, release_version,
          publication_kind, owner_approval, expected_current_manifest_sha256, derived_files,
          prior_derived_pins):
    release = [] if release_root == "." else _publication_path_parts(release_root)
    if PROTECTED.intersection(map(_name_key, release)) or not VERSION.fullmatch(release_version):
        raise ValueError("Supply a release root outside archives and reviews and a canonical vX.Y version.")
    _publication_path_parts(review_manifest_path)
    _validate_sha256(review_manifest_sha256)
    if publication_kind == "supersession":
        _validate_sha256(expected_current_manifest_sha256)
    elif expected_current_manifest_sha256 is not None:
        raise ValueError("First publication requires an absent active manifest and no prior pin.")
    if owner_approval is not None and (
        owner_approval.review_manifest_sha256 != review_manifest_sha256 or owner_approval.release_version != release_version
    ):
        raise ValueError("Owner approval must bind the exact review manifest digest and release version.")
    approval = None
    if owner_approval is not None:
        for field in ("scope", "intended_use", "evidence_reference"):
            _validate_text(getattr(owner_approval, field), field, 2048)
        for limitation in owner_approval.limitations:
            _validate_text(limitation, "limitation", 2048)
        approval = owner_approval.model_dump(mode="json", exclude_none=True)
        if owner_approval.publication_review_sha256 is not None:
            _validate_sha256(owner_approval.publication_review_sha256)
    for row in derived_files:
        sources = [path for path in (row.review_path, row.project_path) if path is not None]
        if len(sources) != 1:
            raise ValueError("Each derivative requires exactly one review_path or project_path source.")
        _publication_path_parts(sources[0])
        _publication_path_parts(row.published_path)
        _validate_sha256(row.sha256)
        _validate_text(row.role, "derived role", 160)
    for pin in prior_derived_pins:
        _publication_path_parts(pin.path)
        _validate_sha256(pin.sha256)
    spec = {
        "release_root": release_root, "review_manifest_path": review_manifest_path,
        "review_manifest_sha256": review_manifest_sha256, "release_version": release_version,
        "publication_kind": publication_kind, "owner_approval": approval,
        "expected_current_manifest_sha256": expected_current_manifest_sha256,
        "derived_files": [row.model_dump(exclude_none=True) for row in derived_files],
        "prior_derived_pins": [row.model_dump() for row in prior_derived_pins],
    }
    return release, spec


def _require_review_pin(spec, review):
    approval = spec["owner_approval"] or {}
    if approval.get("publication_review_sha256") != plan_sha256(review):
        raise ValueError(
            "The publication plan changed. Owner approval must bind the exact publication_review_sha256. "
            "Run a fresh read-only plan and obtain owner approval for that digest."
        )


def _verify_decision(release_fd, spec, review):
    from project_owner_decision import require_publication_decision

    record = require_publication_decision(
        release_fd, spec["project_id"], spec["release_root"], DecisionRef(**spec["decision_ref"]), review,
    )
    return record["attestation"]


def _plan_authorized(root, release_fd, release, spec, active, scope, root_binding):
    intent, files = _plan(root, release, spec, active, scope, root_binding)
    review = intent["publication_review"]
    if decision_ref := spec.get("decision_ref"):
        attestation = _verify_decision(release_fd, spec, review)
        manifest = intent["manifest"]
        manifest.update(decision_ref=decision_ref, approval=attestation,
                        release_date=attestation["date"], scope=attestation["scope"])
        if len(canonical_json(manifest)) > MANIFEST_LIMIT:
            raise ValueError("The new release manifest exceeds the size limit.")
    elif (spec["owner_approval"] or {}).get("publication_review_sha256"):
        _require_review_pin(spec, review)
    return intent, files


def _saved_intent(release_fd, transaction, spec):
    raw = _optional(release_fd, [CONTROL, f"{transaction}.intent.json"], JOURNAL_LIMIT)
    if raw is None:
        return None
    intent = _object(raw)
    expected = intent.get("arguments")
    supplied = spec
    if isinstance(expected, dict) and "publication_review" not in intent and (
        (spec["owner_approval"] or {}).get("publication_review_sha256")
    ):
        # A new recovery decision may have different evidence from the frozen legacy decision.
        supplied = {**spec, "owner_approval": expected.get("owner_approval")}
    if plan_sha256(intent) != transaction or expected != supplied:
        raise ValueError("The durable publication intent conflicts with the supplied write arguments.")
    return intent


def _authorize_intent(intent, scope, release):
    from lifecycle_scope import authorize_publication_file

    archived = {path: row["sha256"] for path, row in _records(intent["archive"]).items()}
    for records in (intent["files"], archived):
        for path, digest in records.items():
            _publication_path_parts(path)
            if scope is not None:
                authorize_publication_file(scope, release, path, digest)


def _legacy_evidence_name(transaction, review_pin):
    return f"{transaction}.{review_pin}.review.json"


def _legacy_receipt(release_fd, intent, transaction, spec):
    name = f"{transaction}.receipt.json"
    raw = _optional(release_fd, [CONTROL, name], JOURNAL_LIMIT)
    if raw is None:
        return None
    result = _result(intent, transaction, "completed")
    if raw != canonical_json(result):
        raise ValueError("The historical receipt conflicts with durable publication intent.")
    approval = spec["owner_approval"] or {}
    if review_pin := approval.get("publication_review_sha256"):
        evidence = _optional(release_fd, [CONTROL, _legacy_evidence_name(transaction, review_pin)], JOURNAL_LIMIT)
        if evidence is None or _object(evidence).get("owner_approval") != approval:
            raise ValueError("The recovery attestation differs from the completed legacy publication evidence.")
    return {
        **result,
        "receipt_path": "/".join([*_release_parts(intent["arguments"]), CONTROL, name]),
        "receipt_sha256": _digest(raw),
    }


def _write(root, release_fd, release, spec, active, transaction, scope, root_binding, config, guide_ack):
    intent_name = f"{transaction}.intent.json"
    intent = _saved_intent(release_fd, transaction, spec)
    new = intent is None
    legacy = not new and "publication_review" not in intent
    if not new:
        _authorize_intent(intent, scope, release)
    if legacy:
        receipt = _legacy_receipt(release_fd, intent, transaction, spec)
        if receipt is not None:
            return receipt
    decision_ref = spec.get("decision_ref")
    if new:
        if not decision_ref and not (spec["owner_approval"] or {}).get("publication_review_sha256"):
            raise ValueError("Owner approval with publication_review_sha256 is required for a new write.")
        intent, files = _plan_authorized(root, release_fd, release, spec, active, scope, root_binding)
        if transaction != plan_sha256(intent):
            raise ValueError("The plan changed. Run a fresh plan before writing.")
        if len(canonical_json(intent)) > JOURNAL_LIMIT:
            raise ValueError("The publication intent exceeds the journal size limit.")
        for path in intent["files"].keys() - _records(intent["archive"]).keys():
            parts = _path_parts(path)
            staging = [*parts[:-1], _stage_name(transaction, path)]
            if _optional(root, staging, FILE_LIMIT) is not None:
                raise ValueError(f"Unowned staging path for {path!r} is already occupied.")
    else:
        active_pin = _manifest_pin(active)
        previous = spec["expected_current_manifest_sha256"]
        if active_pin not in (previous, plan_sha256(intent["manifest"])):
            raise ValueError("A different active manifest conflicts with this publication transaction.")
        receipt_exists = _optional(release_fd, [CONTROL, f"{transaction}.receipt.json"], JOURNAL_LIMIT) is not None
        recorded = active_pin != previous and "asset_id_policy" in intent["manifest"] and receipt_exists
        # A completed receipt uses its frozen identity policy. _complete still reopens all committed pins.
        review = intent["publication_review"] if recorded else _publication_review(
            intent, scope, root_binding, legacy_recovery=legacy, root=root if active_pin == previous else None,
        )
        if review["policy"]["root_binding_sha256"] != root_binding:
            raise ValueError("The durable publication intent belongs to a different root binding.")
        if decision_ref:
            saved_review = intent["publication_review"]
            if plan_sha256(review) != plan_sha256(saved_review):
                raise ValueError("The publication policy changed. The saved owner decision no longer applies.")
            attestation = _verify_decision(release_fd, spec, saved_review)
            if (intent["manifest"].get("approval") != attestation
                    or intent["manifest"].get("decision_ref") != decision_ref):
                raise ValueError("The durable publication intent conflicts with the pinned owner decision.")
        else:
            _require_review_pin(spec, review)
        files = {}
        if receipt_exists:
            with _checked_directory(release_fd, [CONTROL]) as control:
                return _complete(root, release_fd, control, transaction, intent, active, files, require_receipt=True)
        if active_pin == previous:
            review_packet, pins, files, _ = _review_packet(root, spec, release)
            if scope is not None:
                _verify_original_sources(root, review_packet["members"])
            if decision_ref:
                for path, row in _records(intent["archive"]).items():
                    _snapshot(root, _path_parts(path), row["sha256"], FILE_LIMIT)
            if pins != intent["files"]:
                raise ValueError("The reviewed files differ from durable publication intent.")
    identity = plan_sha256([root_binding, transaction, spec])
    blocker = write_blocker(config, "publish_approved_set", identity, guide_ack)
    if blocker is not None:
        return blocker
    with _checked_directory(release_fd, [CONTROL], create=True) as control:
        _check_pending(control, transaction)
        if new:
            _atomic_file(control, intent_name, canonical_json(intent))
        elif legacy:
            # Preserve the frozen manifest, archive index, stage names and legacy receipt format.
            evidence_name = _legacy_evidence_name(transaction, plan_sha256(review))
            evidence = canonical_json({"publication_review": review, "owner_approval": spec["owner_approval"]})
            saved = _optional(control, [evidence_name], JOURNAL_LIMIT)
            if saved is None:
                _atomic_file(control, evidence_name, evidence)
            elif saved != evidence:
                raise ValueError("The legacy recovery approval conflicts with durable evidence.")
            else:
                os.fsync(control)
        else:
            os.fsync(control)
        return _complete(root, release_fd, control, transaction, intent, active, files)


class PublicationResult(GuideBlockerFields, total=False):
    state: Literal["planned", "completed"]
    status: Literal["blocked"]
    message: str
    plan_sha256: str | None
    write_arguments: dict[str, Any] | None
    publication_review: NotRequired[dict[str, Any]]
    publication_review_sha256: NotRequired[str]
    manifest_path: str
    previous_manifest_sha256: str | None
    new_manifest_sha256: str | None
    members: list[dict[str, Any]]
    derived_files: list[dict[str, Any]]
    archive: dict[str, Any] | None
    review_packet: dict[str, str]
    owner_approval: dict[str, Any] | None
    verification: dict[str, bool | None] | None
    project_record_updates: list[str]
    receipt_path: NotRequired[str]
    receipt_sha256: NotRequired[str]
    decision_ref: NotRequired[dict[str, str]]
    decision_attestation: NotRequired[dict[str, Any]]


def _authorize_project_spec(scope, spec):
    from lifecycle_scope import authorize_review

    authorize_review(scope, spec["review_manifest_path"], spec["release_version"])
    if any("project_path" in row for row in spec["derived_files"]):
        raise ValueError("Use a sealed review_path for project publication derivatives.")
    spec["project_id"] = scope.project_id


def _root_binding(root_fd, path):
    identity = os.fstat(root_fd)
    return plan_sha256([str(path), identity.st_dev, identity.st_ino])


def register_publish_approved_set(mcp, root: Path, *, config=None):
    from lifecycle_scope import authorize_release_file, open_lifecycle_root, project_scope

    @mcp.tool()
    def publish_approved_set(
        release_root: str,
        review_manifest_path: str,
        review_manifest_sha256: str,
        release_version: str,
        publication_kind: Annotated[Literal["first", "supersession"], Field(
            description="First requires an absent active manifest. Supersession requires the current manifest SHA-256."
        )],
        owner_approval: OwnerApproval | None = None,
        expected_current_manifest_sha256: str | None = None,
        derived_files: list[DerivedFile] | None = None,
        prior_derived_pins: list[PriorDerivedPin] | None = None,
        execution: Literal["plan", "write"] = "plan",
        expected_plan_sha256: str | None = None,
        project_id: str | None = None,
        decision_ref: DecisionRef | None = None,
        guide_ack: GuideToken | None = None,
    ) -> PublicationResult:
        """Plan or publish an approved sealed set for first publication or supersession.

        Use the sealed manifest pin from prepare_approval_set.
        Supply project_id to use an operator-authorized project binding.

        For a configured project, pass the pinned decision_ref from
        record_project_owner_decision to get exact write_arguments. Send those same
        arguments for the authorized write and any retry. Use only one authorization form.

        Plan without owner_approval to get publication_review and its SHA-256.
        Show both to the owner, then plan again with their attestation binding the
        exact publication_review_sha256. Use the resulting write_arguments to
        publish or retry. Supersession also requires the original active manifest pin.

        Caller-attested evidence records the caller's account of an owner instruction.
        A write retries the same durable transaction and commits by switching SET_MANIFEST.json.
        If a write asks for guide acknowledgment, follow next_call and add guide_ack to the exact write.
        """
        try:
            release, spec = _spec(
                release_root, review_manifest_path, review_manifest_sha256, release_version,
                publication_kind, owner_approval, expected_current_manifest_sha256,
                derived_files or [], prior_derived_pins or [],
            )
            scope = project_scope(config, project_id, release_root)
            if scope is not None:
                _authorize_project_spec(scope, spec)
            if decision_ref is not None:
                if scope is None or owner_approval is not None:
                    raise ValueError("Use decision_ref only on the project route and without inline owner_approval.")
                authorize_release_file(scope, release, f"{release_root}/{OWNER_DECISION_DIR}")
                spec["decision_ref"] = decision_ref.model_dump()
            with open_lifecycle_root(root, scope, execution) as root_fd:
                path = scope.project_root.path if scope else root.resolve()
                root_binding = _root_binding(root_fd, path)
                with _checked_directory(root_fd, release) as release_fd:
                    with _release_lock(release_fd) if execution == "write" else nullcontext():
                        active = _optional(release_fd, [CURRENT_MANIFEST], MANIFEST_LIMIT)
                        if execution == "write":
                            _validate_sha256(expected_plan_sha256)
                            return _write(
                                root_fd, release_fd, release, spec, active, expected_plan_sha256, scope, root_binding,
                                config, guide_ack,
                            )
                        if expected_plan_sha256 is not None:
                            _validate_sha256(expected_plan_sha256)
                            intent = _saved_intent(release_fd, expected_plan_sha256, spec)
                            if intent is None or "publication_review" in intent:
                                raise ValueError("A recovery plan requires an exact saved legacy intent and arguments.")
                            receipt = _legacy_receipt(release_fd, intent, expected_plan_sha256, spec)
                            if receipt is not None:
                                return receipt
                            _authorize_intent(intent, scope, release)
                            review = _publication_review(intent, scope, root_binding, legacy_recovery=True)
                            if (spec["owner_approval"] or {}).get("publication_review_sha256"):
                                _require_review_pin(spec, review)
                            return _result(
                                intent, expected_plan_sha256, "planned", review=review, approval=spec["owner_approval"],
                            )
                        intent, _ = _plan_authorized(root_fd, release_fd, release, spec, active, scope, root_binding)
                        return _result(intent, plan_sha256(intent), "planned")
        except ValueError as exc:
            raise ActionableToolError(str(exc)) from exc
        except OSError as exc:
            raise ActionableToolError(
                "Publication I/O failed. Check path access, symbolic links, free space and filesystem "
                "support. Retry the exact write_arguments to reconcile durable intent."
            ) from exc
