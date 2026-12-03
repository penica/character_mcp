"""Developer fixtures for the production inspection contract."""

from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image, ImageCms

from file_inspection import MAX_TEXT_BYTES, InspectionError, inspect_bound_file
from project_config import load_project_config
from validation_fixture import provision_fixture


class FileInspectionTest(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        provision_fixture(self.directory, self.directory, "inspection")
        self.job = self.directory / "job"
        self.project = self.directory / "project"
        self.binding = load_project_config(self.directory / "project.json", self.job)

    def test_t02_metadata_and_content(self):
        path = self.project / "Originals/profiled.png"
        profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        Image.new("RGB", (520, 260), (11, 22, 33)).save(path, icc_profile=profile, transparency=(11, 22, 33))
        before = path.read_bytes()
        pin = sha256(before).hexdigest()
        result, png = inspect_bound_file(
            self.binding.project_root, "Originals/profiled.png", expected_sha256=pin, pixels=[(0, 0)],
        )
        self.assertEqual((result["file_type"], result["sha256"], result["byte_count"]), ("png", pin, len(before)))
        self.assertEqual(result["image"]["samples"], [{"x": 0, "y": 0, "value": (11, 22, 33)}])
        self.assertEqual(result["image"]["icc_profile"], {"bytes": len(profile), "sha256": sha256(profile).hexdigest()})
        self.assertTrue(result["image"]["has_alpha"])
        self.assertFalse(result["image"]["has_alpha_channel"])
        self.assertTrue(result["preview"]["reduced"])
        with Image.open(BytesIO(png)) as image:
            self.assertEqual(image.size, (512, 256))
            self.assertEqual(image.getpixel((0, 0))[3], 0)
        native, png = inspect_bound_file(self.binding.project_root, "Originals/profiled.png", crop=(3, 5, 5, 6))
        with Image.open(BytesIO(png)) as image:
            self.assertEqual((image.mode, image.size, image.getpixel((0, 0))), ("RGB", (2, 1), (11, 22, 33)))
        self.assertEqual(native["preview"]["origin"], (3, 5))
        with self.assertRaises(InspectionError) as error:
            inspect_bound_file(self.binding.project_root, "Originals/profiled.png", crop=(0, 0, 33, 1), magnification=16)
        self.assertEqual(error.exception.code, "oversize")
        self.assertEqual(path.read_bytes(), before)

        (self.job / "evidence.md").write_bytes("# Findings\r\nτ\n".encode())
        result, png = inspect_bound_file(self.binding.job_root, "evidence.md")
        self.assertEqual(result["markdown"], "# Findings\r\nτ\n")
        self.assertIsNone(png)
        result, png = inspect_bound_file(self.binding.job_root, "fixtures/api_graph.json")
        self.assertEqual(result["json"]["1"]["class_type"], "LoadImage")
        self.assertIsNone(png)

    def test_t03_native_crop_pixel_digest_and_grayscale(self):
        box = (4, 3, 7, 5)
        result, png = inspect_bound_file(
            self.binding.job_root, "fixtures/placed_patch.png", crop=box, magnification=3,
            pixels=[(5, 3), (6, 3), (4, 4)],
        )
        self.assertEqual(result["preview"]["box"], box)
        self.assertEqual(result["preview"]["origin"], (4, 3))
        self.assertEqual(result["preview"]["sha256"], sha256(png).hexdigest())
        rows = [[255, 128, 0], [64, 255, 255]]
        with Image.open(BytesIO(png)) as image:
            self.assertEqual((image.mode, image.size), ("RGBA", (9, 6)))
            self.assertEqual(
                [image.getpixel((x, y)) for y in range(image.height) for x in range(image.width)],
                [(200, 80, 16, rows[y // 3][x // 3]) for y in range(6) for x in range(9)],
            )
        file = Image.open(self.job / "fixtures/placed_patch.png")
        with file:
            prefix = b"character-mcp-pixels-v1\x00RGBA\x00\x00\x00\x00\x0b\x00\x00\x00\x09"
            self.assertEqual(result["image"]["pixel_sha256"], sha256(prefix + file.tobytes()).hexdigest())

        result, png = inspect_bound_file(
            self.binding.job_root, "fixtures/permission.png", pixels=[(3, 3), (4, 3)], preview=False,
        )
        self.assertEqual([sample["value"] for sample in result["image"]["samples"]], [0, 255])
        self.assertIsNone(png)

    def test_t02_error_categories_and_stale_binding(self):
        (self.job / "oversize.md").write_bytes(b"x" * (MAX_TEXT_BYTES + 1))
        (self.job / "link.png").symlink_to(self.project / "Originals/reference-a.png")
        (self.job / "linked-dir").symlink_to(self.project, target_is_directory=True)
        os.mkfifo(self.job / "pipe.png")
        (self.job / "invalid.png").touch()
        (self.job / "fixtures" / "BASE.PNG").touch()
        (self.job / "nonfinite.json").write_text('{"value":1e999}')
        Image.new("1", (2049, 2048)).save(self.job / "huge.png")
        for path, code, options in [
            ("../project/secret.png", "forbidden_path", {}),
            ("/host.png", "forbidden_path", {}),
            ("linked-dir/Originals/reference-a.png", "forbidden_path", {}),
            ("link.png", "forbidden_path", {}),
            ("fixtures/base.png", "forbidden_path", {}),
            ("missing.png", "file_unavailable", {}),
            ("pipe.png", "forbidden_path", {}),
            ("invalid.png", "invalid_content", {}),
            ("nonfinite.json", "invalid_content", {}),
            ("oversize.md", "oversize", {}),
            ("huge.png", "oversize", {}),
            ("fixtures/permission.png", "oversize", {"pixels": [(0, 0)] * 65}),
            ("fixtures/permission.png", "hash_mismatch", {"expected_sha256": "0" * 64}),
            ("fixtures/permission.png", "invalid_region", {"crop": (0, 0, 12, 9)}),
            ("fixtures/permission.png", "invalid_region", {"pixels": [(11, 9)]}),
            ("fixtures/prompt.txt", "unsupported_type", {}),
        ]:
            with self.subTest(path=path, code=code), self.assertRaises(InspectionError) as error:
                inspect_bound_file(self.binding.job_root, path, **options)
            self.assertEqual(error.exception.code, code)
            self.assertNotIn(str(self.directory), str(error.exception))

        # Change the fstat identity at the end of one snapshot, simulating a competing writer.
        with (
            patch("artifact_io._identity", side_effect=[(1,), (2,)]),
            self.assertRaises(InspectionError) as error,
        ):
            inspect_bound_file(self.binding.job_root, "fixtures/permission.png")
        self.assertEqual(error.exception.code, "file_changed")

        self.job.rename(self.directory / "original-job")
        self.job.mkdir()
        with self.assertRaises(InspectionError) as error:
            inspect_bound_file(self.binding.job_root, "fixtures/permission.png")
        self.assertEqual(error.exception.code, "binding_unavailable")
