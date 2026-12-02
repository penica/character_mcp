"""Verify client-visible recovery messages through an in-memory MCP connection."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import anyio
from mcp import ClientSession
from mcp.server.mcpserver import MCPServer
from mcp.shared.memory import create_client_server_memory_streams
from PIL import Image

from comfy_generation import register_comfy
from protected_edit import register_protected_edit
from reference_alignment import register_alignment


async def run_inline(function):
    return function()


class ToolErrorsTest(unittest.IsolatedAsyncioTestCase):
    async def test_recovery_messages_and_unexpected_error_redaction(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            Image.new("RGB", (2, 1)).save(root / "base.png")
            Image.new("L", (2, 1), 255).save(root / "mask.png")

            server = MCPServer("Character MCP")
            register_protected_edit(server, root)
            register_alignment(server, root)
            register_comfy(server, root, "http://127.0.0.1:8188")
            protocol_server = server._lowlevel_server

            with patch("anyio.to_thread.run_sync", run_inline), anyio.fail_after(10):
                async with create_client_server_memory_streams() as (client_streams, server_streams):
                    async with anyio.create_task_group() as tasks:
                        tasks.start_soon(
                            protocol_server.run, *server_streams,
                            protocol_server.create_initialization_options(),
                        )
                        try:
                            async with ClientSession(*client_streams) as client:
                                await client.initialize()
                                await self.check_errors(client)
                        finally:
                            tasks.cancel_scope.cancel()

    async def check_errors(self, client):
        edit = {"base_path": "base.png", "mask_path": "mask.png", "color": "#aabbcc"}
        preview = await client.call_tool("protected_edit", {**edit, "stage": "preview"})
        self.assertFalse(preview.is_error, preview)
        stale = await client.call_tool("protected_edit", {
            **edit, "stage": "apply", "confirmed": True, "color": "#112233",
            "review_id": preview.structured_content["review_id"],
        })
        self.assert_tool_error(
            stale, "Error executing tool protected_edit: "
            "Run a fresh preview and obtain owner confirmation before applying.",
        )

        alignment = {
            "source_path": "base.png", "target_width": 2, "target_height": 1,
            "landmarks": [
                {"source": [0, 0], "target": [0, 0]},
                {"source": [0, 0], "target": [1, 0]},
            ],
        }
        invalid_landmarks = await client.call_tool("align_reference", alignment)
        self.assert_tool_error(
            invalid_landmarks, "Error executing tool align_reference: Supply distinct landmarks in both images.",
        )

        invalid_key = await client.call_tool("comfy_generate", {
            "action": "submit", "submission_key": "malformed-uuid",
        })
        self.assert_tool_error(
            invalid_key, "Error executing tool comfy_generate: Supply a UUID submission key.",
        )

        with (
            patch("reference_alignment.load_png", side_effect=ValueError("/private/input.png")),
            self.assertLogs("mcp.server.mcpserver.server", level="ERROR"),
        ):
            unexpected = await client.call_tool("align_reference", alignment)
        self.assert_tool_error(unexpected, "Error executing tool align_reference")

    def assert_tool_error(self, result, message):
        self.assertTrue(result.is_error, result)
        self.assertEqual([(block.type, block.text) for block in result.content], [("text", message)])
