"""Standalone Character MCP server over Streamable HTTP."""

import argparse
from contextlib import asynccontextmanager
from pathlib import Path

import anyio
from mcp.server.mcpserver import MCPServer

from approval_set import register_prepare_approval_set
from artifact_replay import register_verify_replay
from artifact_source import register_source_packet
from artifact_stage import register_stage_packet
from canvas_geometry import register_canvas_geometry
from comfy_generation import register_comfy
from upscale_detail import WORKFLOW as UPSCALE_WORKFLOW
from z_image_structure import WORKFLOW as STRUCTURE_WORKFLOW
from qwen_masked_graph import WORKFLOWS as NATIVE_INPAINT_WORKFLOWS
from discovery import (
    CONTRACT_VERSION, DEFAULT_SERVER_VERSION, INITIALIZE_INSTRUCTIONS, Environment, public_endpoint, register_discovery,
)
from edit_mask import register_mask_builder
from edit_record import register_record_edit
from feature_selection import register_feature_selection
from file_inspection import register_inspect_file
from generation_readiness import validate_readiness_pin
from geometry_review import register_geometry_review
from normalize_image_color import register_normalize_image_color
from image_region_analysis import register_region_analysis
from prepare_candidates import register_prepare_candidates
from prepare_donor import register_prepare_donor
from project_config import load_project_config
from project_validation import register_validate_project
from project_export import register_export_job_results
from project_governance import register_project_governance
from project_owner_decision import register_project_owner_decisions
from project_stage import register_stage_project_inputs
from production_discovery import register_production_discovery
from protected_edit import register_protected_edit
from publish_approved_set import register_publish_approved_set
from reference_alignment import register_alignment
from regional_generation import register_regional_generation
from review_images import register_review
from structural_exchange import register_structural_exchange
from workflow_resume import register_resume_workflow


def create_server(
    edit_root=None, *, project_config=None, comfy_url=None, enable_qwen_reference=False, enable_text_to_image=False,
    enable_native_inpaint=False, enable_structure_control=False, enable_generation_batches=False,
    enable_image_to_image=False, enable_multi_reference_generate=False, enable_geometry_review=False,
    server_version=DEFAULT_SERVER_VERSION, environment: Environment = "production",
    validation_url=None, bootstrap_url=None, lifecycle_project_root=False,
    enable_upscale_detail=False, upscale_model_path=None,
    enable_structural_exchange=False, blender_transfer_config=None,
    serve_skills=False, r02_validation=False, r03_validation=False, lifecycle_validation=False,
    generation_readiness: tuple[str, str] | None = None,
):
    if environment not in {"production", "validation"}:
        raise ValueError("environment must be production or validation")
    if r03_validation and (environment != "validation" or project_config is None):
        raise ValueError("r03_validation requires a disposable validation binding")
    if lifecycle_validation and (environment != "validation" or project_config is None):
        raise ValueError("lifecycle_validation requires a disposable validation binding")
    if validation_url is not None and bootstrap_url is not None and validation_url != bootstrap_url:
        raise ValueError("validation_url and bootstrap_url must designate the same entry point")
    entry_url = public_endpoint(
        validation_url if validation_url is not None else bootstrap_url, "--validation-url",
    )
    server_version = server_version or DEFAULT_SERVER_VERSION
    if lifecycle_project_root and (environment != "validation" or project_config is None):
        raise ValueError("lifecycle_project_root requires validation and a project binding")
    if enable_geometry_review and edit_root is None:
        raise ValueError("--enable-geometry-review requires --edit-root")
    if enable_structural_exchange and (edit_root is None or project_config is not None):
        raise ValueError("--enable-structural-exchange requires a standalone --edit-root")
    if blender_transfer_config is not None and project_config is None:
        raise ValueError("--blender-transfer-config requires --project-config and --edit-root")
    if project_config is not None and edit_root is None:
        raise ValueError("--project-config requires --edit-root")
    if generation_readiness is not None:
        if project_config is None:
            raise ValueError("--generation-readiness requires --project-config and --edit-root")
        validate_readiness_pin(*generation_readiness)
    if enable_qwen_reference and (edit_root is None or comfy_url is None):
        raise ValueError("--enable-qwen-reference requires --edit-root and --comfy-url")
    if enable_text_to_image and (edit_root is None or comfy_url is None):
        raise ValueError("--enable-text-to-image requires --edit-root and --comfy-url")
    if enable_generation_batches and (edit_root is None or comfy_url is None):
        raise ValueError("--enable-generation-batches requires --edit-root and --comfy-url")
    if enable_structure_control and (edit_root is None or comfy_url is None):
        raise ValueError("--enable-structure-control requires --edit-root and --comfy-url")
    if enable_native_inpaint and (edit_root is None or comfy_url is None):
        raise ValueError("--enable-native-inpaint requires --edit-root and --comfy-url")
    image_workflows = {
        "image_to_image": enable_image_to_image,
        "multi_reference_generate": enable_multi_reference_generate,
    }
    for workflow, enabled in image_workflows.items():
        if enabled and (edit_root is None or comfy_url is None):
            flag = workflow.replace("_", "-")
            raise ValueError(f"--enable-{flag} requires --edit-root and --comfy-url")
    if enable_upscale_detail and (edit_root is None or comfy_url is None):
        raise ValueError("--enable-upscale-detail requires --edit-root and --comfy-url")
    if upscale_model_path is not None and not enable_upscale_detail:
        raise ValueError("--upscale-model-path requires --enable-upscale-detail")
    if comfy_url is not None and edit_root is None:
        raise ValueError("--comfy-url requires --edit-root")
    batch_scheduler = None

    @asynccontextmanager
    async def lifespan(_mcp):
        async with anyio.create_task_group() as workers:
            workers.start_soon(batch_scheduler)
            try:
                yield {}
            finally:
                workers.cancel_scope.cancel()

    server_options = {"lifespan": lifespan} if enable_generation_batches else {}
    if serve_skills:
        from skill_catalog import create_skills_server

        try:
            mcp = create_skills_server(
                Path(__file__).resolve().parent, version=server_version, instructions=INITIALIZE_INSTRUCTIONS,
                **server_options,
            )
        except (OSError, ValueError) as exc:
            raise ValueError(f"--serve-skills: {exc}") from exc
    else:
        mcp = MCPServer(
            "Character MCP", version=server_version, instructions=INITIALIZE_INSTRUCTIONS, **server_options,
        )
    config = None
    if project_config is not None:
        try:
            config = load_project_config(project_config, edit_root)
        except ValueError as exc:
            raise ValueError(f"--project-config: {exc}") from exc
        root = config.job_root.path
        register_stage_project_inputs(mcp, config)
        register_export_job_results(mcp, config)
        register_inspect_file(mcp, config)
        register_validate_project(mcp, config)
        register_production_discovery(mcp, config)
        register_record_edit(mcp, config)
        register_project_governance(mcp, config)
        register_resume_workflow(mcp, config)
        if blender_transfer_config is not None:
            from blender_transfer import register_blender_transfer

            try:
                register_blender_transfer(mcp, config, blender_transfer_config, server_version)
            except (OSError, ValueError) as exc:
                raise ValueError(f"--blender-transfer-config: {exc}") from exc
    elif edit_root is not None:
        try:
            root = Path(edit_root).resolve(strict=True)
            if not root.is_dir():
                raise ValueError
        except (OSError, RuntimeError, ValueError) as exc:
            raise ValueError("--edit-root must be an existing directory") from exc

    workflows = [] if comfy_url is None else ["solid_color"]
    if enable_qwen_reference:
        workflows.append("qwen_reference")
    if enable_text_to_image:
        workflows.append("text_to_image")
    if enable_native_inpaint:
        workflows.extend(NATIVE_INPAINT_WORKFLOWS)
    workflows.extend(workflow for workflow, enabled in image_workflows.items() if enabled)
    if enable_upscale_detail:
        workflows.append(UPSCALE_WORKFLOW)
    if enable_structure_control:
        workflows.append(STRUCTURE_WORKFLOW)
    if r03_validation and comfy_url:
        workflows.append("r03_fixture")
    register_discovery(
        mcp, config=config, has_job_root=edit_root is not None, workflows=workflows,
        server_version=server_version, environment=environment, validation_url=entry_url,
        lifecycle_project_root=lifecycle_project_root, r02_validation=r02_validation, r03_validation=r03_validation,
        lifecycle_validation=lifecycle_validation, generation_readiness=generation_readiness,
    )
    if edit_root is None:
        return mcp

    register_region_analysis(mcp, root)
    register_canvas_geometry(
        mcp, root, enable_native_inpaint=enable_native_inpaint, enable_upscale_detail=enable_upscale_detail,
    )
    register_feature_selection(mcp, root)
    register_protected_edit(mcp, root, server_version=server_version, contract_version=CONTRACT_VERSION, config=config)
    register_prepare_donor(mcp, root)
    register_normalize_image_color(mcp, config.job_root if config else root)
    register_alignment(mcp, root)
    register_review(mcp, root)
    if enable_geometry_review:
        register_geometry_review(mcp, root)
    register_mask_builder(mcp, root)
    if comfy_url is not None:
        try:
            options = {"enable_qwen_reference": True} if enable_qwen_reference else {}
            if enable_text_to_image:
                options["enable_text_to_image"] = True
            if enable_native_inpaint:
                options["enable_native_inpaint"] = True
            options.update({f"enable_{workflow}": True for workflow, enabled in image_workflows.items() if enabled})
            if enable_upscale_detail:
                options.update(enable_upscale_detail=True, upscale_model_path=upscale_model_path)
            if enable_generation_batches:
                options["enable_generation_batches"] = True
            if enable_structure_control:
                options["enable_structure_control"] = True
            if r03_validation:
                options["enable_r03_fixture"] = True
            batch_scheduler = register_comfy(mcp, root, comfy_url, **options)
            if enable_qwen_reference or enable_native_inpaint:
                register_regional_generation(
                    mcp, root, enable_qwen_reference=enable_qwen_reference, enable_native_inpaint=enable_native_inpaint,
                )
        except ValueError as exc:
            raise ValueError(f"--comfy-url: {exc}") from exc
    register_source_packet(mcp, root)
    register_stage_packet(mcp, root)
    if enable_structural_exchange:
        register_structural_exchange(mcp, root)
    register_verify_replay(mcp, root, comfy_url=comfy_url)
    register_prepare_candidates(mcp, root, config=config)
    lifecycle_root = config.project_root.path if lifecycle_project_root else root
    register_prepare_approval_set(mcp, lifecycle_root, config=config)
    register_publish_approved_set(mcp, lifecycle_root, config=config)
    if config is not None:
        register_project_owner_decisions(mcp, config)
    return mcp


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--server-version", default=DEFAULT_SERVER_VERSION, help="Build version reported to MCP clients")
    parser.add_argument("--validation-url", help="Public MCP URL for the validation bootstrap")
    parser.add_argument("--edit-root", type=Path, help="Local job root for character tools")
    parser.add_argument("--project-config", type=Path, help="Operator project binding (requires --edit-root)")
    parser.add_argument("--comfy-url", help="Loopback ComfyUI URL (requires --edit-root)")
    parser.add_argument(
        "--enable-qwen-reference", action="store_true",
        help="Enable the Qwen reference workflow (requires --edit-root and --comfy-url)",
    )
    parser.add_argument(
        "--enable-text-to-image", action="store_true",
        help="Enable FLUX.2 Klein text-to-image (requires --edit-root and --comfy-url)",
    )
    parser.add_argument(
        "--enable-native-inpaint", action="store_true",
        help="Enable native Qwen masked and reference inpaint recipes (requires --edit-root and --comfy-url)",
    )
    parser.add_argument("--enable-image-to-image", action="store_true", help="Enable FLUX.2 Klein image-to-image")
    parser.add_argument("--enable-multi-reference-generate", action="store_true",
                        help="Enable FLUX.2 Klein two-reference generation")
    parser.add_argument(
        "--enable-upscale-detail", action="store_true",
        help="Enable Real-ESRGAN 4× enlargement (requires --edit-root and --comfy-url)",
    )
    parser.add_argument(
        "--upscale-model-path", type=Path,
        help="Approved Real-ESRGAN file served by the configured ComfyUI model selector",
    )
    parser.add_argument(
        "--enable-structure-control", action="store_true",
        help="Enable Z-Image Turbo Union prepared-map control (requires --edit-root and --comfy-url)",
    )
    parser.add_argument(
        "--enable-geometry-review", action="store_true",
        help="Enable native comparisons and deterministic review cards (requires --edit-root)",
    )
    parser.add_argument("--enable-structural-exchange", action="store_true",
                        help="Enable structural exchange validation and staging on a standalone --edit-root")
    parser.add_argument("--blender-transfer-config", type=Path,
                        help="Enable scoped Blender exchange using a separate operator authority file")
    parser.add_argument("--enable-generation-batches", action="store_true",
                        help="Enable durable orchestration for enabled versioned generation recipes")
    parser.add_argument(
        "--generation-readiness", nargs=2, metavar=("JOB_JSON", "SHA256"),
        help="Expose an operator-pinned disposable generation readiness report from the bound job",
    )
    parser.add_argument("--serve-skills", action="store_true", help="Serve the bundled skill via SEP-2640")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("--port must be between 0 and 65535")
    try:
        mcp = create_server(
            args.edit_root, project_config=args.project_config,
            comfy_url=args.comfy_url, enable_qwen_reference=args.enable_qwen_reference,
            enable_native_inpaint=args.enable_native_inpaint,
            enable_structural_exchange=args.enable_structural_exchange,
            blender_transfer_config=args.blender_transfer_config,
            enable_text_to_image=args.enable_text_to_image,
            enable_image_to_image=args.enable_image_to_image,
            enable_multi_reference_generate=args.enable_multi_reference_generate,
            enable_structure_control=args.enable_structure_control,
            enable_geometry_review=args.enable_geometry_review,
            enable_generation_batches=args.enable_generation_batches,
            server_version=args.server_version, validation_url=args.validation_url,
            serve_skills=args.serve_skills, enable_upscale_detail=args.enable_upscale_detail,
            upscale_model_path=args.upscale_model_path,
            generation_readiness=tuple(args.generation_readiness) if args.generation_readiness else None,
        )
    except ValueError as exc:
        parser.error(str(exc))
    mcp.run(transport="streamable-http", host="127.0.0.1", port=args.port)
