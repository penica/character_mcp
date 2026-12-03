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
from pydantic import BaseModel, ConfigDict, Field
from typing_extensions import NotRequired, TypedDict

from approval_set import PROTECTED, _check_alias, _checked_directory, _name_key, _path_parts
from artifact_io import _read_file, _validate_sha256, plan_sha256
from project_config import PORTABLE_ID, ProjectConfig
from project_stage import MAX_INPUTS, MAX_MEMBER_BYTES, MAX_PIXELS, MAX_TOTAL_BYTES
from publish_approved_set import _atomic_file, _validate_tree
from review_images import PREVIEW_LIMIT

PROTECTED_NAMES = PROTECTED | {
    "approval", "approvals", "archives", "_archive", "artifact-packets", "published",
    "archive_index.json", "prepare_complete.json",
}
PROTECTED_TOKEN = re.compile(r"(?:^|[_. -])(manifest|approval|approved|archive|archives)(?:$|[_. -])")
ARCHIVE_TIMESTAMP = re.compile(r"[0-9]{4}(?:-[0-9]{2}){4}")


class ProjectOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_path: str
    role: str
    destination: str
    expected_sha256: str | None = Field(
        default=None, description="Job file SHA-256. Plan discovers an omitted pin. Write requires the reviewed pin."
    )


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


def _destination_parts(config, path, role, allow_markdown):
    parts = _bounded_parts(path)
    keys = list(map(_name_key, parts))
    if any(key in PROTECTED_NAMES or PROTECTED_TOKEN.search(key) or ARCHIVE_TIMESTAMP.fullmatch(key) for key in keys):
        raise ValueError("Choose a destination outside protected manifests, approvals and archives.")
    suffix = PurePosixPath(path).suffix.lower()
    if _name_key(role) == "candidate":
        if suffix != ".png":
            raise ValueError("Export the candidate as a PNG.")
        directories = config.candidate_dirs
    elif suffix in {".png", ".json"} or (suffix == ".md" and config.allow_markdown and allow_markdown):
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


def _decode(data, suffix, preview):
    if suffix == ".png":
        with Image.open(BytesIO(data), formats=["PNG"]) as image:
            if image.width * image.height > MAX_PIXELS or image.n_frames != 1:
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
            json.loads(decoded, parse_constant=_reject_json_constant)
    return None


def _block(code, message, **context):
    return {"code": code, "message": message, **context}


def _prepare_request(config, outputs, execution, preview_role, allow_markdown):
    if not 1 <= len(outputs) <= MAX_INPUTS:
        raise ValueError(f"Supply 1–{MAX_INPUTS} outputs.")
    roles = [row.role for row in outputs]
    if any(not PORTABLE_ID.fullmatch(role) for role in roles) or len(set(map(_name_key, roles))) != len(roles):
        raise ValueError("Supply unique portable role identifiers of 1–64 characters.")
    if preview_role is not None and not any(
        row.role == preview_role and PurePosixPath(row.destination).suffix.lower() == ".png" for row in outputs
    ):
        raise ValueError("Select the exact role of a PNG output for preview.")
    _validate_tree([row.destination for row in outputs])
    _validate_tree(list(dict.fromkeys(row.job_path for row in outputs)))
    paths = []
    for row in outputs:
        if execution == "write" or row.expected_sha256 is not None:
            _validate_sha256(row.expected_sha256)
        source = _bounded_parts(row.job_path)
        destination = _destination_parts(config, row.destination, row.role, allow_markdown)
        if PurePosixPath(row.job_path).suffix.lower() != PurePosixPath(row.destination).suffix.lower():
            raise ValueError(f"Use matching file extensions for role {row.role!r}.")
        paths.append((source, destination))
    return paths


def _source_snapshot(job_fd, source, item, limit, preview):
    context = {"role": item["role"], "job_path": item["job_path"]}
    expected = item.get("expected_sha256")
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
        thumbnail = _decode(data, PurePosixPath(item["job_path"]).suffix.lower(), preview)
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


def _export_locked(project_fd, job_fd, paths, request, execution, expected_plan_sha256, result):
    snapshots = []
    preview = None
    remaining = MAX_TOTAL_BYTES
    items = result["outputs"]
    blockers = result["blockers"]
    for (source, destination), item in zip(paths, items):
        data, thumbnail, source_blocker = _source_snapshot(
            job_fd, source, item, min(MAX_MEMBER_BYTES, remaining), item["role"] == request["preview_role"],
        )
        if source_blocker:
            blockers.append(source_blocker)
        else:
            remaining -= len(data)
        snapshots.append(data)
        if thumbnail is not None:
            preview = thumbnail
        destination_blocker = _inspect_destination(project_fd, destination, item)
        if destination_blocker:
            blockers.append(destination_blocker)

    if execution == "write" or all(data is not None for data in snapshots):
        request["outputs"] = [
            {field: item[field] for field in ("job_path", "destination", "role", "expected_sha256")}
            for item in items
        ]
        digest = plan_sha256({"contract": "export_job_results/v1", **request})
        if execution == "write" and expected_plan_sha256 != digest:
            blockers.append(_block("plan_mismatch", "Pass the digest and exact write_arguments from the reviewed plan."))
        else:
            result.update(
                plan_sha256=digest, write_arguments={**request, "execution": "write", "expected_plan_sha256": digest},
            )
    if blockers:
        if any(item["state"] == "conflict" for item in items):
            result["status"] = "conflict"
        return None
    if execution == "plan":
        result["status"] = "planned"
        return None

    for (_, destination), item, data in zip(paths, items, snapshots):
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
            if any(row["state"] in {"verified", "present_unverified", "unverified"} for row in items):
                result["status"] = "partial"
            elif item["state"] == "conflict":
                result["status"] = "conflict"
            return None
        item["state"] = "verified"

    result["status"] = "complete"
    if preview is not None:
        preview_bytes, geometry = preview
        selected = next(item for item in items if item["role"] == request["preview_role"])
        result["preview"] = {
            "role": selected["role"], "project_path": selected["destination"], "sha256": selected["destination_sha256"],
            **geometry,
        }
        return preview_bytes
    return None


class ExportResult(TypedDict):
    status: Literal["blocked", "planned", "conflict", "partial", "complete"]
    outputs: list[dict[str, object]]
    blockers: list[dict[str, str]]
    project_id: NotRequired[str]
    job_id: NotRequired[str]
    plan_sha256: NotRequired[str]
    write_arguments: NotRequired[dict[str, object]]
    preview: NotRequired[dict[str, object]]


def register_export_job_results(mcp, config: ProjectConfig):
    @mcp.tool(structured_output=True)
    def export_job_results(
        project_id: str,
        job_id: str,
        outputs: list[ProjectOutput],
        execution: Literal["plan", "write"] = "plan",
        expected_plan_sha256: str | None = None,
        preview_role: str | None = None,
        allow_markdown: bool = False,
    ) -> Annotated[CallToolResult, ExportResult]:
        """Copy job-root outputs to authorized bound-project candidate or QC paths.

        Supply the operator-assigned project_id and job_id. Plan discovers omitted
        source pins. Use its exact write_arguments to write or retry. A complete
        write can include an MCP PNG preview. See the export_job_results guide."""
        result = {"status": "blocked", "outputs": [], "blockers": []}
        preview = None
        if project_id != config.project_id or job_id != config.job_id:
            result["blockers"].append(_block("binding_mismatch", "Supply the project_id and job_id assigned to this server."))
        else:
            result.update(project_id=project_id, job_id=job_id)
            try:
                paths = _prepare_request(config, outputs, execution, preview_role, allow_markdown)
                if execution == "write":
                    _validate_sha256(expected_plan_sha256)
            except ValueError as exc:
                result["blockers"].append(_block("invalid_request", str(exc)))
            else:
                result["outputs"] = [dict(row.model_dump(exclude_none=True), state="unexamined") for row in outputs]
                request = {
                    "project_id": project_id, "job_id": job_id, "preview_role": preview_role,
                    "allow_markdown": allow_markdown,
                }
                try:
                    with (
                        config.project_root.open() as project_fd, project_directory_lock(project_fd),
                        config.job_root.open() as job_fd,
                    ):
                        preview = _export_locked(project_fd, job_fd, paths, request, execution, expected_plan_sha256, result)
                except ProjectLockBusy as exc:
                    result["blockers"].append(_block("project_busy", str(exc)))
                except (OSError, ValueError):
                    result["blockers"].append(_block(
                        "root_unavailable", "Ask the operator to restore the project and job roots and check locking support.",
                    ))

        content = [TextContent(type="text", text=json.dumps(result, ensure_ascii=False))]
        if preview is not None:
            content.append(MCPImage(data=preview, format="png").to_image_content())
        return CallToolResult(content=content, structured_content=result)

    return export_job_results
