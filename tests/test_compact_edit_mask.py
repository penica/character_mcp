"""Public mask-tool tests with independent native-pixel oracles for compact recipes."""

import asyncio
from fractions import Fraction
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from PIL import Image

from edit_mask import register_mask_builder

SIZE = (16, 14)
NECK_SHAPE = {"polygon": [[2, 2], [12, 2], [12, 10], [2, 10]]}
NECK_GRADIENT = {
    "start": [2, 2], "end": [12, 10],
    "stops": [{"position": 0, "opacity": 32}, {"position": 250, "opacity": 160},
              {"position": 1000, "opacity": 244}],
}
TAPER_SHAPE = {
    "start": {"point": [2, 10], "width_px": 6},
    "segments": [
        {"control": [6, 10], "end": {"point": [9, 6], "width_px": 3}},
        {"control": [11, 3], "end": {"point": [14, 3], "width_px": 1}},
    ],
}


def neck_oracle(exclusions, feather):
    all_pixels = [(x, y) for y in range(SIZE[1]) for x in range(SIZE[0])]
    permitted = {(x, y) for x, y in all_pixels if 2 <= x <= 12 and 2 <= y <= 10} - exclusions
    outside = set(all_pixels) - permitted
    mask = bytes(255 if pixel in permitted else 0 for pixel in all_pixels)
    opacity = bytearray()
    for x, y in all_pixels:
        if (x, y) not in permitted:
            opacity.append(0)
            continue
        distance = min(max(abs(x - u), abs(y - v)) for u, v in outside)
        axis = Fraction(10 * (x - 2) + 8 * (y - 2), 164)
        value = int(32 + 512 * axis if axis <= Fraction(1, 4) else 132 + 112 * axis)
        opacity.append(min(255, 255 * distance // feather) * value // 255)
    return mask, bytes(opacity)


def straight_run_marks(pixels, *, opacity=False):
    """Measure a legacy baseline using maximal equal-valued horizontal runs."""
    marks = []
    for y in range(SIZE[1]):
        row = pixels[y * SIZE[0]:(y + 1) * SIZE[0]]
        x = 0
        for strength, run in groupby(row):
            end = x + len(list(run))
            if strength:
                mark = {"stroke": [[x, y], [end - 1, y]], "width_px": 1}
                if opacity:
                    mark["opacity"] = strength
                marks.append(mark)
            x = end
    return marks


def taper_oracle():
    # Build rational chord endpoints from each quadratic in power basis and
    # test the squared radial difference at its endpoints and its stationary point.
    chords = []
    start_x, start_y, start_radius = 2, 10, Fraction(3)
    for control, end, end_radius in [((6, 10), (9, 6), Fraction(3, 2)), ((11, 3), (14, 3), Fraction(1, 2))]:
        coordinates = []
        for step in range(17):
            t = Fraction(step, 16)
            x = start_x + 2 * (control[0] - start_x) * t + (start_x - 2 * control[0] + end[0]) * t ** 2
            y = start_y + 2 * (control[1] - start_y) * t + (start_y - 2 * control[1] + end[1]) * t ** 2
            coordinates.append((x, y, (1 - t) * start_radius + t * end_radius))
        chords.extend(zip(coordinates, coordinates[1:]))
        start_x, start_y = end
        start_radius = end_radius

    def covers(x, y, start, end):
        ax, ay, ar = start
        bx, by, br = end

        def radial_difference(t):
            return ((1 - t) * ax + t * bx - x) ** 2 + ((1 - t) * ay + t * by - y) ** 2 - (
                (1 - t) * ar + t * br
            ) ** 2

        left, right = radial_difference(0), radial_difference(1)
        if min(left, right) <= 0:
            return True
        midpoint = radial_difference(Fraction(1, 2))
        curvature = 2 * (left + right) - 4 * midpoint
        if curvature <= 0:
            return False
        stationary = (left + curvature - right) / (2 * curvature)
        return 0 < stationary < 1 and radial_difference(stationary) <= 0

    return bytes(
        255 if any(covers(x, y, start, end) for start, end in chords) else 0
        for y in range(SIZE[1]) for x in range(SIZE[0])
    )


class CompactEditMaskTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        Image.new("RGB", SIZE).save(self.root / "source.png")
        self.mcp = MCPServer("Compact mask tests")
        register_mask_builder(self.mcp, self.root)

    def call(self, **args):
        return asyncio.run(self.mcp.call_tool(
            "build_edit_mask", {"source_path": "source.png", **args},
        )).structured_content

    def build(self, *features):
        return self.call(recipe_version=3, compact_recipe={"features": features})

    def artifact(self, result, role):
        path = self.root / result[f"{role}_path"]
        self.assertEqual(sha256(path.read_bytes()).hexdigest(), result[f"{role}_sha256"])
        with Image.open(path) as image:
            self.assertEqual((image.mode, image.size), ("L", SIZE))
            return image.tobytes()

    def pin_mask(self, image, name="import.png"):
        path = self.root / name
        image.save(path)
        return {"mask_ref": {"path": name, "sha256": sha256(path.read_bytes()).hexdigest()}}

    def evidence(self, result):
        return json.loads((self.root / result["evidence_path"]).read_bytes())

    def test_neck_matches_every_oracle_pixel_and_measures_legacy_runs(self):
        pixels = {(7, y) for y in range(3, 9)}
        excluded = Image.new("L", SIZE)
        for pixel in pixels:
            excluded.putpixel(pixel, 255)
        neck = {"id": "neck", "role": "editable", "shape": NECK_SHAPE,
                "feather_px": 3, "gradient": NECK_GRADIENT}
        guard = {"id": "guard", "role": "exclusion", "shape": self.pin_mask(excluded)}
        expected_mask, expected_opacity = neck_oracle(pixels, 3)
        compact = self.build(neck, guard)
        self.assertEqual(self.artifact(compact, "mask"), expected_mask)
        self.assertEqual(self.artifact(compact, "opacity"), expected_opacity)
        self.assertEqual(self.artifact(compact, "exclusions"), excluded.tobytes())
        self.assertEqual(compact["mark_counts"], {"features": 2, "points": 6, "gradient_stops": 3, "imports": 1})
        self.assertEqual(self.evidence(compact)["version"], 3)
        marks = straight_run_marks(expected_opacity, opacity=True)
        self.assertEqual(len(marks), 93)
        legacy = self.call(
            editable=[NECK_SHAPE], opacity_marks=marks,
            exclusions=[{"stroke": [[7, 3], [7, 8]], "width_px": 1}],
        )
        self.assertEqual(self.artifact(legacy, "mask"), expected_mask)
        self.assertEqual(self.artifact(legacy, "opacity"), expected_opacity)
        self.assertEqual(self.evidence(legacy)["version"], 1)

        replay = self.call(recipe_version=3, prior_definition=compact["definition_ref"])
        for role in ("mask", "opacity", "exclusions", "overlay"):
            self.assertEqual(replay[f"{role}_sha256"], compact[f"{role}_sha256"])
        self.assertEqual(set(self.evidence(replay)["difference_counts"].values()), {0})

        revised = self.call(
            recipe_version=3, prior_definition=compact["definition_ref"],
            compact_revisions=[{"id": "neck", "replacement": {
                "role": "editable", "shape": NECK_SHAPE, "feather_px": 2, "gradient": NECK_GRADIENT,
            }}],
        )
        self.assertEqual(self.artifact(revised, "opacity"), neck_oracle(pixels, 2)[1])
        self.assertEqual(revised["mask_sha256"], compact["mask_sha256"])
        self.assertEqual(revised["exclusions_sha256"], compact["exclusions_sha256"])
        old = self.evidence(compact)["geometry"]["features"]
        current = self.evidence(revised)["geometry"]["features"]
        self.assertEqual(old[1], current[1])
        self.assertEqual(old[0]["feather_px"], 3)
        self.assertEqual(current[0]["id"], "neck")

    def test_taper_matches_every_oracle_pixel_and_measures_legacy_runs(self):
        expected = taper_oracle()
        compact = self.build({"id": "taper", "role": "editable", "shape": TAPER_SHAPE})
        self.assertEqual(self.artifact(compact, "mask"), expected)
        self.assertNotIn("opacity_path", compact)
        self.assertEqual(compact["mark_counts"], {"features": 1, "points": 5, "gradient_stops": 0, "imports": 0})
        marks = straight_run_marks(expected)
        self.assertEqual(len(marks), 12)
        legacy = self.call(editable=marks)
        self.assertEqual(self.artifact(legacy, "mask"), expected)
        self.assertEqual(legacy["mask_sha256"], compact["mask_sha256"])

    def test_overlap_takes_max_and_local_removal_preserves_other_features(self):
        linear = {
            "start": [4, 3], "end": [9, 3],
            "stops": [{"position": 0, "opacity": 0}, {"position": 1000, "opacity": 200}],
        }
        neck = {"id": "neck", "role": "editable", "shape": NECK_SHAPE, "gradient": linear}
        mark = {"id": "line", "role": "editable", "shape": {"stroke": [[3, 3], [6, 3]], "width_px": 1}}
        guard = {"id": "guard", "role": "exclusion", "shape": {"stroke": [[5, 3], [5, 4]], "width_px": 1}}
        result = self.build(neck, mark, guard)
        opacity = self.artifact(result, "opacity")
        self.assertEqual(list(opacity[3 * SIZE[0] + 2:3 * SIZE[0] + 13]),
                         [0, 255, 255, 0, 255, 120, 160, 200, 200, 200, 200])
        reversed_result = self.build(guard, mark, neck)
        self.assertEqual(reversed_result["opacity_sha256"], result["opacity_sha256"])
        revised = self.call(
            recipe_version=3, prior_definition=result["definition_ref"],
            compact_revisions=[{"id": "line", "replacement": None}],
        )
        self.assertEqual(revised["mask_sha256"], result["mask_sha256"])
        self.assertEqual(self.evidence(revised)["difference_counts"]["opacity_changed"], 3)
        self.assertEqual([feature["id"] for feature in self.evidence(revised)["geometry"]["features"]],
                         ["neck", "guard"])

    def test_rejects_bad_imports_and_revalidates_inputs_on_pinned_replay(self):
        full = Image.new("L", SIZE, 255)
        for image, reason in ((Image.new("L", SIZE, 128), "binary"), (full.convert("RGB"), "8-bit L"),
                              (Image.new("L", (3, 3), 255), "8-bit L")):
            with self.subTest(reason=reason), self.assertRaisesRegex(ToolError, reason):
                self.build({"id": "import", "role": "editable", "shape": self.pin_mask(image)})
        shape = self.pin_mask(full)
        result = self.build({"id": "import", "role": "editable", "shape": shape})
        self.assertEqual(self.artifact(result, "mask"), full.tobytes())
        self.pin_mask(Image.new("L", SIZE))
        before = set(self.root.iterdir())
        with self.assertRaisesRegex(ToolError, "SHA-256"):
            self.call(recipe_version=3, prior_definition=result["definition_ref"])
        self.assertEqual(set(self.root.iterdir()), before)

    def test_limits_curve_work_before_writing_artifacts(self):
        Image.new("RGB", (512, 512)).save(self.root / "source.png")
        knot = {"point": [256, 256], "width_px": 256}
        stroke = {"start": knot, "segments": [{"control": knot["point"], "end": knot}] * 32}
        before = set(self.root.iterdir())
        with self.assertRaisesRegex(ToolError, "compact raster work limit"):
            self.build({"id": "large-stroke", "role": "editable", "shape": stroke})
        self.assertEqual(set(self.root.iterdir()), before)

    def test_rejects_invalid_axes_features_and_cross_version_revisions(self):
        neck = {"id": "neck", "role": "editable", "shape": NECK_SHAPE}
        with self.assertRaisesRegex(ToolError, "unique"):
            self.build(neck, neck)
        with self.assertRaisesRegex(ToolError, "outside"):
            self.build({**neck, "gradient": {**NECK_GRADIENT, "end": [16, 0]}})
        with self.assertRaisesRegex(ToolError, "strictly increasing"):
            self.build({**neck, "gradient": {**NECK_GRADIENT, "stops": NECK_GRADIENT["stops"][::-1]}})
        with self.assertRaisesRegex(ToolError, "recipe_version"):
            self.call(compact_recipe={"features": [neck]})
        with self.assertRaisesRegex(ToolError, "only compact"):
            self.call(recipe_version=3, compact_recipe={"features": [neck]}, editable=[NECK_SHAPE])
        result = self.build(neck)
        with self.assertRaisesRegex(ToolError, "version 1 or 2"):
            self.call(prior_definition=result["definition_ref"])
        with self.assertRaisesRegex(ToolError, "Unknown IDs: other"):
            self.call(recipe_version=3, prior_definition=result["definition_ref"],
                      compact_revisions=[{"id": "other", "replacement": None}])
        legacy = self.call(editable=[NECK_SHAPE], refinement={"feather_px": 2})
        with self.assertRaisesRegex(ToolError, "version 3"):
            self.call(recipe_version=3, prior_definition=legacy["definition_ref"])


if __name__ == "__main__":
    unittest.main()
