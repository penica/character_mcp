"""Exercise the server's command-line entry point with a real MCP client."""

import asyncio
from pathlib import Path
import socket
import subprocess
import sys
import time
import unittest

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

SERVER = Path(__file__).resolve().parents[1] / "server.py"


class StreamableHTTPTest(unittest.IsolatedAsyncioTestCase):
    async def test_initialize_and_list_tools(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]

        with subprocess.Popen([sys.executable, str(SERVER), "--port", str(port)]) as process:
            try:
                await self.wait_for_listener(process, port)
                async with asyncio.timeout(10):
                    async with streamable_http_client(f"http://127.0.0.1:{port}/mcp") as (
                        read,
                        write,
                    ):
                        async with ClientSession(read, write) as session:
                            info = await session.initialize()
                            self.assertEqual(info.server_info.name, "Character MCP")
                            self.assertEqual((await session.list_tools()).tools, [])
            finally:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()

    async def wait_for_listener(self, process, port):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if process.poll() is not None:
                self.fail(f"Character MCP exited during startup ({process.returncode})")
            try:
                _, writer = await asyncio.open_connection("127.0.0.1", port)
            except OSError:
                await asyncio.sleep(0.1)
            else:
                writer.close()
                await writer.wait_closed()
                return
        self.fail("Character MCP did not start within 10 seconds")
