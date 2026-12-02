"""Exercise the alignment tool with synthetic PNGs and landmarks."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mcp.server.mcpserver import MCPServer
from PIL import Image

from reference_alignment import register_alignment


class AlignmentTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = self.root / "source.png"
        Image.new("RGB", (4, 3), (10, 20, 30)).save(self.source)
        mcp = MCPServer("Alignment test")
        tool = mcp.tool

        def capture(**kwargs):
            decorate = tool(**kwargs)

            def register(function):
                self.align_reference = function
                return decorate(function)

            return register

        with patch.object(mcp, "tool", side_effect=capture):
            register_alignment(mcp, self.root)
        self.assertEqual(self.align_reference.__name__, "align_reference")

    def align(self, landmarks, **overrides):
        arguments = {
            "source_path": "source.png",
            "target_width": 12,
            "target_height": 12,
            "landmarks": [{"source": source, "target": target}
                          for source, target in landmarks],
        }
        return self.align_reference(**(arguments | overrides))

    def test_translation_and_provenance(self):
        original = self.source.read_bytes()
        pairs = [((0, 0), (3, 2)), ((3, 2), (6, 4))]
        result = self.align(pairs)
        data = result
        self.assertEqual(data["status"], "aligned")
        self.assertEqual(data["transform"], [[1, 0, 3], [0, 1, 2]])
        self.assertEqual(data["landmark_residuals"], [0, 0])
        self.assertEqual(data["input_sha256"], sha256(original).hexdigest())
        self.assertEqual(self.source.read_bytes(), original)
        output = self.root / data["output_path"]
        self.assertEqual(data["output_sha256"], sha256(output.read_bytes()).hexdigest())
        with Image.open(output) as image:
            self.assertEqual((image.mode, image.size), ("RGBA", (12, 12)))
            self.assertEqual(image.getchannel("A").getbbox(), (3, 2, 7, 5))
            self.assertEqual(image.getpixel((3, 2)), (10, 20, 30, 255))
            self.assertEqual(image.getpixel((2, 2)), (0, 0, 0, 0))
        repeated = self.align(pairs)
        self.assertNotEqual(data["output_path"], repeated["output_path"])

    def test_rotation_scale_and_premultiplied_edge(self):
        image = Image.new("RGBA", (4, 3), (0, 0, 255, 0))
        image.putpixel((1, 1), (255, 0, 0, 160))
        image.save(self.source)
        result = self.align([((0, 0), (7, 2)), ((3, 0), (7, 8)), ((0, 2), (3, 2))])
        data = result
        for row, expected in zip(data["transform"], [[0, -2, 7], [2, 0, 2]]):
            for actual, value in zip(row, expected):
                self.assertAlmostEqual(actual, value, delta=1e-10)
        self.assertLessEqual(max(data["landmark_residuals"]), 1e-10)
        with Image.open(self.root / data["output_path"]) as aligned:
            self.assertEqual(aligned.getpixel((5, 4)), (255, 0, 0, 160))
            self.assertEqual(aligned.getpixel((6, 4))[:3], (255, 0, 0))
            self.assertTrue(0 < aligned.getpixel((6, 4))[3] < 160)
            self.assertEqual(aligned.getpixel((0, 0)), (0, 0, 0, 0))

    def test_least_squares_residuals(self):
        result = self.align([((0, 0), (2, 2)), ((2, 0), (5, 2)), ((4, 0), (6, 2))])
        data = result
        self.assertAlmostEqual(data["transform"][0][2], 7 / 3, delta=1e-10)
        for actual, expected in zip(data["landmark_residuals"], [1 / 3, 2 / 3, 1 / 3]):
            self.assertAlmostEqual(actual, expected, delta=1e-10)

    def test_invalid_landmarks_do_not_publish(self):
        for pairs, message in [
            ([((0, 0), (0, 0))], "at least two"),
            ([((0, 0), (0, 0)), ((0, 0), (1, 1))], "distinct"),
            ([((0, 0), (0, 0)), ((1, 1), (0, 0))], "distinct"),
            ([((0, 0), (0, 0)), ((1, 1), (float("inf"), 0))], "finite"),
            ([((0, 0), (0, 0)), ((8, 0), (8, 0)), ((0, 8), (0, -8))], "residuals"),
        ]:
            with self.subTest(message=message, pairs=pairs):
                with self.assertRaisesRegex(ValueError, message):
                    self.align(pairs)
        self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_canvas_limit_and_path_rejection(self):
        pairs = [((0, 0), (0, 0)), ((1, 0), (1, 0))]
        for overrides in [
            {"target_width": 0},
            {"target_width": 8_000_001, "target_height": 1},
            {"source_path": "../source.png"},
        ]:
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                self.align(pairs, **overrides)
        self.assertEqual(list(self.root.iterdir()), [self.source])
