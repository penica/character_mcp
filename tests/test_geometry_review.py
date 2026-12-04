import random
import unittest
from hashlib import sha256
from math import hypot, inf
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw, ImageOps

from geometry_review import Canny, Card, Comparison, View, build_card, compare
from qc_appearance import delta_e_2000, rgb_to_lab
from qc_geometry import boundary_distance, canny, squared_edt_line


class GeometryReviewTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def pin(self, name, image):
        path = self.root / (name + ".png")
        image.save(path)
        return {"path": path.name, "sha256": sha256(path.read_bytes()).hexdigest()}

    def compare(self, *views, **kwargs):
        return compare(self.root, views, **{
            "alpha_threshold": 128, "edge_settings": None, "measure_appearance": False,
            "assume_srgb": False, "overlays": False, **kwargs,
        })

    def test_native_metrics_landmarks_and_pinned_overlays(self):
        reference = Image.new("RGBA", (16, 12))
        candidate = reference.copy()
        ImageDraw.Draw(reference).rectangle((2, 2, 5, 5), fill="red")
        ImageDraw.Draw(candidate).rectangle((3, 2, 6, 5), fill="red")
        # A hidden RGB edit still fails exact transparent background checking.
        candidate.putpixel((0, 0), (1, 0, 0, 0))
        background = Image.new("L", reference.size)
        background.putpixel((0, 0), 255)
        view = Comparison(
            label="front", reference=self.pin("reference", reference), candidate=self.pin("candidate", candidate),
            crop=(1, 1, 10, 9), scanlines=[{"axis": "row", "index": 3}, {"axis": "column", "index": 4}],
            landmarks=[{"label": "corner", "reference": (2, 2), "candidate": (3, 2)}],
            background={"mask": self.pin("background", background), "rgba": (0, 0, 0, 0)},
        )
        report = self.compare(view, edge_settings=Canny(), overlays=True, save_maps=True)
        measured = report["views"][0]
        self.assertAlmostEqual(measured["silhouette"]["iou"], 0.6)
        self.assertEqual(measured["silhouette"]["dice"], 0.75)
        self.assertEqual(measured["silhouette"]["area_delta_pixels"], 0)
        self.assertEqual(measured["boundary"]["hd95_px"], 1)
        self.assertEqual(measured["landmarks"][0]["delta_xy_px"], [1, 0])
        self.assertEqual(measured["scanlines"][0]["candidate"], [[3, 7]])
        self.assertEqual(measured["scanlines"][1]["reference"], [[2, 6]])
        self.assertEqual(measured["background"]["background"]["violation_box"], [0, 0, 1, 1])
        for pin in (*report["artifacts"].values(), report["evidence"]):
            self.assertEqual(sha256((self.root / pin["path"]).read_bytes()).hexdigest(), pin["sha256"])
        with Image.open(self.root / report["artifacts"]["01-silhouette.png"]["path"]) as overlay:
            self.assertEqual(overlay.getpixel((1, 2)), (255, 0, 0, 255))
            self.assertEqual(overlay.getpixel((2, 2)), (255, 255, 255, 255))
            self.assertEqual(overlay.getpixel((5, 2)), (0, 255, 255, 255))
        edge_pin = report["artifacts"]["01-reference-canny.png"]
        with Image.open(self.root / edge_pin["path"]) as edge:
            self.assertEqual((edge.mode, edge.size), ("L", (9, 8)))
            self.assertTrue(edge.histogram()[255])
            self.assertFalse(any(edge.histogram()[1:255]))
        self.assertEqual(report, self.compare(view, edge_settings=Canny(), overlays=True, save_maps=True))
        (self.root / view.reference.path).write_bytes(b"stale")
        with self.assertRaises(ValueError):
            self.compare(view)

    def test_rgb_colors_normalized_texture_and_crop_boundary(self):
        first = Image.new("RGB", (4, 4))
        second = first.copy()
        first.putdata([(x, x, x) for x in range(16)])
        second.putdata([(2*x + 20,) * 3 for x in range(16)])
        full_mask = self.pin("full", Image.new("L", first.size, 255))
        view = Comparison(
            label="detail", reference=self.pin("a", first), candidate=self.pin("b", second),
            reference_mask=full_mask, candidate_mask=full_mask, crop=(1, 1, 3, 3),
        )
        report = self.compare(view, measure_appearance=True, assume_srgb=True)["views"][0]
        self.assertEqual(report["contour"]["reference_pixels"], 0)
        self.assertEqual(report["boundary"]["status"], "unavailable")
        self.assertEqual(report["appearance"]["samples"], 4)
        self.assertEqual(report["appearance"]["rgb_mae"], [27.5] * 3)
        self.assertGreater(report["appearance"]["ciede2000_mean"], 0)
        self.assertAlmostEqual(report["appearance"]["texture"]["zncc"], 1)
        with self.assertRaisesRegex(ValueError, "assume_srgb"):
            self.compare(view, measure_appearance=True)
        with self.assertRaisesRegex(ValueError, "silhouette mask"):
            self.compare(view.model_copy(update={"reference_mask": None}))

    def test_edt_and_ciede2000_oracles(self):
        randomizer = random.Random(129)
        for _ in range(100):
            source = [randomizer.choice([0, 3, 7, inf]) for _ in range(17)]
            expected = [min(v + (x-i)**2 for i, v in enumerate(source)) for x in range(len(source))]
            self.assertEqual(squared_edt_line(source), expected)
        a = Image.new("L", (5, 8))
        b = a.copy()
        a.putpixel((1, 2), 255)
        b.putpixel((3, 5), 255)
        self.assertEqual(boundary_distance(a, b)["hd95_px"], hypot(2, 3))
        self.assertAlmostEqual(delta_e_2000((50, 2.6772, -79.7751), (50, 0, -82.7485)), 2.0425, places=4)
        self.assertAlmostEqual(delta_e_2000((50, 0, 0), (50, -1, 2)), 2.3669, places=4)
        self.assertAlmostEqual(rgb_to_lab((255, 255, 255))[0], 100, places=4)

    def test_canny_nonmax_and_hysteresis(self):
        gray = Image.new("L", (20, 20))
        ImageDraw.Draw(gray).rectangle((10, 0, 19, 19), fill=255)
        result = canny(gray, 1, 40, 100)
        self.assertEqual(result.histogram()[255], 18)
        self.assertIn(result.getbbox(), [(9, 1, 10, 19), (10, 1, 11, 19)])
        self.assertIsNone(canny(Image.new("L", (3, 3)), 0, 1, 2).getbbox())

    def test_cards_mirror_duplicate_and_repeatable_eight_view(self):
        first = Image.new("RGBA", (24, 20))
        ImageDraw.Draw(first).rectangle((1, 3, 6, 11), fill="orange")
        second = ImageOps.mirror(first)
        a, b = self.pin("reference", first), self.pin("mirror", second)
        views = [
            View(label=f"view {i}", reference=a, candidate=b if i != 3 else a, landmarks=[
                {"label": "top", "reference": (1, 3), "candidate": (22 if i != 3 else 1, 3)},
            ]) for i in range(8)
        ]
        options = Card(layout="eight_view", crop=(0, 0, 24, 16), native_scale=True)
        report = build_card(self.root, views, options)
        self.assertEqual(build_card(self.root, views, options), report)
        self.assertEqual([view["label"] for view in report["views"]], [view.label for view in views])
        self.assertEqual(report["views"][0]["orientation"]["assessment"], "consistent_with_horizontal_mirror")
        self.assertEqual(report["views"][3]["orientation"]["assessment"], "consistent_with_duplicate")
        self.assertEqual(len(report["candidate_pair_checks"]), 28)
        self.assertEqual(len(report["verified_row_panels"]), 4)
        self.assertEqual(report["common_scale"], 1)
        card = report["artifacts"]["card.png"]
        with Image.open(self.root / card["path"]) as image:
            left, top, *_ = report["views"][0]["panels"][0]["sheet_box"]
            self.assertEqual(image.getpixel((left + 5, top + 8)), (255, 165, 0, 255))
        with self.assertRaisesRegex(ValueError, "eight ordered"):
            build_card(self.root, views[:1], options)
        symmetric = self.pin("sym", Image.new("RGBA", first.size, "blue"))
        regional = build_card(self.root, [View(label="sym", reference=symmetric, candidate=symmetric)], Card())
        self.assertEqual(regional["views"][0]["orientation"]["assessment"], "ambiguous_direct_and_reflected")
