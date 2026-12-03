"""Read-only inventory of explicitly bound project and job artifacts."""

from collections import Counter
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import json
import os
from pathlib import PurePosixPath
import stat
from typing import Annotated, Literal

from mcp.types import CallToolResult, ToolAnnotations
from pydantic import Field
from typing_extensions import NotRequired, TypedDict

from approval_set import CURRENT_MANIFEST, _basename, _name_key, _path_parts
from artifact_io import SnapshotChanged, SnapshotTooLarge, _directory, _read_file, _validate_sha256, canonical_json
from file_inspection import inspection_result
from prepare_candidates import APPROVED, VERSION, protected_path
from project_config import _unique_object, validate_asset_id

MAX_ENTRIES = 4096
MAX_PAGE = 8
MAX_FILE_BYTES = 16 * 1024 * 1024
MAX_MANIFEST_BYTES = 1024 * 1024
MAX_DEPTH = 32
MAX_PATH_BYTES = 4096
FILE_TYPES = (".png", ".jpg", ".jpeg", ".webp", ".json", ".md")
Scope = Literal["release", "candidate", "qc", "job", "asset", "registry"]


class ArtifactEntry(TypedDict):
    path: str
    kind: NotRequired[Literal["file", "directory"]]
    verification: NotRequired[str]
    sha256: NotRequired[str]
    bytes: NotRequired[int]
    expected_sha256: NotRequired[str]
    asset_id: NotRequired[str]
    authority: NotRequired[dict[str, object]]


class ReleaseManifest(TypedDict):
    path: str
    sha256: str
    bytes: int
    release_version: str
    authority: dict[str, object]
    approval: dict[str, object]


class DiscoveryResult(TypedDict):
    status: Literal["ok"]
    scope: Scope
    path_base: Literal["job_root", "project_root"]
    directory: str | None
    entries: list[ArtifactEntry]
    total: int
    next_offset: int | None
    manifest: NotRequired[ReleaseManifest]
    skipped: NotRequired[int]


class DiscoveryError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _parts(path):
    parts = _path_parts(path)
    if len(parts) > MAX_DEPTH or len(path.encode("utf-8")) > MAX_PATH_BYTES:
        raise ValueError("Path exceeds the discovery limit.")
    return parts


def _names(fd):
    with os.scandir(fd) as entries:
        names = []
        for entry in entries:
            if len(names) == MAX_ENTRIES:
                raise DiscoveryError("directory_limit", "Select a directory with at most 4096 entries.")
            names.append(entry.name)
    return set(names), Counter(map(_name_key, names))


def _exact(name, counts):
    if counts[_name_key(name)] > 1:
        raise DiscoveryError("ambiguous_path", "Ask the operator to resolve case or Unicode aliases.")
    # Exact spelling is checked separately against the names in the directory.


@contextmanager
def _folder(root, parts):
    with ExitStack() as stack:
        fd = root
        for part in parts:
            names, counts = _names(fd)
            _exact(part, counts)
            if part not in names:
                raise FileNotFoundError
            fd = stack.enter_context(_directory(fd, [part]))
        yield fd


def _snapshot(fd, name, names, counts, limit):
    _exact(name, counts)
    if name not in names:
        raise FileNotFoundError
    return _read_file(fd, [name], limit)


def _pin(fd, name, names, counts, expected=None):
    try:
        data = _snapshot(fd, name, names, counts, MAX_FILE_BYTES)
    except SnapshotChanged:
        return {"verification": "file_changed"}
    except SnapshotTooLarge:
        return {"verification": "oversize"}
    except DiscoveryError as exc:
        return {"verification": exc.code}
    except (OSError, ValueError):
        return {"verification": "file_unavailable"}
    digest = sha256(data).hexdigest()
    return {
        "verification": "verified" if expected is None or digest == expected else "hash_mismatch",
        "sha256": digest, "bytes": len(data),
    }


def _page(rows, offset, limit):
    end = offset + limit
    return rows[offset:end], end if end < len(rows) else None


def _authority(record):
    keys = (
        "member_id", "member", "view", "angle", "angle_degrees", "asset_id",
        "scope", "approved_scope", "approval_scope", "intended_applications", "approved_applications",
        "status", "approval_status", "limitations", "source_revision", "source_candidate_revision",
    )
    return {key: record[key] for key in keys if key in record}


def _release(fd, parts, offset, limit):
    names, counts = _names(fd)
    raw = _snapshot(fd, CURRENT_MANIFEST, names, counts, MAX_MANIFEST_BYTES)
    try:
        manifest = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
        canonical_json(manifest)
        version = manifest["release_version"]
        match = VERSION.fullmatch(version)
        members = manifest["members"]
        approval = manifest.get("approval", {})
        if not match or not isinstance(members, list) or not 1 <= len(members) <= MAX_ENTRIES:
            raise ValueError
        filenames = [_basename(member["published_filename"]) for member in members]
        if len(set(map(_name_key, filenames))) != len(filenames):
            raise ValueError
        for member in members:
            _validate_sha256(member["sha256"])
            member_version = VERSION.fullmatch(member.get("release_version", version))
            if member_version is None or member_version.groups() != match.groups():
                raise ValueError
        for record in (manifest, approval):
            if record.get("active") is False or record.get("is_active") is False or any(
                str(record[key]).casefold() not in APPROVED
                for key in ("status", "approval_status") if record.get(key) is not None
            ):
                raise DiscoveryError("inactive_release", "Select the active approved release manifest.")
    except DiscoveryError:
        raise
    except (KeyError, TypeError, ValueError, RecursionError, AttributeError) as exc:
        raise DiscoveryError("invalid_manifest", "Ask the operator to check the active manifest and member pins.") from exc

    selected, next_offset = _page(list(zip(filenames, members)), offset, limit)
    rows = [
        {"path": "/".join([*parts, filename]), "expected_sha256": member["sha256"],
         "authority": _authority(member), **_pin(fd, filename, names, counts, member["sha256"])}
        for filename, member in selected
    ]
    if raw != _snapshot(fd, CURRENT_MANIFEST, names, counts, MAX_MANIFEST_BYTES):
        raise DiscoveryError("file_changed", "Retry after the release manifest is stable.")
    return {
        "manifest": {
            "path": "/".join([*parts, CURRENT_MANIFEST]), "sha256": sha256(raw).hexdigest(),
            "bytes": len(raw), "release_version": version, "authority": _authority(manifest),
            "approval": {**_authority(approval), **{
                key: approval[key] for key in ("intended_use", "date") if key in approval
            }},
        },
        "entries": rows, "total": len(members), "next_offset": next_offset,
    }


def _listing(fd, parts, offset, limit):
    names, counts = _names(fd)
    entries = []
    skipped = 0
    for name in sorted(names):
        try:
            _parts("/".join([*parts, name]))
            _exact(name, counts)
            mode = os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode
        except (OSError, ValueError):
            skipped += 1
            continue
        if stat.S_ISDIR(mode):
            entries.append((name, "directory"))
        elif stat.S_ISREG(mode) and PurePosixPath(name).suffix.lower() in FILE_TYPES:
            entries.append((name, "file"))
        else:
            skipped += 1

    selected, next_offset = _page(entries, offset, limit)
    return {
        "entries": [
            {"path": "/".join([*parts, name]), "kind": kind,
             **(_pin(fd, name, names, counts) if kind == "file" else {})}
            for name, kind in selected
        ],
        "total": len(entries), "next_offset": next_offset, "skipped": skipped,
    }


def _authorized_parts(config, scope, path):
    groups = {"release": config.revision_roots, "candidate": config.candidate_dirs, "qc": config.qc_dirs}
    if scope == "job":
        return _parts(path) if path is not None else []
    roots = groups[scope]
    if path is None and len(roots) == 1:
        path = roots[0]
    if path is None or not any(
        path == root or (scope != "release" and path.startswith(root + "/")) for root in roots
    ):
        raise DiscoveryError(
            "unauthorized_path", 'Choose an authorized directory from get_context({"detail":"full"}).',
        )
    parts = _parts(path)
    if scope == "release":
        for end in range(1, len(parts) + 1):
            if protected_path(PurePosixPath(*parts[:end])):
                raise DiscoveryError("inactive_release", "Choose an active release directory outside archives and review packets.")
    return parts


def _asset(root, config, asset_id):
    validate_asset_id(asset_id)
    mapping = config.assets.get(asset_id)
    if mapping is None:
        raise DiscoveryError("unmapped_asset", "Ask the operator to map this exact ID or use an authorized explicit path and pin.")
    parts = _parts(mapping.project_path)
    with _folder(root, parts[:-1]) as folder:
        names, counts = _names(folder)
        row = _pin(folder, parts[-1], names, counts, mapping.sha256)
    return {"entries": [{
        "asset_id": asset_id, "path": mapping.project_path, "expected_sha256": mapping.sha256,
        "authority": mapping.model_dump(exclude={"project_path", "sha256"}, exclude_none=True), **row,
    }], "total": 1, "next_offset": None}


def _registries(root, paths, offset, limit):
    rows = []
    for path in paths[offset:offset + limit]:
        *parents, name = _parts(path)
        try:
            with _folder(root, parents) as folder:
                names, counts = _names(folder)
                pin = _pin(folder, name, names, counts)
        except (OSError, ValueError):
            pin = {"verification": "file_unavailable"}
        rows.append({"kind": "file", "path": path, **pin})
    end = offset + len(rows)
    return {"entries": rows, "total": len(paths), "next_offset": end if end < len(paths) else None}


def register_production_discovery(mcp, config):
    @mcp.tool(annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False))
    def discover_artifacts(
        scope: Scope, path: str | None = None, asset_id: str | None = None,
        limit: Annotated[int, Field(ge=1, le=MAX_PAGE)] = MAX_PAGE,
        offset: Annotated[int, Field(ge=0, le=MAX_ENTRIES)] = 0,
    ) -> Annotated[CallToolResult, DiscoveryResult]:
        """List authorized release members, artifacts, and project registries, or resolve an exact mapped Asset ID."""
        try:
            if scope == "asset":
                if asset_id is None or path is not None or offset:
                    raise DiscoveryError("invalid_selector", "Supply the exact asset_id without a path or offset.")
            elif asset_id is not None:
                raise DiscoveryError("invalid_selector", "Use asset_id only with the asset scope.")
            if scope == "registry" and path is not None:
                raise DiscoveryError("invalid_selector", "Omit path to page through project registry files.")
            parts = [] if scope in {"asset", "registry"} else _authorized_parts(config, scope, path)
            binding = config.job_root if scope == "job" else config.project_root
            with ExitStack() as stack:
                try:
                    root = stack.enter_context(binding.open())
                except (OSError, ValueError) as exc:
                    raise DiscoveryError("binding_unavailable", "Ask the operator to restore the requested binding.") from exc
                if scope == "asset":
                    result = _asset(root, config, asset_id)
                elif scope == "registry":
                    result = _registries(root, config.registry_paths, offset, limit)
                else:
                    fd = stack.enter_context(_folder(root, parts))
                    result = _release(fd, parts, offset, limit) if scope == "release" else _listing(fd, parts, offset, limit)
        except DiscoveryError as exc:
            code, message = exc.code, str(exc)
        except SnapshotTooLarge:
            code, message = "oversize", "Select a release with a manifest within the documented byte limit."
        except SnapshotChanged:
            code, message = "file_changed", "Retry once the selected file is stable."
        except OSError:
            code, message = "path_unavailable", "Check that the exact authorized path exists without symbolic links."
        except ValueError:
            code, message = "invalid_selector", "Supply a safe relative path or a valid exact Asset ID."
        else:
            return inspection_result({
                "status": "ok", "scope": scope, "path_base": "job_root" if scope == "job" else "project_root",
                "directory": "/".join(parts) if scope not in {"asset", "registry"} else None, **result,
            })
        return inspection_result({"status": "blocked", "code": code, "message": message}, error=True)
