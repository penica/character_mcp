"""Server-owned Real-ESRGAN still-image recipe adapted from archived WF13."""

from hashlib import sha256
import os
from pathlib import Path
import stat
from typing import Literal

from typing_extensions import TypedDict

from artifact_io import plan_sha256
from flux_text_to_image import RecipeDependencyError
from png_snapshot import InspectionError, png_header
from protected_edit import MAX_BYTES, MAX_PIXELS, ExpectedJobError, decode_edit_png

WORKFLOW = "upscale_detail"
RECIPE_VERSION = "realesrgan_x4plus_v1"
SAVE_NODE = "4"
SCALE = 4
MAX_SIDE = 4096
MODEL_NAME = "RealESRGAN_x4plus.safetensors"
MODEL_SHA256 = "37f9a931c215f040aa6d50f711f2cb115f713c46df1d0d6469a8bd7bfe9a60bb"
MODEL_REVISION = "ea19b4cd14f85a5b914eee8aa7ff77bc371039a0"
MODEL_BYTES = 66_857_836
DEPENDENCY_CODES = ["node_missing", "model_missing", "model_mismatch", "incompatible_runtime", "failed_validation"]


class UpscaleSettings(TypedDict):
    workflow_id: Literal["upscale_detail"]
    source: dict[str, str]


class ModelPin(TypedDict):
    filename: str
    sha256: str
    revision: str


def model_pin() -> ModelPin:
    return {"filename": MODEL_NAME, "sha256": MODEL_SHA256, "revision": MODEL_REVISION}


def render_graph(upload_name, output_prefix):
    return {
        "1": {"class_type": "LoadImage", "inputs": {"image": upload_name}},
        "2": {"class_type": "UpscaleModelLoader", "inputs": {"model_name": MODEL_NAME}},
        "3": {"class_type": "ImageUpscaleWithModel", "inputs": {"image": ["1", 0], "upscale_model": ["2", 0]}},
        SAVE_NODE: {"class_type": "SaveImage", "inputs": {"images": ["3", 0], "filename_prefix": output_prefix}},
    }


def recipe_template():
    return render_graph("SOURCE_PNG", "OUTPUT_PREFIX")


def describe_recipe():
    template = recipe_template()
    return {
        "enabled": True, "runtime_state": "unchecked", "recipe_version": RECIPE_VERSION,
        "template_sha256": plan_sha256(template),
        "required_inputs": ["action", "submission_key", "workflow_id", "source"],
        "optional_inputs": [], "defaults": {},
        "limits": {"scale": SCALE, "output_max_edge": MAX_SIDE, "output_max_pixels": MAX_PIXELS,
                   "output_bytes": MAX_BYTES},
        "output_format": "PNG", "output_mode": "RGB",
        "model": model_pin(),
        "node_classes": [node["class_type"] for node in template.values()],
        "dependency_codes": DEPENDENCY_CODES,
    }


def verify_model(path):
    if path is None:
        raise RecipeDependencyError("model_missing", "Configure --upscale-model-path for the staged Real-ESRGAN file.")
    path = Path(path)
    if path.name != MODEL_NAME:
        raise RecipeDependencyError("model_mismatch", f"Use the approved {MODEL_NAME} file.")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode) or before.st_size != MODEL_BYTES:
                raise RecipeDependencyError("model_mismatch", "The staged Real-ESRGAN file has unexpected size or type.")
            digest = sha256()
            remaining = MODEL_BYTES
            while remaining and (chunk := stream.read(min(remaining, 1024 * 1024))):
                digest.update(chunk)
                remaining -= len(chunk)
            after = os.fstat(stream.fileno())
            if (remaining or before.st_ctime_ns != after.st_ctime_ns or before.st_size != after.st_size
                    or digest.hexdigest() != MODEL_SHA256):
                raise RecipeDependencyError("model_mismatch", "The staged Real-ESRGAN file differs from the approved SHA-256.")
    except OSError as exc:
        raise RecipeDependencyError("model_missing", "Use a readable staged Real-ESRGAN file at --upscale-model-path.") from exc


def decode_rgb(raw):
    try:
        header = png_header(raw)
    except InspectionError as exc:
        raise ExpectedJobError(str(exc)) from exc
    if header["icc_profile"] is not None or header["cicp"] is not None or (
        header["srgb_intent"] is None and (header["gamma"] is not None or header["chromaticity"] is not None)
    ):
        raise ExpectedJobError("Use an RGB PNG in sRGB or with no color tags. Review any color conversion first.")
    image = decode_edit_png(raw, {"RGB"})
    if image.getexif().get(274, 1) != 1:
        raise ExpectedJobError("Use an RGB PNG with its intended orientation already applied to the pixels.")
    return image


def input_geometry(raw, expected_sha256):
    if sha256(raw).hexdigest() != expected_sha256:
        raise ExpectedJobError("The source PNG differs from the requested SHA-256 pin.")
    image = decode_rgb(raw)
    output_size = [edge * SCALE for edge in image.size]
    if max(output_size) > MAX_SIDE or output_size[0] * output_size[1] > MAX_PIXELS:
        raise ExpectedJobError(f"At 4×, the output must fit {MAX_SIDE} pixels per side and {MAX_PIXELS} total pixels.")
    return list(image.size), output_size
