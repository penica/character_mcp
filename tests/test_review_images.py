"""Exercise the review tool with synthetic PNGs through MCP registration."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from PIL import Image

from review_images import register_review


class ReviewImagesTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.mcp = MCPServer("Review tests")
        register_review(self.mcp, self.root)

    async def review(self, **arguments):
        # Run the synchronous handler inline so these tests need no thread wakeup socket.
        async def run_inline(callback):
            return callback()

        with patch("anyio.to_thread.run_sync", side_effect=run_inline):
            reply = await self.mcp.call_tool(
                "review_images", {"base_path": "base.png", "result_path": "result.png", **arguments}
            )
        self.assertFalse(reply.is_error)
        report = reply.structured_content
        with (self.root / report["artifacts"]["evidence_path"]).open(encoding="utf-8") as evidence:
            self.assertEqual(json.load(evidence), report)
        return report

    def save_pair(self, base, result):
        base.save(self.root / "base.png")
        result.save(self.root / "result.png")

    def read_panels(self, artifact):
        with Image.open(self.root / artifact["path"]) as sheet:
            self.assertEqual(sheet.format, "PNG")
            return [sheet.crop(artifact["panel_boxes"][label]) for label in ("base", "result")]

    async def test_registration_identical_pixels_and_provenance(self):
        self.assertEqual([tool.name for tool in await self.mcp.list_tools()], ["review_images"])
        base = Image.new("RGB", (4, 3), (2, 3, 5))
        self.save_pair(base, base)
        # Different encoding of the same pixels yields a different source hash.
        base.save(self.root / "result.png", compress_level=0)
        originals = {path.name: path.read_bytes() for path in self.root.iterdir()}
        report = await self.review()
        self.assertEqual(report["status"], "complete")
        self.assertEqual(report["verification"], {
            "available": True,
            "total_pixels": 12,
            "changed_pixels": 0,
            "unchanged_pixels": 12,
            "changed_alpha_pixels": 0,
        })
        for source in report["inputs"].values():
            raw = originals[source["path"]]
            self.assertEqual(source["sha256"], sha256(raw).hexdigest())
            self.assertEqual((self.root / source["path"]).read_bytes(), raw)
        for panel in self.read_panels(report["artifacts"]["comparison"]):
            self.assertEqual(panel.tobytes(), base.convert("RGBA").tobytes())
        second = await self.review()
        self.assertNotEqual(report["artifacts"]["evidence_path"], second["artifacts"]["evidence_path"])

    async def test_alpha_and_color_differences_respect_mask_and_crop_coordinates(self):
        base = Image.new("RGB", (5, 4), (10, 20, 30))
        result = base.convert("RGBA")
        result.putpixel((1, 1), (80, 20, 30, 255))
        result.putpixel((2, 2), (10, 20, 30, 0))
        self.save_pair(base, result)
        mask = Image.new("L", base.size)
        mask.putpixel((1, 1), 255)
        path = self.root / "mask.png"
        mask.save(path)
        original_mask = path.read_bytes()

        report = await self.review(mask_path="mask.png", crop_boxes=[[1, 1, 4, 3]])
        self.assertEqual(report["verification"], {
            "available": True,
            "total_pixels": 20,
            "changed_pixels": 2,
            "unchanged_pixels": 18,
            "changed_alpha_pixels": 1,
            "changed_pixels_inside": 1,
            "changed_pixels_outside": 1,
        })
        self.assertEqual(report["inputs"]["mask"]["sha256"], sha256(original_mask).hexdigest())
        self.assertEqual(path.read_bytes(), original_mask)
        crop, = report["artifacts"]["crops"]
        self.assertEqual(crop["box"], [1, 1, 4, 3])
        self.assertEqual(crop["scale"], 1)
        for panel, source in zip(self.read_panels(crop), (base, result)):
            self.assertEqual(panel.size, (3, 2))
            self.assertEqual(panel.tobytes(), source.convert("RGBA").crop((1, 1, 4, 3)).tobytes())

    async def test_mismatched_images_share_one_scale(self):
        base = Image.new("RGB", (1536, 40))
        result = Image.new("RGBA", (1000, 60), (45, 50, 55, 60))
        self.save_pair(base, result)
        report = await self.review(crop_boxes=[[0, 0, 1000, 40]])
        self.assertEqual(report["verification"], {"available": False, "reason": "dimension_mismatch"})
        comparison = report["artifacts"]["comparison"]
        self.assertEqual(comparison["scale"], 0.5)
        self.assertEqual([p.size for p in self.read_panels(comparison)], [(768, 20), (500, 30)])
        crop, = report["artifacts"]["crops"]
        self.assertEqual([p.size for p in self.read_panels(crop)], [(768, 31), (768, 31)])

    async def test_invalid_inputs_leave_no_artifacts(self):
        self.save_pair(Image.new("RGB", (6, 6)), Image.new("RGB", (4, 4)))
        Image.new("L", (6, 6), 127).save(self.root / "mask.png")
        (self.root / "link.png").symlink_to("base.png")
        originals = set(self.root.iterdir())
        for arguments, message in (
            ({"crop_boxes": [[0, 0, 5, 4]]}, "within both images"),
            ({"crop_boxes": [[0, 0, 0, 4]]}, "nonempty"),
            ({"crop_boxes": [[0, 0, 3.5, 4]]}, "crop_boxes"),
            ({"mask_path": "mask.png"}, "only 0 and 255"),
            ({"base_path": "../base.png"}, "without traversal"),
            ({"base_path": "link.png"}, "without symlinks"),
        ):
            with self.subTest(arguments=arguments):
                with self.assertRaisesRegex(ToolError, message):
                    await self.review(**arguments)
                self.assertEqual(set(self.root.iterdir()), originals)

    async def test_failed_output_write_leaves_no_artifacts(self):
        base = Image.new("RGB", (2, 2))
        self.save_pair(base, base)
        originals = set(self.root.iterdir())
        with patch.object(Path, "write_text", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(ToolError, "Check free space"):
                await self.review()
        self.assertEqual(set(self.root.iterdir()), originals)
