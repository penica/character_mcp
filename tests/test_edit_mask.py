"""Verify the registered mask builder against synthetic PNGs."""

import asyncio
from base64 import b64decode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from PIL import Image

from edit_mask import MAX_VERTICES, PREVIEW_LIMIT, register_mask_builder

RECTANGLE = {"polygon": [[1, 1], [6, 1], [6, 6], [1, 6]]}


class EditMaskTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = self.root / "source.png"
        Image.new("RGB", (10, 10), (0, 0, 0)).save(self.source)
        self.mcp = MCPServer("Mask tests")
        register_mask_builder(self.mcp, self.root)

    def call(self, **overrides):
        inputs = {"source_path": "source.png", "editable": [RECTANGLE], **overrides}
        async def run_inline(callback):
            return callback()

        with patch("anyio.to_thread.run_sync", side_effect=run_inline):
            return asyncio.run(self.mcp.call_tool("build_edit_mask", inputs))

    def open_artifact(self, result, role):
        with Image.open(self.root / result[f"{role}_path"]) as image:
            return image.copy()

    def test_build_polygon_and_clipped_round_stroke(self):
        stroke = {"stroke": [[0, 7], [5, 7]], "width_px": 5}
        result = self.call(editable=[RECTANGLE, stroke]).structured_content
        mask = self.open_artifact(result, "mask")
        self.assertEqual((mask.mode, mask.size), ("L", (10, 10)))
        self.assertEqual(set(mask.tobytes()), {0, 255})
        for pixel in [(1, 1), (6, 6), (0, 9), (7, 7)]:
            self.assertEqual(mask.getpixel(pixel), 255)
        for pixel in [(0, 0), (7, 5), (7, 9), (8, 7)]:
            self.assertEqual(mask.getpixel(pixel), 0)
        self.assertNotIn("exclusions_path", result)
        self.assertNotIn("opacity_path", result)

    def test_opacity_is_ordered_and_limited_by_effective_permission(self):
        excluded_stroke = {"stroke": [[3, 0], [3, 7]], "width_px": 1}
        opacity_marks = [
            {"polygon": [[0, 0], [8, 0], [8, 5], [0, 5]], "opacity": 255},
            {"stroke": [[1, 2], [7, 2]], "width_px": 1, "opacity": 96},
            {"stroke": [[4, 2], [5, 2]], "width_px": 1, "opacity": 0},
        ]
        call = self.call(exclusions=[excluded_stroke], opacity_marks=opacity_marks)
        result = call.structured_content
        mask = self.open_artifact(result, "mask")
        exclusion = self.open_artifact(result, "exclusions")
        opacity = self.open_artifact(result, "opacity")
        self.assertEqual(mask.getpixel((3, 2)), 0)
        self.assertEqual(exclusion.getpixel((3, 0)), 255)
        self.assertEqual(exclusion.getpixel((3, 2)), 255)
        self.assertEqual(opacity.getpixel((2, 1)), 255)
        self.assertEqual(opacity.getpixel((2, 2)), 96)
        for pixel in [(3, 2), (4, 2), (7, 2), (2, 6)]:
            self.assertEqual(opacity.getpixel(pixel), 0)
        self.assertEqual(mask.getpixel((4, 2)), 255)
        self.assertEqual(mask.getpixel((2, 6)), 255)
        with Image.open(BytesIO(b64decode(call.content[1].data))) as inline:
            self.assertEqual(inline.getpixel((3, 2)), (127, 0, 127, 255))
            self.assertEqual(inline.getpixel((4, 2)), (0, 127, 127, 255))

    def test_reproducible_artifacts_and_evidence(self):
        Image.new("RGBA", (1000, 12), (1, 2, 3, 4)).save(self.source)
        source_bytes = self.source.read_bytes()
        first = self.call()
        self.assertEqual(first.structured_content["status"], "built")
        with Image.open(BytesIO(b64decode(first.content[1].data))) as preview:
            self.assertEqual(max(preview.size), PREVIEW_LIMIT)

        first = first.structured_content
        second = self.call().structured_content
        self.assertEqual(first["source_dimensions"], [1000, 12])
        self.assertEqual(first["source_sha256"], sha256(source_bytes).hexdigest())
        self.assertEqual(self.source.read_bytes(), source_bytes)
        for role in ["mask", "overlay", "evidence"]:
            self.assertNotEqual(first[f"{role}_path"], second[f"{role}_path"])
            raw = (self.root / first[f"{role}_path"]).read_bytes()
            self.assertEqual(first[f"{role}_sha256"], sha256(raw).hexdigest())
            self.assertEqual(first[f"{role}_sha256"], second[f"{role}_sha256"])
        evidence = json.loads((self.root / first["evidence_path"]).read_bytes())
        self.assertEqual(evidence["source_sha256"], first["source_sha256"])
        self.assertIn("pixel centers", evidence["coordinate_convention"])
        self.assertEqual(evidence["geometry"]["editable"], [RECTANGLE])
        self.assertEqual(evidence["artifacts"]["mask"]["sha256"], first["mask_sha256"])

    def test_morphology_erodes_at_canvas_edge_before_exclusions(self):
        canvas = {"polygon": [[0, 0], [9, 0], [9, 9], [0, 9]]}
        result = self.call(
            editable=[canvas],
            exclusions=[{"stroke": [[4, 0], [4, 9]], "width_px": 1}],
            refinement={"morphology": [{"operation": "erode", "radius_px": 2}]},
        ).structured_content
        mask = self.open_artifact(result, "mask")
        self.assertEqual(mask.getbbox(), (2, 2, 8, 8))
        self.assertEqual(mask.histogram()[255], 30)
        self.assertEqual(mask.getpixel((4, 4)), 0)
        self.assertEqual(mask.getpixel((5, 4)), 255)

    def test_saved_pixel_mismatch_discards_the_job(self):
        original_save = Image.Image.save

        def corrupt_mask(image, path, *args, **kwargs):
            if isinstance(path, Path) and path.name == "mask.png":
                image = Image.new("L", image.size)
            return original_save(image, path, *args, **kwargs)

        with patch.object(Image.Image, "save", corrupt_mask):
            self.assert_rejected(refinement={"feather_px": 3})

    def test_rejects_bad_source_paths_and_mode(self):
        (self.root / "symlink.png").symlink_to(self.source)
        Image.new("L", (10, 10)).save(self.root / "grayscale.png")
        for path in ["../source.png", str(self.source), "missing.png", "symlink.png", "grayscale.png"]:
            with self.subTest(path=path):
                self.assert_rejected(source_path=path)

    def test_rejects_invalid_geometry_and_empty_permission(self):
        invalid = [
            {"editable": []},
            {"exclusions": []},
            {"opacity_marks": []},
            {"editable": [{"polygon": [[1, 1], [2, 2]]}]},
            {"editable": [{"polygon": [[1, 1], [2, 2], [3, 3]]}]},
            {"editable": [{"polygon": [[0, 0], [6, 6], [0, 5], [4, 0]]}]},
            {"editable": [{"stroke": [[0, 0], [10, 1]], "width_px": 1}]},
            {"editable": [{"stroke": [[0, 0], [True, 1]], "width_px": 1}]},
            {"editable": [{"stroke": [[0, 0], [0, 1]], "width_px": 1.0}]},
            {"editable": [{"stroke": [[0, 0], [0, 1]], "width_px": 0}]},
            {"editable": [{"stroke": [[0, 0], [0, 1]]}]},
            {"editable": [{**RECTANGLE, "stroke": [[0, 0], [1, 1]], "width_px": 1}]},
            {"opacity_marks": [{**RECTANGLE, "opacity": 256}]},
            {"exclusions": [RECTANGLE]},
            {"exclusions": [RECTANGLE] * (MAX_VERTICES // 4)},
        ]
        for index, overrides in enumerate(invalid):
            with self.subTest(case=index):
                self.assert_rejected(**overrides)

    def assert_rejected(self, **overrides):
        with self.assertRaises(ToolError):
            self.call(**overrides)
        self.assertEqual(list(self.root.glob("character-mcp-mask-*")), [])
