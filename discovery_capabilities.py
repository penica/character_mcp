"""Public capability descriptions for the tools registered on this endpoint."""

import comfy_generation
import feature_selection as selection
import file_inspection as inspection
import geometry_review as geometry
import image_region_analysis as analysis
import native_image
import production_discovery as inventory
import protected_edit
import review_images
from project_config import ProjectConfig


def describe_capabilities(tools: list[str], config: ProjectConfig | None, has_job_root: bool):
    # These tools import the discovery binding helper during registration.
    import project_export
    import project_stage

    def describe(tool, unavailable_reason, *, bases=(), file_types=(), limits=None):
        available = tool in tools
        return {
            "available": available,
            "tool": tool if available else None,
            "reason": None if available else unavailable_reason,
            "path_bases": list(bases) if available else [],
            "file_types": list(file_types) if available else [],
            "limits": (limits or {}) if available else {},
        }

    bound = "Requires an operator-bound project and job."
    job = "Requires an edit root."
    discover = describe(
        "discover_artifacts", bound, bases=("project_root", "job_root"),
        file_types=inventory.FILE_TYPES, limits={
            "page_entries": inventory.MAX_PAGE, "directory_entries": inventory.MAX_ENTRIES,
            "manifest_members": inventory.MAX_ENTRIES, "file_bytes": inventory.MAX_FILE_BYTES,
            "manifest_bytes": inventory.MAX_MANIFEST_BYTES, "path_components": inventory.MAX_DEPTH,
            "path_bytes": inventory.MAX_PATH_BYTES,
        },
    )
    scope_configured = {
        "release": bool(config and config.revision_roots),
        "candidate": bool(config and config.candidate_dirs),
        "qc": bool(config and config.qc_dirs),
        "job": has_job_root,
        "asset": bool(config and config.assets),
        "registry": bool(config and config.registry_paths),
    }
    discover["scopes"] = {
        scope: {
            "available": discover["available"] and configured,
            "reason": discover["reason"] or (None if configured else f"No {scope} locations or mappings are configured."),
        }
        for scope, configured in scope_configured.items()
    }

    governance = {}
    if config and config.governance and "govern_project" in tools:
        from project_governance import MAX_SCOPED_DOCUMENT_BYTES, MAX_SCOPED_MARKDOWN_CHARS

        policy = config.governance
        operations = set(policy.targets)
        if policy.markdown_workstreams or policy.markdown_exact:
            operations.add("create_scoped_markdown")
        if policy.markdown_workstreams or policy.markdown_exact or policy.markdown_instructions:
            operations.update(("replace_markdown_text", "append_markdown_text"))
        if policy.checksum_entries:
            operations.add("verify_checksum")
        governance["governance"] = {
            **describe("govern_project", bound, bases=("project_root", "job_root"), file_types=(".md", ".json", ".txt"),
                       limits={"scoped_markdown_field_characters": MAX_SCOPED_MARKDOWN_CHARS,
                               "scoped_markdown_document_bytes": MAX_SCOPED_DOCUMENT_BYTES}),
            "operations": sorted(operations),
            "allowlists": policy.model_dump(mode="json"),
        }

    validation = {}
    if config and config.validation and "validate_project" in tools:
        policy = config.validation
        validation["validation"] = {
            **describe("validate_project", bound, bases=("project_root", "job_root")),
            "repository": policy.repository,
            "release_roots": policy.release_roots,
            "work_budget": policy.work_budget.model_dump(),
            "source_configured": policy.source_root is not None,
            "transport_configured": policy.transport_root is not None,
        }

    transfer = {}
    if "import_blender_transfer" in tools:
        from exchange_transport import MAX_PACKET_BYTES

        transfer["blender_transfer"] = {
            **describe("import_blender_transfer", bound, bases=("job_root",),
                       limits={"packet_bytes": MAX_PACKET_BYTES, "canvas_pixels": 4_194_304}),
            "directions": ["blender_to_character", "character_to_blender"],
            "formats": ["png", "json", "structural_f32le", "structural_f64le", "structural_u32le"],
            "retention": "operator-managed; no automatic removal",
            "authorization": "exact bound project and job, configured Blender peer, immutable manifest pin",
            "group_receipt_tool": "link_blender_transfers",
            "structural_staging_tool": "stage_transferred_structure",
            "reverse_export_tool": "export_character_transfer",
        }

    return {
        **transfer,
        **governance,
        **validation,
        "discovery": discover,
        "staging": describe(
            "stage_project_inputs", bound, bases=("project_root", "job_root"),
            file_types=(".png", ".jpg", ".jpeg", ".webp"), limits={
                "inputs": project_stage.MAX_INPUTS, "file_bytes": project_stage.MAX_MEMBER_BYTES,
                "total_bytes": project_stage.MAX_TOTAL_BYTES, "decoded_pixels": project_stage.MAX_PIXELS,
            },
        ),
        "export": describe(
            "export_job_results", bound, bases=("job_root", "project_root"),
            file_types=(".png", ".json", ".md") if config and (
                config.allow_markdown or config.evidence_bundles and config.evidence_bundles.generated_markdown
            ) else (".png", ".json"),
            limits={
                "outputs": project_export.MAX_INPUTS, "file_bytes": project_export.MAX_MEMBER_BYTES,
                "total_bytes": project_export.MAX_TOTAL_BYTES, "named_previews": project_export.MAX_NAMED_PREVIEWS,
            },
        ),
        "inspection": describe(
            "inspect_file", bound, bases=("project_root", "job_root"),
            file_types=(*inspection.FILE_TYPES, ".txt") if config and config.governance
            and config.governance.checksum_entries else inspection.FILE_TYPES,
            limits={
                "file_bytes": inspection.MAX_BYTES, "text_bytes": inspection.MAX_TEXT_BYTES,
                "decoded_pixels": inspection.MAX_PIXELS, "samples": inspection.MAX_SAMPLES,
                "preview_edge": inspection.PREVIEW_SIDE, "preview_bytes": inspection.MAX_PREVIEW_BYTES,
                "magnification": inspection.MAX_MAGNIFICATION,
                "encoded_inspection_bytes": inspection.MAX_HASH_BYTES, "header_bytes": inspection.MAX_HEADER_BYTES,
            },
        ),
        "color_normalization": describe(
            "normalize_image_color", job, bases=("job_root",), file_types=(".png",),
            limits={"file_bytes": inspection.MAX_BYTES, "decoded_pixels": inspection.MAX_PIXELS},
        ),
        "region_analysis": describe(
            "analyze_image_region", job, bases=("job_root",), file_types=(".png",),
            limits={
                "input_bytes": native_image.MAX_BYTES, "decoded_pixels": native_image.MAX_PIXELS,
                "region_pixels": analysis.MAX_REGION_PIXELS, "samples": analysis.MAX_SAMPLES,
                "tile_pixels": analysis.MAX_TILE_PIXELS, "typical_tile_edge": analysis.TILE_EDGE,
                "dominant_colors": analysis.MAX_COLORS, "components": analysis.MAX_COMPONENTS,
            },
        ),
        "feature_selection": describe(
            "select_native_feature", job, bases=("job_root",), file_types=(".png",),
            limits={
                "input_bytes": native_image.MAX_BYTES, "decoded_pixels": native_image.MAX_PIXELS,
                "refinements": selection.MAX_STEPS, "seeds": selection.MAX_SEEDS,
                "geometry_points": selection.MAX_GEOMETRY_POINTS,
            },
        ),
        "review": describe(
            "review_images", job, bases=("job_root",), file_types=(".png",),
            limits={
                "input_bytes": protected_edit.MAX_BYTES, "decoded_pixels": protected_edit.MAX_PIXELS,
                "panel_edge": review_images.PANEL_LIMIT, "inline_preview_edge": review_images.PREVIEW_LIMIT,
            },
        ),
        **({
            "native_view_comparison": describe(
                "compare_native_views", job, bases=("job_root",), file_types=(".png",),
                limits={
                    "views": geometry.MAX_VIEWS, "input_bytes": native_image.MAX_BYTES,
                    "input_pixels": geometry.MAX_INPUT_PIXELS, "image_edge": geometry.MAX_EDGE,
                    "measured_pixels": geometry.MAX_METRIC_PIXELS, "scanline_segments": geometry.MAX_SCANLINE_SEGMENTS,
                    "packet_png_bytes": geometry.MAX_PACKET_BYTES,
                },
            ),
            "review_card": describe(
                "build_review_card", job, bases=("job_root",), file_types=(".png",),
                limits={
                    "views": geometry.MAX_VIEWS, "input_bytes": native_image.MAX_BYTES,
                    "input_pixels": geometry.MAX_INPUT_PIXELS, "image_edge": geometry.MAX_EDGE,
                    "comparison_pixels": geometry.MAX_METRIC_PIXELS, "sheet_pixels": geometry.MAX_CARD_PIXELS,
                    "landmarks_per_view": geometry.MAX_CARD_LANDMARKS,
                },
            ),
        } if "compare_native_views" in tools else {}),
        "exact_preview": describe(
            "protected_edit", job, bases=("job_root",), file_types=(".png",),
            limits={
                "review_boxes": protected_edit.MAX_REVIEW_BOXES, "review_edge": protected_edit.MAX_REVIEW_EDGE,
                "inline_bytes": protected_edit.MAX_INLINE_BYTES, "inline_edge": protected_edit.MAX_INLINE_EDGE,
            },
        ),
        "replay": {
            **describe(
                "artifact_verify_replay", job, bases=("job_root",), file_types=(".png", ".json"),
                limits={"decoded_pixels": protected_edit.MAX_PIXELS},
            ),
            "history_check": "artifact_verify_replay" in tools and "comfy_generate" in tools,
        },
        "generation": {
            **describe(
                "comfy_generate", "Requires an edit root and a configured ComfyUI endpoint.",
                bases=("job_root",), file_types=(".png", ".json"),
                limits={
                    "backend_json_bytes": comfy_generation.JSON_LIMIT,
                    "solid_color_output_bytes": comfy_generation.PNG_LIMIT,
                },
            ),
            "runtime_state": "unchecked" if "comfy_generate" in tools else "not_applicable",
        },
        "documentation": describe("get_tool_guide", "No tool guide transport is registered.", file_types=(".md",)),
        "workflow_resume": describe(
            "resume_protected_workflow", bound, bases=("job_root", "project_root"), file_types=(".json", ".png"),
        ),
        "record": describe("record_edit", bound, bases=("job_root", "project_root"), file_types=(".json",)),
    }
