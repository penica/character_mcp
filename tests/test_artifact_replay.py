"""Synthetic regressions for masked commit replay and receipt verification."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mcp.server.mcpserver import MCPServer
from PIL import Image, PngImagePlugin

from artifact_replay import FileRef, register_verify_replay
from comfy_generation import workflow_graph


class ToolRegistry:
    def tool(self, **options):
        def register(function):
            self.call = function
            return function
        return register


class ArtifactReplayTest(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.registry = ToolRegistry()
        register_verify_replay(self.registry, self.root)

    def pin(self, name):
        return FileRef(path=name, sha256=sha256((self.root / name).read_bytes()).hexdigest())

    def save(self, name, image, **options):
        image.save(self.root / name, **options)
        return self.pin(name)

    def fixture(self):
        base = Image.new("RGB", (4, 3), (0, 0, 10))
        donor = Image.new("RGBA", base.size, (12, 0, 10, 0))
        donor.putpixel((2, 1), (0, 0, 10, 255))
        mask = Image.new("L", base.size)
        mask.putpixel((1, 1), 255)
        mask.putpixel((2, 1), 255)
        expected = base.copy()
        expected.putpixel((1, 1), (12, 0, 10))
        metadata = PngImagePlugin.PngInfo()
        metadata.add(b"sRGB", b"\x00")
        return {
            "task_id": "test-commit", "check_kind": "offline_fixture",
            "recipe_id": "masked_rgb_commit_v1", "frozen_from_row": 2, "srgb_intent": 0,
            "expected_permission_pixels": 2, "expected_changed_pixels": 1,
            "base_ref": self.save("base.png", base),
            "patch_ref": self.save("patch.png", donor),
            "mask_ref": self.save("permission.png", mask),
            "expected_ref": self.save("expected.png", expected, pnginfo=metadata),
        }

    def test_exact_rgb_replay_plan_and_sealed_write(self):
        args = self.fixture()
        before = sorted(self.root.iterdir())
        plan = self.registry.call(**args)
        self.assertEqual(plan["status"], "verified", plan)
        self.assertEqual(sorted(self.root.iterdir()), before)
        self.assertTrue(plan["metrics"]["file_match"])
        self.assertTrue(plan["metrics"]["pixel_match"])
        self.assertEqual(plan["metrics"]["changed_bounds"], [1, 1, 2, 2])
        self.assertEqual(plan["metrics"]["changed_pixels_outside"], 0)
        self.assertEqual(plan["metrics"]["frozen_changed_pixels"], 0)
        stale = self.registry.call(**args, execution="write", expected_plan_sha256="0" * 64)
        self.assertEqual(stale["status"], "blocked")
        self.assertEqual(sorted(self.root.iterdir()), before)

        write = self.registry.call(**args, execution="write", expected_plan_sha256=plan["plan_sha256"])
        self.assertEqual(write["status"], "written", write)
        output = self.root / write["artifacts"]["replay.png"]
        self.assertEqual(output.read_bytes(), (self.root / "expected.png").read_bytes())
        evidence = json.loads((self.root / write["artifacts"]["evidence.json"]).read_bytes())
        self.assertEqual(evidence, plan)
        self.assertEqual(
            self.registry.call(**args, execution="write", expected_plan_sha256=plan["plan_sha256"]), write,
        )
        output.write_bytes(b"corrupt")
        retry = self.registry.call(**args, execution="write", expected_plan_sha256=plan["plan_sha256"])
        self.assertEqual(retry["status"], "blocked")
        self.assertEqual(output.read_bytes(), b"corrupt")

    def test_pixel_match_does_not_override_byte_mismatch(self):
        args = self.fixture()
        args["srgb_intent"] = None
        plan = self.registry.call(**args)
        self.assertEqual(plan["status"], "blocked")
        self.assertTrue(plan["metrics"]["pixel_match"])
        self.assertFalse(plan["metrics"]["file_match"])
        write = self.registry.call(**args, execution="write", expected_plan_sha256=plan["plan_sha256"])
        self.assertEqual(write["artifacts"], {})
        self.assertFalse((self.root / "artifact-packets").exists())

    def test_fixture_guards(self):
        args = self.fixture()
        bad_masks = [
            self.save("gray.png", Image.new("L", (4, 3), 127)),
            self.save("rgb.png", Image.new("RGB", (4, 3))),
            self.save("small.png", Image.new("L", (2, 3))),
            FileRef(path="../permission.png", sha256=args["mask_ref"].sha256),
            FileRef(path="permission.png", sha256="f" * 64),
        ]
        (self.root / "symlink.png").symlink_to("permission.png")
        bad_masks.append(self.pin("symlink.png"))
        for mask_ref in bad_masks:
            with self.subTest(path=mask_ref.path):
                result = self.registry.call(**{**args, "mask_ref": mask_ref})
                self.assertEqual(result["status"], "blocked")

        result = self.registry.call(**{**args, "frozen_from_row": 1, "expected_changed_pixels": 0})
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["metrics"]["frozen_changed_pixels"], 1)
        self.assertEqual(len(result["blockers"]), 2)

    def receipt(self):
        image = self.save("retained.png", Image.new("RGB", (4, 3)))
        source = self.save("source.png", Image.new("P", (4, 3)), bits=1)
        graph = workflow_graph("synthetic", 4, 3, "#000000")
        receipt = {
            "status": "completed", "prompt_id": "prompt-1", "graph": graph,
            "inputs": [{**source.model_dump(), "slot": 1, "upload_name": "unused.png"}],
            "outputs": [image.model_dump()], "settings": {"private_note": "/private/host/path"},
        }
        (self.root / "job.json").write_text(json.dumps(receipt), encoding="utf-8")
        args = {"task_id": "test-receipt", "check_kind": "live_receipt",
                "expected_prompt_id": "prompt-1", "receipt_ref": self.pin("job.json")}
        return args, receipt

    def test_local_receipt_pins_and_skipped_history(self):
        args, _ = self.receipt()
        plan = self.registry.call(**args, check_history=True)
        self.assertEqual(plan["status"], "verified", plan)
        self.assertEqual(plan["metrics"]["local_check"], "verified")
        self.assertEqual(plan["live_history"], {"status": "unchecked"})
        self.assertNotIn("/private/host/path", json.dumps(plan))
        wrong_id = self.registry.call(**{**args, "expected_prompt_id": "wrong-id"})
        self.assertEqual(wrong_id["metrics"]["local_check"], "failed")
        for path in ("source.png", "retained.png"):
            with self.subTest(path=path):
                file = self.root / path
                original = file.read_bytes()
                file.write_bytes(b"wrong")
                plan = self.registry.call(**args)
                self.assertEqual(plan["status"], "blocked")
                self.assertEqual(plan["metrics"]["local_check"], "failed")
                file.write_bytes(original)

    @patch("comfy_generation.HTTPConnection")
    def test_live_history_uses_only_get_and_reports_missing(self, connection_type):
        args, receipt = self.receipt()
        register_verify_replay(self.registry, self.root, "http://127.0.0.1:8188")
        connection = connection_type.return_value
        response = connection.getresponse.return_value.__enter__.return_value
        response.status = 200
        response.read.return_value = json.dumps({
            "prompt-1": {"prompt": [1, "prompt-1", receipt["graph"]]},
        }).encode()
        skipped = self.registry.call(**args)
        connection.request.assert_not_called()
        result = self.registry.call(**args, check_history=True)
        connection.request.assert_called_once_with("GET", "/history/prompt-1")
        self.assertEqual(result["live_history"]["status"], "found")
        self.assertTrue(result["live_history"]["graph_match"])
        self.assertEqual(result["plan_sha256"], skipped["plan_sha256"])
        response.read.return_value = b"{}"
        result = self.registry.call(**args, check_history=True)
        self.assertEqual(result["live_history"], {"status": "missing"})
        self.assertEqual(result["metrics"]["local_check"], "verified")
        response.read.return_value = json.dumps({
            "prompt-1": {"prompt": [1, "prompt-1", {"different": {}}]},
        }).encode()
        result = self.registry.call(**args, check_history=True)
        self.assertFalse(result["live_history"]["graph_match"])
        self.assertEqual(result["metrics"]["local_check"], "verified")
        connection.request.reset_mock()
        (self.root / "retained.png").unlink()
        result = self.registry.call(**args, check_history=True)
        self.assertEqual(result["status"], "blocked")
        connection.request.assert_not_called()


class RegistrationTest(unittest.IsolatedAsyncioTestCase):
    async def test_mcp_registration_and_structured_result(self):
        with TemporaryDirectory() as root:
            server = MCPServer("test")
            register_verify_replay(server, root)
            self.assertEqual([tool.name for tool in await server.list_tools()], ["artifact_verify_replay"])

            async def run_inline(function):
                return function()

            with patch("anyio.to_thread.run_sync", run_inline):
                response = await server.call_tool("artifact_verify_replay", {
                    "task_id": "test-registration", "check_kind": "offline_fixture",
                    "recipe_id": "masked_rgb_commit_v1",
                })
            self.assertEqual(response.structured_content["status"], "blocked")
            self.assertTrue(response.structured_content["blockers"])


if __name__ == "__main__":
    unittest.main()
