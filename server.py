"""Standalone Character MCP server over Streamable HTTP."""

import argparse
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from protected_edit import register_protected_edit

mcp = MCPServer("Character MCP")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--edit-root", type=Path, help="Local job root for protected editing")
    args = parser.parse_args()
    if args.edit_root is not None:
        root = args.edit_root.resolve()
        if not root.is_dir():
            parser.error("--edit-root must be an existing directory")
        register_protected_edit(mcp, root)
    mcp.run(transport="streamable-http", host="127.0.0.1", port=args.port)
