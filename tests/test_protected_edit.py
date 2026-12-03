"""Check the publication gate with an intentional protected-channel change."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

from pixel_digest import decoded_pixel_sha256
from protected_edit import change_counts, save_verified


class ProtectedEditTest(unittest.TestCase):
    def test_protected_alpha_change_is_never_published(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            base = Image.new("RGBA", (2, 1), (10, 20, 30, 40))
            result = base.copy()
            result.putpixel((1, 0), (10, 20, 30, 41))
            editable = Image.new("L", base.size)
            editable.putpixel((0, 0), 255)
            with self.assertRaisesRegex(ValueError, "Protected pixels changed"):
                save_verified(root, base, result, editable)
            self.assertEqual(list(root.iterdir()), [])


    def test_same_count_different_composite_is_never_published(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            base = Image.new("RGB", (1, 1), "black")
            proposed = Image.new("RGB", base.size, "red")
            other = Image.new("RGB", base.size, "blue")
            editable = Image.new("L", base.size, 255)
            with patch.object(proposed, "save", side_effect=other.save):
                with self.assertRaisesRegex(ValueError, "differs from the proposed composite"):
                    save_verified(
                        root, base, proposed, editable,
                        proposed_digest=decoded_pixel_sha256(proposed),
                        proposed_counts=change_counts(base, proposed, editable, None),
                    )
            self.assertEqual(list(root.iterdir()), [])
