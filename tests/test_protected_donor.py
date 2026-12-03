"""Verify donor coverage, compositing, and approval with synthetic PNGs."""

from base64 import b64decode
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from PIL import Image

from protected_edit import register_protected_edit


class ProtectedDonorTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.size = (5, 1)
        self.write_png("base.png", "RGB", (0, 0, 0))
        self.write_png("mask.png", "L", 0, [0, 255, 255, 255, 0])
        self.write_png("exclude.png", "L", 0, [0, 0, 255, 0, 0])
        self.write_png("donor.png", "RGBA", (255, 100, 50, 0), [
            (255, 100, 50, alpha) for alpha in (15, 128, 16, 255, 50)
        ])
        server = Mock()
        register_protected_edit(server, self.root)
        self.edit = server.tool.return_value.call_args.args[0]

    def write_png(self, name, mode, color, pixels=None, **options):
        image = Image.new(mode, self.size, color)
        if pixels is not None:
            image.putdata(pixels)
        image.save(self.root / name, **options)

    def call(self, stage="preview", **options):
        return self.edit(stage, "base.png", "mask.png", **options)

    def apply(self, **options):
        preview = self.call(**options).structured_content
        applied = self.call("apply", confirmed=True, review_id=preview["review_id"],
                            **options).structured_content
        self.assertEqual(applied["changed_pixels_outside"], 0)
        return Image.open(self.root / applied["output_path"])

    def test_strand_coverage_precedes_permission_and_opacity(self):
        self.write_png("opacity.png", "L", 0)
        options = dict(donor_path="donor.png", exclusions_path="exclude.png", opacity_path="opacity.png")
        preview = self.call(**options)
        self.assertEqual(preview.structured_content["donor_coverage"], {
            "available": True,
            "threshold": 16,
            "meaningful_pixels": 4,
            "outside_permission": {"pixels": 2, "bbox": [2, 0, 5, 1]},
            "over_exclusions": {"pixels": 1, "bbox": [2, 0, 3, 1]},
        })
        self.assertEqual(preview.structured_content["overlay"]["clipped_donor"], "orange")
        with Image.open(BytesIO(b64decode(preview.content[1].data))) as overlay:
            self.assertEqual(overlay.getpixel((2, 0)), (255, 165, 0, 255))
            self.assertEqual(overlay.getpixel((4, 0)), (255, 165, 0, 255))
        with self.apply(**options) as output:
            self.assertEqual(output.tobytes(), bytes(15))
        with self.apply(donor_path="donor.png", exclusions_path="exclude.png") as output:
            self.assertEqual(output.mode, "RGB")
            self.assertEqual(output.getpixel((1, 0)), (128, 50, 25))
            self.assertEqual(output.getpixel((2, 0)), (0, 0, 0))
            self.assertEqual(output.getpixel((3, 0)), (255, 100, 50))
            self.assertEqual(output.getpixel((4, 0)), (0, 0, 0))

    def test_alpha_and_opacity_preserve_rgba_base_alpha(self):
        self.write_png("base.png", "RGBA", (0, 30, 250, 7))
        self.write_png("opacity.png", "L", 128)
        with self.apply(donor_path="donor.png", donor_blend="alpha") as output:
            self.assertEqual(output.getpixel((1, 0)), (128, 65, 150, 7))
        with self.apply(donor_path="donor.png", opacity_path="opacity.png") as output:
            self.assertEqual(output.getpixel((1, 0)), (64, 48, 200, 7))
            self.assertEqual(output.getpixel((0, 0)), (0, 30, 250, 7))
        with self.apply(color="#ff6432", opacity_path="opacity.png") as output:
            self.assertEqual(output.getpixel((1, 0)), (128, 65, 150, 7))
        with self.apply(donor_path="donor.png") as output:
            self.assertEqual(output.getpixel((1, 0)), (255, 100, 50, 128))
            self.assertEqual(output.getpixel((0, 0)), (0, 30, 250, 7))

    def test_opaque_donor_needs_feature_mask_for_coverage(self):
        self.write_png("base.png", "RGBA", (0, 0, 0, 7))
        self.write_png("opaque.png", "RGB", (255, 100, 50))
        self.write_png("feature.png", "L", 0, [255, 255, 0, 0, 0])
        options = {"donor_path": "opaque.png", "donor_blend": "alpha"}
        self.assertFalse(self.call(**options).structured_content["donor_coverage"]["available"])
        coverage = self.call(**options, donor_feature_path="feature.png").structured_content["donor_coverage"]
        self.assertEqual(coverage["meaningful_pixels"], 2)
        self.assertEqual(coverage["outside_permission"], {"pixels": 1, "bbox": [0, 0, 1, 1]})
        self.assertEqual(coverage["over_exclusions"], {"pixels": 0, "bbox": None})
        coverage = self.call(donor_path="donor.png", donor_feature_path="feature.png",
                             coverage_threshold=128).structured_content["donor_coverage"]
        self.assertEqual(coverage["meaningful_pixels"], 1)
        self.assertEqual(coverage["outside_permission"], {"pixels": 0, "bbox": None})
        with self.apply(**options) as output:
            self.assertEqual(output.getpixel((1, 0)), (255, 100, 50, 7))

    def test_review_binds_options_paths_and_bytes(self):
        self.write_png("opacity.png", "L", 128)
        self.write_png("feature.png", "L", 255)
        options = dict(donor_path="donor.png", opacity_path="opacity.png", donor_feature_path="feature.png")
        review_id = self.call(**options).structured_content["review_id"]
        (self.root / "alias.png").write_bytes((self.root / "feature.png").read_bytes())
        for change in ({"donor_blend": "alpha"}, {"coverage_threshold": 17},
                       {"opacity_path": None}, {"donor_feature_path": "alias.png"}):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "fresh preview"):
                self.call("apply", confirmed=True, review_id=review_id, **(options | change))
        for path, replacement in (("opacity.png", 129), ("feature.png", 0)):
            with self.subTest(path=path):
                original = (self.root / path).read_bytes()
                self.write_png(path, "L", replacement)
                with self.assertRaisesRegex(ValueError, "fresh preview"):
                    self.call("apply", confirmed=True, review_id=review_id, **options)
                (self.root / path).write_bytes(original)
        self.assertEqual(list(self.root.glob("character-mcp-edit-*")), [])

    def test_validates_new_inputs_and_donor_icc(self):
        self.write_png("invalid-feature.png", "L", 128)
        Image.new("L", (1, 1), 128).save(self.root / "invalid-opacity.png")
        self.write_png("icc.png", "RGBA", (0, 0, 0, 255), icc_profile=b"profile")
        for options, message in (
            ({"coverage_threshold": 0}, "coverage_threshold"),
            ({"coverage_threshold": 256}, "coverage_threshold"),
            ({"donor_feature_path": "invalid-feature.png"}, "only 0 and 255"),
            ({"opacity_path": "invalid-opacity.png"}, "native-size L-mode opacity"),
            ({"opacity_path": "../invalid-opacity.png"}, "root-relative"),
            ({"donor_path": "icc.png"}, "ICC profile"),
        ):
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, message):
                self.call(**({"donor_path": "donor.png"} | options))
