"""Verify lossless source staging and deterministic derivatives with synthetic inputs."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
import unittest
from zlib import compress, crc32

from PIL import Image, PngImagePlugin

from artifact_io import read_pinned
from examples.structural_exchange_fixture import write_fixture
from server import create_server
from structural_exchange import SCHEMA_URI, TOOL, structural_exchange


class StructuralExchangeTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ref = write_fixture(self.root)
        self.path = self.root / self.ref["path"]
        self.manifest = json.loads(self.path.read_bytes())

    def pin_manifest(self):
        data = json.dumps(self.manifest).encode()
        self.path.write_bytes(data)
        self.ref["sha256"] = sha256(data).hexdigest()

    def replace_member(self, role, data):
        ref = self.manifest["members"][role]["ref"]
        (self.root / ref["path"]).write_bytes(data)
        ref["sha256"] = sha256(data).hexdigest()
        self.pin_manifest()

    def stage(self, plan):
        return structural_exchange(self.root, self.ref, "stage", plan)

    def test_round_trip_exact_sources_and_converted_samples(self):
        validated = structural_exchange(self.root, self.ref)
        self.assertEqual(validated["status"], "validated")
        self.assertFalse((self.root / "artifact-packets").exists())
        self.assertEqual(len(validated["members"]), 11)

        result = self.stage(validated["plan_sha256"])
        self.assertEqual(result["status"], "verified")
        self.assertEqual(self.stage(validated["plan_sha256"]), result)
        packet = self.root / result["packet_path"]
        self.assertEqual((packet / result["manifest"]["path"]).read_bytes(), self.path.read_bytes())
        receipt = result["receipt"]
        canonical = json.loads(read_pinned(self.root, receipt["path"], receipt["sha256"]))
        self.assertEqual(canonical["members"], result["members"])

        for role, member in result["members"].items():
            with self.subTest(role=role):
                pin = member["source"]
                copied = read_pinned(packet, pin["path"], pin["sha256"])
                expected = self.root / self.manifest["members"][role]["ref"]["path"]
                self.assertEqual(copied, expected.read_bytes())
        expected_derivatives = {
            "float_depth": (128, 0, 255, 255),
            "relative_depth": (128, 255, 0, 1),
            "alpha": (128, 255, 0, 64),
            "camera_normals": (255, 128, 128, 128, 0, 128, 128, 128, 255, 0, 128, 128),
            "world_normals": (128, 128, 255) * 4,
            "object_segmentation": (1, 0, 1, 0, 1, 0, 0, 0, 0, 0, 1, 0),
            "material_segmentation": (0, 255, 255, 0, 3, 232, 0, 0, 0, 0, 3, 232),
        }
        for role, expected in expected_derivatives.items():
            with self.subTest(role=role):
                artifact = result["members"][role]["conditioning"]["artifact"]
                png = read_pinned(packet, artifact["path"], artifact["sha256"])
                with Image.open(BytesIO(png)) as image:
                    self.assertEqual(image.size, (2, 2))
                    self.assertEqual(image.tobytes(), bytes(expected))
                    self.assertFalse(image.info)
        depth = result["members"]["float_depth"]["conditioning"]["conversion"]
        relative = result["members"]["relative_depth"]["conditioning"]["conversion"]
        self.assertEqual(depth["clipped_samples"], 2)
        self.assertEqual(relative["provenance"]["kind"], "estimated")
        self.assertEqual(relative["origin"], "top_left")

    def test_stale_plan_conflict_and_concurrent_retry(self):
        plan = structural_exchange(self.root, self.ref)["plan_sha256"]
        self.manifest["members"]["float_depth"]["conversion"]["polarity"] = "near_black"
        self.pin_manifest()
        with self.assertRaisesRegex(ValueError, "matching plan_sha256"):
            self.stage(plan)
        self.assertFalse((self.root / "artifact-packets").exists())
        new_plan = structural_exchange(self.root, self.ref)["plan_sha256"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            result, retry = pool.map(self.stage, [new_plan, new_plan])
        self.assertEqual(result, retry)
        packet = self.root / result["packet_path"]
        (packet / "conditioning" / "alpha.png").write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "conflicts"):
            self.stage(new_plan)
        self.assertEqual((packet / "conditioning" / "alpha.png").read_bytes(), b"corrupt")

    def test_pins_traversal_and_symlinks(self):
        manifest_ref = self.ref.copy()
        manifest_ref["sha256"] = "1" * 64
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            structural_exchange(self.root, manifest_ref)
        member = self.manifest["members"]["float_depth"]
        path = self.root / member["ref"]["path"]
        raw = path.read_bytes()
        path.write_bytes(b"wrong")
        with self.assertRaisesRegex(ValueError, "float_depth:.*SHA-256"):
            structural_exchange(self.root, self.ref)
        path.write_bytes(raw)
        link = self.root / "linked"
        link.symlink_to(path)
        for unsafe in ("../outside", str(path), link.name):
            with self.subTest(path=unsafe):
                member["ref"]["path"] = unsafe
                self.pin_manifest()
                with self.assertRaisesRegex(ValueError, "float_depth:.*(relative|symbolic)"):
                    structural_exchange(self.root, self.ref)

    def test_unsupported_format_and_invalid_structural_values(self):
        depth = self.manifest["members"]["float_depth"]
        depth["format"] = "exr"
        self.pin_manifest()
        with self.assertRaisesRegex(ValueError, r"members.float_depth.format:.*f32le, f64le"):
            structural_exchange(self.root, self.ref)
        depth["format"] = "f64le"
        for data, error in [
            (pack("<3d", 0, 1, 2), "byte count"),
            (pack("<4d", 0, 1, 2, float("inf")), "finite structural"),
            (pack("<4d", 0, 1, 2, -1), "nonnegative"),
        ]:
            with self.subTest(error=error):
                self.replace_member("float_depth", data)
                with self.assertRaisesRegex(ValueError, error):
                    structural_exchange(self.root, self.ref)

    def test_structural_color_tags_and_wrong_canvas(self):
        raw = BytesIO()
        pnginfo = PngImagePlugin.PngInfo()
        pnginfo.add(b"gAMA", pack(">I", 45455))
        Image.new("L", (2, 2)).save(raw, format="PNG", pnginfo=pnginfo)
        self.manifest["members"]["alpha"]["format"] = "png"
        self.replace_member("alpha", raw.getvalue())
        with self.assertRaisesRegex(ValueError, "untagged structural"):
            structural_exchange(self.root, self.ref)
        raw = BytesIO()
        Image.new("L", (1, 1)).save(raw, format="PNG")
        self.replace_member("alpha", raw.getvalue())
        with self.assertRaisesRegex(ValueError, "dimensions disagree"):
            structural_exchange(self.root, self.ref)

    def test_rgb16_beauty_is_byte_exact_and_rgb16_normals_require_array_export(self):
        def chunk(name, data):
            return pack(">I", len(data)) + name + data + pack(">I", crc32(name + data))

        raw = (
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", pack(">IIBBBBB", 2, 2, 16, 2, 0, 0, 0))
            + chunk(b"IDAT", compress((b"\0" + pack(">6H", 1, 257, 317, 400, 500, 65535)) * 2))
            + chunk(b"IEND", b"")
        )
        self.replace_member("beauty", raw)
        result = structural_exchange(self.root, self.ref)
        result = self.stage(result["plan_sha256"])
        beauty = result["members"]["beauty"]
        self.assertEqual(beauty["source_encoding"]["bit_depth"], 16)
        self.assertNotIn("conditioning", beauty)
        self.assertEqual((self.root / result["packet_path"] / beauty["source"]["path"]).read_bytes(), raw)

        self.replace_member("world_normals", raw)
        with self.assertRaisesRegex(ValueError, "RGB16 decoding is unsupported"):
            structural_exchange(self.root, self.ref)

    def test_uint32_original_without_lossy_label_conversion(self):
        member = self.manifest["members"]["object_segmentation"]
        member["labels"]["4294967295"] = "last"
        data = pack("<4I", 0, 0, 0, 0xFFFFFFFF)
        self.replace_member("object_segmentation", data)
        with self.assertRaisesRegex(ValueError, "16777215"):
            structural_exchange(self.root, self.ref)
        del member["conversion"]
        self.pin_manifest()
        result = structural_exchange(self.root, self.ref)
        member = result["members"]["object_segmentation"]
        self.assertNotIn("conditioning", member)
        self.assertEqual(member["source"]["sha256"], sha256(data).hexdigest())

    def test_metadata_and_transforms_have_semantic_checks(self):
        mesh = {"vertices": [[0, 0, 0], [1, 0, 0], [0, 1, 0]], "triangles": [[0, 1, 3]]}
        self.replace_member("mesh", json.dumps(mesh).encode())
        with self.assertRaisesRegex(ValueError, "reference existing vertices"):
            structural_exchange(self.root, self.ref)
        self.manifest["camera"]["world_from_camera"][0] = [0, 0, 0, 0]
        self.pin_manifest()
        with self.assertRaisesRegex(ValueError, "invertible affine"):
            structural_exchange(self.root, self.ref)


class StructuralExchangeDiscoveryTest(unittest.IsolatedAsyncioTestCase):
    async def test_opt_in_and_discovery(self):
        with TemporaryDirectory() as temp:
            default = create_server(temp)
            self.assertNotIn(TOOL, {tool.name for tool in await default.list_tools()})
            server = create_server(temp, enable_structural_exchange=True)
            ctx = (await server.call_tool("get_context", {})).structured_content
            self.assertIn(TOOL, ctx["tools"])
            self.assertEqual(ctx["path_bases"][TOOL], "job_root")
            guide_call = ctx["guide_calls"][TOOL]
            guide = await server.call_tool(guide_call["name"], guide_call["arguments"])
            self.assertIn(SCHEMA_URI, guide.structured_content["markdown"])
            self.assertIn(SCHEMA_URI, {str(resource.uri) for resource in await server.list_resources()})
            ref = write_fixture(Path(temp))
            response = await server.call_tool(TOOL, {"manifest_ref": ref})
            self.assertEqual(response.structured_content["status"], "validated")
