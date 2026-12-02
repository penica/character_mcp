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
from protected_edit import register_protected_edit
from publish_approved_set import register_publish_approved_set
from reference_alignment import register_alignment
from review_images import register_review

mcp = MCPServer("Character MCP")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--edit-root", type=Path, help="Local job root for character tools")
    parser.add_argument("--comfy-url", help="Loopback ComfyUI URL (requires --edit-root)")
    parser.add_argument(
        "--enable-qwen-reference", action="store_true",
        help="Enable the Qwen reference workflow (requires --edit-root and --comfy-url)",
    )
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("--port must be between 0 and 65535")
    if args.enable_qwen_reference and (args.edit_root is None or args.comfy_url is None):
        parser.error("--enable-qwen-reference requires --edit-root and --comfy-url")
    if args.comfy_url is not None and args.edit_root is None:
        parser.error("--comfy-url requires --edit-root")
    if args.edit_root is not None:
        try:
            root = args.edit_root.resolve(strict=True)
            if not root.is_dir():
                parser.error("--edit-root must be an existing directory")
        except (OSError, RuntimeError, ValueError):
            parser.error("--edit-root must be an existing directory")
        register_protected_edit(mcp, root)
        register_alignment(mcp, root)
        register_review(mcp, root)
        register_mask_builder(mcp, root)
        if args.comfy_url is not None:
            try:
                options = {"enable_qwen_reference": True} if args.enable_qwen_reference else {}
                register_comfy(mcp, root, args.comfy_url, **options)
            except ValueError as exc:
                parser.error(f"--comfy-url: {exc}")
        register_source_packet(mcp, root)
        register_stage_packet(mcp, root)
        register_verify_replay(mcp, root, comfy_url=args.comfy_url)
        register_prepare_candidates(mcp, root)
        register_prepare_approval_set(mcp, root)
        register_publish_approved_set(mcp, root)
    mcp.run(transport="streamable-http", host="127.0.0.1", port=args.port)
