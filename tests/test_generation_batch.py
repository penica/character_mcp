import asyncio
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from generation_batch import POLL_INTERVAL
import test_streamable_http as streamable_http
from test_flux_text_to_image import png_bytes, simulated_backend
import test_generation_variations as variations


class GenerationBatchTests(unittest.IsolatedAsyncioTestCase):
    session = streamable_http.StreamableHTTPTest.session
    server_url = streamable_http.StreamableHTTPTest.server_url
    wait_for_listener = streamable_http.StreamableHTTPTest.wait_for_listener
    finish = staticmethod(variations.GenerationVariationTests.finish)

    async def call(self, client, key, action, *, error=None, **options):
        result = await client.call_tool(
            "generation_batch", {"request": {"batch_key": key, "action": action, **options}},
        )
        self.assertEqual(bool(result.is_error), error is not None, result.content)
        if error is not None:
            self.assertIn(error, result.content[0].text)
        return result.structured_content

    def assert_pin(self, directory, ref):
        raw = (Path(directory) / ref["path"]).read_bytes()
        self.assertEqual(sha256(raw).hexdigest(), ref["sha256"])
        return raw

    @staticmethod
    def states(result):
        return [member["status"] for member in result["members"]]

    @staticmethod
    def select_failure(result, index):
        member = result["members"][index]
        return {
            "member_id": member["member_id"],
            "failed_submission_key": member["attempts"][-1]["submission_key"],
        }

    @staticmethod
    def recipe(seed):
        return {"workflow_id": "text_to_image", "prompt": "Synthetic blue cube", "seed": seed}

    async def wait_for(self, condition):
        async with asyncio.timeout(8):
            while not condition():
                await asyncio.sleep(0.05)

    async def test_authorized_scheduler_survives_disconnect_pause_and_process_restart(self):
        with TemporaryDirectory() as root, simulated_backend() as (backend, url):
            args = ("--edit-root", root, "--comfy-url", url, "--enable-text-to-image", "--enable-generation-batches")
            key = str(uuid4())
            async with self.server_url(*args) as endpoint:
                async with streamable_http_client(endpoint) as (read, write), ClientSession(read, write) as client:
                    await client.initialize()
                    plan = await self.call(client, key, "plan", members=[self.recipe(seed) for seed in range(5)])
                    pin = {"plan_sha256": plan["plan_sha256"]}
                    await self.call(client, str(uuid4()), "plan", members=[self.recipe(99)])
                    legacy = await self.call(client, str(uuid4()), "plan", members=[self.recipe(98)])
                    legacy_path = Path(root) / legacy["state_ref"]["path"]
                    legacy_manifest = json.loads(legacy_path.read_bytes())
                    legacy_manifest.pop("admission_authorized")
                    legacy_path.write_text(json.dumps(legacy_manifest))
                    await asyncio.sleep(2 * POLL_INTERVAL)
                    self.assertEqual(backend.requests, [])
                    first = await self.call(client, key, "submit", **pin)
                    self.assertEqual(self.states(first), ["submitted"] + ["waiting"] * 4)

                # Drive only the fake backend. No MCP connection remains open.
                self.finish(backend, backend.prompts[0])
                await self.wait_for(lambda: len(backend.prompts) >= 2)
                self.finish(backend, backend.prompts[1])
                await self.wait_for(lambda: len(backend.prompts) >= 3)
                self.assertEqual(len(backend.prompts), 3)
                third_job = next(
                    Path(root) / f"character-mcp-comfy-{member['attempts'][0]['submission_key']}" / "job.json"
                    for member in first["members"] if member["settings"]["seed"] == 2
                )
                async with streamable_http_client(endpoint) as (read, write), ClientSession(read, write) as client:
                    await client.initialize()
                    paused = await self.call(client, key, "pause")
                    self.assertEqual(self.states(paused), ["completed", "completed", "submitted", "waiting", "waiting"])
                self.finish(backend, backend.prompts[2])
                await self.wait_for(lambda: json.loads(third_job.read_bytes())["status"] == "completed")
                await asyncio.sleep(2 * POLL_INTERVAL)
                self.assertEqual(len(backend.prompts), 3)

                async with streamable_http_client(endpoint) as (read, write), ClientSession(read, write) as client:
                    await client.initialize()
                    resumed = await self.call(client, key, "resume", **pin)
                    self.assertEqual(self.states(resumed), ["completed"] * 3 + ["submitted", "waiting"])

            # Start a fresh process with a journaled prompt still running and a waiting member.
            async with self.server_url(*args) as endpoint:
                fourth_id = backend.prompts[3]["prompt_id"]
                calls_before_restart = backend.history_reads.count(fourth_id)
                await self.wait_for(lambda: backend.history_reads.count(fourth_id) > calls_before_restart)
                self.assertEqual(len(backend.prompts), 4)
                self.finish(backend, backend.prompts[3])
                await self.wait_for(lambda: len(backend.prompts) >= 5)
                self.finish(backend, backend.prompts[4])
                fifth_key = first["members"][4]["attempts"][0]["submission_key"]
                fifth_job = Path(root) / f"character-mcp-comfy-{fifth_key}" / "job.json"
                await self.wait_for(lambda: fifth_job.exists() and
                                    json.loads(fifth_job.read_bytes())["status"] == "completed")
                async with streamable_http_client(endpoint) as (read, write), ClientSession(read, write) as client:
                    await client.initialize()
                    settled = await self.call(client, key, "inspect")
                ids = [prompt["prompt_id"] for prompt in backend.prompts]
                self.assertEqual(len(ids), 5)
                self.assertEqual(len(set(ids)), 5)
                self.assertEqual(self.states(settled), ["completed"] * 5)
                self.assertEqual(ids, [member["attempts"][0]["prompt_id"] for member in settled["members"]])

    async def test_concurrent_lost_ack_restart_exact_queue_and_history_reconciliation(self):
        with TemporaryDirectory() as root, simulated_backend() as (backend, url):
            args = ("--edit-root", root, "--comfy-url", url, "--enable-text-to-image", "--enable-generation-batches")
            key = str(uuid4())
            async with self.session(*args) as one, self.session(*args) as two:
                tools = {tool.name: tool for tool in (await one.list_tools()).tools}
                self.assertEqual(set(tools), streamable_http.ROOT_TOOLS | {
                    "comfy_generate", "generate_variations", "generation_batch",
                })
                schema = tools["generation_batch"].input_schema["properties"]["request"]
                self.assertIn("retry_failed", schema["discriminator"]["mapping"])
                guide = await one.call_tool("get_tool_guide", {"tool_name": "generation_batch"})
                self.assertFalse(guide.is_error, guide.content)
                context = await one.call_tool("get_context", {"detail": "full"})
                self.assertIn("generation_batch", context.structured_content["guide_calls"])
                self.assertEqual(context.structured_content["capabilities"]["generation_batch"]["workflows"],
                                 ["text_to_image"])
                self.assertEqual((await self.call(one, key, "inspect"))["status"], "unknown")
                plan = await self.call(one, key, "plan", members=[self.recipe(0), self.recipe(1), self.recipe(2)])
                self.assertEqual(plan["status"], "planned")
                self.assertEqual(backend.requests, [])
                pin = {"plan_sha256": plan["plan_sha256"]}
                manifest = json.loads(self.assert_pin(root, plan["state_ref"]))
                self.assertEqual(manifest["plan"]["members"][0]["settings"]["width"], 512)
                await self.call(one, key, "submit", plan_sha256="0" * 64, error="exact batch plan")
                backend.lose_prompt_response = True
                first, second = await asyncio.gather(
                    self.call(one, key, "submit", **pin), self.call(two, key, "submit", **pin),
                )
                self.assertEqual(first, second)
                self.assertEqual(self.states(first), ["ambiguous", "waiting", "waiting"])
                self.assertEqual(len(backend.prompts), 1)
                job = first["members"][0]["attempts"][0]
                self.assertEqual(job["prompt_id"], backend.prompts[0]["prompt_id"])

            backend.lose_prompt_response = False
            accepted = backend.prompts[0]
            async with self.session(*args) as client:
                # A matching UUID with a different graph is insufficient to confirm acceptance.
                backend.queue["queue_pending"] = [[0, accepted["prompt_id"], {}]]
                wrong = await self.call(client, key, "inspect")
                self.assertEqual(self.states(wrong), ["ambiguous", "waiting", "waiting"])
                backend.queue["queue_pending"] = [[0, accepted["prompt_id"], accepted["prompt"]]]
                matched = await self.call(client, key, "inspect")
                self.assertEqual(self.states(matched), ["submitted", "waiting", "waiting"])
                self.assertEqual(matched["members"][0]["attempts"][0]["submission_key"], job["submission_key"])
                await self.call(client, key, "pause")
                paused = await self.call(client, key, "submit", **pin)
                self.assertEqual(paused["status"], "paused")
                self.assertEqual(len(backend.prompts), 1)
            async with self.session(*args) as client:
                backend.queue["queue_pending"] = []
                self.finish(backend, accepted)
                paused = await self.call(client, key, "submit", **pin)
                self.assertEqual(self.states(paused), ["completed", "waiting", "waiting"])
                self.assertEqual(len(backend.prompts), 1)
                advanced = await self.call(client, key, "resume", **pin)
                self.assertEqual(self.states(advanced), ["completed", "submitted", "waiting"])
                self.assertEqual(len(backend.prompts), 2)
                requests = list(backend.requests)
                cancelled = await self.call(client, key, "cancel_pending")
                self.assertEqual(self.states(cancelled), ["completed", "submitted", "cancelled"])
                self.assertEqual(requests, backend.requests)
                self.finish(backend, backend.prompts[1])

            async with self.session(*args) as client:
                result = await self.call(client, key, "submit", **pin)
                self.assertEqual(self.states(result), ["completed", "completed", "cancelled"])
                self.assertEqual(len(backend.prompts), 2)
                requests = list(backend.requests)
                exported = await self.call(client, key, "export")
                self.assertEqual(await self.call(client, key, "export"), exported)
                self.assertEqual(requests, backend.requests)
                index = json.loads(self.assert_pin(root, exported["export_ref"]))
                packet = (Path(root) / exported["export_ref"]["path"]).parent
                for member in index[:2]:
                    attempt = member["attempts"][0]
                    self.assert_pin(packet, attempt["record_ref"])
                    self.assertEqual(self.assert_pin(packet, attempt["outputs"][0]), backend.png)
                output = index[0]["attempts"][0]["outputs"][0]
                (Path(root) / output["path"]).write_bytes(b"edited")
                await self.call(client, key, "export", error="SHA-256")

    async def test_retry_through_disconnect_only_for_current_definitive_failure(self):
        with TemporaryDirectory() as root, simulated_backend() as (backend, url):
            args = ("--edit-root", root, "--comfy-url", url, "--enable-text-to-image", "--enable-generation-batches")
            key = str(uuid4())
            async with self.session(*args) as client:
                plan = await self.call(client, key, "plan", members=[self.recipe(9), self.recipe(10), self.recipe(11)])
                pin = {"plan_sha256": plan["plan_sha256"]}
                backend.reject_prompt = True
                initial = await self.call(client, key, "submit", **pin)
                initial = await self.call(client, key, "submit", **pin)
                selected = self.select_failure(initial, 0)
                self.assertEqual(self.states(initial), ["failed", "failed", "waiting"])
                await self.call(client, key, "retry_failed", members=[
                    selected, self.select_failure(initial, 2),
                ], error="definitive failure")
                self.assertEqual((await self.call(client, key, "inspect"))["state_ref"], initial["state_ref"])
                retry = await self.call(client, key, "retry_failed", members=[selected])
                self.assertEqual(self.states(retry), ["waiting", "failed", "waiting"])
                self.assertEqual(retry["members"][0]["attempts"][0], initial["members"][0]["attempts"][0])
                await asyncio.sleep(2 * POLL_INTERVAL)
                self.assertEqual(len(backend.prompts), 2)
            async with self.session(*args) as client:
                await self.call(client, key, "retry_failed", members=[selected], error="definitive failure")
                backend.reject_prompt = False
                backend.lose_prompt_response = True
                attempt = await self.call(client, key, "submit", **pin)
                self.assertEqual(self.states(attempt), ["ambiguous", "failed", "waiting"])
                await self.call(client, key, "retry_failed", members=[self.select_failure(attempt, 0)],
                                error="definitive failure")
                cancelled = await self.call(client, key, "cancel_pending")
                self.assertEqual(self.states(cancelled), ["ambiguous", "failed", "cancelled"])
                self.assertEqual(len(backend.prompts), 3)
                self.assertNotEqual(backend.prompts[0]["prompt_id"], backend.prompts[-1]["prompt_id"])
                current = backend.prompts[-1]
                backend.history[current["prompt_id"]] = {
                    "status": {"status_str": "error"}, "prompt": [0, current["prompt_id"], current["prompt"]],
                }
            async with self.session(*args) as client:
                settled = await self.call(client, key, "inspect")
                self.assertEqual(self.states(settled), ["failed", "failed", "cancelled"])
                self.assertEqual(len(settled["members"][0]["attempts"]), 2)
                self.assertEqual(len(settled["members"][1]["attempts"]), 1)
                self.assertEqual(len(backend.prompts), 3)
                exported = await self.call(client, key, "export")
                packet = (Path(root) / exported["export_ref"]["path"]).parent
                for member in settled["members"][:2]:
                    for attempt in member["attempts"]:
                        receipt = json.loads(self.assert_pin(packet, attempt["record_ref"]))
                        self.assertEqual(receipt["prompt_id"], attempt["prompt_id"])

    async def test_source_pins_recipe_validation_and_external_queue(self):
        with TemporaryDirectory() as root, simulated_backend() as (backend, url):
            args = ("--edit-root", root, "--comfy-url", url, "--enable-image-to-image", "--enable-generation-batches")
            source = Path(root) / "source.png"
            raw = png_bytes(64, 64)
            source.write_bytes(raw)
            recipe = {
                "workflow_id": "image_to_image", "prompt": "Synthetic cube",
                "source": {"path": "source.png", "sha256": sha256(raw).hexdigest()},
            }
            key = str(uuid4())
            async with self.session(*args) as client:
                await self.call(client, key, "plan", members=[self.recipe(0)], error="enabled versioned")
                await self.call(client, key, "plan", members=[{**recipe, "graph": {}}], error="graph")
                plan = await self.call(client, key, "plan", members=[recipe])
                pin = {"plan_sha256": plan["plan_sha256"]}
                self.assertEqual(plan["members"][0]["inputs"][0]["sha256"], recipe["source"]["sha256"])
                await self.call(client, key, "plan", members=[{**recipe, "steps": 14}], error="existing batch plan")
                source.write_bytes(png_bytes(64, 64, color="purple"))
                blocked = await self.call(client, key, "submit", **pin)
                self.assertEqual(self.states(blocked), ["blocked"])
                self.assertEqual(backend.requests, [])
                source.write_bytes(raw)
                backend.queue["queue_running"] = [[0, "external"]]
                busy = await self.call(client, key, "submit", **pin)
                self.assertEqual(self.states(busy), ["busy"])
                self.assertEqual(backend.uploads, [])
                self.assertEqual(backend.prompts, [])

            backend.queue["queue_running"] = []
            for node in ("LoadImage", "ImageScale", "VAEEncode", "SplitSigmasDenoise"):
                backend.nodes[node] = {"input": {"required": {}}}
            backend.lose_upload_response = True
            async with self.session(*args) as client:
                lost = await self.call(client, key, "submit", **pin)
                self.assertEqual(self.states(lost), ["upload_error"])
                submission = lost["members"][0]["attempts"][0]
                self.assertIsNone(submission["prompt_id"])
                await asyncio.sleep(2 * POLL_INTERVAL)
                self.assertEqual(len(backend.uploads), 1)
                self.assertEqual(backend.prompts, [])
            backend.lose_upload_response = False
            async with self.session(*args) as client:
                submitted = await self.call(client, key, "submit", **pin)
                self.assertEqual(self.states(submitted), ["submitted"])
                self.assertEqual(submitted["members"][0]["attempts"][0]["submission_key"],
                                 submission["submission_key"])
                self.assertEqual(len(backend.prompts), 1)
                self.assertEqual([data for _, data in backend.uploads], [raw, raw])
                self.assertNotEqual(backend.uploads[0][0], backend.uploads[1][0])

    async def test_native_target_bytes_must_match_plan_after_service_restart(self):
        with TemporaryDirectory() as root, simulated_backend() as (backend, url):
            args = ("--edit-root", root, "--comfy-url", url, "--enable-native-inpaint", "--enable-generation-batches")
            target, mask = Path(root) / "target.png", Path(root) / "mask.png"
            raw = png_bytes(64, 64)
            mask_bytes = png_bytes(64, 64, color="white", mode="L")
            target.write_bytes(raw)
            mask.write_bytes(mask_bytes)
            member = {
                "workflow_id": "masked_inpaint", "prompt": "Synthetic masked generation",
                "target_path": target.name, "generation_mask": {
                    "path": mask.name, "sha256": sha256(mask_bytes).hexdigest(),
                },
            }
            key = str(uuid4())
            async with self.session(*args) as client:
                plan = await self.call(client, key, "plan", members=[member])
                self.assertEqual(plan["members"][0]["inputs"][0]["sha256"], sha256(raw).hexdigest())
            target.write_bytes(png_bytes(64, 64, color="red"))
            async with self.session(*args) as client:
                blocked = await self.call(client, key, "submit", plan_sha256=plan["plan_sha256"])
                self.assertEqual(self.states(blocked), ["blocked"])
                self.assertIn("batch-planned PNG", blocked["members"][0]["attempts"][0]["recovery"])
                self.assertEqual(backend.requests, [])
