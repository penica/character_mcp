"""Plan and stage exact project image snapshots in the bound job directory."""

import json
import os
from hashlib import sha256
from io import BytesIO
from typing import Literal

from PIL import Image
from pydantic import BaseModel, ConfigDict
from typing_extensions import NotRequired, TypedDict

from approval_set import _check_alias, _checked_directory, _name_key, _path_parts
from artifact_io import (
    _SEAL, _packet_entries, _read_file, _validate_sha256, canonical_json, plan_sha256, publish_packet,
)
from discovery import binding_blocker
from project_config import CONFIG_LIMIT, PORTABLE_ID, ProjectConfig, validate_asset_id

FAMILY = "project_inputs"
PACKET_PARENT = "artifact-packets"
MAX_INPUTS = 128
MAX_MEMBER_BYTES = 32 * 1024 * 1024
MAX_TOTAL_BYTES = 128 * 1024 * 1024
MAX_PIXELS = 32 * 1024 * 1024
EXTENSIONS = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}
REF_FIELDS = ("role", "sha256", "authority", "authority_scope", "authority_status")


class ProjectInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: str
    expected_sha256: str
    project_path: str | None = None
    asset_id: str | None = None


class StageBlocker(ValueError):
    def __init__(self, code, message, **context):
        super().__init__(message)
        self.record = {"code": code, "message": message, **context}


def _image_metadata(data, remaining_pixels):
    try:
        with Image.open(BytesIO(data), formats=list(EXTENSIONS)) as image:
            if image.width * image.height > remaining_pixels:
                raise ValueError("Select fewer or smaller images to meet the decoded pixel limit.")
            if getattr(image, "n_frames", 1) != 1:
                raise ValueError("Select a single-frame image.")
            image.load()
            profile = image.info.get("icc_profile")
            return {
                "format": image.format, "mode": image.mode, "size": list(image.size),
                "has_alpha": any(band in {"A", "a"} for band in image.getbands())
                or "transparency" in image.info
                or (image.palette is not None and image.palette.mode == "RGBA"),
                "icc_profile": {"bytes": len(profile), "sha256": sha256(profile).hexdigest()} if profile else None,
            }
    except (OSError, SyntaxError, TypeError, Image.DecompressionBombError) as exc:
        raise ValueError("Select a readable PNG, JPEG, or WebP image.") from exc


def _resolve_input(config, row):
    if (row.project_path is None) == (row.asset_id is None):
        raise StageBlocker("invalid_input", "Supply exactly one project_path or asset_id per role.", role=row.role)
    try:
        _validate_sha256(row.expected_sha256)
    except ValueError as exc:
        raise StageBlocker("invalid_pin", str(exc), role=row.role) from exc
    source = {}
    path = row.project_path
    authority = {}
    if row.asset_id is not None:
        try:
            validate_asset_id(row.asset_id)
        except ValueError as exc:
            raise StageBlocker("invalid_asset_id", str(exc), role=row.role) from exc
        source["asset_id"] = row.asset_id
        asset = config.assets.get(row.asset_id)
        if asset is None:
            raise StageBlocker(
                "unmapped_asset", "Ask the operator to map this exact asset ID or supply its project_path and SHA-256.",
                role=row.role, **source,
            )
        path = asset.project_path
        if asset.sha256 != row.expected_sha256:
            raise StageBlocker(
                "asset_pin_mismatch", "Use the operator-pinned asset SHA-256 or supply an explicit project_path and pin.",
                role=row.role, project_path=path, **source,
            )
        authority = asset.model_dump(exclude={"project_path", "sha256"}, exclude_none=True)
    try:
        parts = _path_parts(path)
        if len(path.encode("utf-8")) > 4096 or len(parts) > 64:
            raise ValueError("Project path exceeds the size limit.")
    except (ValueError, UnicodeError) as exc:
        raise StageBlocker("invalid_path", "Supply a portable project-relative image path.", role=row.role) from exc
    source["project_path"] = path
    return parts, source, authority


def _snapshot(root_fd, parts, pin, limit, context, execution):
    try:
        with _checked_directory(root_fd, parts[:-1]) as folder:
            _check_alias(folder, parts[-1])
            data = _read_file(folder, parts[-1:], limit)
    except FileNotFoundError as exc:
        code = "stale_source" if execution == "write" else "missing_source"
        raise StageBlocker(code, "Restore the missing project input or pin a replacement and plan again.", **context) from exc
    except OSError as exc:
        raise StageBlocker(
            "unreadable_source", "Select a readable regular file without symbolic links.", **context,
        ) from exc
    except ValueError as exc:
        raise StageBlocker("invalid_source", str(exc), **context) from exc
    actual = sha256(data).hexdigest()
    if actual != pin:
        raise StageBlocker(
            "stale_source", "The source SHA-256 changed. Restore the intended bytes or pin the replacement and plan again.",
            actual_sha256=actual, expected_sha256=pin, **context,
        )
    return data


def _stage_snapshots(root_fd, config, inputs, execution):
    if not 1 <= len(inputs) <= MAX_INPUTS:
        raise StageBlocker("input_limit", f"Supply 1–{MAX_INPUTS} project inputs.")
    if any(not PORTABLE_ID.fullmatch(row.role) for row in inputs):
        raise StageBlocker("invalid_role", "Use portable role identifiers of 1–64 characters.")
    if len({_name_key(row.role) for row in inputs}) != len(inputs):
        raise StageBlocker("duplicate_role", "Supply unique roles, including after case normalization.")
    files = {}
    records = []
    remaining_bytes, remaining_pixels = MAX_TOTAL_BYTES, MAX_PIXELS
    for index, row in enumerate(inputs, 1):
        parts, source, authority = _resolve_input(config, row)
        context = {"role": row.role, **source}
        data = _snapshot(root_fd, parts, row.expected_sha256, min(MAX_MEMBER_BYTES, remaining_bytes), context, execution)
        try:
            metadata = _image_metadata(data, remaining_pixels)
        except ValueError as exc:
            raise StageBlocker("invalid_image", str(exc), **context) from exc
        remaining_bytes -= len(data)
        width, height = metadata["size"]
        remaining_pixels -= width * height
        path = f"inputs/{index:03d}.{EXTENSIONS[metadata['format']]}"
        files[path] = data
        records.append({**context, **authority, **metadata, "path": path, "bytes": len(data), "sha256": row.expected_sha256})
    return files, records


def _metadata_bytes(manifest, digest):
    return (json.dumps({**manifest, "plan_sha256": digest}, ensure_ascii=False, sort_keys=True, indent=2)
            + "\n").encode("utf-8")


def _completed_stage(job_fd, config, arguments, digest):
    packet = f"{PACKET_PARENT}/{FAMILY}/{digest}"
    try:
        with _checked_directory(job_fd, [PACKET_PARENT, FAMILY]) as parent:
            _check_alias(parent, digest)
            try:
                os.stat(digest, dir_fd=parent, follow_symlinks=False)
            except FileNotFoundError:
                return None
            try:
                with _checked_directory(parent, [digest]) as fd:
                    return _verify_completed_stage(fd, config, arguments, digest)
            except FileNotFoundError as exc:
                raise ValueError("Incomplete packet.") from exc
    except FileNotFoundError:
        return None
    except StageBlocker:
        raise
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as exc:
        message = "The packet conflicts with existing files. Inspect the packet before retrying."
        raise StageBlocker("packet_unverified", message, packet_path=packet) from exc


def _verify_completed_stage(fd, config, arguments, digest):
    # One mapped authority record may appear in every input.
    raw = _read_file(fd, ["evidence.json"], MAX_INPUTS * (CONFIG_LIMIT + 64 * 1024))
    manifest = json.loads(raw)
    if not isinstance(manifest, dict) or manifest.pop("plan_sha256", None) != digest or plan_sha256(manifest) != digest:
        raise ValueError("Packet digest differs.")
    records = manifest["inputs"]
    if (
        manifest.get("schema_version") != "1.0"
        or raw != _metadata_bytes(manifest, digest)
        or not isinstance(records, list)
        or not 1 <= len(records) <= MAX_INPUTS
    ):
        raise ValueError("Packet metadata differs.")
    recorded_arguments = [
        {"role": row["role"], "expected_sha256": row["sha256"],
         **({"asset_id": row["asset_id"]} if "asset_id" in row else {"project_path": row["project_path"]})}
        for row in records
    ]
    if (
        manifest["project_id"] != config.project_id or manifest["job_id"] != config.job_id
        or recorded_arguments != arguments
    ):
        raise StageBlocker("plan_mismatch", "Pass the exact reviewed write_arguments for this staged packet.")

    paths = [f"inputs/{index:03d}.{EXTENSIONS[row['format']]}" for index, row in enumerate(records, 1)]
    if paths != [row["path"] for row in records]:
        raise ValueError("Packet member paths differ.")
    evidence_pin = sha256(raw).hexdigest()
    seal = canonical_json({
        "plan_sha256": digest,
        "files": {"evidence.json": evidence_pin, **{row["path"]: row["sha256"] for row in records}},
    })
    if (
        _packet_entries(fd) != {"evidence.json", _SEAL, "inputs/", *paths}
        or _read_file(fd, [_SEAL], len(seal)) != seal
    ):
        raise ValueError("Packet seal differs.")

    remaining = MAX_TOTAL_BYTES
    for row in records:
        data = _read_file(fd, row["path"].split("/"), min(MAX_MEMBER_BYTES, remaining))
        if len(data) != row["bytes"] or sha256(data).hexdigest() != row["sha256"]:
            raise ValueError("Packet member bytes differ.")
        remaining -= len(data)
    return _stage_result(config, arguments, records, digest, evidence_pin)


def _stage(config, inputs, execution, expected_plan_sha256):
    arguments = [row.model_dump(exclude_none=True) for row in inputs]
    with config.job_root.open() as job_fd:
        if execution == "write":
            try:
                _validate_sha256(expected_plan_sha256)
            except ValueError as exc:
                raise StageBlocker("plan_mismatch", "Plan again and pass the matching expected_plan_sha256.") from exc
            completed = _completed_stage(job_fd, config, arguments, expected_plan_sha256)
            if completed is not None:
                return completed
        with config.project_root.open() as project_fd:
            files, records = _stage_snapshots(project_fd, config, inputs, execution)
        manifest = {
            "schema_version": "1.0", "project_id": config.project_id, "job_id": config.job_id, "inputs": records,
        }
        digest = plan_sha256(manifest)
        if execution == "plan":
            return _stage_result(config, arguments, records, digest)
        if expected_plan_sha256 != digest:
            raise StageBlocker("plan_mismatch", "Plan again and pass the matching expected_plan_sha256.")
        metadata_bytes = _metadata_bytes(manifest, digest)
        files["evidence.json"] = metadata_bytes
        packet = f"{PACKET_PARENT}/{FAMILY}/{digest}"
        try:
            publish_packet(job_fd, FAMILY, digest, files, verify_published=True)
        except (OSError, ValueError) as exc:
            message = str(exc) if isinstance(exc, ValueError) else "Check the packet directories and job storage access."
            raise StageBlocker("packet_unverified", message, packet_path=packet) from exc
        return _stage_result(config, arguments, records, digest, sha256(metadata_bytes).hexdigest())


def _stage_result(config, arguments, records, digest, evidence_pin=None):
    packet = f"{PACKET_PARENT}/{FAMILY}/{digest}"
    result = {
        "status": "planned", "project_id": config.project_id, "job_id": config.job_id,
        "plan_sha256": digest, "packet_path": packet, "inputs": [], "blockers": [],
        "write_arguments": {
            "project_id": config.project_id, "job_id": config.job_id,
            "inputs": arguments, "execution": "write",
            "expected_plan_sha256": digest,
        },
    }
    for record in records:
        job_path = f"{packet}/{record['path']}"
        ref = {field: record[field] for field in REF_FIELDS if field in record}
        result["inputs"].append({
            **{field: value for field, value in record.items() if field != "path"},
            "job_path": job_path, "ref": {**ref, "path": job_path},
        })
    if evidence_pin is None:
        return result
    return {**result, "status": "verified", "byte_exact": True,
            "evidence": {"path": f"{packet}/evidence.json", "sha256": evidence_pin}}


class StageProjectResult(TypedDict):
    status: Literal["planned", "verified", "blocked"]
    blockers: list[dict[str, object]]
    project_id: NotRequired[str]
    job_id: NotRequired[str]
    plan_sha256: NotRequired[str]
    packet_path: NotRequired[str]
    inputs: NotRequired[list[dict[str, object]]]
    write_arguments: NotRequired[dict[str, object]]
    byte_exact: NotRequired[Literal[True]]
    evidence: NotRequired[dict[str, str]]


def register_stage_project_inputs(mcp, config: ProjectConfig):
    @mcp.tool(structured_output=True)
    def stage_project_inputs(
        project_id: str,
        job_id: str,
        inputs: list[ProjectInput],
        execution: Literal["plan", "write"] = "plan",
        expected_plan_sha256: str | None = None,
    ) -> StageProjectResult:
        """Plan or seal byte-exact project images in the bound job root.

        Get the assigned project_id and job_id from get_context. Pin each input
        by SHA-256 and supply either a project-relative path or a mapped asset ID.
        Plan first, then pass write_arguments unchanged to seal or retry the packet.
        Pass verified inputs[i].ref to artifact_source_packet or use the job paths in image tools. On blocked results,
        read blockers for the reason and any recovery call.
        """
        try:
            if project_id != config.project_id or job_id != config.job_id:
                return {"status": "blocked", "blockers": [
                    binding_blocker("Supply the project_id and job_id assigned to this server."),
                ]}
            return _stage(config, inputs, execution, expected_plan_sha256)
        except StageBlocker as exc:
            return {"status": "blocked", "blockers": [exc.record]}
        except (OSError, ValueError):
            return {"status": "blocked", "blockers": [{
                "code": "root_unavailable", "message": "Ask the operator to restore the configured project and job roots.",
            }]}

    return stage_project_inputs
