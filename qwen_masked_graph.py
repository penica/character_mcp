"""Server-owned Qwen Image 2.1 masked edit graph qualified on the local XPU."""

from typing import Annotated, Literal

from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, StrictStr
from typing_extensions import NotRequired, TypedDict

from artifact_io import plan_sha256
from flux_text_to_image import LOADERS, MAX_PROMPT_BYTES
from protected_edit import MAX_BYTES, MAX_PIXELS

WORKFLOWS = ("masked_inpaint", "reference_inpaint")
RECIPE_VERSION = "qwen_image21_native_inpaint_v1"
DEFAULT_STEPS = 16
EDGE_MULTIPLE = 32
OUTPUT_NODE = "preview"
SLOT_ROLES = ("target_canvas", "generation_mask", "visual_reference")
NativeWorkflow = Literal["masked_inpaint", "reference_inpaint"]


class GenerationMaskRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: Annotated[StrictStr, Field(min_length=1)]
    sha256: Annotated[StrictStr, Field(pattern=r"^[a-f0-9]{64}$")]


class NativeSettings(TypedDict):
    workflow_id: NativeWorkflow
    target_path: str
    generation_mask: dict[str, str]
    reference_paths: NotRequired[list[str]]
    prompt: str
    seed: int
    steps: int


def validate_working_images(
    target: Image.Image, generation_mask: Image.Image, visual_reference: Image.Image | None = None,
) -> None:
    """Check decoded PNG snapshots before uploading them under server-owned names."""
    for role, image in (("target", target), ("visual reference", visual_reference)):
        if image is None:
            continue
        if image.mode != "RGB":
            raise ValueError(f"Supply an RGB working PNG for the {role}.")
        if min(image.size) < EDGE_MULTIPLE or any(edge % EDGE_MULTIPLE for edge in image.size):
            raise ValueError(f"Use positive multiples of 32 for the {role} dimensions.")

    if generation_mask.mode != "L" or generation_mask.size != target.size:
        raise ValueError("Supply a grayscale generation mask at the target's working size.")
    if any(generation_mask.histogram()[1:255]):
        raise ValueError("Use a binary generation mask: white denoises and black retains the source latent.")


def build_graph(
    *,
    target: str,
    generation_mask: str,
    visual_reference: str | None = None,
    prompt: str,
    negative_prompt: str = "",
    seed: int,
    steps: int = DEFAULT_STEPS,
) -> dict:
    """Build the preview graph using the upload names of validated working PNGs."""
    return {
        "target": {"class_type": "LoadImage", "inputs": {"image": target}},
        **({"reference": {"class_type": "LoadImage", "inputs": {"image": visual_reference}}}
           if visual_reference is not None else {}),
        "load_mask": {"class_type": "LoadImage", "inputs": {"image": generation_mask}},
        "mask": {"class_type": "ImageToMask", "inputs": {"image": ["load_mask", 0], "channel": "red"}},
        "model": {"class_type": "UNETLoader", "inputs": {
            "unet_name": "qwen_image_2.1_int8_convrot.safetensors", "weight_dtype": "default",
        }},
        "cache": {"class_type": "QwenImage21Cache", "inputs": {
            "model": ["model", 0], "device": "cpu", "dtype": "default",
        }},
        "clip": {"class_type": "CLIPLoader", "inputs": {
            "clip_name": "qwen3vl_8b_w4a8.safetensors", "type": "qwen_image", "device": "default",
        }},
        "vae": {"class_type": "VAELoader", "inputs": {"vae_name": "qwen_image_2.1_vae_bf16.safetensors"}},
        "condition": {"class_type": "TextEncodeQwenImage21", "inputs": {
            "clip": ["clip", 0], "vae": ["vae", 0], "resolution": 0,
            "prompt": prompt, "negative_prompt": negative_prompt,
            "images.image_1": ["target", 0],
            **({"images.image_2": ["reference", 0]} if visual_reference is not None else {}),
        }},
        "source": {"class_type": "VAEEncode", "inputs": {"pixels": ["target", 0], "vae": ["vae", 0]}},
        "masked": {"class_type": "SetLatentNoiseMask", "inputs": {
            "samples": ["source", 0], "mask": ["mask", 0],
        }},
        "sample": {"class_type": "KSampler", "inputs": {
            "model": ["cache", 0], "positive": ["condition", 0], "negative": ["condition", 1],
            "latent_image": ["masked", 0], "seed": seed, "steps": steps,
            "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0,
        }},
        "decode": {"class_type": "VAEDecode", "inputs": {"samples": ["sample", 0], "vae": ["vae", 0]}},
        "preview": {"class_type": "PreviewImage", "inputs": {"images": ["decode", 0]}},
    }


def recipe_template(workflow):
    return build_graph(
        target="target.png", generation_mask="generation-mask.png",
        visual_reference="reference.png" if workflow == "reference_inpaint" else None,
        prompt="", seed=0,
    )


def describe_recipe(workflow, max_steps, seed_bits):
    template = recipe_template(workflow)
    required = ["action", "submission_key", "workflow_id", "target_path", "generation_mask", "prompt"]
    if workflow == "reference_inpaint":
        required.append("reference_paths")
    return {
        "enabled": True,
        "runtime_state": "unchecked",
        "recipe_version": RECIPE_VERSION,
        "template_sha256": plan_sha256(template),
        "required_inputs": required,
        "optional_inputs": ["steps", "seed"],
        "defaults": {"steps": DEFAULT_STEPS, "seed": 0},
        "limits": {
            "edge_multiple": EDGE_MULTIPLE, "min_edge": EDGE_MULTIPLE,
            "reference_count": int(workflow == "reference_inpaint"),
            "input_file_bytes": MAX_BYTES, "input_decoded_pixels": MAX_PIXELS, "output_bytes": MAX_BYTES,
            "min_steps": 1, "max_steps": max_steps, "seed_bits": seed_bits, "prompt_utf8_bytes": MAX_PROMPT_BYTES,
            "mask_denoise_value": 255, "mask_retain_value": 0,
        },
        "output_format": "PNG",
        "dependency_codes": ["node_missing", "model_missing", "incompatible_runtime", "failed_validation"],
        "node_classes": sorted({node["class_type"] for node in template.values()}),
        "model_files": {
            name: node["inputs"][LOADERS[name]]
            for node in template.values() if (name := node["class_type"]) in LOADERS
        },
        "validation_evidence": {
            "graph_controls": "Five local XPU previews qualified sampler masking and independent reference conditioning",
            "disposable_qualification": "passed in ComfyUI Phase 1 synthetic XPU qualification",
            "public_live_execution": "not established for this endpoint by that qualification",
            "public_live_acceptance": "not established for this endpoint by that qualification",
            "artistic_approval": "pending",
        },
    }


def render_graph(settings, inputs):
    target, mask, *reference = [item["upload_name"] for item in inputs]
    return build_graph(
        target=target, generation_mask=mask, visual_reference=reference[0] if reference else None,
        prompt=settings["prompt"], seed=settings["seed"], steps=settings["steps"],
    )
