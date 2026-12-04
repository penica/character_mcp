"""Synthetic graph and public Streamable HTTP checks for same-model structure comparisons."""

import asyncio
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from jsonschema import Draft202012Validator
from PIL import Image, ImageDraw

from test_flux_text_to_image import graph_hash
from test_native_inpaint import finish, png_bytes, save, synthetic_backend
import test_streamable_http as http
from z_image_structure import TEMPLATE, render_graph

TEMPLATE_PIN = "4853de6d5b5746993527a682da41a9adab54f164d99442ce42d0eb393d70e074"
MODELS = {
    "UNETLoader": ("unet_name", "z_image_turbo_bf16.safetensors"),
    "CLIPLoader": ("clip_name", "qwen_3_4b.safetensors"),
    "VAELoader": ("vae_name", "ae.safetensors"),
    "ModelPatchLoader": ("name", "Z-Image-Turbo-Fun-Controlnet-Union.safetensors"),
}


def register_synthetic_schemas(backend):
    # Relevant fields from ComfyUI 0.47.0 object_info, with synthetic selector availability.
    specs = {
        "UNETLoader": ("MODEL", {"weight_dtype": [["default"]]}),
        "CLIPLoader": ("CLIP", {"type": [["lumina2"]]}),
        "VAELoader": ("VAE", {}),
        "ModelPatchLoader": ("MODEL_PATCH", {}),
        "LoadImage": ("IMAGE", {"image": [[]]}),
        "ZImageFunControlnet": ("MODEL", {
            "model": ["MODEL"], "model_patch": ["MODEL_PATCH"], "vae": ["VAE"], "strength": ["FLOAT"],
        }),
        "ModelSamplingAuraFlow": ("MODEL", {"model": ["MODEL"], "shift": ["FLOAT"]}),
        "CLIPTextEncode": ("CONDITIONING", {"clip": ["CLIP"], "text": ["STRING"]}),
        "ConditioningZeroOut": ("CONDITIONING", {"conditioning": ["CONDITIONING"]}),
        "EmptySD3LatentImage": ("LATENT", {key: ["INT"] for key in ("width", "height", "batch_size")}),
        "KSampler": ("LATENT", {
            "model": ["MODEL"], "positive": ["CONDITIONING"], "negative": ["CONDITIONING"], "latent_image": ["LATENT"],
            "seed": ["INT"], "steps": ["INT"], "cfg": ["FLOAT"], "denoise": ["FLOAT"],
            "sampler_name": [["res_multistep"]], "scheduler": [["simple"]],
        }),
        "VAEDecode": ("IMAGE", {"samples": ["LATENT"], "vae": ["VAE"]}),
        "PreviewImage": (None, {"images": ["IMAGE"]}),
    }
    backend.nodes = {
        name: {"input": {"required": fields}, "output": [output] if output else []}
        for name, (output, fields) in specs.items()
    }
    for name, (selector, model) in MODELS.items():
        backend.nodes[name]["input"]["required"][selector] = ["COMBO", {"options": [model]}]
    backend.nodes["CLIPLoader"]["input"]["optional"] = {"device": [["default"]]}
    backend.nodes["ZImageFunControlnet"]["input"]["optional"] = {
        "image": ["IMAGE"], "start_percent": ["FLOAT"], "end_percent": ["FLOAT"],
    }


class StructureGraphTests(unittest.TestCase):
    def test_graph_uses_prepared_map_and_only_the_four_approved_weights(self):
        for kind in ("pose", "depth", "contour"):
            with self.subTest(kind=kind):
                settings = {"control": {"kind": kind, "strength": 1.25}, "prompt": "Synthetic blocks", "seed": 42, "steps": 9}
                graph = render_graph(settings, f"{kind}.png", [320, 256])
                by_class = {node["class_type"]: node["inputs"] for node in graph.values()}
                self.assertEqual(len(graph), 13)
                self.assertEqual({value for node in graph.values() for value in node["inputs"].values()
                                  if isinstance(value, str) and value.endswith(".safetensors")},
                                 {model for _, model in MODELS.values()})
                self.assertEqual(by_class["LoadImage"]["image"], f"{kind}.png")
                self.assertEqual(by_class["ZImageFunControlnet"], {
                    "model": ["unet", 0], "model_patch": ["patch", 0], "vae": ["vae", 0], "image": ["map", 0],
                    "strength": 1.25, "start_percent": 0.0, "end_percent": 1.0,
                })
                self.assertEqual(by_class["ModelSamplingAuraFlow"], {"model": ["control", 0], "shift": 3.0})
                self.assertEqual(by_class["KSampler"], {
                    "model": ["shift", 0], "positive": ["positive", 0], "negative": ["negative", 0],
                    "latent_image": ["latent", 0], "seed": 42, "steps": 9, "cfg": 1.0,
                    "sampler_name": "res_multistep", "scheduler": "simple", "denoise": 1.0,
                })
                self.assertEqual(by_class["EmptySD3LatentImage"], {"width": 320, "height": 256, "batch_size": 1})
                self.assertEqual(by_class["PreviewImage"], {"images": ["decode", 0]})
                if kind == "pose":
                    self.assertEqual(graph_hash(graph), "da5d1d853cecf684311b944f329ea2ffaf987153185c25cafe7707af538267c2")
        self.assertEqual(graph_hash(TEMPLATE), TEMPLATE_PIN)

    def test_baseline_changes_only_control_wiring(self):
        sampling = {"prompt": "Synthetic blocks", "seed": 42, "steps": 9}
        zero = render_graph({**sampling, "control": {"strength": 0.0}}, "pose.png", [320, 256])
        baseline = render_graph({**sampling, "width": 320, "height": 256}, None, [320, 256])
        self.assertEqual(zero["control"]["inputs"]["strength"], 0.0)
        self.assertEqual(set(zero) - set(baseline), {"map", "patch", "control"})
        self.assertEqual(baseline["shift"]["inputs"], {"model": ["unet", 0], "shift": 3.0})
        self.assertEqual({name: node for name, node in baseline.items() if name != "shift"},
                         {name: zero[name] for name in baseline if name != "shift"})


class StructureMCPTests(unittest.IsolatedAsyncioTestCase):
    session = http.StreamableHTTPTest.session
    server_url = http.StreamableHTTPTest.server_url
    wait_for_listener = http.StreamableHTTPTest.wait_for_listener

    async def call(self, client, request):
        result = await client.call_tool("comfy_generate", request)
        self.assertFalse(result.is_error, result.content)
        return result.structured_content

    async def test_prepared_maps_over_public_mcp(self):
        with TemporaryDirectory() as directory, synthetic_backend() as (backend, binding):
            register_synthetic_schemas(backend)
            root = Path(directory)
            size = (320, 256)
            maps = {}
            for kind in ("pose", "depth", "contour"):
                mode = "RGB" if kind == "pose" else "L"
                fill = {"pose": "red", "depth": 128, "contour": 255}[kind]
                image = Image.new(mode, size)
                ImageDraw.Draw(image).line((20, 40, 100, 120), fill=fill, width=8)
                maps[kind] = {"kind": kind, **save(root, f"{kind}.png", image)}
            small = save(root, "small.png", Image.new("L", (16, 16)))
            args = ("--edit-root", directory, *binding)
            submit = {"action": "submit", "submission_key": str(uuid4()), "workflow_id": "structure_control",
                      "prompt": "A synthetic colored shape", "control": maps["pose"]}
            async with self.session(*args) as client:
                self.assertTrue((await client.call_tool("comfy_generate", submit)).is_error)
            enabled = (*args, "--enable-structure-control")
            async with self.session(*enabled) as client:
                tools = {tool.name: tool for tool in (await client.list_tools()).tools}
                self.assertEqual(set(tools), http.ROOT_TOOLS | {"comfy_generate"})
                Draft202012Validator.check_schema(tools["comfy_generate"].input_schema)
                context = (await client.call_tool("get_context", {"detail": "full"})).structured_content
                self.assertEqual(context["workflows"]["structure_control"]["template_sha256"], TEMPLATE_PIN)
                for overrides in (
                    {"steps": 13}, {"seed": -1}, {"width": 320}, {"target_path": "pose.png"}, {"prompt": " "},
                    {"control": None}, {"control": {**maps["pose"], "sha256": "0" * 64}},
                    {"control": {**maps["pose"], "path": "../pose.png"}},
                    {"control": {**maps["pose"], "strength": -0.01}},
                    {"control": {**maps["pose"], "strength": True}},
                    {"control": {**maps["pose"], "kind": "normal"}},
                    {"control": {**maps["pose"], "kind": "depth"}},
                    {"control": {**maps["depth"], "kind": "contour"}},
                    {"control": {"kind": "depth", **small}},
                ):
                    with self.subTest(overrides=overrides):
                        result = await client.call_tool("comfy_generate", {**submit, **overrides})
                        self.assertTrue(result.is_error, result.structured_content)
                self.assertEqual(backend.requests, [])
                backend.queue["queue_pending"] = [["busy"]]
                self.assertEqual((await self.call(client, submit))["status"], "busy")
                backend.queue["queue_pending"] = []
                fields = backend.nodes["ZImageFunControlnet"]["input"]["optional"]
                fields["image"] = ["MASK"]
                self.assertEqual((await self.call(client, submit))["code"], "incompatible_runtime")
                fields["image"] = ["IMAGE"]
                node = backend.nodes.pop("ZImageFunControlnet")
                self.assertEqual((await self.call(client, submit))["code"], "node_missing")
                backend.nodes["ZImageFunControlnet"] = node
                selector = backend.nodes["ModelPatchLoader"]["input"]["required"]["name"]
                model = selector[1]["options"].pop()
                self.assertEqual((await self.call(client, submit))["code"], "model_missing")
                selector[1]["options"].append(model)
                self.assertEqual(backend.uploads, [])
                self.assertEqual(backend.prompts, [])

                for kind, control in maps.items():
                    with self.subTest(kind=kind):
                        strength = 0.0 if kind == "pose" else 1.0
                        request = {**submit, "submission_key": str(uuid4()), "control": {**control, "strength": strength}}
                        backend.lose_prompt_response = kind == "contour"
                        started = await self.call(client, request)
                        self.assertEqual(started["status"], "ambiguous" if kind == "contour" else "submitted")
                        graph = backend.prompts[-1]["prompt"]
                        name, _, raw = backend.uploads[-1]
                        self.assertEqual(raw, (root / control["path"]).read_bytes())
                        self.assertEqual(graph["map"]["inputs"]["image"], name)
                        self.assertEqual(graph["control"]["inputs"]["strength"], strength)
                        self.assertEqual(started["graph_sha256"], graph_hash(graph))
                        self.assertEqual(started["settings"]["control"], {**control, "strength": strength})
                        output = (root / maps["pose"]["path"]).read_bytes()
                        history, _ = finish(backend, output)
                        poll = {"action": "status", "submission_key": request["submission_key"]}
                        if kind == "pose":
                            history["prompt"][2] = {}
                            self.assertEqual((await self.call(client, poll))["status"], "output_error")
                            history["prompt"][2] = graph
                        if kind == "contour":
                            continue
                        done = await self.call(client, poll)
                        self.assertEqual(done["status"], "completed")
                        self.assertEqual(done, await self.call(client, request))
                        self.assertEqual(done["record_ref"]["sha256"],
                                         sha256((root / done["record_path"]).read_bytes()).hexdigest())
                        self.assertEqual((root / done["outputs"][0]["path"]).read_bytes(), output)
            async with self.session(*enabled) as client:
                done = await self.call(client, poll)
                self.assertEqual(done["status"], "completed")
                self.assertEqual(done["prompt_id"], started["prompt_id"])
                self.assertEqual(done, await self.call(client, request))
                self.assertEqual(len(backend.prompts), 3)
                self.assertEqual(len(backend.uploads), 3)

    async def test_baseline_submit_replay_and_batch_without_control_dependencies(self):
        with TemporaryDirectory() as directory, synthetic_backend() as (backend, binding):
            register_synthetic_schemas(backend)
            for name in ("LoadImage", "ModelPatchLoader", "ZImageFunControlnet"):
                del backend.nodes[name]
            args = ("--edit-root", directory, *binding, "--enable-structure-control", "--enable-generation-batches")
            recipe = {"workflow_id": "structure_control", "prompt": "Synthetic cube", "width": 320, "height": 256}
            submit = {"action": "submit", "submission_key": str(uuid4()), **recipe}
            async with self.session(*args) as client:
                context = (await client.call_tool("get_context", {"detail": "full"})).structured_content
                modes = context["workflows"]["structure_control"]["input_modes"]
                self.assertEqual(modes["controlled"]["required_inputs"], ["control"])
                self.assertEqual(modes["baseline"]["required_inputs"], ["width", "height"])
                for overrides in (
                    {"height": None}, {"width": 240}, {"height": 1040}, {"width": 321},
                    {"width": "320"}, {"height": 256.0}, {"width": True},
                    {"control": {"kind": "pose", "path": "pose.png", "sha256": "0" * 64}},
                ):
                    with self.subTest(overrides=overrides):
                        result = await client.call_tool("comfy_generate", {**submit, **overrides})
                        self.assertTrue(result.is_error, result.structured_content)
                self.assertEqual(backend.requests, [])
                started = await self.call(client, submit)
                self.assertEqual(started["status"], "submitted")
                self.assertEqual(started["inputs"], [])
                self.assertEqual(started["working_size"], [320, 256])
                self.assertEqual(started["template_sha256"], TEMPLATE_PIN)
                poll = {"action": "status", "submission_key": submit["submission_key"]}
                finish(backend, png_bytes(Image.new("RGB", (256, 320))))
                self.assertEqual((await self.call(client, poll))["status"], "output_error")
                png = png_bytes(Image.new("RGB", (320, 256)))
                finish(backend, png)
                done = await self.call(client, poll)
                self.assertEqual(done["status"], "completed")
                self.assertEqual(done, await self.call(client, submit))
                replay = await client.call_tool("artifact_verify_replay", {
                    "task_id": "structure-baseline", "check_kind": "live_receipt",
                    "receipt_ref": done["record_ref"], "expected_prompt_id": done["prompt_id"],
                })
                self.assertFalse(replay.is_error, replay.content)
                metrics = replay.structured_content["metrics"]
                self.assertEqual(metrics["local_check"], "verified")
                self.assertEqual(metrics["receipt_files"]["inputs"], [])

                batch_key = str(uuid4())

                async def batch(action, **options):
                    result = await client.call_tool("generation_batch", {
                        "request": {"action": action, "batch_key": batch_key, **options},
                    })
                    self.assertFalse(result.is_error, result.content)
                    return result.structured_content

                plan = await batch("plan", members=[recipe])
                self.assertEqual(plan["members"][0]["inputs"], [])
                self.assertEqual(plan["members"][0]["recipe"]["template_sha256"], TEMPLATE_PIN)
                launched = await batch("submit", plan_sha256=plan["plan_sha256"])
                self.assertEqual(launched["members"][0]["status"], "submitted")
                self.assertEqual(backend.prompts[1]["prompt"], backend.prompts[0]["prompt"])
                finish(backend, png)
                async with asyncio.timeout(8):
                    while (await batch("inspect"))["members"][0]["status"] != "completed":
                        await asyncio.sleep(0.1)
                self.assertEqual(len(backend.prompts), 2)
                self.assertEqual(backend.uploads, [])
