"""Server-owned FLUX.2 Klein API graphs for staged PNGs."""

from copy import deepcopy
import json
from pathlib import Path
import re
from typing import Annotated, Literal

from pydantic import ConfigDict, Field
from typing_extensions import TypedDict

from artifact_io import plan_sha256
from protected_edit import MAX_BYTES, MAX_PIXELS

from flux_text_to_image import (
    DEFAULTS,
    EDGE_MULTIPLE,
    MAX_EDGE,
    MAX_PROMPT_BYTES,
    LIMITS,
    LOADERS,
    MAX_STEPS,
    MIN_EDGE,
    SAVE_NODE,
    SEED_BITS,
)

IMG2IMG_VERSION = "flux2_klein_9b_img2img_v1"
MULTI_REFERENCE_VERSION = "flux2_klein_9b_multi_reference_v1"
REFERENCE_EDGE = 512
ReferenceRole = Literal["target", "appearance"]
ROLE_PROMPT = {"target": "the target canvas", "appearance": "the appearance reference"}


class ReferenceInput(TypedDict):
    role: ReferenceRole
    upload_name: str


IMAGE_RECIPE_VERSIONS = {
    "image_to_image": IMG2IMG_VERSION,
    "multi_reference_generate": MULTI_REFERENCE_VERSION,
}
DEFAULT_DENOISE = 0.5


class PinnedPNG(TypedDict):
    __pydantic_config__ = ConfigDict(extra="forbid")

    path: Annotated[str, Field(min_length=1)]
    sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class PinnedReference(PinnedPNG):
    role: ReferenceRole


class ImageToImageSettings(TypedDict):
    workflow_id: Literal["image_to_image"]
    source: PinnedPNG
    width: int
    height: int
    prompt: str
    steps: int
    seed: int
    denoise: float


class MultiReferenceSettings(TypedDict):
    workflow_id: Literal["multi_reference_generate"]
    references: list[PinnedReference]
    width: int
    height: int
    prompt: str
    steps: int
    seed: int


def load_template(version):
    path = Path(__file__).resolve().parent / "workflows" / f"{version}.json"
    return json.loads(path.read_bytes())


def describe_method(workflow):
    img2img = workflow == "image_to_image"
    return {
        "method": (
            "Resize RGB PNG with Lanczos, VAE-encode it and sample the low-sigma tail."
            if img2img else
            "Append two VAE-encoded reference latents in caller order to both CFG branches."
        ),
        "limitation": (
            "Sampling can change the whole frame. Aspect ratio changes stretch the source. "
            "Denoise selects round(steps * denoise) transitions."
            if img2img else
            "Exactly two distinct 512 × 512 RGB PNGs, one target and one appearance. "
            "Role names label the prompt. Semantic adherence requires review."
        ),
    }


def describe_recipe(workflow):
    version = IMAGE_RECIPE_VERSIONS[workflow]
    template = load_template(version)
    img2img = workflow == "image_to_image"
    return {
        "enabled": True,
        "runtime_state": "unchecked",
        "recipe_version": version,
        "template_sha256": plan_sha256(template),
        "required_inputs": ["action", "submission_key", "workflow_id", "prompt",
                            "source" if img2img else "references"],
        "optional_inputs": ["steps", "seed", *(("width", "height", "denoise") if img2img else ())],
        "defaults": {**DEFAULTS, **({"denoise": DEFAULT_DENOISE} if img2img else {})},
        "limits": {
            **LIMITS, "input_bytes": MAX_BYTES, "input_pixels": MAX_PIXELS,
            **({} if img2img else {"min_edge": REFERENCE_EDGE, "max_edge": REFERENCE_EDGE, "reference_slots": 2}),
        },
        **describe_method(workflow),
        "output_format": "PNG",
        "output_dimensions": "requested dimensions" if img2img else [REFERENCE_EDGE, REFERENCE_EDGE],
        "dependency_codes": ["node_missing", "model_missing", "incompatible_runtime", "failed_validation"],
        "node_classes": sorted({node["class_type"] for node in template.values()}),
        "model_files": {
            name: node["inputs"][LOADERS[name]]
            for node in template.values() if (name := node["class_type"]) in LOADERS
        },
        "validation_evidence": {
            "disposable_qualification": "passed in ComfyUI Phase 1 synthetic XPU qualification",
            "public_live_acceptance": "not established for this endpoint by that qualification",
        },
    }


def _graph(version, job_name, prompt, steps, seed, template):
    if not isinstance(job_name, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", job_name):
        raise ValueError("job_name must be a server-generated output basename")
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt.encode("utf-8")) > MAX_PROMPT_BYTES:
        raise ValueError(f"prompt must be nonempty and at most {MAX_PROMPT_BYTES} UTF-8 bytes")
    if type(steps) is not int or not 1 <= steps <= MAX_STEPS:
        raise ValueError(f"steps must be an integer from 1 to {MAX_STEPS}")
    if type(seed) is not int or not 0 <= seed < 2**SEED_BITS:
        raise ValueError(f"seed must be an unsigned {SEED_BITS}-bit integer")

    graph = load_template(version) if template is None else deepcopy(template)
    graph[SAVE_NODE]["inputs"]["filename_prefix"] = job_name
    graph["75:62"]["inputs"]["steps"] = steps
    graph["75:73"]["inputs"]["noise_seed"] = seed
    graph["75:74"]["inputs"]["text"] = prompt
    return graph


def _upload_name(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,200}\.png", value):
        raise ValueError("upload_name must be a server-staged PNG basename")
    return value


def build_img2img_graph(
    job_name: str,
    *,
    source_upload_name: str,
    prompt: str,
    denoise: float = DEFAULT_DENOISE,
    width: int = DEFAULTS["width"],
    height: int = DEFAULTS["height"],
    steps: int = DEFAULTS["steps"],
    seed: int = DEFAULTS["seed"],
    template: dict | None = None,
) -> dict:
    """Resize the source to the requested geometry and sample its encoded latent."""
    graph = _graph(IMG2IMG_VERSION, job_name, prompt, steps, seed, template)
    if type(denoise) not in (int, float) or not 0 < denoise <= 1 or round(steps * denoise) < 1:
        raise ValueError("denoise must be in (0, 1] and retain at least one sampling step")
    for name, value in (("width", width), ("height", height)):
        if type(value) is not int or not MIN_EDGE <= value <= MAX_EDGE or value % EDGE_MULTIPLE:
            raise ValueError(f"{name} must be a multiple of {EDGE_MULTIPLE} from {MIN_EDGE} to {MAX_EDGE}")
    graph["76"]["inputs"]["image"] = _upload_name(source_upload_name)
    graph["75:68"]["inputs"]["value"] = width
    graph["75:69"]["inputs"]["value"] = height
    graph["79"]["inputs"]["denoise"] = float(denoise)
    return graph


def build_multi_reference_graph(
    job_name: str,
    *,
    references: list[ReferenceInput],
    prompt: str,
    steps: int = DEFAULTS["steps"],
    seed: int = DEFAULTS["seed"],
    template: dict | None = None,
) -> dict:
    """Bind two ordered, staged 512 x 512 PNGs. Role labels are prompt semantics."""
    if not isinstance(references, list) or len(references) != 2:
        raise ValueError("references must contain exactly two ordered inputs")
    roles = []
    uploads = []
    for reference in references:
        if not isinstance(reference, dict) or set(reference) != {"role", "upload_name"}:
            raise ValueError("each reference must contain only role and upload_name")
        role = reference["role"]
        if not isinstance(role, str) or role not in ROLE_PROMPT:
            raise ValueError("reference role must be target or appearance")
        roles.append(role)
        uploads.append(_upload_name(reference["upload_name"]))
    if set(roles) != set(ROLE_PROMPT) or len(set(uploads)) != 2:
        raise ValueError("provide one target and one appearance reference with distinct uploads")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("prompt must be nonempty")
    labeled_prompt = reference_prompt(roles, prompt)
    graph = _graph(MULTI_REFERENCE_VERSION, job_name, labeled_prompt, steps, seed, template)
    graph["76"]["inputs"]["image"], graph["81"]["inputs"]["image"] = uploads
    return graph


def reference_prompt(roles, prompt):
    first, second = roles
    return f"The first image is {ROLE_PROMPT[first]}. The second image is {ROLE_PROMPT[second]}.\n\n{prompt}"


def render_graph(template, job_name, settings, inputs):
    options = {name: settings[name] for name in ("prompt", "steps", "seed")}
    if settings["workflow_id"] == "image_to_image":
        return build_img2img_graph(
            job_name, source_upload_name=inputs[0]["upload_name"], template=template, **options,
            width=settings["width"], height=settings["height"], denoise=settings["denoise"],
        )
    return build_multi_reference_graph(
        job_name, references=[{"role": item["role"], "upload_name": item["upload_name"]} for item in inputs],
        template=template, **options,
    )
