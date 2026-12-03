"""Stage and restore crops for the existing Qwen reference generation workflow."""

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


def geometry(image, editable, crop_box=None, context=None):
    left, top, right, bottom = editable.getbbox()
    if crop_box is not None:
        if context is not None:
            raise ValueError("Choose crop_box or context, or omit both for the pilot default.")
        x1, y1, x2, y2 = crop_box
        if not (0 <= x1 <= left < right <= x2 <= image.width
                and 0 <= y1 <= top < bottom <= y2 <= image.height):
            raise ValueError("Supply a native half-open crop_box containing all effective permission.")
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


def prepare(root, base, permission, references, exclusions=None, *, crop_box=None, context=None):
    """Seal the crop, two ordered references and inverse placement instructions."""
    if len(references) != 2:
        raise ValueError("Supply primary and secondary references in that order.")
    image, editable = load_inputs(root, base, permission, exclusions)
    transform = geometry(image, editable, crop_box, context)
    crop = image.crop(transform["native_crop"]).convert("RGBA")
    rgb = Image.new("RGB", crop.size, "white")
    rgb.paste(crop, mask=crop.getchannel("A"))
    target = Image.new("RGB", (SIDE, SIDE), "white")
    target.paste(rgb.resize(transform["resized_size"], Image.Resampling.LANCZOS),
                 transform["working_content"][:2])
    files = {"target.png": png_bytes(target)}
    for index, reference in enumerate(references, 1):
        raw = read_pin(root, reference)
        check_srgb(decode_edit_png(raw, {"RGB", "RGBA"}))
        files[f"reference-{index}.png"] = raw
    plan = {
        "recipe": RECIPE, "method": "reference_generation_then_protected_composite",
        "generation_mask": None, "permission": permission, "exclusions": exclusions,
        "base": base, "source_references": references, "transform": transform,
        "generation_inputs": [pin(name, raw) for name, raw in files.items()],
    }
    if crop_box is not None:
        plan["crop_box"] = list(crop_box)
    if context is not None:
        plan["context"] = context
    files["plan.json"] = canonical_json(plan)
    directory = publish_packet(root, RECIPE, plan_sha256(plan), files, verify_published=True, durable=True)
    target_path, *reference_paths = [f"{directory}/{name}" for name in files if name.endswith(".png")]
    return {"plan": pin(f"{directory}/plan.json", files["plan.json"]),
            "generation": {"workflow_id": "qwen_reference", "target_path": target_path,
                           "reference_paths": reference_paths}, "transform": transform}


def restore(root, plan_pin, job_pin, *, verify_server_receipt=False):
    """Restore a pinned working PNG and return protected preview arguments."""
    plan = json.loads(read_pin(root, plan_pin))
    if plan["recipe"] != RECIPE:
        raise ValueError("Use a plan produced by the regional prepare step.")
    if verify_server_receipt and plan_pin["path"] != f"artifact-packets/{RECIPE}/{plan_sha256(plan)}/plan.json":
        raise ValueError("Use the plan pin returned by regional_generation prepare.")
    base, editable = load_inputs(root, plan["base"], plan["permission"], plan["exclusions"])
    transform = geometry(base, editable, plan.get("crop_box"), plan.get("context"))
    if plan["transform"] != transform:
        raise ValueError("Use the original regional placement plan.")
    job = (verify_generation_receipt(root, job_pin) if verify_server_receipt
           else json.loads(read_pin(root, job_pin)))
    packet_dir = Path(plan_pin["path"]).parent.as_posix()
    expected_inputs = [
        {**item, "path": f"{packet_dir}/{item['path']}"}
        for item in plan["generation_inputs"]
    ]
    if (job["status"] != "completed" or job["settings"]["workflow_id"] != "qwen_reference"
            or [{key: item[key] for key in ("path", "sha256")} for item in job["inputs"]] != expected_inputs):
        raise ValueError("Supply the completed Qwen job record for the staged regional inputs.")
    output, = job["outputs"]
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
    references: tuple[FileRef, FileRef]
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
    workflow_id: Literal["qwen_reference"]
    target_path: str
    reference_paths: list[str]


class RegionalPreview(TypedDict):
    stage: Literal["preview"]
    base_path: str
    mask_path: str
    donor_path: str
    donor_blend: Literal["alpha"]
    save_review_receipt: Literal[True]
    exclusions_path: NotRequired[str]


class RegionalResult(TypedDict, total=False):
    plan: GenerationFile
    generation: RegionalSubmit
    transform: RegionalTransform
    restore: GenerationFile
    donor: GenerationFile
    preview: RegionalPreview


def register_regional_generation(mcp, root):
    @mcp.tool()
    def regional_generation(
        request: Annotated[PrepareRequest | RestoreRequest, Field(discriminator="action")],
    ) -> Annotated[CallToolResult, RegionalResult]:
        """Stage a native Qwen crop or restore its completed generation into a protected-edit donor.

        Prepare returns generation arguments for comfy_generate. Restore takes the prepare plan
        and comfy_generate record_ref, then returns preview arguments for protected_edit.
        """
        try:
            if isinstance(request, PrepareRequest):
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
