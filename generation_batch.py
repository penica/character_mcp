"""Plan and advance serial generation batches using the single-job journal."""

from functools import partial
from hashlib import sha256
import json
import logging
import os
import re
from typing import Annotated, Literal
from uuid import UUID, uuid5

import anyio
from mcp.types import CallToolResult, TextContent
from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictInt
from typing_extensions import NotRequired, TypedDict

from artifact_io import _read_file, plan_sha256, publish_packet, read_pinned
from comfy_generation import (
    FLUX_VERSIONS,
    ComfyResponseError,
    GenerationFile,
    GenerationInput,
    GenerationResult,
    atomic_write,
    capture_generation_inputs,
    locked_root,
    record_bytes,
    refresh,
    run_generation,
    save_record,
)
from flux_image_recipes import ImageToImageSettings, MultiReferenceSettings, PinnedPNG, PinnedReference
from flux_text_to_image import TextToImageSettings
from protected_edit import ActionableToolError, ExpectedJobError, MAX_BYTES
import qwen_masked_graph as native
import upscale_detail as upscale
import z_image_structure as structure

MAX_MEMBERS = 16
MAX_ATTEMPTS = 5
EXPORT_LIMIT = 64 * 1024 * 1024
DOCUMENT_LIMIT = 1024 * 1024
POLL_INTERVAL = 1
MANIFEST_NAME = re.compile(r"character-mcp-batch-([0-9a-f-]{36})\.json")
logger = logging.getLogger(__name__)
PENDING = {"waiting", "uploading", "upload_error", "busy", "dependency_error"}
TERMINAL = {"completed", "failed", "cancelled"}
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Workflow = Literal[
    "text_to_image", "image_to_image", "multi_reference_generate",
    "masked_inpaint", "reference_inpaint", "upscale_detail", "structure_control",
]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RecipeArguments(StrictModel):
    workflow_id: Workflow
    width: StrictInt | None = None
    height: StrictInt | None = None
    target_path: str | None = None
    reference_paths: Annotated[list[str], Field(max_length=2)] | None = None
    prompt: str | None = None
    seed: StrictInt | None = None
    steps: StrictInt | None = None
    generation_mask: native.GenerationMaskRef | None = None
    source: PinnedPNG | None = None
    references: Annotated[list[PinnedReference], Field(min_length=2, max_length=2)] | None = None
    denoise: StrictFloat | None = None
    control: structure.PreparedControl | None = None


class BatchRequest(StrictModel):
    batch_key: UUID


class Plan(BatchRequest):
    action: Literal["plan"]
    members: Annotated[list[RecipeArguments], Field(min_length=1, max_length=MAX_MEMBERS)]


class Advance(BatchRequest):
    action: Literal["submit", "resume"]
    plan_sha256: Digest


class Inspect(BatchRequest):
    action: Literal["inspect", "pause", "cancel_pending", "export"]


class RetrySelection(StrictModel):
    member_id: UUID
    failed_submission_key: UUID


class Retry(BatchRequest):
    action: Literal["retry_failed"]
    members: Annotated[list[RetrySelection], Field(min_length=1, max_length=MAX_MEMBERS)]


class RecipePin(TypedDict):
    recipe_version: str
    template_sha256: str


AttemptState = Literal[
    "waiting", "uploading", "upload_error", "busy", "dependency_error", "ambiguous",
    "submitted", "failed", "completed", "unavailable", "output_error", "blocked",
]


class PlannedMember(TypedDict):
    member_id: str
    recipe: RecipePin
    settings: (
        TextToImageSettings | ImageToImageSettings | MultiReferenceSettings
        | native.NativeSettings | upscale.UpscaleSettings | structure.ControlledSettings | structure.BaselineSettings
    )
    settings_sha256: str
    inputs: list[GenerationInput]


class Attempt(TypedDict):
    submission_key: str
    status: AttemptState
    prompt_id: str | None
    record_ref: NotRequired[GenerationFile]
    outputs: NotRequired[list[GenerationFile]]
    error: NotRequired[str]
    recovery: NotRequired[str]


class MemberResult(PlannedMember):
    attempts: list[Attempt]
    status: AttemptState | Literal["cancelled"]


class BatchResult(TypedDict):
    batch_key: str
    status: Literal["unknown", "planned", "ready", "paused", "active", "blocked", "settled"]
    plan_sha256: NotRequired[str]
    state_ref: NotRequired[GenerationFile]
    mode: NotRequired[Literal["ready", "paused"]]
    members: NotRequired[list[MemberResult]]
    export_ref: NotRequired[GenerationFile]


def recipe_pins(workflows, templates):
    pins = {}
    for workflow in workflows:
        if workflow in FLUX_VERSIONS:
            version, template = FLUX_VERSIONS[workflow], templates[workflow]
        elif workflow in native.WORKFLOWS:
            version, template = native.RECIPE_VERSION, native.recipe_template(workflow)
        elif workflow == structure.WORKFLOW:
            version, template = structure.RECIPE_VERSION, structure.TEMPLATE
        elif workflow == upscale.WORKFLOW:
            version, template = upscale.RECIPE_VERSION, upscale.recipe_template()
        else:
            continue
        pins[workflow] = {"recipe_version": version, "template_sha256": plan_sha256(template)}
    return pins


def member_id(batch_key, index):
    return str(uuid5(batch_key, f"character-mcp:generation_batch:v1:{index}"))


def submission_key(identity, attempt):
    return str(uuid5(UUID(identity), f"character-mcp:comfy_generate:v1:{attempt}"))


def file_ref(path, raw):
    return {"path": path, "sha256": sha256(raw).hexdigest()}


def load_manifest(root_fd, path, batch_key):
    try:
        raw = _read_file(root_fd, [path], DOCUMENT_LIMIT)
    except FileNotFoundError:
        return None, None
    try:
        manifest = json.loads(raw)
        plan = manifest["plan"]
        members = plan["members"]
        if (plan["version"] != 1 or plan["batch_key"] != str(batch_key)
                or plan_sha256(plan) != manifest["plan_sha256"]
                or not 1 <= len(members) <= MAX_MEMBERS or manifest["mode"] not in {"ready", "paused"}
                or type(manifest.get("admission_authorized", False)) is not bool):
            raise ValueError
        progress = manifest["progress"]
        if set(progress) != {member_id(batch_key, index) for index in range(len(members))}:
            raise ValueError
        for index, member in enumerate(members):
            identity = member_id(batch_key, index)
            state = progress[identity]
            if (member["member_id"] != identity or plan_sha256(member["settings"]) != member["settings_sha256"]
                    or type(state["attempt_count"]) is not int or not 1 <= state["attempt_count"] <= MAX_ATTEMPTS
                    or type(state["cancelled"]) is not bool or type(state.get("retry_held", False)) is not bool):
                raise ValueError
    except (ValueError, KeyError, TypeError) as exc:
        raise ExpectedJobError("Restore the batch manifest from verified job-root storage.") from exc
    return manifest, raw


def make_plan(root_fd, request, normalize, recipes, backend_pin):
    members = []
    for index, arguments in enumerate(request.members):
        workflow = arguments.workflow_id
        if workflow not in recipes:
            raise ExpectedJobError(f"Member {index + 1} needs an enabled versioned generation recipe.")
        settings = normalize("submit", **dict(arguments))
        inputs, _, _, _ = capture_generation_inputs(root_fd, settings)
        members.append({
            "member_id": member_id(request.batch_key, index), "recipe": recipes[workflow],
            "settings": settings, "settings_sha256": plan_sha256(settings), "inputs": inputs,
        })
    return {"version": 1, "batch_key": str(request.batch_key), "backend_sha256": backend_pin, "members": members}


def read_attempt(root_fd, key, member):
    name = f"character-mcp-comfy-{key}"
    try:
        raw = _read_file(root_fd, [name, "job.json"], DOCUMENT_LIMIT)
    except FileNotFoundError:
        # A partial directory or symlink is a storage error. Only a wholly absent job is pending.
        try:
            os.stat(name, dir_fd=root_fd, follow_symlinks=False)
        except FileNotFoundError:
            return None, None
        raise ExpectedJobError("Inspect the incomplete generation directory before advancing the batch.") from None
    try:
        record = json.loads(raw)
        inputs = [{k: v for k, v in item.items() if k != "upload_name"} for item in record["inputs"]]
        state = record["status"]
        if (record["record_path"] != f"{name}/job.json" or record["submission_key"] != key
                or record["settings"] != member["settings"] or inputs != member["inputs"]
                or any(record.get(k) != pin for k, pin in member["recipe"].items())):
            raise ValueError
        if state in {"uploading", "upload_error"}:
            if record["prompt_id"] is not None:
                raise ValueError
        elif state in {"ambiguous", "submitted", "failed", "completed"}:
            UUID(record["prompt_id"])
            if plan_sha256(record["graph"]) != record["graph_sha256"]:
                raise ValueError
        else:
            raise ValueError
        if state == "completed":
            outputs = record["outputs"]
            if not isinstance(outputs, list) or len(outputs) != 1:
                raise ValueError
            prefix, _, filename = outputs[0]["path"].partition("/")
            if (prefix != name or not re.fullmatch(r"[A-Za-z0-9_-]+\.png", filename)
                    or not re.fullmatch(r"[a-f0-9]{64}", outputs[0]["sha256"])):
                raise ValueError
        elif "outputs" in record:
            raise ValueError
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ExpectedJobError("Inspect the generation receipt against the batch pins.") from exc
    return record, raw


def reconcile(client, job, record):
    result = refresh(client, job, record)
    if result["status"] != "ambiguous":
        return result
    # History may not contain an accepted prompt until it finishes. Queue presence with
    # the exact graph confirms acceptance. Queue absence leaves the journal ambiguous.
    try:
        queue = client.object("/queue")
        running, pending = queue.get("queue_running"), queue.get("queue_pending")
        if not isinstance(running, list) or not isinstance(pending, list):
            raise ComfyResponseError("ComfyUI returned an unexpected queue response.")
    except ComfyResponseError as exc:
        return {**result, "error": str(exc)}
    matches = [
        entry for entry in running + pending
        if isinstance(entry, list) and len(entry) >= 2 and entry[1] == record["prompt_id"]
    ]
    if (len(matches) == 1 and len(matches[0]) >= 3 and isinstance(matches[0][2], dict)
            and plan_sha256(matches[0][2]) == record["graph_sha256"]):
        confirmed = {k: v for k, v in record.items() if k not in {"error", "recovery"}}
        return save_record(job, {**confirmed, "status": "submitted"})
    return result


def summarize_attempt(key, record: GenerationResult | None, raw, observed=None):
    observed = observed or record or {"status": "waiting"}
    attempt = {
        "submission_key": key, "status": observed["status"], "prompt_id": None,
        **{field: observed[field] for field in ("error", "recovery", "outputs") if field in observed},
    }
    if record is not None:
        attempt["prompt_id"] = record["prompt_id"]
        attempt["record_ref"] = file_ref(record["record_path"], raw)
    return attempt


def inspect_members(root, root_fd, client, manifest, *, refresh_active):
    results = []
    for member in manifest["plan"]["members"]:
        identity = member["member_id"]
        progress = manifest["progress"][identity]
        attempts = []
        for number in range(progress["attempt_count"]):
            key = submission_key(identity, number)
            current = number == progress["attempt_count"] - 1
            try:
                record, raw = read_attempt(root_fd, key, member)
                if not current and (record is None or record["status"] != "failed"):
                    raise ExpectedJobError("Restore the previous definitive failure receipt.")
                observed = None
                if current and record and refresh_active:
                    observed = reconcile(client, root / f"character-mcp-comfy-{key}", record)
                    record, raw = read_attempt(root_fd, key, member)
                    if record is None:
                        raise ExpectedJobError("Restore the generation receipt before advancing.")
                attempts.append(summarize_attempt(key, record, raw, observed))
            except (ValueError, OSError):
                attempts.append({
                    "submission_key": key, "status": "blocked", "prompt_id": None,
                    "recovery": "Inspect generation receipt storage and restore its exact batch pins.",
                })
        state = attempts[-1]["status"]
        if progress["cancelled"] and state in PENDING:
            state = "cancelled"
        if any(attempt["status"] == "blocked" for attempt in attempts):
            state = "blocked"
        results.append({**member, "attempts": attempts, "status": state})
    return results


def retry_members(manifest, members, request):
    by_id = {member["member_id"]: member for member in members}
    selected = set()
    for item in request.members:
        identity = str(item.member_id)
        member = by_id.get(identity)
        if (member is None or identity in selected or member["status"] != "failed"
                or member["attempts"][-1]["submission_key"] != str(item.failed_submission_key)
                or len(member["attempts"]) >= MAX_ATTEMPTS):
            raise ExpectedJobError("Select distinct current definitive failure keys within the attempt limit.")
        selected.add(identity)
    for identity in selected:
        manifest["progress"][identity]["attempt_count"] += 1
        manifest["progress"][identity]["retry_held"] = True
    # An explicit subsequent submit/resume admits the retry.
    for member in members:
        if member["member_id"] in selected:
            key = submission_key(member["member_id"], len(member["attempts"]))
            member["attempts"].append(summarize_attempt(key, None, None))
            member["status"] = "waiting"


def export_batch(root_fd, members, raw):
    files = {"batch.json": raw, "members.json": record_bytes(members)}
    remaining = EXPORT_LIMIT - sum(map(len, files.values()))
    for member in members:
        for attempt in member["attempts"]:
            if attempt["status"] == "blocked":
                raise ExpectedJobError("Restore the blocked receipt before exporting evidence.")
            if "record_ref" not in attempt:
                continue
            for ref in [attempt["record_ref"], *attempt.get("outputs", [])]:
                data = read_pinned(root_fd, ref["path"], ref["sha256"], limit=min(remaining, MAX_BYTES))
                files[ref["path"]] = data
                remaining -= len(data)
    digest = plan_sha256({path: sha256(data).hexdigest() for path, data in files.items()})
    directory = publish_packet(root_fd, "generation-batch", digest, files, verify_published=True, durable=True)
    return file_ref(f"{directory}/members.json", files["members.json"])


def run_batch(root, client, normalize, recipes, templates, upscale_model_path, backend_pin, batch_key, request=None):
    key = str(batch_key)
    action = request.action if request else None
    name = f"character-mcp-batch-{key}.json"
    path = root / name
    with locked_root(root) as root_fd:
        manifest, raw = load_manifest(root_fd, name, batch_key)
        initial = manifest is None
        if action is None and (initial or not manifest.get("admission_authorized", False)
                               or manifest["plan"]["backend_sha256"] != backend_pin):
            return
        if action == "plan":
            plan = make_plan(root_fd, request, normalize, recipes, backend_pin)
            if initial:
                manifest = {
                    "plan": plan, "plan_sha256": plan_sha256(plan), "mode": "ready",
                    "admission_authorized": False,
                    "progress": {
                        member["member_id"]: {"attempt_count": 1, "cancelled": False, "retry_held": False}
                        for member in plan["members"]
                    },
                }
                raw = record_bytes(manifest)
                # Reserve room for the longest mutable mode value.
                if len(raw) + len("paused") - len("ready") > DOCUMENT_LIMIT:
                    raise ExpectedJobError("Reduce the batch manifest to less than 1 MiB.")
                atomic_write(path, raw, replace=False)
            elif manifest["plan"] != plan:
                raise ExpectedJobError("Use the existing batch plan or choose a new batch UUID.")
        elif initial:
            return {"batch_key": key, "status": "unknown"}
        offline = action in {"plan", "export", "pause", "cancel_pending"}
        if not offline and manifest["plan"]["backend_sha256"] != backend_pin:
            raise ExpectedJobError("Reopen the original ComfyUI binding for this batch.")
        if action in {"resume", "submit"} and request.plan_sha256 != manifest["plan_sha256"]:
            raise ExpectedJobError("Use the exact batch plan SHA-256 from plan or inspect.")

        if action == "resume" or (action == "submit" and manifest["mode"] == "ready"):
            manifest["mode"] = "ready"
            manifest["admission_authorized"] = True
            for progress in manifest["progress"].values():
                progress["retry_held"] = False
            authorized = record_bytes(manifest)
            if len(authorized) + len("paused") - len("ready") > DOCUMENT_LIMIT:
                raise ExpectedJobError("Reduce the batch manifest to less than 1 MiB.")
            if authorized != raw:
                atomic_write(path, authorized)
                raw = authorized

        members = inspect_members(root, root_fd, client, manifest, refresh_active=not offline)
        if action == "cancel_pending":
            for member in members:
                if member["status"] in PENDING:
                    manifest["progress"][member["member_id"]]["cancelled"] = True
                    member["status"] = "cancelled"
        elif action == "pause":
            manifest["mode"] = "paused"
        elif action == "retry_failed":
            retry_members(manifest, members, request)

        if action in {"pause", "cancel_pending", "retry_failed"}:
            raw = record_bytes(manifest)
            if len(raw) > DOCUMENT_LIMIT:
                raise ExpectedJobError("Reduce the batch manifest to less than 1 MiB.")
            atomic_write(path, raw)

        if action in {None, "submit", "resume"} and manifest["mode"] == "ready":
            pending = [member for member in members if member["status"] in PENDING]
            if (pending and not manifest["progress"][pending[0]["member_id"]].get("retry_held", False)
                    and (action is not None or pending[0]["status"] != "upload_error")
                    and all(member["status"] in TERMINAL | PENDING for member in members)):
                member = pending[0]
                settings = member["settings"]
                workflow = settings["workflow_id"]
                attempt = member["attempts"][-1]
                try:
                    if recipes.get(workflow) != member["recipe"]:
                        raise ExpectedJobError("Restore the planned recipe version and template before submission.")
                    result = run_generation(
                        client, root, "submit", attempt["submission_key"], settings,
                        flux_template=templates.get(workflow), locked_root_fd=root_fd,
                        expected_template_sha256=member["recipe"]["template_sha256"],
                        expected_inputs=member["inputs"], upscale_model_path=upscale_model_path,
                    )
                    record, receipt = read_attempt(root_fd, attempt["submission_key"], member)
                    member["attempts"][-1] = summarize_attempt(attempt["submission_key"], record, receipt, result)
                    member["status"] = result["status"]
                except ValueError as exc:
                    attempt.update(status="blocked", recovery=str(exc))
                    member["status"] = "blocked"

        if action is None:
            return
        states = {member["status"] for member in members}
        if states <= TERMINAL:
            status = "settled"
        elif manifest["mode"] == "paused":
            status = "paused"
        elif not manifest.get("admission_authorized", False) and states == {"waiting"}:
            status = "planned"
        elif states & {"ambiguous", "unavailable", "output_error", "blocked", "dependency_error", "upload_error", "busy"}:
            status = "blocked"
        elif states & {"submitted", "uploading"}:
            status = "active"
        else:
            status = "ready"

        result = {
            "batch_key": key, "status": status, "plan_sha256": manifest["plan_sha256"],
            "state_ref": file_ref(name, raw), "mode": manifest["mode"], "members": members,
        }
        if action == "export":
            result["export_ref"] = export_batch(root_fd, members, raw)
        return result


def register_generation_batch(mcp, root, client, normalize, workflows, templates, upscale_model_path):
    recipes = recipe_pins(workflows, templates)
    if not recipes:
        raise ValueError("--enable-generation-batches requires an enabled versioned recipe")
    backend_pin = plan_sha256([client.connection.__name__, client.host, client.port, client.base_path])
    advance = partial(run_batch, root, client, normalize, recipes, templates, upscale_model_path, backend_pin)

    @mcp.tool()
    async def generation_batch(
        request: Annotated[Plan | Advance | Inspect | Retry, Field(discriminator="action")],
    ) -> Annotated[CallToolResult, BatchResult]:
        """Plan, submit, inspect, pause, resume, cancel pending, retry failures, or export a durable generation batch."""
        try:
            result = await anyio.to_thread.run_sync(advance, request.batch_key, request)
        except ActionableToolError:
            raise
        except ValueError as exc:
            raise ActionableToolError(str(exc)) from exc
        except OSError as exc:
            raise ActionableToolError("Check job-root access and storage, then retry with the same batch UUID.") from exc
        return CallToolResult(content=[TextContent(type="text", text=json.dumps(result))], structured_content=result)

    return partial(schedule_batches, root, advance)


async def schedule_batches(root, advance):
    """Reopen durable work serially, with one admission per manifest per pass."""
    while True:
        await anyio.sleep(POLL_INTERVAL)
        try:
            with os.scandir(root) as entries:
                for entry in entries:
                    match = MANIFEST_NAME.fullmatch(entry.name)
                    if match is None:
                        continue
                    try:
                        key = UUID(match[1])
                        if str(key) == match[1]:
                            await anyio.to_thread.run_sync(advance, key)
                    except Exception:
                        logger.warning("Cannot advance generation batch %s", entry.name, exc_info=True)
        except OSError:
            logger.warning("Cannot scan generation batch storage", exc_info=True)
