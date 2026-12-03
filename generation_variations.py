"""Durable groups of serial submissions to the qualified FLUX recipe."""

from hashlib import sha256
import json
from typing import Annotated, Literal
from uuid import UUID, uuid5

from mcp.types import CallToolResult, TextContent
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from typing_extensions import NotRequired, TypedDict

from artifact_io import plan_sha256
from comfy_generation import (
    GenerationFile,
    GenerationResult,
    atomic_write,
    locked_root,
    normalize_text_to_image,
    record_bytes,
    run_generation,
)
import flux_text_to_image as flux
from protected_edit import ActionableToolError, ExpectedJobError

MAX_VARIATIONS = 4
TERMINAL_STATES = {"completed", "failed"}


class GroupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    group_key: UUID


class GroupStatus(GroupRequest):
    action: Literal["status"]


class GroupSubmit(GroupRequest):
    action: Literal["submit"]
    workflow_id: Literal["text_to_image"] = "text_to_image"
    count: Annotated[StrictInt, Field(ge=1, le=MAX_VARIATIONS)]
    prompt: str
    width: StrictInt | None = None
    height: StrictInt | None = None
    steps: StrictInt | None = None
    seed: StrictInt | None = None

    def normalized(self):
        settings = normalize_text_to_image(self.prompt, self.width, self.height, self.steps, self.seed)
        if settings["seed"] + self.count > 2**flux.SEED_BITS:
            raise ActionableToolError("Lower seed or count so the final variation seed fits in 64 bits.")
        return {"count": self.count, "settings": settings}


class Variation(TypedDict):
    index: int
    seed: int
    submission_key: str
    status: str
    job: NotRequired[GenerationResult]
    error: NotRequired[str]
    record_ref: NotRequired[GenerationFile]


class GroupResult(TypedDict):
    status: Literal["unknown", "conflict", "blocked", "in_progress", "completed", "partial_failure", "failed"]
    group_key: str
    recovery: NotRequired[str]
    group_ref: NotRequired[GenerationFile]
    variations: NotRequired[list[Variation]]


def read_group(path, key):
    if path.is_symlink() or not path.is_file():
        raise ExpectedJobError("Ask the operator to inspect the variation group manifest.")
    raw = path.read_bytes()
    try:
        manifest = json.loads(raw)
        request = manifest["request"]
        normalized = GroupSubmit(
            action="submit", group_key=key, count=request["count"], **request["settings"],
        ).normalized()
        if (manifest["version"] != 1 or manifest["group_key"] != key or normalized != request
                or len(bytes.fromhex(manifest["template_sha256"])) != 32):
            raise ValueError
    except (ValueError, KeyError, TypeError) as exc:
        raise ExpectedJobError("Ask the operator to inspect the variation group manifest.") from exc
    return manifest, raw


def child_result(client, root, root_fd, action, child, settings, template, template_pin):
    child = dict(child)
    try:
        job = run_generation(
            client, root, action, child["submission_key"], settings, flux_template=template,
            locked_root_fd=root_fd, expected_template_sha256=template_pin,
        )
        child["status"] = job["status"]
        if job["status"] == "unknown":
            child["status"] = "waiting"
        else:
            child["job"] = job
        if job["status"] == "completed":
            path = f"character-mcp-comfy-{child['submission_key']}/job.json"
            child["record_ref"] = {"path": path, "sha256": sha256((root / path).read_bytes()).hexdigest()}
    except ExpectedJobError as exc:
        child.update(status="blocked", error=str(exc))
    except OSError:
        child.update(status="blocked", error="Ask the operator to check access to the child receipt.")
    return child


def run_group(client, root, request, template, template_pin):
    key = str(request.group_key)
    path = root / f"character-mcp-variations-{key}.json"
    requested = request.normalized() if request.action == "submit" else None
    # Hold the same lock as single jobs across receipt inspection and admission.
    with locked_root(root) as root_fd:
        if path.exists() or path.is_symlink():
            manifest, raw = read_group(path, key)
            if requested is not None and requested != manifest["request"]:
                return {"status": "conflict", "group_key": key,
                        "recovery": "Retry with the original settings or use a new group UUID."}
        elif requested is None:
            return {"status": "unknown", "group_key": key,
                    "recovery": "Check the group UUID or submit a group with it."}
        else:
            manifest = {"version": 1, "group_key": key, "template_sha256": template_pin, "request": requested}
            raw = record_bytes(manifest)
            atomic_write(path, raw, replace=False)

        template_matches = manifest["template_sha256"] == template_pin
        settings = manifest["request"]["settings"]
        count = manifest["request"]["count"]
        variations = []
        for index in range(count):
            seed = settings["seed"] + index
            child = {
                "index": index, "seed": seed,
                "submission_key": str(uuid5(request.group_key, f"character-mcp:generate_variations:v1:{index}")),
            }
            child_settings = {**settings, "seed": seed}
            child = child_result(client, root, root_fd, "status", child, child_settings, template,
                                 manifest["template_sha256"])
            variations.append(child)

        states = {child["status"] for child in variations}
        if (request.action == "submit" and template_matches and "waiting" in states
                and states <= TERMINAL_STATES | {"waiting"}):
            index = next(child["index"] for child in variations if child["status"] == "waiting")
            child = variations[index]
            variations[index] = child_result(
                client, root, root_fd, "submit", child, {**settings, "seed": child["seed"]},
                template, manifest["template_sha256"],
            )
            states = {child["status"] for child in variations}
        result = {
            "group_key": key, "variations": variations,
            "group_ref": {"path": path.name, "sha256": sha256(raw).hexdigest()},
        }
        if states == {"completed"}:
            result["status"] = "completed"
        elif states == {"failed"}:
            result["status"] = "failed"
        elif states == TERMINAL_STATES:
            result["status"] = "partial_failure"
        elif not template_matches and "waiting" in states:
            result.update(status="blocked", recovery="Restore the original recipe template to admit more children.")
        elif states & {"ambiguous", "blocked", "output_error", "unavailable", "dependency_error", "busy"}:
            result.update(status="blocked", recovery="See the affected child's error or recovery instructions.")
        else:
            result.update(status="in_progress", recovery="Poll status or repeat submit with the original settings "
                          "to advance to the next variation.")
        return result


def register_variations(mcp, root, client, template):
    template_pin = plan_sha256(template)

    @mcp.tool()
    def generate_variations(
        request: Annotated[GroupSubmit | GroupStatus, Field(discriminator="action")],
    ) -> Annotated[CallToolResult, GroupResult]:
        """Advance or poll up to four serial variations of the qualified FLUX.2 Klein text-to-image recipe."""
        try:
            result = run_group(client, root, request, template, template_pin)
        except ExpectedJobError as exc:
            raise ActionableToolError(str(exc)) from exc
        except OSError as exc:
            raise ActionableToolError("Check job root access and free space, then retry with the same group UUID.") from exc
        return CallToolResult(content=[TextContent(type="text", text=json.dumps(result))], structured_content=result)
