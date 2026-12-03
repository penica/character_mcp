from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

import test_flux_text_to_image as flux_http
from test_flux_text_to_image import graph_hash, png_bytes, simulated_backend

FLAGS = ("--enable-image-to-image", "--enable-multi-reference-generate")
PINNED_TEMPLATES = {
    "image_to_image": ("flux2_klein_9b_img2img_v1", "9fa6d4e5099d9374cf7da50274f260636e244ecd0bf91af1442f47d7a9643043"),
    "multi_reference_generate": (
        "flux2_klein_9b_multi_reference_v1", "37d1d058483fcee3a19273cfa5094ae0ffc929cdb7d45a0e9ae82e40e32fbe3d"
    ),
}


def pinned_file(root, name, raw):
    (Path(root) / name).write_bytes(raw)
    return {"path": name, "sha256": sha256(raw).hexdigest()}


class FluxImageMCPTests(unittest.IsolatedAsyncioTestCase):
    session = flux_http.FluxTextToImageTests.session
    server_url = flux_http.FluxTextToImageTests.server_url
    wait_for_listener = flux_http.FluxTextToImageTests.wait_for_listener
    call = flux_http.FluxTextToImageTests.call

    async def test_image_workflow_discovery_and_invalid_inputs(self):
        with TemporaryDirectory() as root, simulated_backend() as (backend, url):
            args = ("--edit-root", root, "--comfy-url", url)
            a = pinned_file(root, "first.png", png_bytes(512, 512))
            b = pinned_file(root, "second.png", png_bytes(256, 320))
            invalid = pinned_file(root, "invalid.png", b"not a PNG")
            alpha = pinned_file(root, "alpha.png", png_bytes(512, 512, mode="RGBA"))
            base = {"action": "submit", "submission_key": str(uuid4()), "prompt": "Synthetic test"}
            img = {**base, "workflow_id": "image_to_image", "source": a}
            refs = [{**a, "role": "target"}, {**b, "role": "appearance"}]
            multi = {**base, "workflow_id": "multi_reference_generate", "references": refs}
            async with self.session(*args) as client:
                for request in (img, multi):
                    self.assertTrue((await client.call_tool("comfy_generate", request)).is_error)
            async with self.session(*args, *FLAGS, "--enable-native-inpaint", "--enable-text-to-image") as client:
                tools = {tool.name: tool for tool in (await client.list_tools()).tools}
                schema = tools["comfy_generate"].input_schema
                self.assertEqual(set(schema["properties"]["workflow_id"]["enum"]), {
                    "solid_color", "text_to_image", "masked_inpaint", "reference_inpaint", *PINNED_TEMPLATES,
                })
                self.assertIn("generate_variations", tools)
                compact = await self.call(client, "get_context", {})
                full = await self.call(client, "get_context", {"detail": "full"})
                for workflow, (version, digest) in PINNED_TEMPLATES.items():
                    self.assertEqual(compact["generation_workflows"][workflow], "unchecked")
                    recipe = full["workflows"][workflow]
                    self.assertEqual(recipe["recipe_version"], version)
                    self.assertEqual(recipe["template_sha256"], digest)
                    self.assertEqual(compact["generation_methods"][workflow], {
                        "method": recipe["method"], "limitation": recipe["limitation"],
                    })
                for request in (
                    {**img, "source": {**a, "sha256": b["sha256"]}},
                    {**img, "source": invalid}, {**img, "source": alpha},
                    {**img, "source": {**a, "path": "../first.png"}},
                    {**img, "source": {**a, "weight": 1}},
                    {**img, "denoise": 0.01}, {**img, "denoise": "0.5"}, {**img, "width": 512.0},
                    {**img, "mask": "mask.png"},
                    {**img, "generation_mask": a},
                    {**base, "workflow_id": "masked_inpaint", "target_path": a["path"],
                     "generation_mask": b, "source": a},
                    {**base, "workflow_id": "text_to_image", "denoise": 0.5},
                    multi,  # The second slot has the wrong geometry.
                    {**multi, "references": [*refs, refs[0]]},
                    {**multi, "references": [refs[0], {**refs[1], "role": "target"}]},
                    {**multi, "references": [refs[0], {**a, "role": "appearance"}]},
                    {**multi, "references": [refs[0], {**refs[1], "weight": 0.5}]},
                    {**multi, "references": [refs[0], {**refs[1], "sha256": a["sha256"], "path": "missing.png"}]},
                    {**multi, "prompt": "a" * 8192},
                    {**multi, "width": 512}, {**multi, "denoise": 0.5},
                ):
                    with self.subTest(workflow=request["workflow_id"], keys=list(request)):
                        self.assertTrue((await client.call_tool("comfy_generate", request)).is_error)
            self.assertEqual(backend.requests, [])
            self.assertEqual(sorted(p.name for p in Path(root).iterdir()), ["alpha.png", "first.png", "invalid.png", "second.png"])

    async def test_image_workflows_recover_lost_response(self):
        for workflow, (version, digest) in PINNED_TEMPLATES.items():
            with self.subTest(workflow=workflow), TemporaryDirectory() as root, simulated_backend() as (backend, url):
                args = ("--edit-root", root, "--comfy-url", url)
                flag = "--enable-" + workflow.replace("_", "-")
                dimensions = (256, 320) if workflow == "image_to_image" else (512, 512)
                raw = png_bytes(512, 512)
                first = pinned_file(root, "first.png", raw)
                other_raw = png_bytes(512, 512, color="orange")
                second = pinned_file(root, "second.png", other_raw)
                roles = ["source"] if workflow == "image_to_image" else ["appearance", "target"]
                pins = [first] if workflow == "image_to_image" else [second, first]
                options = (
                    {"source": first, "width": dimensions[0], "height": dimensions[1], "denoise": 0.75}
                    if workflow == "image_to_image" else
                    {"references": [{**pin, "role": role} for role, pin in zip(roles, pins, strict=True)]}
                )
                submit = {"action": "submit", "workflow_id": workflow, "submission_key": str(uuid4()),
                          "prompt": "Synthetic subject", **options}
                status = {"action": "status", "submission_key": submit["submission_key"]}
                backend.lose_prompt_response = True
                async with self.session(*args, flag) as client:
                    backend.queue["queue_running"] = [[1]]
                    self.assertEqual((await self.call(client, "comfy_generate", submit))["status"], "busy")
                    self.assertEqual(backend.requests, [("/queue", {})])
                    backend.queue["queue_running"].clear()
                    blocked = await self.call(client, "comfy_generate", submit)
                    self.assertEqual(blocked["code"], "node_missing")
                    self.assertEqual(backend.uploads, [])
                    for node in ("LoadImage", "ImageScale", "VAEEncode", "SplitSigmasDenoise",
                                 "ImageScaleToTotalPixels", "GetImageSize", "ReferenceLatent"):
                        backend.nodes[node] = {}
                    backend.lose_upload_response = True
                    interrupted = await self.call(client, "comfy_generate", submit)
                    self.assertEqual(interrupted["status"], "upload_error")
                    self.assertEqual((await self.call(client, "comfy_generate", status))["status"], "upload_error")
                    self.assertEqual(backend.prompts, [])
                    interrupted_name, _ = backend.uploads.pop()
                    backend.lose_upload_response = False
                    ambiguous = await self.call(client, "comfy_generate", submit)
                    self.assertNotEqual(interrupted_name, ambiguous["inputs"][0]["upload_name"])
                    self.assertEqual(ambiguous["status"], "ambiguous")
                    self.assertEqual(await self.call(client, "comfy_generate", submit), ambiguous)
                    self.assertEqual(ambiguous["recipe_version"], version)
                    self.assertEqual(ambiguous["template_sha256"], digest)
                graph, prompt_id, inputs = ambiguous["graph"], ambiguous["prompt_id"], ambiguous["inputs"]
                self.assertEqual(graph_hash(graph), ambiguous["graph_sha256"])
                self.assertEqual(
                    [{k: v for k, v in item.items() if k != "upload_name"} for item in inputs],
                    [{"slot": i, "role": role, **pin} for i, (role, pin) in enumerate(zip(roles, pins, strict=True), 1)],
                )
                self.assertEqual(graph["76"]["inputs"]["image"], inputs[0]["upload_name"])
                if workflow == "image_to_image":
                    self.assertEqual(graph["79"]["inputs"]["denoise"], 0.75)
                    expected_raw = [raw]
                else:
                    self.assertEqual(graph["81"]["inputs"]["image"], inputs[1]["upload_name"])
                    self.assertIn("first image is the appearance reference", graph["75:74"]["inputs"]["text"])
                    self.assertIn("second image is the target canvas", graph["75:74"]["inputs"]["text"])
                    expected_raw = [other_raw, raw]
                self.assertEqual(backend.uploads, [(item["upload_name"], data)
                                                  for item, data in zip(inputs, expected_raw, strict=True)])
                self.assertEqual(backend.prompts, [{"prompt": graph, "prompt_id": prompt_id}])
                filename = graph["9"]["inputs"]["filename_prefix"] + "_00001_.png"
                wrong = deepcopy(graph)
                wrong["75:74"]["inputs"]["text"] = "unexpected graph"
                backend.history[prompt_id] = {
                    "status": {"status_str": "success", "completed": True},
                    "prompt": [0, prompt_id, wrong, {}, ["9"]],
                    "outputs": {"9": {"images": [{"filename": filename, "type": "output", "subfolder": ""}]}},
                }
                async with self.session(*args, flag) as client:
                    self.assertEqual((await self.call(client, "comfy_generate", status))["status"], "output_error")
                    self.assertFalse(any(path == "/view" for path, _ in backend.requests))
                    backend.history[prompt_id]["prompt"][2] = graph
                    backend.png = png_bytes(256, 256)
                    self.assertIn("dimensions", (await self.call(client, "comfy_generate", status))["error"])
                    backend.png = png_bytes(*dimensions)
                    done = await self.call(client, "comfy_generate", status)
                    self.assertEqual(done["status"], "completed")
                    self.assertEqual(done["readiness"], "runtime_validated")
                    self.assertEqual(done["inputs"], inputs)
                    output, = done["outputs"]
                    self.assertEqual((Path(root) / output["path"]).read_bytes(), backend.png)
                    self.assertEqual(output["sha256"], sha256(backend.png).hexdigest())
                    ref = done["record_ref"]
                    self.assertEqual(sha256((Path(root) / ref["path"]).read_bytes()).hexdigest(), ref["sha256"])
                    verified = await self.call(client, "artifact_verify_replay", {
                        "task_id": "synthetic-flux-images", "check_kind": "live_receipt", "check_history": True,
                        "expected_prompt_id": prompt_id, "receipt_ref": ref,
                    })
                    self.assertEqual(verified["blockers"], [])
                    self.assertTrue(verified["live_history"]["graph_match"])
                    backend.history.clear()
                    self.assertEqual(await self.call(client, "comfy_generate", submit), done)
                    if workflow == "multi_reference_generate":
                        reordered = {**submit, "references": list(reversed(submit["references"]))}
                        self.assertTrue((await client.call_tool("comfy_generate", reordered)).is_error)
                    (Path(root) / first["path"]).write_bytes(other_raw)
                    self.assertTrue((await client.call_tool("comfy_generate", submit)).is_error)
                async with self.session(*args) as client:
                    self.assertEqual(await self.call(client, "comfy_generate", status), done)
                self.assertEqual(len(backend.prompts), 1)
                self.assertEqual(len(backend.uploads), len(inputs))
