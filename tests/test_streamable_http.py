"""Exercise the server's command-line entry point with a real MCP client."""

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from PIL import Image

SERVER = Path(__file__).resolve().parents[1] / "server.py"


class StreamableHTTPTest(unittest.IsolatedAsyncioTestCase):
    @asynccontextmanager
    async def session(self, *args):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]

        command = [sys.executable, str(SERVER), "--port", str(port), *args]
        with subprocess.Popen(command) as process:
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
                            yield session
            finally:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()

    async def test_default_has_no_tools(self):
        async with self.session() as session:
            self.assertEqual((await session.list_tools()).tools, [])

    async def test_protected_edit(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            base = Image.new("RGBA", (3, 1), (10, 20, 30, 40))
            donor = Image.new("RGBA", base.size, (1, 2, 3, 4))
            mask = Image.new("L", base.size)
            mask.putdata([255, 255, 0])
            exclusions = Image.new("L", base.size)
            exclusions.putdata([0, 255, 0])
            for name, image in (("base", base), ("donor", donor), ("mask", mask),
                                ("exclusions", exclusions)):
                image.save(root / f"{name}.png")
            initial = {file.name: file.read_bytes() for file in root.glob("*.png")}
            (root / "link.png").symlink_to(root / "mask.png")
            Image.new("L", (1, 1), 255).save(root / "small.png")
            Image.new("L", base.size, 128).save(root / "nonbinary.png")

            async with self.session("--edit-root", directory) as session:
                self.assertEqual([tool.name for tool in (await session.list_tools()).tools],
                                 ["protected_edit"])

                async def call(**overrides):
                    arguments = dict(stage="preview", base_path="base.png", mask_path="mask.png",
                                     exclusions_path="exclusions.png", color="#aabbcc")
                    return await session.call_tool("protected_edit", {**arguments, **overrides})

                for bad_mask in ("../mask.png", "link.png", "small.png", "nonbinary.png"):
                    self.assertTrue((await call(mask_path=bad_mask)).is_error)
                self.assertTrue((await call(stage="apply", confirmed=True)).is_error)
                preview = await call()
                self.assertFalse(preview.is_error, preview)
                self.assertEqual(preview.content[1].type, "image")
                review_id = preview.structured_content["review_id"]
                self.assertTrue((await call(stage="apply", confirmed=True, review_id=review_id,
                                            color="#aabbcd")).is_error)
                base.save(root / "base.png", compress_level=0)
                self.assertNotEqual((root / "base.png").read_bytes(), initial["base.png"])
                self.assertTrue((await call(stage="apply", confirmed=True, review_id=review_id)).is_error)
                (root / "base.png").write_bytes(initial["base.png"])
                self.assertEqual(list(root.glob("character-mcp-edit-*")), [])
                result = await call(stage="apply", confirmed=True, review_id=review_id)
                self.assertFalse(result.is_error, result)
                data = result.structured_content
                self.assertEqual(data["changed_pixels_outside"], 0)
                with Image.open(root / data["output_path"]) as image:
                    self.assertEqual(image.getpixel((0, 0)), (170, 187, 204, 40))
                    self.assertEqual(image.getpixel((1, 0)), base.getpixel((1, 0)))
                    self.assertEqual(image.getpixel((2, 0)), base.getpixel((2, 0)))

                donor_options = dict(color=None, donor_path="donor.png")
                preview = await call(**donor_options)
                self.assertFalse(preview.is_error, preview)
                result = await call(stage="apply", confirmed=True,
                                    review_id=preview.structured_content["review_id"], **donor_options)
                self.assertFalse(result.is_error, result)
                with Image.open(root / result.structured_content["output_path"]) as image:
                    self.assertEqual(image.getpixel((0, 0)), donor.getpixel((0, 0)))
                    self.assertEqual(image.getpixel((2, 0)), base.getpixel((2, 0)))
            for name, raw in initial.items():
                self.assertEqual((root / name).read_bytes(), raw)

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
