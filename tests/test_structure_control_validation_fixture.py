from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import UUID

from PIL import Image

from structure_control_validation_fixture import provision_structure_control_fixture
from validation_fixture import _png, provision_fixture


class StructureControlValidationFixtureTests(unittest.TestCase):
    def test_portable_manifest_and_reproducible_pngs(self):
        with TemporaryDirectory() as temporary:
            first, second = (Path(temporary) / name for name in ("first", "second"))
            pairs = provision_structure_control_fixture(first, "one", _png)
            self.assertEqual(pairs, provision_structure_control_fixture(second, "one", _png))
            other_run = provision_structure_control_fixture(second, "two", _png)
            self.assertEqual(set(pairs), {"contour", "pose", "depth"})
            self.assertEqual(len(list(first.rglob("*.png"))), 6)
            keys = set()
            for kind, pair in pairs.items():
                self.assertEqual(set(pair), {"a", "b"})
                for variant, entry in pair.items():
                    with self.subTest(kind=kind, variant=variant):
                        ref = entry["ref"]
                        path = f"fixtures/structure_control/{kind}-{variant}.png"
                        data = (first / path).read_bytes()
                        self.assertEqual(data, (second / path).read_bytes())
                        pin = {"path": path, "sha256": sha256(data).hexdigest()}
                        self.assertEqual(ref, {"root": "job", **pin})
                        self.assertEqual(ref, other_run[kind][variant]["ref"])
                        self.assertTrue(entry["expected_map"])
                        mode = "RGB" if kind == "pose" else "L"
                        with Image.open(first / path) as image:
                            self.assertEqual((image.format, image.size, image.mode), ("PNG", (512, 512), mode))
                        self.assertEqual(entry["size"], [512, 512])
                        self.assertEqual(entry["mode"], mode)
                        args = entry["comfy_generate_arguments"]
                        self.assertEqual(args["control"], {"kind": kind, **pin, "strength": 1.0})
                        self.assertEqual(args["action"], "submit")
                        self.assertEqual(args["workflow_id"], "structure_control")
                        self.assertEqual((args["seed"], args["steps"]), (42, 9))
                        self.assertTrue(args["prompt"])
                        self.assertEqual(args["prompt"], pair["a"]["comfy_generate_arguments"]["prompt"])
                        key = args["submission_key"]
                        self.assertEqual(str(UUID(key)), key)
                        self.assertNotEqual(key, other_run[kind][variant]["comfy_generate_arguments"]["submission_key"])
                        keys.add(key)
            self.assertEqual(len(keys), 6)

    def test_map_geometry(self):
        with TemporaryDirectory() as temporary:
            job = Path(temporary)
            pairs = provision_structure_control_fixture(job, "geometry", _png)
            expected = {
                "contour": {
                    (72, 176): (0, 255), (280, 176): (255, 0),
                    (152, 176): (255, 255), (360, 176): (255, 255),
                    (152, 256): (0, 0), (360, 256): (0, 0),
                },
                "pose": {
                    (139, 93): ((255, 113, 91), (0, 0, 0)),
                    (139, 267): ((0, 0, 0), (255, 113, 91)),
                    (373, 93): ((0, 0, 0), (96, 216, 255)),
                    (373, 267): ((96, 216, 255), (0, 0, 0)),
                    (256, 200): ((255, 255, 255), (255, 255, 255)),
                    (198, 443): ((255, 113, 91), (255, 113, 91)),
                    (314, 443): ((96, 216, 255), (96, 216, 255)),
                },
                "depth": {
                    (180, 253): (224, 112), (280, 253): (224, 224),
                    (395, 253): (112, 224), (235, 138): (112, 224),
                    (0, 0): (0, 0),
                },
            }
            for kind, samples in expected.items():
                with Image.open(job / pairs[kind]["a"]["ref"]["path"]) as a:
                    with Image.open(job / pairs[kind]["b"]["ref"]["path"]) as b:
                        for point, values in samples.items():
                            with self.subTest(kind=kind, point=point):
                                self.assertEqual((a.getpixel(point), b.getpixel(point)), values)
                        if kind == "contour":
                            self.assertEqual(set(a.tobytes()), {0, 255})
                            self.assertEqual(set(b.tobytes()), {0, 255})
                        if kind == "depth":
                            self.assertEqual(set(a.tobytes()), {0, 112, 224})
                            self.assertEqual(set(b.tobytes()), {0, 112, 224})

    def test_default_fixture_only_writes_maps_when_opted_in(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            plain, enabled, final = (root / name for name in ("plain", "enabled", "final"))
            provision_fixture(plain, final, "run")
            provision_fixture(enabled, final, "run", include_structure_control=True)
            plain_manifest = json.loads((plain / "fixture.json").read_text())
            enabled_manifest = json.loads((enabled / "fixture.json").read_text())
            controls = enabled_manifest.pop("structure_control")
            self.assertEqual(plain_manifest, enabled_manifest)
            self.assertFalse((plain / "job/fixtures/structure_control").exists())
            self.assertEqual((plain / "project.json").read_bytes(), (enabled / "project.json").read_bytes())
            enabled.rename(final)
            for pair in controls.values():
                for entry in pair.values():
                    ref = entry["ref"]
                    self.assertEqual(sha256((final / "job" / ref["path"]).read_bytes()).hexdigest(), ref["sha256"])
