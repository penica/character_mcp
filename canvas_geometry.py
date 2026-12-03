"""Pinned native canvas extension and deterministic interpolation for job roots."""

import json
from hashlib import sha256
from io import BytesIO
from typing import Annotated, Literal

from mcp.types import CallToolResult, TextContent
from PIL import Image, ImageChops, __version__ as PILLOW_VERSION
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from typing_extensions import TypedDict

from artifact_io import canonical_json, plan_sha256, publish_packet, read_pinned
from artifact_replay import FileRef
from comfy_generation import GenerationFile
import upscale_detail as upscale
from protected_edit import (
    MAX_BYTES, MAX_PIXELS, ActionableToolError, decode_edit_png, encode_edit_png, png_color_description,
)

FAMILY = "canvas-geometry-v1"
MAX_SIDE = upscale.MAX_SIDE
MAX_OVERLAP = 128
MAX_SCALE = 8
BORDER_RGBA = (0, 0, 0, 255)


def _pin(path, raw):
    return {"path": path, "sha256": sha256(raw).hexdigest()}


def _read(root, pin, limit=MAX_BYTES):
    return read_pinned(root, pin["path"], pin["sha256"], limit)


def _check_size(size):
    width, height = size
    if not (1 <= width <= MAX_SIDE and 1 <= height <= MAX_SIDE and width * height <= MAX_PIXELS):
        raise ValueError(f"Supply dimensions within {MAX_SIDE} per side and {MAX_PIXELS} total pixels.")


def _decode(raw):
    image = decode_edit_png(raw, {"RGB", "RGBA"})
    _check_size(image.size)
    return image


def _profile(image):
    icc, srgb, gamma, chromaticity = png_color_description(image)
    return {
        "icc_sha256": sha256(icc).hexdigest() if icc is not None else None,
        "srgb": srgb,
        "gamma": gamma,
        "chromaticity": list(chromaticity) if chromaticity is not None else None,
    }


def _png(image, profile_source):
    stream = BytesIO()
    encode_edit_png(profile_source, image, stream)
    data = stream.getvalue()
    if len(data) > MAX_BYTES:
        raise ValueError(f"Prepared PNG exceeds {MAX_BYTES} bytes. Reduce the canvas size.")
    return data


def _prepare(root, source, image, method, transform, artifacts):
    files = {f"{role}.png": _png(output, profile) for role, (output, profile) in artifacts.items()}
    plan = {
        "recipe": FAMILY,
        "source": source,
        "method": method,
        "mode": image.mode,
        "profile": _profile(image),
        "transform": transform,
        "artifacts": {role: _pin(f"{role}.png", files[f"{role}.png"]) for role in artifacts},
    }
    files["plan.json"] = canonical_json(plan)
    directory = publish_packet(root, FAMILY, plan_sha256(plan), files, verify_published=True, durable=True)
    return {
        **plan,
        "plan": _pin(f"{directory}/plan.json", files["plan.json"]),
        "artifacts": {
            role: {**pin, "path": f"{directory}/{pin['path']}"}
            for role, pin in plan["artifacts"].items()
        },
    }


def _extension_transform(size, margins, overlap):
    if (not isinstance(margins, (list, tuple)) or len(margins) != 4
            or any(type(value) is not int or value < 0 for value in margins) or not any(margins)):
        raise ValueError("Supply four nonnegative integer margins [left, top, right, bottom] with an extension.")
    if type(overlap) is not int or not 0 <= overlap <= MAX_OVERLAP:
        raise ValueError(f"Supply generation overlap from 0 to {MAX_OVERLAP} pixels.")
    left, top, right, bottom = margins
    width, height = size
    output_size = [left + width + right, top + height + bottom]
    _check_size(output_size)
    # Each extended side can contribute source context to the generation mask.
    return {
        "source_size": list(size),
        "output_size": output_size,
        "source_box": [left, top, left + width, top + height],
        "margins": list(margins),
        "generation_overlap": overlap,
        "border_rgba": list(BORDER_RGBA),
    }


def prepare_outpaint(root, source, margins, *, generation_overlap=0):
    """Place source samples at native size. White mask pixels select a region.

    Generation overlap may enter the source from extended sides. Permission
    is limited to the added border, including when overlap is requested.
    """
    image = _decode(_read(root, source))
    transform = _extension_transform(image.size, margins, generation_overlap)
    size = transform["output_size"]
    left, top, right, bottom = transform["source_box"]
    fill = BORDER_RGBA if image.mode == "RGBA" else BORDER_RGBA[:3]
    canvas = Image.new(image.mode, size, fill)
    canvas.paste(image, (left, top))

    permission = Image.new("L", size, 255)
    permission.paste(0, transform["source_box"])
    generation = Image.new("L", size, 255)
    inset_left, inset_top, inset_right, inset_bottom = [
        generation_overlap if margin else 0 for margin in margins
    ]
    protected = (left + inset_left, top + inset_top, right - inset_right, bottom - inset_bottom)
    if protected[0] < protected[2] and protected[1] < protected[3]:
        generation.paste(0, protected)

    return _prepare(root, source, image, "native_canvas_extension", transform, {
        "canvas": (canvas, image),
        "generation_mask": (generation, generation),
        "permission_mask": (permission, permission),
    })


def _upscale_transform(size, scale):
    if type(scale) is not int or not 2 <= scale <= MAX_SCALE:
        raise ValueError(f"Supply a whole-number interpolation scale from 2 to {MAX_SCALE}.")
    output_size = [dimension * scale for dimension in size]
    _check_size(output_size)
    return {
        "source_size": list(size),
        "output_size": output_size,
        "scale": scale,
        "resampling": "lanczos",
        "implementation": f"Pillow {PILLOW_VERSION}",
    }


def prepare_upscale(root, source, *, scale=2):
    """Stage an aspect-preserving, CPU Lanczos interpolation baseline."""
    image = _decode(_read(root, source))
    transform = _upscale_transform(image.size, scale)
    resized = image.resize(transform["output_size"], Image.Resampling.LANCZOS)
    return _prepare(root, source, image, "deterministic_interpolation", transform, {
        "canvas": (resized, image),
    })


def validate_canvas(root, plan_pin, candidate):
    """Verify a pinned final outpaint composite or deterministic upscale PNG."""
    raw = _read(root, plan_pin, 16 * 1024)
    plan = json.loads(raw)
    if not isinstance(plan, dict) or plan.get("recipe") != FAMILY or raw != canonical_json(plan):
        raise ValueError("Supply a canvas geometry plan pin returned by preparation.")
    directory = f"artifact-packets/{FAMILY}/{plan_sha256(plan)}"
    if plan_pin["path"] != f"{directory}/plan.json":
        raise ValueError("Use the original canvas geometry plan path.")

    source = _decode(_read(root, plan["source"]))
    output = _decode(_read(root, candidate))
    transform = plan["transform"]
    if list(output.size) != transform["output_size"] or output.mode != source.mode:
        raise ValueError("Candidate dimensions or pixel mode differ from the canvas plan.")
    if _profile(output) != plan["profile"] or _profile(source) != plan["profile"]:
        raise ValueError("Candidate or source PNG color profile differs from the canvas plan.")

    staged = {
        role: _read(root, {**pin, "path": f"{directory}/{pin['path']}"})
        for role, pin in plan["artifacts"].items()
    }

    if plan["method"] == "native_canvas_extension":
        expected = _extension_transform(source.size, transform["margins"], transform["generation_overlap"])
        if transform != expected:
            raise ValueError("Canvas placement differs from the source and requested margins.")
        if output.crop(transform["source_box"]).tobytes() != source.tobytes():
            raise ValueError("Candidate changed protected source pixels.")
        if source.mode == "RGBA":
            expected_alpha = Image.new("L", output.size, 255)
            expected_alpha.paste(source.getchannel("A"), tuple(transform["source_box"][:2]))
            if ImageChops.difference(output.getchannel("A"), expected_alpha).getbbox():
                raise ValueError("Candidate border alpha must remain opaque.")
        baseline = _decode(staged["canvas"])
        border_changed = bool(ImageChops.difference(baseline, output).getbbox(alpha_only=False))
        return {"protected_source_match": True, "border_opaque": True, "border_changed": border_changed}
    if plan["method"] == "deterministic_interpolation":
        if transform != _upscale_transform(source.size, transform["scale"]):
            raise ValueError("Interpolation geometry or Pillow version differs from the original plan.")
        expected = source.resize(output.size, Image.Resampling.LANCZOS)
        if output.tobytes() != expected.tobytes():
            raise ValueError("Candidate pixels differ from the deterministic interpolation.")
        return {"interpolation_pixels_match": True}
    raise ValueError("Use a supported canvas geometry plan.")


Margin = Annotated[StrictInt, Field(ge=0, le=MAX_SIDE)]


class PrepareOutpaintRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["prepare_outpaint"]
    source: FileRef
    margins: tuple[Margin, Margin, Margin, Margin]
    generation_overlap: Annotated[StrictInt, Field(ge=0, le=MAX_OVERLAP)] = 0


class UpscaleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["upscale"]
    source: FileRef
    method: Literal["lanczos", "model_based"]
    scale: Annotated[StrictInt, Field(ge=2, le=MAX_SCALE)] | None = None


class VerifyCanvasRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["verify"]
    plan_pin: FileRef
    candidate: FileRef


class OutpaintRegionalRequest(TypedDict):
    action: Literal["prepare"]
    workflow_id: Literal["masked_inpaint"]
    base: GenerationFile
    permission: GenerationFile
    generation_mask: GenerationFile


class RegionalArguments(TypedDict):
    request: OutpaintRegionalRequest


class UpscaleGenerationArguments(TypedDict):
    action: Literal["submit"]
    workflow_id: Literal["upscale_detail"]
    source: GenerationFile


class CanvasResult(TypedDict, total=False):
    status: Literal["prepared", "interpolated", "verified", "unavailable"]
    recipe: str
    source: GenerationFile
    method: str
    mode: str
    profile: dict
    transform: dict
    artifacts: dict[str, GenerationFile]
    plan: GenerationFile
    candidate: GenerationFile
    checks: dict[str, bool]
    regional_state: Literal["ready_for_prepare", "operator_enable_required", "normalize_source"]
    regional_arguments: RegionalArguments
    model_state: Literal["operator_enable_required", "ready_for_submit"]
    generation_arguments: UpscaleGenerationArguments
    next_step: str


def register_canvas_geometry(mcp, root, *, enable_native_inpaint=False, enable_upscale_detail=False):
    @mcp.tool()
    def canvas_geometry(
        request: Annotated[
            PrepareOutpaintRequest | UpscaleRequest | VerifyCanvasRequest, Field(discriminator="action")
        ],
    ) -> Annotated[CallToolResult, CanvasResult]:
        """Prepare pinned outpaint geometry, interpolate with Lanczos, or independently verify a candidate.

        Outpaint preparation stages the opaque border and distinct generation and permission
        masks. Use regional_arguments with regional_generation, then review and apply through
        protected_edit. Verify the resulting PNG with the original canvas plan and output pin.
        Model-based enlargement prepares a fixed 4× handoff to comfy_generate.
        """
        try:
            if isinstance(request, PrepareOutpaintRequest):
                result = prepare_outpaint(
                    root, request.source.model_dump(), request.margins,
                    generation_overlap=request.generation_overlap,
                )
                result["status"] = "prepared"
                profile = result["profile"]
                if not enable_native_inpaint:
                    result.update(regional_state="operator_enable_required", next_step=(
                        "Ask the operator to enable native inpaint with --comfy-url and --enable-native-inpaint."
                    ))
                elif profile["icc_sha256"] is not None or (
                    profile["srgb"] is None and (profile["gamma"] is not None or profile["chromaticity"] is not None)
                ):
                    result.update(regional_state="normalize_source", next_step=(
                        "Normalize the source for the regional sRGB workflow, review its pixels, "
                        "and prepare again with the normalized PNG pin."
                    ))
                else:
                    files = result["artifacts"]
                    result.update(
                        regional_state="ready_for_prepare",
                        next_step="Call regional_generation with regional_arguments.",
                        regional_arguments={"request": {
                            "action": "prepare", "workflow_id": "masked_inpaint", "base": files["canvas"],
                            "permission": files["permission_mask"], "generation_mask": files["generation_mask"],
                        }},
                    )
            elif isinstance(request, VerifyCanvasRequest):
                plan = request.plan_pin.model_dump()
                candidate = request.candidate.model_dump()
                result = {
                    "status": "verified", "plan": plan, "candidate": candidate,
                    "checks": validate_canvas(root, plan, candidate),
                }
            elif request.method == "model_based":
                if not enable_upscale_detail:
                    result = {"status": "unavailable", "method": "model_based",
                              "model_state": "operator_enable_required", "next_step": (
                        "Ask the operator to enable upscale_detail, or request method='lanczos'."
                    )}
                else:
                    if request.scale not in (None, upscale.SCALE):
                        raise ValueError(f"Use scale {upscale.SCALE} or omit it for model_based.")
                    source = request.source.model_dump()
                    source_size, output_size = upscale.input_geometry(_read(root, source), source["sha256"])
                    result = {
                        "status": "prepared", "method": "model_based", "source": source, "mode": "RGB",
                        "transform": {"source_size": source_size, "output_size": output_size, "scale": upscale.SCALE},
                        "model_state": "ready_for_submit",
                        "generation_arguments": {"action": "submit", "workflow_id": upscale.WORKFLOW, "source": source},
                        "next_step": "Add a submission_key UUID and pass generation_arguments to comfy_generate.",
                    }
            else:
                scale = 2 if request.scale is None else request.scale
                result = prepare_upscale(root, request.source.model_dump(), scale=scale)
                result["status"] = "interpolated"
        except ValueError as exc:
            raise ActionableToolError(str(exc)) from exc
        except (OSError, KeyError, TypeError, RecursionError) as exc:
            raise ActionableToolError("Check the original canvas plan, job files and available storage.") from exc
        return CallToolResult(
            content=[TextContent(type="text", text=json.dumps(result))], structured_content=result,
        )
