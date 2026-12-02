"""Check the publication gate with an intentional protected-channel change."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

from protected_edit import save_verified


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
