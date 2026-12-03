import asyncio
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mcp.server.mcpserver import MCPServer
from PIL import Image

from artifact_stage import PromptBinding, StageRef, StageSlot, StageTransform, register_stage_packet
from protected_edit import ActionableToolError


class ToolCapture:
    def tool(self):
        def register(function):
            self.call = function
            return function

        return register


class ArtifactStageTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        tools = ToolCapture()
        register_stage_packet(tools, self.root)
        self.call = tools.call

        self.image_paths = ["canvas/shared.png", "reference/shared.png"]
        for path in self.image_paths:
            (self.root / path).parent.mkdir()
        image = Image.new("P", (2, 1))
        image.putpalette([255, 0, 0, 0, 255, 0])
        image.putdata([0, 1])
        image.save(self.root / self.image_paths[0], bits=1, transparency=0)
        Image.new("RGB", (2, 1), "navy").save(self.root / self.image_paths[1])

        self.prompt = "Café\r\nsecond line\n\n"
        self.graph = {
            "1": {"class_type": "LoadImage", "inputs": {"image": "canvas.png"}},
            "2": {"class_type": "LoadImage", "inputs": {"image": "ref.png"}},
            "3": {
                "class_type": "Condition",
                "inputs": {"text": "placeholder", "image": ["1", 0], "other": ["2", 0]},
                "_meta": {"title": "Condition"},
            },
        }
        self.options = {
            "task_id": "test-stage",
            "expected_roles": ["target_canvas", "reference"],
            "slots": [
                StageSlot(slot=index, role=role, expected_format="PNG", ref=self.ref(path),
                          node_id=str(index), input_key="image")
                for index, (role, path) in enumerate(
                    zip(["target_canvas", "reference"], self.image_paths, strict=True), 1
                )
            ],
            "prompt_ref": self.write_ref("prompt.txt", self.prompt.encode()),
            "workflow_ref": self.write_graph(),
            "prompt_binding": PromptBinding(node_id="3", input_key="text"),
        }

    def ref(self, path):
        return StageRef(path=path, sha256=sha256((self.root / path).read_bytes()).hexdigest())

    def write_ref(self, path, contents):
        (self.root / path).write_bytes(contents)
        return self.ref(path)

    def write_graph(self):
        return self.write_ref("api.json", json.dumps(self.graph).encode())

    def stage(self, **overrides):
        return self.call(**{**self.options, **overrides})

    def assert_no_packets(self):
        self.assertFalse((self.root / "artifact-packets").exists())

    def test_registered_tool_accepts_json_arguments(self):
        async def run_inline(callback):
            return callback()

        async def call_registered():
            mcp = MCPServer("Stage tests")
            register_stage_packet(mcp, self.root)
            self.assertEqual([tool.name for tool in await mcp.list_tools()], ["artifact_stage_packet"])
            arguments = {
                **self.options,
                "slots": [slot.model_dump(mode="json") for slot in self.options["slots"]],
            }
            for name in ("workflow_ref", "prompt_ref", "prompt_binding"):
                arguments[name] = self.options[name].model_dump(mode="json")
            with patch("anyio.to_thread.run_sync", side_effect=run_inline):
                reply = await mcp.call_tool("artifact_stage_packet", arguments)
            self.assertFalse(reply.is_error)
            self.assertEqual(reply.structured_content, self.stage())

        asyncio.run(call_registered())
        self.assert_no_packets()

    def test_dry_run_and_verified_bytes_with_indexed_transparency(self):
        options = {
            "mask_polarity": "positive_permission",
            "transforms": [StageTransform(slot=1, crop=(1, 2, 3, 5), scale=(1, 1), pad=(0, 1, 2, 3))],
            "runtime_pins": {"comfyui": "1.2.3"},
        }
        before = {path: path.read_bytes() for path in self.root.rglob("*") if path.is_file()}
        plan = self.stage(**options)
        self.assertEqual(plan["status"], "planned")
        self.assertEqual(plan["inputs"]["workflow_ref"]["sha256"], self.options["workflow_ref"].sha256)
        self.assertEqual(plan["inputs"]["mask_polarity"], "positive_permission")
        self.assertEqual(plan["inputs"]["transforms"][0]["crop"], [1, 2, 3, 5])
        self.assertEqual(plan["inputs"]["runtime_pins"], {"comfyui": "1.2.3"})
        self.assertEqual(plan["metrics"]["slot_count"], 2)
        self.assertEqual(plan["warnings"], [])
        self.assertEqual(plan["blockers"], [])
        self.assert_no_packets()
        self.assertEqual(before, {path: path.read_bytes() for path in before})

        write = self.stage(execution="write", expected_plan_sha256=plan["plan_sha256"], **options)
        self.assertEqual(write["status"], "verified")
        self.assertEqual(write["artifacts"], plan["artifacts"])
        packet = self.root / write["packet_path"]
        receipts = {item["path"]: item for item in write["receipts"]}
        for index, source in enumerate(self.image_paths, 1):
            path = f"slots/{index}/shared.png"
            self.assertEqual((packet / path).read_bytes(), before[self.root / source])
            self.assertTrue(receipts[f"{write['packet_path']}/{path}"]["byte_exact"])

        first = receipts[f"{write['packet_path']}/slots/1/shared.png"]
        self.assertEqual((first["mode"], first["pixel_mode"]), ("P", "RGBA"))
        expected_pixels = bytes((255, 0, 0, 0, 0, 255, 0, 255))
        self.assertEqual(first["pixel_sha256"], sha256(expected_pixels).hexdigest())
        self.assertEqual((packet / "prompt.txt").read_bytes(), self.prompt.encode())
        staged_graph = json.loads((packet / "workflow.json").read_bytes())
        self.assertEqual(staged_graph["1"]["inputs"]["image"], "slots/1/shared.png")
        self.assertEqual(staged_graph["2"]["inputs"]["image"], "slots/2/shared.png")
        self.assertEqual(staged_graph["3"]["inputs"]["text"], self.prompt)
        self.assertEqual(staged_graph["3"]["inputs"]["image"], ["1", 0])
        for receipt in receipts.values():
            self.assertEqual(receipt["sha256"], sha256((self.root / receipt["path"]).read_bytes()).hexdigest())
        self.assertEqual(before, {path: path.read_bytes() for path in before})

        retry = self.stage(execution="write", expected_plan_sha256=plan["plan_sha256"], **options)
        self.assertEqual(retry, write)
        (packet / "prompt.txt").write_bytes(b"tampered\n")
        with self.assertRaisesRegex(ActionableToolError, "conflicts"):
            self.stage(execution="write", expected_plan_sha256=plan["plan_sha256"], **options)

    def test_rejects_reversed_order_and_noncontiguous_slots(self):
        with self.assertRaisesRegex(ActionableToolError, "roles"):
            self.stage(expected_roles=["reference", "target_canvas"])
        with self.assertRaisesRegex(ActionableToolError, "contiguous"):
            self.stage(slots=list(reversed(self.options["slots"])))
        self.assert_no_packets()

    def test_rejects_missing_nonstring_and_duplicate_bindings(self):
        for binding, message in (
            (PromptBinding(node_id="4", input_key="text"), "existing string"),
            (PromptBinding(node_id="3", input_key="image"), "existing string"),
            (PromptBinding(node_id="1", input_key="image"), "distinct"),
        ):
            with self.subTest(binding=binding), self.assertRaisesRegex(ActionableToolError, message):
                self.stage(prompt_binding=binding)
        self.assert_no_packets()

    def test_rejects_wrong_image_format_and_invalid_prompt(self):
        bad_slot = self.options["slots"][0].model_copy(update={"expected_format": "JPEG"})
        with self.assertRaisesRegex(ActionableToolError, "declared image format"):
            self.stage(slots=[bad_slot, self.options["slots"][1]])
        with self.assertRaisesRegex(ActionableToolError, "UTF-8 prompt"):
            self.stage(prompt_ref=self.write_ref("prompt.txt", b"\xff"))
        self.assert_no_packets()

    def test_rejects_stale_write_even_if_updated_input_is_repinned(self):
        plan = self.stage()
        new_prompt = self.write_ref("prompt.txt", b"updated\n")
        with self.assertRaisesRegex(ActionableToolError, "SHA-256"):
            self.stage(execution="write", expected_plan_sha256=plan["plan_sha256"])
        with self.assertRaisesRegex(ActionableToolError, "matching expected_plan_sha256"):
            self.stage(
                execution="write", expected_plan_sha256=plan["plan_sha256"], prompt_ref=new_prompt
            )
        self.assert_no_packets()

    def test_rejects_secret_metadata_and_absolute_host_paths(self):
        for metadata in (
            {"api_key": "do-not-echo"},
            {"title": "Bearer do-not-echo"},
            {"title": "/private/do-not-echo"},
            {"other": "do-not-echo"},
        ):
            self.graph["3"]["_meta"] = metadata
            with self.subTest(metadata=metadata), self.assertRaises(ActionableToolError) as failure:
                self.stage(workflow_ref=self.write_graph())
            self.assertNotIn("do-not-echo", str(failure.exception))
        self.assert_no_packets()

    def test_rejects_symlink_and_path_escape(self):
        (self.root / "linked.png").symlink_to(self.image_paths[0])
        first, second = self.options["slots"]
        for path in ("linked.png", "../outside.png", str(self.root / self.image_paths[0])):
            ref = StageRef(path=path, sha256=first.ref.sha256)
            with self.subTest(path=path), self.assertRaises(ActionableToolError):
                self.stage(slots=[first.model_copy(update={"ref": ref}), second])
        self.assert_no_packets()
