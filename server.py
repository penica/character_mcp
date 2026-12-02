"""Standalone Character MCP server over Streamable HTTP."""

import argparse
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from approval_set import register_prepare_approval_set
from artifact_replay import register_verify_replay
from artifact_source import register_source_packet
from artifact_stage import register_stage_packet
from comfy_generation import register_comfy
from edit_mask import register_mask_builder
from prepare_candidates import register_prepare_candidates
from project_config import load_project_config
from project_export import register_export_job_results
from project_stage import register_stage_project_inputs
from protected_edit import register_protected_edit
from publish_approved_set import register_publish_approved_set
from reference_alignment import register_alignment
from review_images import register_review


def create_server(edit_root=None, *, project_config=None, comfy_url=None, enable_qwen_reference=False):
    mcp = MCPServer("Character MCP")
    if project_config is not None and edit_root is None:
        raise ValueError("--project-config requires --edit-root")
    if enable_qwen_reference and (edit_root is None or comfy_url is None):
        raise ValueError("--enable-qwen-reference requires --edit-root and --comfy-url")
    if comfy_url is not None and edit_root is None:
        raise ValueError("--comfy-url requires --edit-root")
    if edit_root is None:
        return mcp

    config = None
    if project_config is not None:
        try:
            config = load_project_config(project_config, edit_root)
        except ValueError as exc:
            raise ValueError(f"--project-config: {exc}") from exc
        root = config.job_root.path
        register_stage_project_inputs(mcp, config)
        register_export_job_results(mcp, config)
    else:
        try:
            root = Path(edit_root).resolve(strict=True)
            if not root.is_dir():
                raise ValueError
        except (OSError, RuntimeError, ValueError) as exc:
            raise ValueError("--edit-root must be an existing directory") from exc

    register_protected_edit(mcp, root)
    register_alignment(mcp, root)
    register_review(mcp, root)
    register_mask_builder(mcp, root)
    if comfy_url is not None:
        try:
            options = {"enable_qwen_reference": True} if enable_qwen_reference else {}
            register_comfy(mcp, root, comfy_url, **options)
        except ValueError as exc:
            raise ValueError(f"--comfy-url: {exc}") from exc
    register_source_packet(mcp, root)
    register_stage_packet(mcp, root)
    register_verify_replay(mcp, root, comfy_url=comfy_url)
    register_prepare_candidates(mcp, root, config=config)
    register_prepare_approval_set(mcp, root)
    register_publish_approved_set(mcp, root)
    return mcp


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--edit-root", type=Path, help="Local job root for character tools")
    parser.add_argument("--project-config", type=Path, help="Operator project binding (requires --edit-root)")
    parser.add_argument("--comfy-url", help="Loopback ComfyUI URL (requires --edit-root)")
    parser.add_argument(
        "--enable-qwen-reference", action="store_true",
        help="Enable the Qwen reference workflow (requires --edit-root and --comfy-url)",
    )
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("--port must be between 0 and 65535")
    try:
        mcp = create_server(
            args.edit_root, project_config=args.project_config,
            comfy_url=args.comfy_url, enable_qwen_reference=args.enable_qwen_reference,
        )
    except ValueError as exc:
        parser.error(str(exc))
    mcp.run(transport="streamable-http", host="127.0.0.1", port=args.port)
