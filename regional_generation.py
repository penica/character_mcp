"""Stage and restore Qwen regional generation crops."""

import argparse
import json
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from mcp.types import CallToolResult, TextContent
from PIL import Image, ImageChops
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from typing_extensions import NotRequired, TypedDict

from artifact_io import canonical_json, plan_sha256, publish_packet, read_pinned
from artifact_replay import FileRef, reconcile_receipt
from comfy_generation import GenerationFile
from image_coordinates import NativeBox
import qwen_masked_graph as native
from protected_edit import (
    MAX_BYTES, ActionableToolError, decode_edit_png, encode_edit_png, png_color_description,
)

RECIPE = "qwen-regional-v1"
SIDE = 512
CONTEXT = 16
MAX_CONTEXT = 128


def read_pin(root, pin):
    return read_pinned(root, pin["path"], pin["sha256"], MAX_BYTES)


def check_srgb(image):
    icc, srgb, gamma, chromaticity = png_color_description(image)
    if icc is not None or (srgb is None and (gamma is not None or chromaticity is not None)):
        raise ValueError("Normalize the image to sRGB before running the regional workflow.")


def png_bytes(image, base=None):
    stream = BytesIO()
    encode_edit_png(image if base is None else base, image, stream)
    return stream.getvalue()


def pin(path, data):
    return {"path": path, "sha256": sha256(data).hexdigest()}


def load_inputs(root, base, permission, exclusions):
    image = decode_edit_png(read_pin(root, base), {"RGB", "RGBA"})
    check_srgb(image)
    masks = []
    for mask_pin in (permission, exclusions):
        if mask_pin is None:
            continue
        mask = decode_edit_png(read_pin(root, mask_pin), {"L"})
        if mask.size != image.size or any(mask.histogram()[1:255]):
            raise ValueError("Use native-size binary L-mode permission and exclusion masks.")
        masks.append(mask)
    editable = ImageChops.subtract(*masks) if exclusions is not None else masks[0]
    if not editable.getbbox():
        raise ValueError("Supply permission containing editable pixels after exclusions.")
    return image, editable


def geometry(image, editable, crop_box=None, context=None, *, include_generation_mask=False):
    left, top, right, bottom = editable.getbbox()
    if crop_box is not None:
        if context is not None:
            raise ValueError("Choose crop_box or context, or omit both for the pilot default.")
        x1, y1, x2, y2 = crop_box
        if not (0 <= x1 <= left < right <= x2 <= image.width
                and 0 <= y1 <= top < bottom <= y2 <= image.height):
            requirement = "effective permission"
            if include_generation_mask:
                requirement += " and white generation-mask pixels"
            raise ValueError(f"Supply a native half-open crop_box containing all {requirement}.")
        requested = list(crop_box)
    else:
        margin = CONTEXT if context is None else context
        if type(margin) is not int or not 0 <= margin <= MAX_CONTEXT:
            raise ValueError(f"Supply context from 0 to {MAX_CONTEXT} native pixels.")
        requested = [left - margin, top - margin, right + margin, bottom + margin]
    crop = [max(0, requested[0]), max(0, requested[1]),
            min(image.width, requested[2]), min(image.height, requested[3])]
    width, height = crop[2] - crop[0], crop[3] - crop[1]
    scale = SIDE / max(width, height)
    resized = [max(1, round(width * scale)), max(1, round(height * scale))]
    x, y = [(SIDE - edge) // 2 for edge in resized]
    return {
        "native_size": list(image.size),
        "requested_crop": requested,
        "native_crop": crop,
        "resized_size": resized,
        "working_size": [SIDE, SIDE],
        "working_content": [x, y, x + resized[0], y + resized[1]],
        "resize": "lanczos",
        "padding_rgb": [255, 255, 255],
    }


def regional_geometry(root, image, editable, generation_mask, opacity, crop_box, context):
    if opacity is not None:
        weight = decode_edit_png(read_pin(root, opacity), {"L"})
        if weight.size != image.size:
            raise ValueError("Use a native-size L-mode opacity PNG.")
    mask = None
    if generation_mask is not None:
        mask = decode_edit_png(read_pin(root, generation_mask), {"L"})
        if mask.size != image.size or any(mask.histogram()[1:255]):
            raise ValueError("Use a native-size binary L-mode generation mask. White denoises and black retains.")
        editable = ImageChops.lighter(editable, mask)
    return geometry(image, editable, crop_box, context, include_generation_mask=mask is not None), mask


def working_generation_mask(mask, transform):
    crop = mask.crop(transform["native_crop"]).resize(transform["resized_size"], Image.Resampling.NEAREST)
    result = Image.new("L", tuple(transform["working_size"]))
    result.paste(crop, tuple(transform["working_content"][:2]))
    if mask.getbbox() and not result.getbbox():
        raise ValueError("The working transform lost all white generation pixels. Choose a tighter crop.")
    return result


def prepare(root, base, permission, references=None, exclusions=None, *, crop_box=None, context=None,
            workflow_id="qwen_reference", generation_mask=None, opacity=None):
    """Seal working inputs and inverse placement instructions."""
    references = [] if references is None else references
    inpaint = workflow_id in native.WORKFLOWS
    if inpaint:
        if generation_mask is None:
            raise ValueError("Supply a separately pinned native generation mask for inpaint.")
        if len(references) != int(workflow_id == "reference_inpaint"):
            raise ValueError("Supply one visual reference for reference_inpaint and omit it for masked_inpaint.")
    elif workflow_id != "qwen_reference" or len(references) != 2 or generation_mask is not None:
        raise ValueError("Supply primary and secondary references in order for qwen_reference.")
    image, editable = load_inputs(root, base, permission, exclusions)
    transform, mask = regional_geometry(root, image, editable, generation_mask, opacity, crop_box, context)
    crop = image.crop(transform["native_crop"]).convert("RGBA")
    rgb = Image.new("RGB", crop.size, "white")
    rgb.paste(crop, mask=crop.getchannel("A"))
    target = Image.new("RGB", (SIDE, SIDE), "white")
    target.paste(rgb.resize(transform["resized_size"], Image.Resampling.LANCZOS),
                 transform["working_content"][:2])
    files = {"target.png": png_bytes(target)}
    working_mask = working_generation_mask(mask, transform) if inpaint else None
    if inpaint:
        files["generation-mask.png"] = png_bytes(working_mask)
        if not references:
            native.validate_working_images(target, working_mask)
    for index, reference in enumerate(references, 1):
        raw = read_pin(root, reference)
        reference_image = decode_edit_png(raw, {"RGB"} if inpaint else {"RGB", "RGBA"})
        check_srgb(reference_image)
        if inpaint:
            native.validate_working_images(target, working_mask, reference_image)
        files[f"reference-{index}.png"] = raw
    plan = {
        "recipe": RECIPE, "method": "reference_generation_then_protected_composite",
        "generation_mask": generation_mask, "permission": permission, "exclusions": exclusions,
        "base": base, "source_references": references, "transform": transform,
        "generation_inputs": [pin(name, raw) for name, raw in files.items()],
    }
    if inpaint:
        plan.update(workflow_id=workflow_id, method="native_inpaint_then_protected_composite",
                    mask_transform={"resize": "nearest", "padding": 0, "denoise": 255,
                                    "retain": 0, "expansion": 0, "feather": 0})
    if opacity is not None:
        plan["opacity"] = opacity
    if crop_box is not None:
        plan["crop_box"] = list(crop_box)
    if context is not None:
        plan["context"] = context
    files["plan.json"] = canonical_json(plan)
    directory = publish_packet(root, RECIPE, plan_sha256(plan), files, verify_published=True, durable=True)
    generation = {"workflow_id": workflow_id, "target_path": f"{directory}/target.png"}
    if inpaint:
        generation["generation_mask"] = pin(f"{directory}/generation-mask.png", files["generation-mask.png"])
    if references:
        generation["reference_paths"] = [f"{directory}/reference-{i}.png" for i in range(1, len(references) + 1)]
    return {"plan": pin(f"{directory}/plan.json", files["plan.json"]),
            "generation": generation, "transform": transform}


def restore(root, plan_pin, job_pin, *, verify_server_receipt=False):
    """Restore a pinned working PNG and return protected preview arguments."""
    plan = json.loads(read_pin(root, plan_pin))
    if plan["recipe"] != RECIPE:
        raise ValueError("Use a plan produced by the regional prepare step.")
    if verify_server_receipt and plan_pin["path"] != f"artifact-packets/{RECIPE}/{plan_sha256(plan)}/plan.json":
        raise ValueError("Use the plan pin returned by regional_generation prepare.")
    base, editable = load_inputs(root, plan["base"], plan["permission"], plan["exclusions"])
    workflow = plan.get("workflow_id", "qwen_reference")
    inpaint = workflow in native.WORKFLOWS
    transform, mask = regional_geometry(root, base, editable, plan.get("generation_mask"), plan.get("opacity"),
                                        plan.get("crop_box"), plan.get("context"))
    if plan["transform"] != transform:
        raise ValueError("Use the original regional placement plan.")
    job = (verify_generation_receipt(root, job_pin) if verify_server_receipt
           else json.loads(read_pin(root, job_pin)))
    packet_dir = Path(plan_pin["path"]).parent.as_posix()
    expected_inputs = [
        {**item, "path": f"{packet_dir}/{item['path']}"}
        for item in plan["generation_inputs"]
    ]
    if (job["status"] != "completed" or job["settings"]["workflow_id"] != workflow
            or [{key: item[key] for key in ("path", "sha256")} for item in job["inputs"]] != expected_inputs):
        raise ValueError("Supply the completed Qwen job record for the staged regional inputs.")
    output, = job["outputs"]
    if inpaint:
        roles = native.SLOT_ROLES[:2 + int(workflow == "reference_inpaint")]
        mask_ref = expected_inputs[1]
        settings = job["settings"]
        expected_graph = native.render_graph(settings, job["inputs"])
        if ([(item["slot"], item["role"]) for item in job["inputs"]] != list(enumerate(roles, 1))
                or settings["target_path"] != expected_inputs[0]["path"]
                or settings["generation_mask"] != mask_ref
                or settings.get("reference_paths", []) != [ref["path"] for ref in expected_inputs[2:]]
                or mask_ref["path"] != f"{packet_dir}/generation-mask.png"
                or job["working_size"] != transform["working_size"]
                or job["recipe_version"] != native.RECIPE_VERSION
                or job["template_sha256"] != plan_sha256(native.recipe_template(workflow))
                or job["readiness"] != "runtime_validated"
                or job["graph"] != expected_graph or job["graph_sha256"] != plan_sha256(expected_graph)
                or output["path"] != f"character-mcp-comfy-{job['submission_key']}/raw.png"
                or str(UUID(job["prompt_id"])) != job["prompt_id"]):
            raise ValueError("Supply the exact native inpaint receipt for this plan.")
        staged_mask = decode_edit_png(read_pin(root, mask_ref), {"L"})
        working_mask = working_generation_mask(mask, transform)
        if staged_mask.size != working_mask.size or staged_mask.tobytes() != working_mask.tobytes():
            raise ValueError("The working generation mask differs from the recorded transform.")
    generated = decode_edit_png(read_pin(root, output), {"RGB", "RGBA"})
    check_srgb(generated)
    if list(generated.size) != transform["working_size"]:
        raise ValueError("The generated PNG must have the recorded working dimensions.")
    left, top, right, bottom = transform["native_crop"]
    crop = generated.convert("RGB").crop(transform["working_content"])
    crop = crop.resize((right - left, bottom - top), Image.Resampling.LANCZOS)
    donor = base.convert("RGB")
    donor.paste(crop, (left, top))
    difference = ImageChops.difference(base.convert("RGB"), donor)
    difference.paste((0, 0, 0), mask=ImageChops.invert(editable))
    if not difference.getbbox():
        raise ValueError("The restored donor would make no RGB change inside effective permission.")
    raw = png_bytes(donor, base)
    if len(raw) > MAX_BYTES:
        raise ValueError("The restored donor exceeds the protected-edit PNG byte limit.")
    receipt = {"plan": plan_pin, "job": job_pin, "raw_output": output, "donor": pin("donor.png", raw)}
    files = {"donor.png": raw, "restore.json": canonical_json(receipt)}
    directory = publish_packet(root, RECIPE, plan_sha256(receipt), files, verify_published=True, durable=True)
    preview = {"stage": "preview", "base_path": plan["base"]["path"],
               "mask_path": plan["permission"]["path"], "donor_path": f"{directory}/donor.png",
               "donor_blend": "alpha", "save_review_receipt": True}
    if plan["exclusions"] is not None:
        preview["exclusions_path"] = plan["exclusions"]["path"]
    if plan.get("opacity") is not None:
        preview["opacity_path"] = plan["opacity"]["path"]
    return {"restore": pin(f"{directory}/restore.json", files["restore.json"]),
            "donor": pin(preview["donor_path"], raw), "preview": preview}


def verify_generation_receipt(root, job_pin):
    path = job_pin["path"]
    directory, _, filename = path.partition("/")
    key_text = directory.removeprefix("character-mcp-comfy-")
    message = "Supply record_ref from a completed comfy_generate job."
    try:
        key = str(UUID(key_text))
    except ValueError as exc:
        raise ValueError(message) from exc
    if directory != f"character-mcp-comfy-{key}" or filename != "job.json":
        raise ValueError(message)

    job = json.loads(read_pin(root, job_pin))
    try:
        prompt_id = job["prompt_id"]
        output, = job["outputs"]
        if (key != job["submission_key"] or job["record_path"] != path
                or not isinstance(prompt_id, str) or not prompt_id
                or Path(output["path"]).parent.as_posix() != directory):
            raise ValueError(message)
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(message) from exc
    reconcile_receipt(root, FileRef(**job_pin), prompt_id, {"inputs": {}, "metrics": {}})
    return job


class PrepareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["prepare"]
    base: FileRef
    permission: FileRef
    references: Annotated[tuple[FileRef, ...], Field(max_length=2)] | None = None
    workflow_id: Literal["qwen_reference", "masked_inpaint", "reference_inpaint"] = "qwen_reference"
    generation_mask: native.GenerationMaskRef | None = None
    opacity: FileRef | None = None
    exclusions: FileRef | None = None
    crop_box: NativeBox | None = None
    context: Annotated[StrictInt, Field(ge=0, le=MAX_CONTEXT)] | None = None


class RestoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["restore"]
    plan_pin: FileRef
    job_pin: FileRef


class RegionalTransform(TypedDict):
    native_size: list[int]
    requested_crop: list[int]
    native_crop: list[int]
    resized_size: list[int]
    working_size: list[int]
    working_content: list[int]
    resize: Literal["lanczos"]
    padding_rgb: list[int]


class RegionalSubmit(TypedDict):
    workflow_id: Literal["qwen_reference", "masked_inpaint", "reference_inpaint"]
    target_path: str
    reference_paths: NotRequired[list[str]]
    generation_mask: NotRequired[GenerationFile]


class RegionalPreview(TypedDict):
    stage: Literal["preview"]
    base_path: str
    mask_path: str
    donor_path: str
    donor_blend: Literal["alpha"]
    save_review_receipt: Literal[True]
    exclusions_path: NotRequired[str]
    opacity_path: NotRequired[str]


class RegionalResult(TypedDict, total=False):
    plan: GenerationFile
    generation: RegionalSubmit
    transform: RegionalTransform
    restore: GenerationFile
    donor: GenerationFile
    preview: RegionalPreview


def register_regional_generation(mcp, root, *, enable_qwen_reference=True, enable_native_inpaint=False):
    @mcp.tool()
    def regional_generation(
        request: Annotated[PrepareRequest | RestoreRequest, Field(discriminator="action")],
    ) -> Annotated[CallToolResult, RegionalResult]:
        """Prepare a native crop for Qwen reference generation or inpainting, then restore a
        completed generation as a native protected-edit donor.

        Copy the prepare result's generation fields into comfy_generate. Add prompt,
        submission_key and action=submit, then poll for completion. Set restore request.plan_pin to the
        prepare result plan and request.job_pin to the completed record_ref. Pass
        restore result preview to protected_edit and show the native composite for approval.
        The generation mask directs sampling, permission bounds final changes and
        opacity controls blend weight within permission."""
        try:
            if isinstance(request, PrepareRequest):
                enabled = enable_qwen_reference if request.workflow_id == "qwen_reference" else enable_native_inpaint
                if not enabled:
                    raise ValueError("Choose a regional generation workflow enabled by the operator.")
                options = request.model_dump(exclude={"action"}, mode="json")
                result = prepare(root, **options)
            else:
                result = restore(root, request.plan_pin.model_dump(), request.job_pin.model_dump(),
                                 verify_server_receipt=True)
        except (OSError, ValueError, KeyError, TypeError, RecursionError) as exc:
            if isinstance(exc, ValueError):
                raise ActionableToolError(str(exc)) from exc
            raise ActionableToolError("Check the job inputs and available storage, then retry.") from exc
        return CallToolResult(content=[TextContent(type="text", text=json.dumps(result))],
                              structured_content=result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "restore"])
    parser.add_argument("root", type=Path)
    parser.add_argument("inputs", type=Path, help="JSON file containing keyword arguments for the selected action")
    args = parser.parse_args()
    action = prepare if args.action == "prepare" else restore
    try:
        result = action(args.root, **json.loads(args.inputs.read_text()))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
