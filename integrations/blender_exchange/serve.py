"""Run the opt-in exchange overlay on an access-controlled Unix socket."""

import argparse
from pathlib import Path
import socket

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
import uvicorn

if __package__:
    from .adapter import Config, register
else:
    from adapter import Config, register


def build_server(config=None):
    mcp = FastMCP(
        "blender-artifact-exchange", stateless_http=True, streamable_http_path="/mcp",
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True, allowed_hosts=["localhost"], allowed_origins=[],
        ),
    )
    register(mcp, config)
    return mcp


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--socket", type=Path, required=True)
    args = parser.parse_args()
    app = build_server(Config.load(args.config)).streamable_http_app()
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        listener.bind(str(args.socket))
        args.socket.chmod(0o660)
        listener.listen(16)
        info = args.socket.stat()
        try:
            uvicorn.run(app, fd=listener.fileno(), lifespan="on", access_log=False,
                        proxy_headers=False, limit_concurrency=8)
        finally:
            # Remove only this process's socket, if it is still at the original path.
            if args.socket.exists() and args.socket.stat().st_ino == info.st_ino:
                args.socket.unlink()


if __name__ == "__main__":
    main()
