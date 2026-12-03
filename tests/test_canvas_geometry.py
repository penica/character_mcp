import json
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path

from PIL import Image, PngImagePlugin

from canvas_geometry import prepare_outpaint, prepare_upscale, validate_canvas


class CanvasGeometryTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = Image.new("RGBA", (4, 3), (40, 50, 60, 127))
        self.source.putpixel((0, 0), (1, 2, 3, 0))
        self.profile = PngImagePlugin.PngInfo()
        self.profile.add(b"sRGB", b"\x00")
        self.base = self.save("source.png", self.source, profile=self.profile)

    def pin(self, name):
        return {"path": name, "sha256": sha256((self.root / name).read_bytes()).hexdigest()}

    def save(self, name, image, *, profile=None):
        image.save(self.root / name, pnginfo=profile)
        return self.pin(name)

    def open(self, pin):
        with Image.open(self.root / pin["path"]) as image:
            return image.copy()

    def test_outpaint_placement_profile_and_asymmetric_masks(self):
        result = prepare_outpaint(self.root, self.base, [2, 0, 0, 1], generation_overlap=1)
        self.assertEqual(result, prepare_outpaint(self.root, self.base, (2, 0, 0, 1), generation_overlap=1))
        self.assertEqual(result["transform"]["source_size"], [4, 3])
        self.assertEqual(result["transform"]["output_size"], [6, 4])
        self.assertEqual(result["transform"]["source_box"], [2, 0, 6, 3])
        self.assertEqual(result["profile"]["srgb"], 0)
        plan = json.loads((self.root / result["plan"]["path"]).read_bytes())
        self.assertEqual(plan["source"], self.base)
        pins = result["artifacts"]
        canvas = self.open(pins["canvas"])
        self.assertEqual(canvas.info["srgb"], 0)
        self.assertEqual(canvas.getpixel((1, 0)), (0, 0, 0, 255))
        self.assertEqual(canvas.crop((2, 0, 6, 3)).tobytes(), self.source.tobytes())
        permission = self.open(pins["permission_mask"])
        generation = self.open(pins["generation_mask"])
        for y in range(4):
            for x in range(6):
                self.assertEqual(permission.getpixel((x, y)), 255 if x < 2 or y == 3 else 0)
                self.assertEqual(generation.getpixel((x, y)), 255 if x < 3 or y >= 2 else 0)
        self.assertEqual(self.pin("source.png"), self.base)

    def test_default_masks_and_final_source_protection(self):
        result = prepare_outpaint(self.root, self.base, [1, 1, 1, 1])
        pins = result["artifacts"]
        self.assertNotEqual(pins["generation_mask"]["path"], pins["permission_mask"]["path"])
        self.assertEqual(pins["generation_mask"]["sha256"], pins["permission_mask"]["sha256"])
        plan = result["plan"]
        self.assertEqual(validate_canvas(self.root, plan, pins["canvas"]),
                         {"protected_source_match": True, "border_opaque": True, "border_changed": False})
        canvas = self.open(pins["canvas"])
        canvas.putpixel((0, 0), (1, 0, 0, 255))
        candidate = self.save("candidate.png", canvas, profile=self.profile)
        self.assertTrue(validate_canvas(self.root, plan, candidate)["border_changed"])
        canvas.putpixel((1, 1), (255, 2, 3, 0))
        with self.assertRaisesRegex(ValueError, "changed protected source"):
            validate_canvas(self.root, plan, self.save("candidate.png", canvas, profile=self.profile))
        canvas.putpixel((1, 1), (1, 2, 3, 255))
        with self.assertRaisesRegex(ValueError, "changed protected source"):
            validate_canvas(self.root, plan, self.save("candidate.png", canvas, profile=self.profile))

    def test_upscale_matches_cpu_interpolation(self):
        result = prepare_upscale(self.root, self.base, scale=3)
        pin = result["artifacts"]["canvas"]
        self.assertEqual(result, prepare_upscale(self.root, self.base, scale=3))
        self.assertEqual(result["method"], "deterministic_interpolation")
        self.assertEqual(result["transform"]["output_size"], [12, 9])
        self.assertEqual(self.open(pin).info["srgb"], 0)
        self.assertEqual(self.open(pin).tobytes(),
                         self.source.resize((12, 9), Image.Resampling.LANCZOS).tobytes())
        self.assertTrue(validate_canvas(self.root, result["plan"], pin)["interpolation_pixels_match"])
        output = self.open(pin)
        output.putpixel((0, 0), (255, 0, 0, 255))
        with self.assertRaisesRegex(ValueError, "differ from the deterministic interpolation"):
            validate_canvas(self.root, result["plan"], self.save("wrong.png", output, profile=self.profile))

    def test_rejects_bad_geometry_and_caps_before_writing(self):
        for margins in ((0, 0, 0, 0), (-1, 1, 0, 0), (1, 2), (True, 1, 0, 0),
                        (4096, 0, 0, 0), (0, 0, 4092, 4093)):
            with self.subTest(margins=margins), self.assertRaises(ValueError):
                prepare_outpaint(self.root, self.base, margins)
        with self.assertRaisesRegex(ValueError, "generation overlap"):
            prepare_outpaint(self.root, self.base, [1, 0, 0, 0], generation_overlap=129)
        for scale in (1, 1.5, 9, True):
            with self.subTest(scale=scale), self.assertRaises(ValueError):
                prepare_upscale(self.root, self.base, scale=scale)
        large = self.save("wide.png", Image.new("RGB", (2049, 1)))
        with self.assertRaisesRegex(ValueError, "dimensions"):
            prepare_upscale(self.root, large)
        self.assertFalse((self.root / "artifact-packets").exists())

    def test_rejects_stale_unsafe_or_incompatible_inputs(self):
        (self.root / "link.png").symlink_to(self.root / "source.png")
        for path in ("../source.png", "link.png"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                prepare_upscale(self.root, {**self.base, "path": path})
        result = prepare_outpaint(self.root, self.base, [1, 0, 0, 0])
        pins = result["artifacts"]
        canvas = self.open(pins["canvas"])
        with self.assertRaisesRegex(ValueError, "color profile"):
            validate_canvas(self.root, result["plan"], self.save("untagged.png", canvas))
        with self.assertRaisesRegex(ValueError, "dimensions or pixel mode"):
            validate_canvas(self.root, result["plan"], self.base)
        (self.root / pins["permission_mask"]["path"]).write_bytes(b"changed")
        with self.assertRaises(ValueError):
            validate_canvas(self.root, result["plan"], pins["canvas"])
        (self.root / "source.png").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            prepare_upscale(self.root, self.base)
