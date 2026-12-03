"""Versioned FLUX.2 Klein text-to-image recipe and read-only dependency checks."""

from copy import deepcopy
import json
from pathlib import Path
from typing import Literal

from typing_extensions import TypedDict

from artifact_io import plan_sha256
from protected_edit import MAX_BYTES

RECIPE_VERSION = "flux2_klein_9b_v1"
SAVE_NODE = "9"
MIN_EDGE = 256
MAX_EDGE = 1024
EDGE_MULTIPLE = 16
MAX_STEPS = 20
SEED_BITS = 64
MAX_PROMPT_BYTES = 8192
DEFAULTS = {"width": 512, "height": 512, "steps": 12, "seed": 0}
LIMITS = {
    "min_edge": MIN_EDGE, "max_edge": MAX_EDGE, "edge_multiple": EDGE_MULTIPLE,
    "min_steps": 1, "max_steps": MAX_STEPS, "seed_bits": SEED_BITS,
    "prompt_utf8_bytes": MAX_PROMPT_BYTES, "output_bytes": MAX_BYTES,
}
LOADERS = {
    "UNETLoader": "unet_name", "CLIPLoader": "clip_name", "VAELoader": "vae_name", "ModelPatchLoader": "name",
}
DependencyCode = Literal["node_missing", "model_missing", "model_mismatch", "incompatible_runtime", "failed_validation"]


class TextToImageSettings(TypedDict):
    workflow_id: Literal["text_to_image"]
    width: int
    height: int
    prompt: str
    steps: int
    seed: int


class BackendEvidence(TypedDict):
    comfyui_version: str
    devices: list[str]


class RecipeDependencyError(ValueError):
    def __init__(self, code: DependencyCode, message: str):
        super().__init__(message)
        self.code = code


def load_template():
    return json.loads((Path(__file__).resolve().parent / "workflows" / f"{RECIPE_VERSION}.json").read_bytes())


def describe_recipe():
    template = load_template()
    return {
        "enabled": True,
        "runtime_state": "unchecked",
        "recipe_version": RECIPE_VERSION,
        "template_sha256": plan_sha256(template),
        "required_inputs": ["action", "submission_key", "workflow_id", "prompt"],
        "optional_inputs": list(DEFAULTS),
        "defaults": DEFAULTS,
        "limits": LIMITS,
        "output_format": "PNG",
        "dependency_codes": ["node_missing", "model_missing", "incompatible_runtime", "failed_validation"],
        "node_classes": sorted({node["class_type"] for node in template.values()}),
        "model_files": {
            name: node["inputs"][LOADERS[name]]
            for node in template.values() if (name := node["class_type"]) in LOADERS
        },
        "validation_evidence": {
            "selector_resolution": "observed during planning on ComfyUI 0.47.0 Intel Arc Pro B70",
            "live_execution": "passed on one local XPU fixture", "artistic_approval": "pending",
        },
    }


def render_graph(template, job_name, settings):
    graph = deepcopy(template)
    graph[SAVE_NODE]["inputs"]["filename_prefix"] = job_name
    graph["75:68"]["inputs"]["value"] = settings["width"]
    graph["75:69"]["inputs"]["value"] = settings["height"]
    # Match the FLOAT representation retained by ComfyUI prompt validation.
    graph["75:63"]["inputs"]["cfg"] = float(graph["75:63"]["inputs"]["cfg"])
    graph["75:62"]["inputs"]["steps"] = settings["steps"]
    graph["75:73"]["inputs"]["noise_seed"] = settings["seed"]
    graph["75:74"]["inputs"]["text"] = settings["prompt"]
    return graph


def check_node_inputs(name, spec, inputs, model_input, *, link_types=None):
    try:
        sections = spec["input"]
        required = sections["required"]
        fields = {**required, **sections.get("optional", {})}
        if set(required) - inputs.keys() or inputs.keys() - fields.keys():
            raise ValueError
        for field, value in inputs.items():
            if field == model_input or (name, field) == ("LoadImage", "image"):
                continue
            descriptor = fields[field]
            kind = descriptor[0]
            options = descriptor[1] if len(descriptor) > 1 else {}
            if isinstance(value, list) and link_types is not None:
                source, slot = value
                if link_types[source][slot] != kind:
                    raise ValueError
            elif isinstance(kind, list) or kind == "COMBO":
                choices = kind if isinstance(kind, list) else options["options"]
                if value not in choices:
                    raise ValueError
            elif type(value) in (int, float):
                if kind != ("INT" if type(value) is int else "FLOAT"):
                    raise ValueError
                if not options.get("min", value) <= value <= options.get("max", value):
                    raise ValueError
            elif isinstance(value, str) and kind != "STRING":
                raise ValueError
    except (AttributeError, IndexError, KeyError, TypeError, ValueError) as exc:
        raise RecipeDependencyError(
            "incompatible_runtime", f"ComfyUI did not expose the expected input schema for {name}.",
        ) from exc


def resolve_dependencies(client, graph, *, loaders=LOADERS, check_schema=False) -> BackendEvidence:
    stats = client.object("/system_stats")
    system, devices = stats.get("system"), stats.get("devices")
    version = system.get("comfyui_version") if isinstance(system, dict) else None
    if not isinstance(version, str) or not version or not isinstance(devices, list) or not devices or any(
        not isinstance(device, dict) or not isinstance(device.get("name"), str) or not device["name"]
        for device in devices
    ):
        raise RecipeDependencyError("incompatible_runtime", "ComfyUI did not report its version and devices.")
    specs = {}
    for name, inputs in sorted({node["class_type"]: node["inputs"] for node in graph.values()}.items()):
        result = client.object(f"/object_info/{name}")
        if name not in result:
            raise RecipeDependencyError("node_missing", f"ComfyUI does not expose the required node {name}.")
        spec = result[name]
        if not isinstance(spec, dict):
            raise RecipeDependencyError("incompatible_runtime", f"ComfyUI reported invalid metadata for {name}.")
        model_input = loaders.get(name)
        specs[name] = spec
        if model_input is None:
            continue
        try:
            selector = spec["input"]["required"][model_input]
            choices = selector[1]["options"] if selector[0] == "COMBO" else selector[0]
            if not isinstance(choices, list):
                raise TypeError
        except (IndexError, KeyError, TypeError) as exc:
            raise RecipeDependencyError(
                "incompatible_runtime", f"ComfyUI did not expose the expected {name}.{model_input} selector.",
            ) from exc
        model = inputs[model_input]
        if model not in choices:
            raise RecipeDependencyError("model_missing", f"ComfyUI {name}.{model_input} must expose {model}.")
    if check_schema:
        link_types = {key: specs[node["class_type"]].get("output", []) for key, node in graph.items()}
        for node in graph.values():
            name = node["class_type"]
            model_input = loaders.get(name)
            check_node_inputs(name, specs[name], node["inputs"], model_input, link_types=link_types)
    return {"comfyui_version": version, "devices": [device["name"] for device in devices]}
