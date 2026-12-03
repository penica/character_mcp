"""Verify the documented requests and their evidence through the MCP HTTP client."""

import asyncio
from base64 import b64decode
from contextlib import asynccontextmanager, suppress
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from PIL import Image

from server import create_server
from test_comfy_generation import FakeComfy
from test_qwen_generation import QwenSocket

GUIDES = Path(__file__).resolve().parents[1] / "docs" / "mcp-guides"
TOOL_NAMES = {"align_reference", "build_edit_mask", "comfy_generate", "protected_edit", "review_images"}
EXAMPLE = re.compile(r"<!-- example: (\w+) (\w+) -->\s*```json\n(.*?)\n```", re.S)
REFERENCE = re.compile(r"^\$\{([\w.]+)\}$")
INK = (200, 110, 50)
BASE = (20, 30, 40)


def substitute(value, results):
    if isinstance(value, dict):
        return {key: substitute(item, results) for key, item in value.items()}
    if isinstance(value, list):
        return [substitute(item, results) for item in value]
    match = REFERENCE.fullmatch(value) if isinstance(value, str) else None
    if match:
        for part in match[1].split("."):
            results = results[int(part) if isinstance(results, list) else part]
        return results
    return value


async def poll_thread_callbacks():
    while True:
        await asyncio.sleep(0.02)


@asynccontextmanager
async def session(server):
    app = server.streamable_http_app(json_response=True, stateless_http=False)
    async with (
        asyncio.timeout(12),
        app.router.lifespan_context(app),
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app)) as client,
        streamable_http_client("http://127.0.0.1:8876/mcp", http_client=client) as (read, write),
        ClientSession(read, write) as mcp,
    ):
        callbacks = asyncio.create_task(poll_thread_callbacks())
        try:
            await mcp.initialize()
            yield mcp
        finally:
            callbacks.cancel()
            with suppress(asyncio.CancelledError):
                await callbacks


class ImageGuideTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        Image.new("RGB", (11, 9), BASE).save(self.root / "base.png")
        Image.new("RGB", (3, 2), INK).save(self.root / "donor.png")
        Image.new("RGBA", (7, 6), (*INK, 128)).save(self.root / "padded.png")
        Image.new("L", (7, 6), 128).save(self.root / "padded-opacity.png")
        self.examples = {}
        self.results = {}
        for tool_name in sorted(TOOL_NAMES):
            guide = GUIDES / f"{tool_name}.md"
            for name, tool, payload in EXAMPLE.findall(guide.read_text()):
                self.assertNotIn(name, self.examples)
                self.examples[name] = (tool, json.loads(payload))

    async def call(self, tool, args, image=False):
        result = await self.mcp.call_tool(tool, args)
        self.assertFalse(result.is_error, result.content)
        data = result.structured_content
        self.assertEqual(json.loads(result.content[0].text), data)
        self.assertEqual([block.type for block in result.content], ["text", "image"] if image else ["text"])
        if image:
            preview = result.content[1]
            self.assertEqual(preview.mime_type, "image/png")
            with Image.open(BytesIO(b64decode(preview.data))) as opened:
                self.assertEqual(opened.format, "PNG")
                opened.load()
        return data

    async def example(self, name, image=False, **overrides):
        tool, payload = self.examples[name]
        data = await self.call(tool, substitute({**payload, **overrides}, self.results), image=image)
        self.results[name] = data
        return data

    def pixels(self, path, digest=None):
        raw = (self.root / path).read_bytes()
        if digest is not None:
            self.assertEqual(sha256(raw).hexdigest(), digest)
        with Image.open(BytesIO(raw)) as opened:
            return opened.copy()

    def pin(self, path):
        return {"path": path, "sha256": sha256((self.root / path).read_bytes()).hexdigest()}

    def assert_canvas(self, image, mode, background, overrides):
        golden = Image.new(mode, (11, 9), background)
        for coordinate, pixel in overrides.items():
            golden.putpixel(coordinate, pixel)
        self.assertEqual(image.mode, golden.mode)
        self.assertEqual(image.size, golden.size)
        self.assertEqual(image.tobytes(), golden.tobytes())
        return golden

    async def test_examples_pixels_schemas_and_receipt(self):
        stub = FakeComfy()
        stub.uploads = []
        stub.upload_subfolder = ""
        stub.after_upload = None
        self.enterContext(patch("http.client.socket.create_connection", lambda *args: QwenSocket(stub)))
        async with session(create_server()) as unbound:
            self.assertCountEqual(
                [tool.name for tool in (await unbound.list_tools()).tools],
                ["get_context", "get_tool_guide"],
            )
        configured = create_server(self.root, comfy_url="http://127.0.0.1:1", enable_qwen_reference=True)
        async with session(configured) as self.mcp:
            inventory = {tool.name: tool for tool in (await self.mcp.list_tools()).tools}
            self.assertLessEqual(TOOL_NAMES, inventory.keys())
            for name in TOOL_NAMES:
                self.assertEqual(inventory[name].output_schema["type"], "object")
                self.assertIn("status", inventory[name].output_schema["required"])
                self.assertNotIn("result", inventory[name].output_schema["properties"])

            crop = [(x, y) for x in range(4, 7) for y in range(3, 5)]
            for name, pixel in [("landmark", (*INK, 255)), ("direct", (*INK, 255)), ("padded", (199, 111, 51, 64))]:
                aligned = await self.example(name)
                self.assert_canvas(self.pixels(aligned["output_path"], aligned["output_sha256"]),
                                   "RGBA", (0, 0, 0, 0), dict.fromkeys(crop, pixel))
            self.assertEqual(self.results["landmark"]["landmark_residuals"], [0, 0])
            self.assertEqual(self.results["direct"]["transform"], [[1, 0, 4], [0, 1, 3]])

            mask = await self.example("mask", image=True)
            permitted = [xy for xy in crop if xy[0] != 6]
            self.assert_canvas(self.pixels(mask["mask_path"], mask["mask_sha256"]),
                               "L", 0, dict.fromkeys(permitted, 255))
            self.assert_canvas(self.pixels(mask["exclusions_path"], mask["exclusions_sha256"]),
                               "L", 0, {(6, 3): 255, (6, 4): 255})
            self.assert_canvas(self.pixels(mask["opacity_path"], mask["opacity_sha256"]),
                               "L", 0, {(4, 3): 128, (4, 4): 128, (5, 3): 255})
            self.assertEqual(self.pin(mask["evidence_path"])["sha256"], mask["evidence_sha256"])

            preview = await self.example("preview", image=True)
            self.assertEqual(preview["donor_coverage"]["outside_permission"], {"pixels": 2, "bbox": [6, 3, 7, 5]})
            applied = await self.example("applied")
            self.assertEqual(applied["changed_pixels_outside"], 0)
            self.assert_canvas(self.pixels(applied["output_path"], applied["output_sha256"]), "RGB", BASE,
                               {(4, 3): (110, 70, 45), (4, 4): (110, 70, 45), (5, 3): INK})
            review = await self.example("review", image=True)
            self.assertEqual(review["verification"]["changed_pixels_inside"], 3)
            self.assertEqual(review["verification"]["changed_pixels_outside"], 0)
            self.assertEqual(review["artifacts"]["crops"][0]["box"], [4, 3, 7, 5])
            self.assertEqual(json.loads((self.root / review["artifacts"]["evidence_path"]).read_text()), review)

            await self.example("color_preview", image=True)
            color = await self.example("color_applied")
            golden = self.assert_canvas(self.pixels(color["output_path"], color["output_sha256"]),
                                        "RGB", BASE, dict.fromkeys(permitted, INK))
            golden.save(self.root / "golden.png")
            Image.new("RGBA", (11, 9), (*INK, 255)).save(self.root / "solid-patch.png")
            self.results.update(
                base_pin=self.pin("base.png"), patch_pin=self.pin("solid-patch.png"),
                mask_pin=self.pin(mask["mask_path"]), golden_pin=self.pin("golden.png"),
            )
            replay = await self.example("golden_replay")
            replay_written = await self.example(
                "golden_replay", execution="write", expected_plan_sha256=replay["plan_sha256"],
            )
            self.assertEqual(replay_written["status"], "written")
            self.assertEqual(self.pin(replay_written["artifacts"]["replay.png"])["sha256"], color["output_sha256"])
            self.assertEqual(replay["status"], "verified", replay)
            self.assertTrue(replay["metrics"]["file_match"])
            self.assertEqual(replay["metrics"]["pixel_sha256"], sha256(golden.tobytes()).hexdigest())
            self.assertEqual(replay["metrics"]["file_sha256"], color["output_sha256"])

            Image.new("RGBA", (11, 9), (*BASE, 75)).save(self.root / "rgba.png")
            rgba_preview = await self.example("preview", image=True, base_path="rgba.png",
                                              donor_path=self.results["padded"]["output_path"], opacity_path=None)
            rgba_edit = await self.example("applied", base_path="rgba.png",
                                           donor_path=self.results["padded"]["output_path"], opacity_path=None,
                                           review_id=rgba_preview["review_id"])
            self.assert_canvas(self.pixels(rgba_edit["output_path"], rgba_edit["output_sha256"]),
                               "RGBA", (*BASE, 75), dict.fromkeys(permitted, (65, 50, 43, 75)))

            solid = await self.example("solid")
            self.assertEqual(solid["status"], "submitted")
            stub.png = (self.root / "donor.png").read_bytes()
            self.finish_stub(stub, solid, "2")
            completed = await self.example("solid_status")
            self.assertEqual(completed["status"], "completed")
            self.assertEqual(await self.example("solid", width=3.0, height="2"), completed)
            output, = completed["outputs"]
            self.assertEqual(self.pin(output["path"]), output)
            self.assertEqual((self.root / output["path"]).read_bytes(), stub.png)
            self.results["solid_receipt"] = self.pin(completed["record_path"])
            receipt = await self.example("receipt")
            written = await self.example("receipt", execution="write", expected_plan_sha256=receipt["plan_sha256"])
            self.assertEqual(written["status"], "written")
            self.assertTrue((self.root / written["artifacts"]["evidence.json"]).is_file())
            self.assertEqual(receipt["metrics"]["local_check"], "verified")
            self.assertTrue(receipt["live_history"]["graph_match"])
            self.assertEqual(receipt["metrics"]["receipt_files"]["outputs"][0]["sha256"], output["sha256"])
            generated = await self.example("generated")
            self.assertEqual(generated["input_sha256"], output["sha256"])
            self.assertEqual(generated["output_sha256"], self.results["direct"]["output_sha256"])
            generated_preview = await self.example("preview", image=True, donor_path=generated["output_path"])
            generated_edit = await self.example("applied", donor_path=generated["output_path"],
                                                review_id=generated_preview["review_id"])
            self.assertEqual(generated_edit["output_sha256"], applied["output_sha256"])
            await self.example("review", image=True)

            qwen = await self.example("qwen")
            self.assertEqual(qwen["status"], "submitted")
            expected_inputs = [self.pin(path) for path in ("base.png", "donor.png", "padded.png")]
            self.assertEqual([{k: item[k] for k in ("path", "sha256")} for item in qwen["inputs"]], expected_inputs)
            self.assertEqual([item["role"] for item in qwen["inputs"]],
                             ["target_canvas", "primary_reference", "secondary_reference"])
            self.finish_stub(stub, qwen, "save")
            qwen_done = await self.call("comfy_generate", {"action": "status", "submission_key": qwen["submission_key"]})
            self.assertEqual(qwen_done["status"], "completed")
            self.assertEqual(qwen_done["outputs"], [self.pin(qwen_done["outputs"][0]["path"])])
            qwen_receipt = await self.example(
                "receipt", task_id="qwen-guide-receipt", receipt_ref=self.pin(qwen_done["record_path"]),
                expected_prompt_id=qwen_done["prompt_id"],
            )
            self.assertEqual(qwen_receipt["metrics"]["local_check"], "verified")
            self.assertTrue(qwen_receipt["live_history"]["graph_match"])
            self.assertEqual(len(stub.prompts), 2)
            self.assertEqual(len(stub.uploads), 3)

    async def test_optional_shapes_and_numeric_compatibility(self):
        async with session(create_server(self.root, comfy_url="http://127.0.0.1:1")) as self.mcp:
            inventory = {tool.name: tool for tool in (await self.mcp.list_tools()).tools}
            self.assertNotIn("qwen_reference", json.dumps(inventory["comfy_generate"].input_schema))
            direct = await self.example("direct", target_width=11.0, target_height="9", landmarks=None)
            self.assertEqual(direct["transform"], [[1, 0, 4], [0, 1, 3]])
            mask = await self.example("mask", image=True, exclusions=None, opacity_marks=None)
            self.assertNotIn("exclusions_path", mask)
            self.assertNotIn("opacity_path", mask)
            preview = await self.call("protected_edit", {
                "stage": "preview", "base_path": "base.png", "mask_path": mask["mask_path"],
                "donor_path": "base.png", "review_id": "ignored", "confirmed": True,
            }, image=True)
            self.assertEqual(preview["donor_coverage"], {
                "available": False, "threshold": 16, "reason": "opaque_donor_requires_feature_mask",
            })
            self.assertNotIn("output_path", preview)
            review = await self.call("review_images", {
                "base_path": "base.png", "result_path": "donor.png", "crop_boxes": [],
            }, image=True)
            self.assertEqual(review["verification"], {"available": False, "reason": "dimension_mismatch"})
            self.assertNotIn("mask", review["inputs"])
            self.assertEqual(review["artifacts"]["crops"], [])
            unknown = await self.call("comfy_generate", {
                "action": "status", "submission_key": "aaecb9db-197f-468a-8fe3-5592d83cc64b",
            })
            self.assertEqual(unknown["status"], "unknown")
            self.assertNotIn("outputs", unknown)

    @staticmethod
    def finish_stub(stub, job, node):
        filename = job["graph"][node]["inputs"]["filename_prefix"] + "_00001_.png"
        prompt_id = job["prompt_id"]
        stub.history = {prompt_id: {
            "status": {"status_str": "success", "completed": True},
            "prompt": [0, prompt_id, job["graph"]],
            "outputs": {node: {"images": [{"filename": filename, "type": "output", "subfolder": ""}]}},
        }}
