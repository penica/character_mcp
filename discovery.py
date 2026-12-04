"""Portable context and packaged guides for MCP clients."""

from pathlib import Path
import re
from typing import Annotated, Literal
from urllib.parse import urlsplit

from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from pydantic import ConfigDict, Field, RootModel
from typing_extensions import NotRequired, TypedDict

from comfy_generation import (
    MAX_BYTES, MAX_PIXELS, PNG_LIMIT, QWEN_MAX_STEPS, QWEN_ROLES, QWEN_SEED_BITS, SOLID_MAX_EDGE, tracked_workflow,
)
from discovery_capabilities import describe_capabilities
from discovery_policies import PublicPolicies, describe_policies, tool_schema_sha256
from discovery_summaries import ToolSummary, summarize_tool
import flux_image_recipes as flux_images
from flux_text_to_image import describe_recipe
from generation_batch import EXPORT_LIMIT, MAX_ATTEMPTS, MAX_MEMBERS
from generation_readiness import GUIDE_NAME as READINESS_GUIDE, readiness_guide
from guide_ack import GUIDE_SELECTORS, GuideToken, guide_policy, issue_ack, read_guide
from upscale_detail import WORKFLOW as UPSCALE_WORKFLOW, ModelPin, describe_recipe as describe_upscale
from z_image_structure import WORKFLOW as STRUCTURE_WORKFLOW, describe_recipe as describe_structure_recipe
from qwen_masked_graph import WORKFLOWS as NATIVE_INPAINT_WORKFLOWS, describe_recipe as describe_inpaint
from project_config import ProjectConfig
from skill_catalog import SKILL_FILES, SKILL_NAME, read_packaged_file

CONTRACT_VERSION = "1.0"
DEFAULT_SERVER_VERSION = "unversioned"
REPO_ROOT = Path(__file__).resolve().parent
GUIDE_DIRECTORY = REPO_ROOT / "docs" / "mcp-guides"
INITIALIZE_INSTRUCTIONS = (
    "For Character MCP tasks, call get_context first. For protected edits, "
    "use its character-protected-edit guide call before choosing tools."
)
WORKFLOW_GUIDES = {
    SKILL_NAME if path == "SKILL.md" else f"{SKILL_NAME}/{path}": f"skills/{SKILL_NAME}/{path}"
    for path in SKILL_FILES
}
PROJECT_OWNER_TOOLS = (
    "discover_project_reviews", "plan_publication_intent", "record_project_owner_decision", "get_project_owner_decision",
)
Environment = Literal["production", "validation"]
PathBase = Literal["job_root", "project_root"]
LifecycleBase = Literal["job_root", "project_root", "release_root", "review_packet"]


class ToolCall(TypedDict):
    name: str
    arguments: dict[str, str]


class BundleDestinations(TypedDict):
    qc_root: str
    groups: dict[str, str]
    generated_markdown: bool
    automatic: NotRequired[bool]


class Destinations(TypedDict):
    candidate_dirs: tuple[str, ...]
    qc_dirs: tuple[str, ...]
    revision_roots: tuple[str, ...]
    allow_markdown: bool
    evidence_bundles: NotRequired[BundleDestinations]


class Binding(TypedDict):
    project_id: str | None
    job_id: str | None
    environment: Environment


class ReviewDestination(TypedDict):
    scope: PathBase | None
    packet_path: str
    manifest_path: str


class DestinationContext(Destinations):
    export_scope: Literal["project_root"] | None
    review: ReviewDestination


class PathConvention(TypedDict):
    base: LifecycleBase | None
    description: str
    consumers: list[str]


class WorkflowInputMode(TypedDict):
    required_inputs: list[str]
    omit: list[str]
    description: str


class Workflow(TypedDict):
    enabled: bool
    runtime_state: Literal["unchecked", "not_applicable"]
    required_inputs: list[str]
    optional_inputs: list[str]
    input_modes: NotRequired[dict[str, WorkflowInputMode]]
    defaults: dict[str, int | float | str]
    limits: dict[str, int]
    recipe_version: NotRequired[str]
    template_sha256: NotRequired[str]
    output_format: NotRequired[Literal["PNG"]]
    dependency_codes: NotRequired[list[str]]
    node_classes: NotRequired[list[str]]
    control_kinds: NotRequired[list[str]]
    model_files: NotRequired[dict[str, str]]
    model: NotRequired[ModelPin]
    output_mode: NotRequired[Literal["RGB"]]
    validation_evidence: NotRequired[dict[str, str]]
    method: NotRequired[str]
    limitation: NotRequired[str]
    output_dimensions: NotRequired[str | list[int]]


class Guide(TypedDict):
    call: ToolCall


class ValidationConnection(TypedDict):
    transport: Literal["streamable-http"]
    url: str


class ValidationEntry(TypedDict):
    available: bool
    reason: str | None
    connection: ValidationConnection | None
    url: str | None
    call: ToolCall | None


class CompactValidationEntry(TypedDict):
    available: bool
    connection_scope: Literal["separate"] | None
    connection: ValidationConnection | None
    call: ToolCall | None
    reason: str | None


class ContextResult(TypedDict):
    server_version: str
    contract_version: str
    binding: Binding
    path_bases: dict[str, LifecycleBase | PathConvention | None]
    validation: ValidationEntry | CompactValidationEntry
    generation_workflows: list[str] | dict[str, str]
    generation_methods: NotRequired[dict[str, dict[str, str]]]
    tools: list[str]
    guide_calls: dict[str, ToolCall]
    # Fields specific to the full response.
    environment: NotRequired[Environment]
    project_id: NotRequired[str | None]
    job_id: NotRequired[str | None]
    authorized_destinations: NotRequired[Destinations | None]
    destinations: NotRequired[DestinationContext]
    workflows: NotRequired[dict[str, Workflow]]
    tool_schema_sha256: NotRequired[str]
    policies: NotRequired[PublicPolicies]
    guide_acknowledgment: NotRequired[dict[str, str]]
    guides: NotRequired[dict[str, Guide]]
    capabilities: NotRequired[dict[str, dict[str, object]]]
    job_retention: NotRequired[dict[str, object]]
    # Fields specific to the compact response.
    detail: NotRequired[Literal["compact"]]
    enabled_operations: NotRequired[list[str]]
    first_call: NotRequired[ToolCall]


class DiscoveryResult(RootModel[ContextResult | ToolSummary]):
    # Keep both response shapes as top-level objects on the wire.
    model_config = ConfigDict(json_schema_extra={"type": "object"})


class GuideResult(TypedDict):
    status: Literal["available", "unavailable"]
    tool_name: str
    markdown: str | None
    guide_ack: NotRequired[str]
    message: str | None


def context_call() -> ToolCall:
    return {"name": "get_context", "arguments": {}}


def binding_blocker(message: str) -> dict[str, object]:
    return {"code": "binding_mismatch", "message": message, "next_call": context_call()}


def public_endpoint(url: str | None, option: str) -> str | None:
    if url is None:
        return None
    try:
        parsed = urlsplit(url)
        if (
            parsed.scheme in {"http", "https"} and parsed.hostname
            and parsed.username is None and parsed.password is None
            and "?" not in url and "#" not in url
            and "\\" not in url and not any(char.isspace() or ord(char) < 32 for char in url)
            and parsed.port != 0
        ):
            return url
    except ValueError:
        pass
    raise ValueError(f"{option} must be an HTTP(S) MCP URL without credentials, query, or fragment.")


def register_discovery(
    mcp, *, config: ProjectConfig | None, has_job_root: bool,
    workflows: list[str], server_version: str, environment: Environment,
    validation_url: str | None, lifecycle_project_root: bool, r02_validation: bool = False,
    r03_validation: bool = False, lifecycle_validation: bool = False,
    generation_readiness: tuple[str, str] | None = None,
):
    @mcp.tool(annotations=ToolAnnotations(read_only_hint=True))
    async def get_context(
        detail: Literal["full", "compact", "summary"] = "compact",
        tool_name: Annotated[str | None, Field(max_length=64)] = None,
    ) -> DiscoveryResult:
        """Call first to get the bound project and job IDs and enabled operations.

        Follow first_call for the workflow guide when present. Use detail="full" for exact
        grants, path bases, capabilities, policies, and limits. Use detail="summary" with an
        exact registered tool_name for a short schema summary and guide call."""
        if (detail == "summary") != (tool_name is not None):
            raise ToolError('Supply one exact tool_name with detail="summary". Call get_context({}) for tool names.')
        inventory = await mcp.list_tools()
        if detail == "summary":
            tool = next((entry for entry in inventory if entry.name == tool_name), None)
            if tool is None:
                raise ToolError("Tool is unavailable on this binding. Call get_context({}) for registered tool names.")
            return DiscoveryResult(summarize_tool(tool))
        tools = sorted(tool.name for tool in inventory)
        job_base = "job_root" if has_job_root else None
        project_base = "project_root" if config is not None else None
        lifecycle_base = project_base if lifecycle_project_root else job_base
        project_id = config.project_id if config else None
        job_id = config.job_id if config else None
        review_packet = "<candidates_path>/_For_Approval/<release_version>/<selection_id>"
        validation_call = {"name": "open_validation_run", "arguments": {}} if validation_url else None
        enabled_workflows = workflows if "comfy_generate" in tools else []
        image_workflows = [workflow for workflow in enabled_workflows if workflow in flux_images.IMAGE_RECIPE_VERSIONS]
        path_bases: dict[str, PathBase | PathConvention | None] = {
            "job_paths": job_base,
            "project_paths": project_base,
            "stage_project_inputs.source": project_base,
            "stage_project_inputs.destination": job_base if config else None,
            "record_edit.output": job_base if config else None,
            "record_edit.references.job": job_base if config else None,
            "record_edit.references.project": project_base,
            "export_job_results.source": job_base if config else None,
            "export_job_results.destination": project_base,
            "inspect_file.job": job_base if config else None,
            "inspect_file.project": project_base,
            "analyze_image_region": job_base,
            "select_native_feature": job_base,
            "review_images": job_base,
            **{name: job_base for name in ("compare_native_views", "build_review_card") if name in tools},
            "prepare_candidates": job_base,
            "prepare_donor": job_base,
            **{name: job_base for name in ("generate_variations", "generation_batch") if name in tools},
            "canvas_geometry": job_base,
            **({"regional_generation": job_base} if "regional_generation" in tools else {}),
            "normalize_image_color": job_base,
            **({"stage_structural_exchange": job_base} if "stage_structural_exchange" in tools else {}),
            **{name: job_base for name in ("import_blender_transfer", "stage_transferred_structure", "link_blender_transfers")
               if name in tools},
            **({"export_character_transfer.job": job_base, "export_character_transfer.project": project_base}
               if "export_character_transfer" in tools else {}),
            "prepare_candidates.with_project_id": project_base,
            "prepare_approval_set": lifecycle_base,
            "publish_approved_set": lifecycle_base,
            "prepare_approval_set.with_project_id": project_base if config and config.allow_project_lifecycle else None,
            "publish_approved_set.with_project_id": project_base if config and config.allow_project_lifecycle else None,
            **{name: project_base for name in PROJECT_OWNER_TOOLS if name in tools},
            "job_relative": {
                "base": job_base,
                "description": "Relative to the job root when the corresponding tool uses job_root.",
                "consumers": [
                    "align_reference", "analyze_image_region", "artifact_source_packet", "artifact_stage_packet",
                    "artifact_verify_replay", "build_edit_mask", "canvas_geometry", "comfy_generate",
                    "export_job_results", "prepare_approval_set", "prepare_candidates", "prepare_donor",
                    "normalize_image_color", "protected_edit", "publish_approved_set", "review_images", "select_native_feature",
                    *(name for name in ("compare_native_views", "build_review_card") if name in tools),
                    *(name for name in ("stage_structural_exchange", "stage_transferred_structure",
                                        "export_character_transfer") if name in tools),
                    *(name for name in ("generate_variations", "generation_batch") if name in tools),
                    *(["regional_generation"] if "regional_generation" in tools else []),
                ],
            },
            "project_relative": {
                "base": project_base,
                "description": "Relative to the bound project root when the corresponding tool uses project_root.",
                "consumers": [
                    "stage_project_inputs", "export_job_results", "prepare_candidates",
                    "prepare_approval_set", "publish_approved_set",
                    *(name for name in (*PROJECT_OWNER_TOOLS, "export_character_transfer") if name in tools),
                ],
            },
            "release_relative": {
                "base": "release_root" if lifecycle_base else None,
                "description": "Relative to the supplied release directory, for example published member filenames.",
                "consumers": ["prepare_candidates", "prepare_approval_set", "publish_approved_set"],
            },
            "review_packet_relative": {
                "base": "review_packet" if lifecycle_base else None,
                "description": "Relative to the directory containing REVIEW_MANIFEST.json, for sealed review files.",
                "consumers": ["prepare_approval_set", "publish_approved_set"],
            },
        }
        binding: Binding = {"project_id": project_id, "job_id": job_id, "environment": environment}
        extra_guides = {"r02_validation"} if r02_validation else set()
        if r03_validation:
            extra_guides.add("r03_validation")
        if lifecycle_validation:
            extra_guides.add("lifecycle_validation")
        if generation_readiness is not None:
            extra_guides.add(READINESS_GUIDE)
        guide_names = sorted(set(tools) | {"acceptance", *WORKFLOW_GUIDES} | extra_guides)
        guide_calls = {
            name: {"name": "get_tool_guide", "arguments": {"tool_name": name}}
            for name in guide_names
        }
        if detail == "compact":
            operations = [*tools]
            if config and config.revision_roots:
                if "prepare_candidates" in tools:
                    operations.append("prepare_candidates.with_project_id")
                if config.allow_project_lifecycle:
                    operations.extend(f"{tool}.with_project_id" for tool in (
                        "prepare_approval_set", "publish_approved_set"
                    ) if tool in tools)
            compact_bases = {}
            for name, convention in path_bases.items():
                if isinstance(convention, dict):
                    if convention["base"] and any(tool in tools for tool in convention["consumers"]):
                        compact_bases[name] = convention["base"]
                elif convention and (name in {"job_paths", "project_paths"} or name.split(".")[0] in tools):
                    if not name.endswith(".with_project_id") or name in operations:
                        compact_bases[name] = convention
            return DiscoveryResult({
                "detail": "compact",
                "server_version": server_version,
                "contract_version": CONTRACT_VERSION,
                "binding": binding,
                "path_bases": compact_bases,
                "tools": tools,
                "enabled_operations": sorted(operations),
                "generation_workflows": {
                    workflow: "connectivity_probe" if workflow == "solid_color" else "unchecked"
                    for workflow in enabled_workflows
                },
                **({"generation_methods": {
                    workflow: flux_images.describe_method(workflow) for workflow in image_workflows
                }} if image_workflows else {}),
                "guide_calls": guide_calls,
                "first_call": guide_calls["lifecycle_validation" if lifecycle_validation else SKILL_NAME],
                "validation": {
                    "available": validation_url is not None,
                    "connection_scope": "separate" if validation_url else None,
                    "connection": {"transport": "streamable-http", "url": validation_url} if validation_url else None,
                    "call": validation_call,
                    "reason": None if validation_url else (
                        "No validation bootstrap is configured. Ask the operator for its Streamable HTTP URL."
                    ),
                },
            })
        destinations = None if config is None else {
            "candidate_dirs": config.candidate_dirs,
            "qc_dirs": config.qc_dirs,
            "revision_roots": config.revision_roots,
            "allow_markdown": config.allow_markdown,
        }
        bundle_destinations = (
            {"evidence_bundles": config.evidence_bundles.model_dump(mode="json", exclude_none=True)}
            if config and config.evidence_bundles else {}
        )
        if destinations is not None:
            destinations.update(bundle_destinations)
        capabilities = describe_capabilities(tools, config, has_job_root)
        if "generation_batch" in tools:
            capabilities["generation_batch"] = {
                "available": True, "tool": "generation_batch", "reason": None,
                "workflows": [workflow for workflow in enabled_workflows if tracked_workflow(workflow)],
                "path_bases": ["job_root"], "file_types": [".json", ".png"],
                "limits": {"members": MAX_MEMBERS, "attempts_per_member": MAX_ATTEMPTS, "export_bytes": EXPORT_LIMIT},
            }
        solid_enabled = "solid_color" in enabled_workflows
        qwen_enabled = "qwen_reference" in enabled_workflows
        return DiscoveryResult({
            "server_version": server_version,
            "contract_version": CONTRACT_VERSION,
            "environment": environment,
            "project_id": project_id,
            "job_id": job_id,
            "binding": binding,
            "path_bases": path_bases,
            "authorized_destinations": destinations,
            "destinations": {
                "candidate_dirs": config.candidate_dirs if config else (),
                "qc_dirs": config.qc_dirs if config else (),
                "revision_roots": config.revision_roots if config else (),
                "allow_markdown": config.allow_markdown if config else False,
                **bundle_destinations,
                "export_scope": project_base,
                "review": {
                    "scope": lifecycle_base,
                    "packet_path": review_packet,
                    "manifest_path": f"{review_packet}/REVIEW_MANIFEST.json",
                },
            },
            "generation_workflows": enabled_workflows,
            "capabilities": capabilities,
            "job_retention": {
                "policy": "operator_managed" if has_job_root else None,
                "automatic_cleanup": False if has_job_root else None,
                "reason": None if has_job_root else "No job root is bound.",
            },
            "workflows": {
                "solid_color": {
                    "enabled": solid_enabled,
                    "runtime_state": "unchecked" if solid_enabled else "not_applicable",
                    "required_inputs": ["action", "submission_key"],
                    "optional_inputs": ["workflow_id", "width", "height", "color"],
                    "defaults": {"workflow_id": "solid_color", "width": 64, "height": 64, "color": "#000000"},
                    "limits": {"min_edge": 1, "max_edge": SOLID_MAX_EDGE, "output_bytes": PNG_LIMIT}
                    if solid_enabled else {},
                },
                **({"r03_fixture": {
                    "enabled": True, "runtime_state": "unchecked",
                    "required_inputs": ["action", "submission_key", "workflow_id", "target_path"],
                    "optional_inputs": [], "defaults": {}, "limits": {"output_bytes": PNG_LIMIT},
                }} if "r03_fixture" in enabled_workflows else {}),
                **({"text_to_image": describe_recipe()} if "text_to_image" in enabled_workflows else {}),
                **({UPSCALE_WORKFLOW: describe_upscale()} if UPSCALE_WORKFLOW in enabled_workflows else {}),
                **({STRUCTURE_WORKFLOW: describe_structure_recipe()} if STRUCTURE_WORKFLOW in enabled_workflows else {}),
                **{name: describe_inpaint(name, QWEN_MAX_STEPS, QWEN_SEED_BITS) for name in NATIVE_INPAINT_WORKFLOWS
                   if name in enabled_workflows},
                **{workflow: flux_images.describe_recipe(workflow) for workflow in image_workflows},
                "qwen_reference": {
                    "enabled": qwen_enabled,
                    "runtime_state": "unchecked" if qwen_enabled else "not_applicable",
                    "required_inputs": [
                        "action", "submission_key", "workflow_id", "target_path", "reference_paths", "prompt",
                    ],
                    "optional_inputs": ["seed", "steps"],
                    "defaults": {"seed": 0, "steps": 25},
                    "limits": {
                        "reference_count": len(QWEN_ROLES) - 1, "min_steps": 1, "max_steps": QWEN_MAX_STEPS,
                        "seed_bits": QWEN_SEED_BITS, "input_file_bytes": MAX_BYTES,
                        "input_decoded_pixels": MAX_PIXELS, "output_bytes": MAX_BYTES,
                    } if qwen_enabled else {},
                },
            },
            "tools": tools,
            "tool_schema_sha256": tool_schema_sha256(inventory),
            "policies": describe_policies(tools, config),
            "guide_acknowledgment": {name: guide for name, guide in guide_policy(config).items() if name in tools},
            "guide_calls": guide_calls,
            "guides": {name: {"call": call} for name, call in guide_calls.items()},
            "validation": {
                "available": validation_url is not None,
                "reason": None if validation_url else "No validation bootstrap endpoint is configured.",
                "connection": {"transport": "streamable-http", "url": validation_url} if validation_url else None,
                "url": validation_url,
                "call": validation_call,
            },
        })

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=True))
    def get_tool_guide(
        tool_name: str, acknowledgment_challenge: GuideToken | None = None,
    ) -> Annotated[CallToolResult, GuideResult]:
        """Read a guide using the exact selector and call from get_context guide_calls.

        Start with the workflow guide to choose a route. Open a tool or linked reference
        for its constraints, handoff fields, and recovery. Pass a write blocker's
        acknowledgment_challenge to obtain guide_ack."""
        markdown = None
        try:
            if tool_name == READINESS_GUIDE:
                if generation_readiness is not None and config is not None:
                    markdown = readiness_guide(config.job_root, generation_readiness, workflows, server_version)
            elif tool_name in WORKFLOW_GUIDES:
                markdown = read_packaged_file(REPO_ROOT, WORKFLOW_GUIDES[tool_name]).decode("utf-8")
            elif tool_name in PROJECT_OWNER_TOOLS:
                markdown = read_packaged_file(GUIDE_DIRECTORY, "project_owner_decision.md").decode("utf-8")
            elif tool_name in GUIDE_SELECTORS:
                markdown = read_guide(tool_name)
            elif re.fullmatch(r"[a-z][a-z0-9_]{0,63}", tool_name) and (
                (tool_name != "r02_validation" or r02_validation)
                and (tool_name != "r03_validation" or r03_validation)
                and (tool_name != "lifecycle_validation" or lifecycle_validation)
            ):
                markdown = read_packaged_file(GUIDE_DIRECTORY, f"{tool_name}.md").decode("utf-8")
        except (OSError, ValueError):
            pass
        message = None if markdown is not None else "No packaged guide for that name. Get guide calls from get_context."
        acknowledgment = None
        if acknowledgment_challenge is not None:
            acknowledgment = issue_ack(config, tool_name, acknowledgment_challenge, markdown)
            if markdown is not None and acknowledgment is None:
                message = "Acknowledgment challenge is invalid or expired. Retry the exact reviewed write for a new one."
        return CallToolResult(
            content=[TextContent(type="text", text=markdown if markdown is not None else message)],
            structured_content={
                "status": "available" if markdown is not None else "unavailable",
                "tool_name": tool_name,
                "markdown": markdown,
                **({"guide_ack": acknowledgment} if acknowledgment else {}),
                "message": message,
            },
        )
