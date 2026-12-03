import asyncio
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

import test_streamable_http as streamable_http
from test_flux_text_to_image import png_bytes, simulated_backend


class GenerationVariationTests(unittest.IsolatedAsyncioTestCase):
    session = streamable_http.StreamableHTTPTest.session
    server_url = streamable_http.StreamableHTTPTest.server_url
    wait_for_listener = streamable_http.StreamableHTTPTest.wait_for_listener

    async def call(self, client, request):
        result = await client.call_tool("generate_variations", {"request": request})
        self.assertFalse(result.is_error, result.content)
        return result.structured_content

    def assert_pin(self, root, ref):
        raw = (Path(root) / ref["path"]).read_bytes()
        self.assertEqual(ref["sha256"], sha256(raw).hexdigest())
        return raw

    async def test_supported_recipe_and_bounds(self):
        with TemporaryDirectory() as root, simulated_backend() as (backend, url):
            args = ("--edit-root", root, "--comfy-url", url)
            status = {"action": "status", "group_key": str(uuid4())}
            submit = {**status, "action": "submit", "prompt": "Synthetic cube", "count": 2}
            async with self.session(*args) as client:
                self.assertNotIn("generate_variations", {tool.name for tool in (await client.list_tools()).tools})
            async with self.session(*args, "--enable-text-to-image") as client:
                self.assertEqual((await self.call(client, status))["status"], "unknown")
                tools = {tool.name: tool for tool in (await client.list_tools()).tools}
                self.assertEqual(set(tools), streamable_http.ROOT_TOOLS | {"comfy_generate", "generate_variations"})
                guide = await client.call_tool("get_tool_guide", {"tool_name": "generate_variations"})
                self.assertFalse(guide.is_error, guide.content)
                self.assertIn("flux2_klein_9b_v1", guide.structured_content["markdown"])
                for request in (
                    {**status, "seed": 0}, {**submit, "workflow_id": "qwen_reference"},
                    {**submit, "count": 0}, {**submit, "count": 5}, {**submit, "count": True},
                    {**submit, "seed": 2**64 - 1}, {**submit, "seed": -1},
                    {**submit, "width": 256.0}, {**submit, "height": 255}, {**submit, "steps": 21},
                    {**submit, "group_key": "../job"}, {**submit, "prompt": "  "},
                    {**submit, "graph": {}}, {**submit, "output_path": "out.png"},
                ):
                    with self.subTest(request=request):
                        response = await client.call_tool("generate_variations", {"request": request})
                        self.assertTrue(response.is_error, response)
            self.assertEqual(list(Path(root).iterdir()), [])
            self.assertEqual(backend.requests, [])

    async def test_concurrent_submit_restart_partial_failure_and_receipt_reuse(self):
        with TemporaryDirectory() as root, simulated_backend() as (backend, url):
            args = ("--edit-root", root, "--comfy-url", url, "--enable-text-to-image")
            status = {"action": "status", "group_key": str(uuid4())}
            submit = {**status, "action": "submit", "prompt": "Synthetic cube", "count": 3, "seed": 2**64 - 3}
            backend.queue["queue_running"] = [["busy"]]
            async with self.session(*args) as client:
                busy = await self.call(client, submit)
                self.assertEqual([x["status"] for x in busy["variations"]], ["busy", "waiting", "waiting"])
                self.assertEqual(backend.prompts, [])
            backend.queue["queue_running"] = []
            backend.lose_prompt_response = True
            async with self.session(*args) as one, self.session(*args) as two:
                first, second = await asyncio.gather(self.call(one, submit), self.call(two, submit))
                self.assertEqual(first, second)
                self.assertEqual([x["status"] for x in first["variations"]], ["ambiguous", "waiting", "waiting"])
            self.assertEqual(len(backend.prompts), 1)
            raw = self.assert_pin(root, first["group_ref"])
            self.assertEqual(first["group_ref"], busy["group_ref"])
            self.assertEqual(json.loads(raw)["request"]["settings"], {
                "workflow_id": "text_to_image", "prompt": submit["prompt"],
                "width": 512, "height": 512, "steps": 12, "seed": submit["seed"],
            })

            async with self.session(*args) as client:
                before = list(backend.requests)
                rejected = await self.call(client, {**submit, "steps": 13})
                self.assertEqual(rejected["status"], "conflict")
                self.assertIn("original settings", rejected["recovery"])
                self.assertEqual(backend.requests, before)
                self.assertEqual(await self.call(client, status), first)
                equivalent = {**submit, "group_key": submit["group_key"].upper(), "width": 512, "steps": 12}
                self.assertEqual(await self.call(client, equivalent), first)
                self.assertEqual(len(backend.prompts), 1)

                self.finish(backend, backend.prompts[0])
                polled = await self.call(client, status)
                self.assertEqual([x["status"] for x in polled["variations"]], ["completed", "waiting", "waiting"])
                self.assertEqual(len(backend.prompts), 1)
                backend.lose_prompt_response = False
                backend.reject_prompt = True
                partial = await self.call(client, submit)
                self.assertEqual([x["status"] for x in partial["variations"]], ["completed", "failed", "waiting"])
                backend.reject_prompt = False
                last = await self.call(client, submit)
                self.assertEqual([x["status"] for x in last["variations"]], ["completed", "failed", "submitted"])
                pending = await self.call(client, submit)
                self.assertEqual([x["status"] for x in pending["variations"]], ["completed", "failed", "submitted"])
                self.assertEqual(pending["variations"][-1]["job"]["prompt_id"],
                                 last["variations"][-1]["job"]["prompt_id"])
            self.assertEqual(len(backend.prompts), 3)
            self.assertEqual([x["prompt"]["75:73"]["inputs"]["noise_seed"] for x in backend.prompts],
                             list(range(2**64 - 3, 2**64)))
            self.finish(backend, backend.prompts[-1])
            async with self.session(*args) as client:
                done = await self.call(client, status)
                self.assertEqual(done["status"], "partial_failure")
                self.assertEqual(await self.call(client, submit), done)
                self.assertEqual(len(backend.prompts), 3)
                for child in done["variations"]:
                    old = first["variations"][child["index"]]
                    self.assertEqual(child["submission_key"], old["submission_key"])
                    ordinary = await client.call_tool("comfy_generate", {
                        "action": "status", "submission_key": child["submission_key"],
                    })
                    self.assertFalse(ordinary.is_error, ordinary.content)
                    self.assertEqual(ordinary.structured_content, child["job"])
                    if child["status"] == "completed":
                        self.assertEqual(json.loads(self.assert_pin(root, child["record_ref"])), child["job"])
                        self.assertEqual(self.assert_pin(root, child["job"]["outputs"][0]), backend.png)
                        replay = await client.call_tool("artifact_verify_replay", {
                            "task_id": f"variation-{child['index']}", "check_kind": "live_receipt",
                            "receipt_ref": child["record_ref"], "expected_prompt_id": child["job"]["prompt_id"],
                        })
                        self.assertFalse(replay.is_error, replay.content)
                        self.assertEqual(replay.structured_content["metrics"]["local_check"], "verified")

    @staticmethod
    def finish(backend, payload):
        graph, prompt_id = payload["prompt"], payload["prompt_id"]
        filename = graph["9"]["inputs"]["filename_prefix"] + "_00001_.png"
        backend.png = png_bytes(512, 512)
        backend.history[prompt_id] = {
            "status": {"status_str": "success", "completed": True},
            "prompt": [0, prompt_id, graph, {}, ["9"]],
            "outputs": {"9": {"images": [{"filename": filename, "type": "output", "subfolder": ""}]}},
        }
