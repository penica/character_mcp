"""Standalone Character MCP server over Streamable HTTP."""

import argparse

from mcp.server.mcpserver import MCPServer

mcp = MCPServer("Character MCP")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    mcp.run(transport="streamable-http", host="127.0.0.1", port=args.port)
