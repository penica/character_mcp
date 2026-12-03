"""Regression checks for JSON numeric coordinates and pinned review sheets."""

import base64
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from jsonschema import Draft202012Validator
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from PIL import Image

from edit_mask import register_mask_builder
from reference_alignment import register_alignment
from review_images import register_review


class CoordinateEvidenceTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        image = Image.new("RGB", (4, 4), "red")
        image.putpixel((1, 1), (12, 34, 56))
        image.save(self.root / "source.png")
        self.mcp = MCPServer("Coordinate evidence")
        for register in (register_alignment, register_mask_builder, register_review):
            register(self.mcp, self.root)
        self.schemas = {
            tool.name: Draft202012Validator(tool.input_schema) for tool in await self.mcp.list_tools()
        }

    async def call(self, tool, arguments):
        self.schemas[tool].validate(arguments)
        reply = await self.mcp.call_tool(tool, arguments)
        self.assertFalse(reply.is_error)
        return reply

    async def test_alignment_preserves_fractional_and_legacy_landmarks(self):
        arguments = {
            "source_path": "source.png", "target_width": 6, "target_height": 6,
            "landmarks": [
                {"source": [0.5, 0], "target": [1.5, 1]},
                {"source": [1.5, 0], "target": [2.5, 1]},
            ],
        }
        reply = await self.call("align_reference", arguments)
        self.assertEqual(reply.structured_content["transform"], [[1, 0, 1], [0, 1, 1]])
        arguments["landmarks"][0]["source"][0] = "0.5"
        legacy = await self.mcp.call_tool("align_reference", arguments)
        self.assertEqual(legacy.structured_content["output_sha256"], reply.structured_content["output_sha256"])

    async def test_integral_placement_numbers_preserve_native_pixels(self):
        reply = await self.call("align_reference", {
            "source_path": "source.png", "target_width": 6, "target_height": 6,
            "placement": {
                "crop_box": [1.0, 1, 5, 5],
                "source_canvas_size": [4.0, 4],
                "source_content_box": [0, 0.0, 4, 4],
            },
        })
        result = reply.structured_content
        path = self.root / result["output_path"]
        self.assertEqual(sha256(path.read_bytes()).hexdigest(), result["output_sha256"])
        with Image.open(path) as output:
            self.assertEqual(output.getpixel((2, 2)), (12, 34, 56, 255))
            self.assertEqual(output.getpixel((0, 0)), (0, 0, 0, 0))

    async def test_mask_points_accept_integer_valued_numbers(self):
        arguments = {
            "source_path": "source.png",
            "editable": [{"polygon": [[0.0, 0], [3, 0], [0, 3]]}],
            "opacity_marks": [{"stroke": [[0, 0], [1.0, 1]], "width_px": 1, "opacity": 128}],
        }
        reply = await self.call("build_edit_mask", arguments)
        result = reply.structured_content
        with Image.open(self.root / result["opacity_path"]) as opacity:
            self.assertEqual(opacity.getpixel((0, 0)), 128)
            self.assertEqual(opacity.getpixel((3, 3)), 0)
        self.assertEqual(reply.content[1].mime_type, "image/png")
        for value in (0.25, "0", True):
            with self.subTest(value=value), self.assertRaises(ToolError):
                arguments["editable"][0]["polygon"][0][0] = value
                await self.mcp.call_tool("build_edit_mask", arguments)

    async def test_review_crop_origin_inline_png_and_file_pins(self):
        reply = await self.call("review_images", {
            "base_path": "source.png", "result_path": "source.png", "crop_boxes": [[1.0, 1, 3, 3]],
        })
        artifacts = reply.structured_content["artifacts"]
        comparison = artifacts["comparison"]
        crop, = artifacts["crops"]
        self.assertEqual(crop["box"], [1, 1, 3, 3])
        for artifact in (comparison, crop):
            self.assertEqual(sha256((self.root / artifact["path"]).read_bytes()).hexdigest(), artifact["sha256"])
        with Image.open(self.root / crop["path"]) as sheet:
            for box in crop["panel_boxes"].values():
                panel = sheet.crop(box)
                self.assertEqual(panel.size, (2, 2))
                self.assertEqual(panel.getpixel((0, 0)), (12, 34, 56, 255))
        self.assertEqual(reply.content[1].mime_type, "image/png")
        with Image.open(BytesIO(base64.b64decode(reply.content[1].data))) as inline:
            with Image.open(self.root / comparison["path"]) as saved:
                self.assertEqual(inline.tobytes(), saved.tobytes())
