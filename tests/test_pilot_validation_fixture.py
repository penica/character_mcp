"""Verify the synthetic pilot fixture through currently available tool contracts."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from PIL import Image

from validation_fixture import provision_fixture


class PilotFixtureTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        provision_fixture(self.root, self.root, "pilot")
        self.fixture = json.loads((self.root / "fixture.json").read_bytes())
        self.pilot = self.fixture["pilot"]
        self.job = self.root / "job"

    def test_pins_and_geometry(self):
        inputs = self.pilot["job"]
        for root, ref in [
            *(("job", ref) for ref in inputs.values()),
            ("job", self.pilot["expectations_ref"]),
            ("project", self.pilot["project_base"]),
        ]:
            self.assertEqual(sha256((self.root / root / ref["path"]).read_bytes()).hexdigest(), ref["sha256"])
        self.assertEqual(inputs["base"]["sha256"], self.pilot["project_base"]["sha256"])

        def mask_points(name):
            with Image.open(self.job / inputs[name]["path"]) as mask:
                self.assertEqual((mask.mode, mask.size), ("L", (7, 5)))
                self.assertLessEqual(set(mask.tobytes()), {0, 255})
                return {(x, y) for y in range(5) for x in range(7) if mask.getpixel((x, y))}

        old, donor = mask_points("source_feature"), mask_points("donor_feature")
        allowed, refined = mask_points("permission"), mask_points("refined_permission")
        excluded = mask_points("exclusion")
        self.assertEqual(old - donor - mask_points("deliberate_preservation"), {(1, 2), (4, 2), (5, 2)})
        self.assertEqual(mask_points("restoration_region"), old - donor)
        self.assertEqual(old - allowed, {(5, 2)})
        self.assertEqual(donor - (allowed - excluded), set())
        self.assertEqual(refined ^ allowed, {(5, 2)})

        layout = self.fixture["lifecycle"]["prop_release"]
        self.assertEqual(layout["release_root"], "Props/Travel Kit")
        self.assertEqual(layout["candidates_root"], "Working/Travel Kit")
        self.assertEqual([member["member_id"] for member in layout["members"]], ["case", "strap", "latch"])

        case_ref = self.fixture["asset_refs"]["travel_kit_case"]
        config = json.loads((self.root / "project.json").read_bytes())
        self.assertEqual(config["assets"][case_ref["asset_id"]], {
            "project_path": layout["members"][0]["path"], "sha256": layout["members"][0]["sha256"],
        })
        self.assertEqual(sha256((self.root / "project" / case_ref["path"]).read_bytes()).hexdigest(),
                         case_ref["sha256"])
