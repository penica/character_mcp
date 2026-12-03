import hashlib
import json
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from mcp.server.mcpserver import MCPServer
from PIL import Image

import artifact_io
from artifact_io import canonical_json, plan_sha256, publish_packet, read_pinned
from artifact_source import Observation, SourceRef, register_source_packet


def sha256(data):
    return hashlib.sha256(data).hexdigest()


class ArtifactIOTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_pinned_snapshot_and_unsafe_inputs(self):
        (self.root / "source").mkdir()
        path = self.root / "source" / "data.bin"
        path.write_bytes(b"snapshot")
        pin = sha256(b"snapshot")
        (self.root / "alias").symlink_to("source", target_is_directory=True)
        (self.root / "link").symlink_to(path)
        os.mkfifo(self.root / "fifo")
        snapshot = read_pinned(self.root, "source/data.bin", pin, limit=8)
        path.write_bytes(b"updated")
        self.assertEqual(snapshot, b"snapshot")
        with self.assertRaisesRegex(ValueError, "does not match"):
            read_pinned(self.root, "source/data.bin", pin)
        with self.assertRaisesRegex(ValueError, "size limit"):
            read_pinned(self.root, "source/data.bin", pin, limit=1)
        with self.assertRaisesRegex(ValueError, "lower-case"):
            read_pinned(self.root, "source/data.bin", pin.upper())
        for unsafe in ("alias/data.bin", "link", "fifo", "source", "/x", "source/../x", "source//x", "C:\\x"):
            with self.subTest(path=unsafe), self.assertRaises(ValueError):
                read_pinned(self.root, unsafe, pin)

    def test_canonical_json(self):
        self.assertEqual(canonical_json({"z": 2, "a": "é"}), b'{"a":"\xc3\xa9","z":2}')
        self.assertEqual(plan_sha256({"z": 2, "a": 1}), plan_sha256({"a": 1, "z": 2}))
        with self.assertRaises(ValueError):
            canonical_json({"bad": float("nan")})

    def test_sealed_reuse_and_conflicts(self):
        digest = plan_sha256({"job": 1})
        files = {"first": b"a", "child/second": b"bb"}
        relative = publish_packet(self.root, "source", digest, files)
        packet = self.root / relative
        self.assertEqual(publish_packet(self.root, "source", digest, dict(reversed(list(files.items())))), relative)
        seal = json.loads((packet / ".seal.json").read_bytes())
        self.assertEqual(seal, {"plan_sha256": digest, "files": {p: sha256(b) for p, b in files.items()}})
        (packet / "child" / "second").write_bytes(b"xx")
        with self.assertRaisesRegex(ValueError, "conflicts"):
            publish_packet(self.root, "source", digest, files)
        (packet / "child" / "second").write_bytes(b"bb")
        (packet / "empty").mkdir()
        with self.assertRaisesRegex(ValueError, "conflicts"):
            publish_packet(self.root, "source", digest, files)
        (packet / "empty").rmdir()
        (packet / ".seal.json").unlink()
        with self.assertRaisesRegex(ValueError, "conflicts"):
            publish_packet(self.root, "source", digest, files)

    def test_atomic_publication_and_concurrent_reuse(self):
        digest = plan_sha256({"job": "concurrent"})
        files = {"nested/artifact": b"complete"}
        family = self.root / "artifact-packets" / "source"
        rename = artifact_io._rename_new
        ready = threading.Barrier(2)

        def publish_after_check(parent, temporary, name):
            self.assertFalse((family / digest).exists())
            self.assertEqual((family / temporary / "nested" / "artifact").read_bytes(), b"complete")
            self.assertTrue((family / temporary / ".seal.json").is_file())
            ready.wait(timeout=5)
            rename(parent, temporary, name)

        with patch("artifact_io._rename_new", side_effect=publish_after_check):
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(publish_packet, self.root, "source", digest, files) for _ in range(2)]
                self.assertEqual([future.result() for future in futures], [f"artifact-packets/source/{digest}"] * 2)
        self.assertEqual(list(family.iterdir()), [family / digest])

    def test_publish_failure_removes_pending_and_preserves_partial_target(self):
        digest = plan_sha256({"job": "partial"})
        family = self.root / "artifact-packets" / "source"
        rename = artifact_io._rename_new

        def create_partial(parent, temporary, name):
            os.mkdir(name, dir_fd=parent)
            rename(parent, temporary, name)

        with patch("artifact_io._rename_new", side_effect=create_partial):
            with self.assertRaisesRegex(ValueError, "conflicts"):
                publish_packet(self.root, "source", digest, {"artifact": b"content"})
        self.assertEqual(list(family.iterdir()), [family / digest])
        self.assertEqual(list((family / digest).iterdir()), [])

    def test_output_path_rejects_symlink_and_traversal(self):
        (self.root / "elsewhere").mkdir()
        (self.root / "artifact-packets").symlink_to("elsewhere", target_is_directory=True)
        digest = plan_sha256({})
        with self.assertRaises(ValueError):
            publish_packet(self.root, "source", digest, {"artifact": b"content"})
        with self.assertRaises(ValueError):
            publish_packet(self.root, "source", digest, {"../artifact": b"content"})
        self.assertEqual(list((self.root / "elsewhere").iterdir()), [])


class SourcePacketTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.mcp = MCPServer("synthetic")
        self.tool = register_source_packet(self.mcp, self.root)
        self.image = Image.new("P", (3, 2))
        self.image.putpalette([255, 0, 0, 0, 255, 0, 0, 0, 255])
        self.image.putdata([0, 1, 2, 1, 2, 0])
        self.image.info["transparency"] = bytes([0, 127, 255])
        self.image.save(self.root / "a.png")
        (self.root / "z.png").write_bytes((self.root / "a.png").read_bytes())
        (self.root / "vendor.txt").write_text("synthetic source")
        self.ref = self._ref("a.png", role="original", authority={"scope": "reference only"})
        self.obs = Observation(
            feature_id="detail", piece_id="piece", view="front", source_path="a.png",
            box=(1, 0, 3, 2), purpose="document detail", certainty="observed", limitations=["synthetic"],
        )

    def _ref(self, path, **kwargs):
        return SourceRef(path=path, sha256=sha256((self.root / path).read_bytes()), **kwargs)

    def _call(self, **kwargs):
        args = {
            "task_id": "sample", "originals": [self._ref("z.png"), self.ref],
            "piece_ids": ["piece"], "observations": [self.obs],
            "vendor_evidence": [self._ref("vendor.txt")],
        }
        return self.tool(**(args | kwargs))

    def test_plan_native_rgba_crop_inventory_and_read_only_write_gate(self):
        before = {path.name: path.read_bytes() for path in self.root.iterdir()}
        plan = self._call()
        self.assertEqual(plan["status"], "planned")
        self.assertEqual(before, {path.name: path.read_bytes() for path in self.root.iterdir()})
        self.assertEqual(self._call(originals=[self.ref, self._ref("z.png")]), plan)
        originals = plan["inputs"]["originals"]
        self.assertEqual([ref["path"] for ref in originals], ["a.png", "z.png"])
        self.assertEqual(originals[0]["authority"], {"scope": "reference only"})
        self.assertEqual(originals[0]["mode"], "P")
        self.assertTrue(originals[0]["palette"]["has_transparency"])
        self.assertEqual(plan["metrics"]["exact_duplicate_groups"], [
            {"sha256": self.ref.sha256, "paths": ["a.png", "z.png"]},
        ])
        self.assertEqual(self._call(execution="write", expected_plan_sha256="0" * 64)["status"], "blocked")
        self.assertEqual(before, {path.name: path.read_bytes() for path in self.root.iterdir()})

        result = self._call(execution="write", expected_plan_sha256=plan["plan_sha256"])
        self.assertEqual(result["status"], "written")
        self.assertEqual(self._call(execution="write", expected_plan_sha256=plan["plan_sha256"]), result)
        crop = result["artifacts"]["crops"][0]
        expected = self.image.convert("RGBA").crop(self.obs.box).tobytes()
        data = (self.root / crop["path"]).read_bytes()
        with Image.open(self.root / crop["path"]) as actual:
            self.assertEqual(actual.mode, "RGBA")
            self.assertEqual(actual.tobytes(), expected)
        self.assertEqual(crop["sha256"], sha256(data))
        self.assertEqual(crop["pixel_sha256"], sha256(expected))
        contact = result["artifacts"]["contact_sheet"]
        self.assertTrue(contact["derived_display"])
        self.assertEqual(contact["panels"][0]["crop_path"], crop["path"])
        self.assertEqual(json.loads((self.root / result["artifacts"]["evidence_path"]).read_bytes()), plan)
        for path, data in before.items():
            self.assertEqual((self.root / path).read_bytes(), data)

    def test_missing_support_bounds_stale_pin_and_private_fields(self):
        tests = [
            ({"observations": [self.obs.model_copy(update={"source_path": "missing.png"})]}, "source_path"),
            ({"observations": [self.obs.model_copy(update={"box": (1, 0, 4, 2)})]}, "native box"),
            ({"originals": [self.ref.model_copy(update={"sha256": "0" * 64})]}, "does not match"),
            ({"originals": [self.ref.model_copy(update={"path": "missing.png"})]}, "readable regular"),
            ({"originals": [self.ref.model_copy(update={"authority": {"token": "synthetic"}})]}, "credentials"),
            ({"observations": [self.obs.model_copy(update={"limitations": "/private/reference"})]}, "host paths"),
        ]
        for args, message in tests:
            with self.subTest(args=args):
                result = self._call(**args)
                self.assertEqual(result["status"], "blocked")
                self.assertIn(message, result["blockers"][0])
        self.assertFalse((self.root / "artifact-packets").exists())

    def test_unknown_without_support_and_exif_native_orientation(self):
        image = Image.new("RGB", (4, 2), "red")
        exif = Image.Exif()
        exif[274] = 6
        image.save(self.root / "jpeg.jpg", exif=exif)
        known = self.obs.model_copy(update={"source_path": "jpeg.jpg", "box": (2, 0, 4, 2)})
        unknown = self.obs.model_copy(update={"source_path": None, "box": None, "certainty": "unknown"})
        result = self._call(originals=[self._ref("jpeg.jpg")], observations=[known, unknown])
        self.assertEqual(result["status"], "planned")
        self.assertEqual(result["inputs"]["originals"][0]["size"], [4, 2])
        self.assertEqual(result["inputs"]["originals"][0]["exif"]["orientation"], 6)
        self.assertIsNone(result["observations"][1]["crop_path"])
        self.assertEqual(result["metrics"]["crop_count"], 1)

    async def test_mcp_registration_accepts_json_inputs(self):
        self.assertEqual([tool.name for tool in await self.mcp.list_tools()], ["artifact_source_packet"])

        async def run_inline(callback):
            return callback()

        with patch("anyio.to_thread.run_sync", side_effect=run_inline):
            reply = await self.mcp.call_tool("artifact_source_packet", {
                "task_id": "sample", "piece_ids": ["piece"],
                "originals": [self.ref.model_dump(exclude_none=True)],
                "observations": [self.obs.model_dump(mode="json")],
            })
        self.assertFalse(reply.is_error)
        self.assertEqual(reply.structured_content["status"], "planned")
