"""Versioned Z-Image Turbo graph with optional prepared-map control."""

from copy import deepcopy
import json
from pathlib import Path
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
    strength: Annotated[float, Field(
        strict=True, ge=0, le=2, description="Zero keeps the control patch for same-model comparisons.",
    )] = 1.0


class ControlSettings(TypedDict):
    kind: ControlKind
    path: str
    sha256: str
    strength: float


class StructureSampling(TypedDict):
    workflow_id: Literal["structure_control"]
    prompt: str
    seed: int
    steps: int


class ControlledSettings(StructureSampling):
    control: ControlSettings


class BaselineSettings(StructureSampling):
    width: int
    height: int


TEMPLATE = json.loads(
    (Path(__file__).resolve().parent / "workflows" / f"{RECIPE_VERSION}.json").read_bytes()
)


def render_graph(settings, upload_name, working_size):
    graph = deepcopy(TEMPLATE)
    if "control" in settings:
        graph["map"]["inputs"]["image"] = upload_name
        graph["control"]["inputs"]["strength"] = settings["control"]["strength"]
    else:
        for node in ("map", "patch", "control"):
            del graph[node]
        graph["shift"]["inputs"]["model"] = ["unet", 0]
    graph["positive"]["inputs"]["text"] = settings["prompt"]
    width, height = working_size
    graph["latent"]["inputs"].update(width=width, height=height)
    graph["sample"]["inputs"].update(seed=settings["seed"], steps=settings["steps"])
    return graph


def describe_recipe():
    return {
        "enabled": True, "runtime_state": "unchecked", "recipe_version": RECIPE_VERSION,
        "template_sha256": plan_sha256(TEMPLATE),
        "required_inputs": ["action", "submission_key", "workflow_id", "prompt"],
        "optional_inputs": ["seed", "steps"],
        "input_modes": {
            "controlled": {
                "required_inputs": ["control"], "omit": ["width", "height"],
                "description": "Use the pinned map dimensions. Strength zero keeps the control patch.",
            },
            "baseline": {
                "required_inputs": ["width", "height"], "omit": ["control"],
                "description": "Use explicit dimensions and bypass the control patch and image upload.",
            },
        },
        "defaults": {"seed": 0, "steps": DEFAULT_STEPS, "control_strength": 1},
        "limits": {
            "control_count": 1, "min_control_strength": 0,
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
