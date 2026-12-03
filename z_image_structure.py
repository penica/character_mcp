"""Versioned Z-Image Turbo Union graph for one prepared control map."""

from copy import deepcopy
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictStr
from typing_extensions import TypedDict

from artifact_io import plan_sha256
from flux_text_to_image import EDGE_MULTIPLE, LOADERS, MAX_EDGE, MAX_PROMPT_BYTES, MIN_EDGE, SEED_BITS
from protected_edit import MAX_BYTES

WORKFLOW = "structure_control"
RECIPE_VERSION = "z_image_turbo_union_v1"
OUTPUT_NODE = "preview"
DEFAULT_STEPS = 9
MAX_STEPS = 12
ControlKind = Literal["pose", "depth", "contour"]


class PreparedControl(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: ControlKind
    path: Annotated[StrictStr, Field(min_length=1)]
    sha256: Annotated[StrictStr, Field(pattern=r"^[a-f0-9]{64}$")]
    strength: Annotated[float, Field(strict=True, gt=0, le=2)] = 1.0


class ControlSettings(TypedDict):
    kind: ControlKind
    path: str
    sha256: str
    strength: float


class StructureSettings(TypedDict):
    workflow_id: Literal["structure_control"]
    control: ControlSettings
    prompt: str
    seed: int
    steps: int


TEMPLATE = {
    "unet": {"class_type": "UNETLoader", "inputs": {
        "unet_name": "z_image_turbo_bf16.safetensors", "weight_dtype": "default",
    }},
    "clip": {"class_type": "CLIPLoader", "inputs": {
        "clip_name": "qwen_3_4b.safetensors", "type": "lumina2", "device": "default",
    }},
    "vae": {"class_type": "VAELoader", "inputs": {"vae_name": "ae.safetensors"}},
    "patch": {"class_type": "ModelPatchLoader", "inputs": {"name": "Z-Image-Turbo-Fun-Controlnet-Union.safetensors"}},
    "map": {"class_type": "LoadImage", "inputs": {"image": ""}},
    "control": {"class_type": "ZImageFunControlnet", "inputs": {
        "model": ["unet", 0], "model_patch": ["patch", 0], "vae": ["vae", 0], "image": ["map", 0],
        "strength": 1.0, "start_percent": 0.0, "end_percent": 1.0,
    }},
    "shift": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["control", 0], "shift": 3.0}},
    "positive": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["clip", 0], "text": ""}},
    "negative": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["positive", 0]}},
    "latent": {"class_type": "EmptySD3LatentImage", "inputs": {"width": 0, "height": 0, "batch_size": 1}},
    "sample": {"class_type": "KSampler", "inputs": {
        "model": ["shift", 0], "positive": ["positive", 0], "negative": ["negative", 0], "latent_image": ["latent", 0],
        "seed": 0, "steps": DEFAULT_STEPS, "cfg": 1.0, "sampler_name": "res_multistep", "scheduler": "simple",
        "denoise": 1.0,
    }},
    "decode": {"class_type": "VAEDecode", "inputs": {"samples": ["sample", 0], "vae": ["vae", 0]}},
    OUTPUT_NODE: {"class_type": "PreviewImage", "inputs": {"images": ["decode", 0]}},
}


def render_graph(settings, upload_name, working_size):
    graph = deepcopy(TEMPLATE)
    graph["map"]["inputs"]["image"] = upload_name
    graph["control"]["inputs"]["strength"] = settings["control"]["strength"]
    graph["positive"]["inputs"]["text"] = settings["prompt"]
    width, height = working_size
    graph["latent"]["inputs"].update(width=width, height=height)
    graph["sample"]["inputs"].update(seed=settings["seed"], steps=settings["steps"])
    return graph


def describe_recipe():
    return {
        "enabled": True, "runtime_state": "unchecked", "recipe_version": RECIPE_VERSION,
        "template_sha256": plan_sha256(TEMPLATE),
        "required_inputs": ["action", "submission_key", "workflow_id", "prompt", "control"],
        "optional_inputs": ["seed", "steps"],
        "defaults": {"seed": 0, "steps": DEFAULT_STEPS, "control_strength": 1},
        "limits": {
            "control_count": 1,
            "min_edge": MIN_EDGE, "max_edge": MAX_EDGE, "edge_multiple": EDGE_MULTIPLE,
            "min_steps": 1, "max_steps": MAX_STEPS, "seed_bits": SEED_BITS,
            "prompt_utf8_bytes": MAX_PROMPT_BYTES, "max_control_strength": 2,
            "input_file_bytes": MAX_BYTES, "output_bytes": MAX_BYTES,
        },
        "control_kinds": ["pose", "depth", "contour"],
        "output_format": "PNG",
        "dependency_codes": ["node_missing", "model_missing", "incompatible_runtime", "failed_validation"],
        "node_classes": sorted({node["class_type"] for node in TEMPLATE.values()}),
        "model_files": {
            name: node["inputs"][LOADERS[name]]
            for node in TEMPLATE.values() if (name := node["class_type"]) in LOADERS
        },
    }
