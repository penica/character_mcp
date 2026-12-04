from contextlib import contextmanager
from email import policy
from email.parser import BytesParser
from hashlib import sha256
from http.server import ThreadingHTTPServer
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from uuid import uuid4

from PIL import Image

from test_comfy_generation import FakeComfyHandler
import test_streamable_http as streamable_http

# Derived independently from the Daisy API export after removing editor metadata and sample text.
TEMPLATE_SHA256 = "6921f0d4038fa8b4b4295cd9f9c4fb01534ba01b14937279dd52c754f8d7b10c"
MODEL_SELECTORS = {
    "UNETLoader": ("unet_name", "flux-2-klein-base-9b-fp8.safetensors"),
    "CLIPLoader": ("clip_name", "qwen_3_8b_fp8mixed.safetensors"),
    "VAELoader": ("vae_name", "full_encoder_small_decoder.safetensors"),
}
CLASSES = {
    *MODEL_SELECTORS, "SaveImage", "KSamplerSelect", "Flux2Scheduler", "CFGGuider", "SamplerCustomAdvanced",
    "VAEDecode", "EmptyFlux2LatentImage", "CLIPTextEncode", "PrimitiveInt", "RandomNoise",
}


def graph_hash(graph):
    return sha256(json.dumps(graph, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def png_bytes(width, height, color="teal", mode="RGB"):
    buffer = BytesIO()
    Image.new(mode, (width, height), color).save(buffer, format="PNG")
    return buffer.getvalue()


class FluxComfyHandler(FakeComfyHandler):
    def do_GET(self):
        backend = self.server
        if self.path == "/system_stats":
            self.send(backend.stats)
        elif self.path.startswith("/object_info/"):
            name = self.path.rsplit("/", 1)[-1]
            self.send({name: backend.nodes[name]} if name in backend.nodes else {})
        elif self.path.startswith("/history/"):
            prompt_id = self.path.rsplit("/", 1)[-1]
            if hasattr(backend, "history_reads"):
                backend.history_reads.append(prompt_id)
            self.send({prompt_id: backend.history[prompt_id]} if prompt_id in backend.history else {})
        else:
            super().do_GET()

    def do_POST(self):
        backend = self.server
        backend.requests.append((self.path, {}))
        raw = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path == "/upload/image":
            header = f'Content-Type: {self.headers["Content-Type"]}\r\n\r\n'.encode()
            form = BytesParser(policy=policy.default).parsebytes(header + raw)
            kind, image = list(form.iter_parts())
            name = image.get_filename()
            backend.uploads.append((name, image.get_payload(decode=True)))
            if backend.lose_upload_response:
                self.close_connection = True
            else:
                self.send({"name": name, "type": kind.get_payload(), "subfolder": ""})
            return
        if self.path != "/prompt":
            self.send({}, 404)
            return
        payload = json.loads(raw)
        backend.prompts.append(payload)
        if backend.reject_prompt:
            self.send({"error": {"type": "prompt_outputs_failed_validation"}}, 400)
        elif backend.lose_prompt_response:
            self.close_connection = True
        else:
            self.send({"prompt_id": payload.get("prompt_id", "legacy-prompt")})

@contextmanager
def simulated_backend():
    with ThreadingHTTPServer(("127.0.0.1", 0), FluxComfyHandler) as backend:
        backend.requests, backend.prompts, backend.uploads = [], [], []
        backend.queue, backend.queue_status = {"queue_running": [], "queue_pending": []}, 200
        backend.redirect_queue = backend.reject_prompt = backend.lose_prompt_response = False
        backend.lose_upload_response = False
        backend.history, backend.history_reads = {}, []
        backend.png = b""
        backend.stats = {"system": {"comfyui_version": "0.47.0"}, "devices": [{"name": "Simulated Arc Pro B70"}]}
        backend.nodes = {name: {"input": {"required": {}}} for name in CLASSES}
        for name, (field, model) in MODEL_SELECTORS.items():
            backend.nodes[name]["input"]["required"][field] = [[model], {}]
        thread = Thread(target=backend.serve_forever, kwargs={"poll_interval": 0.05})
        thread.start()
        try:
            yield backend, f"http://127.0.0.1:{backend.server_port}"
        finally:
            backend.shutdown()
            thread.join()


class FluxTextToImageTests(unittest.IsolatedAsyncioTestCase):
    session = streamable_http.StreamableHTTPTest.session
    server_url = streamable_http.StreamableHTTPTest.server_url
    wait_for_listener = streamable_http.StreamableHTTPTest.wait_for_listener

    async def call(self, client, name, args):
        result = await client.call_tool(name, args)
        self.assertFalse(result.is_error, result.content)
        return result.structured_content

    async def test_opt_in_and_strict_inputs(self):
        with TemporaryDirectory() as root, simulated_backend() as (backend, url):
            args = ("--edit-root", root, "--comfy-url", url)
            submit = {"action": "submit", "submission_key": str(uuid4()), "workflow_id": "text_to_image",
                      "prompt": "A teal ceramic cube"}
            async with self.session(*args) as client:
                context = await self.call(client, "get_context", {})
                self.assertEqual(context["generation_workflows"], {"solid_color": "connectivity_probe"})
                self.assertTrue((await client.call_tool("comfy_generate", submit)).is_error)
            async with self.session(*args, "--enable-text-to-image", "--enable-qwen-reference") as client:
                tools = {tool.name: tool for tool in (await client.list_tools()).tools}
                self.assertEqual(set(tools), streamable_http.ROOT_TOOLS | {
                    "comfy_generate", "generate_variations", "regional_generation",
                })
                schema = tools["comfy_generate"].input_schema
                self.assertFalse(schema["additionalProperties"])
                self.assertEqual(set(schema["properties"]["workflow_id"]["enum"]),
                                 {"solid_color", "qwen_reference", "text_to_image"})
                compact = await self.call(client, "get_context", {})
                self.assertEqual(compact["generation_workflows"]["text_to_image"], "unchecked")
                context = await self.call(client, "get_context", {"detail": "full"})
                recipe = context["workflows"]["text_to_image"]
                self.assertEqual(recipe["template_sha256"], TEMPLATE_SHA256)
                self.assertEqual(recipe["runtime_state"], "unchecked")
                self.assertEqual(set(recipe["node_classes"]), CLASSES)
                self.assertEqual(recipe["validation_evidence"]["live_execution"], "passed on one local XPU fixture")
                guide = await self.call(client, "get_tool_guide", {"tool_name": "comfy_generate"})
                self.assertIn("flux2_klein_9b_v1", guide["markdown"])
                for bad in (
                    {"width": 255}, {"width": 513}, {"height": 1040}, {"height": "512"}, {"width": 512.0},
                    {"steps": 0}, {"steps": 21}, {"steps": True}, {"seed": -1}, {"seed": 2**64},
                    {"prompt": " "}, {"prompt": "é" * 4097}, {"target_path": "base.png"},
                    {"reference_paths": []}, {"color": "#ffffff"}, {"negative_prompt": "x"},
                    {"graph": {}}, {"filename_prefix": "elsewhere"}, {"model": "other"},
                ):
                    with self.subTest(bad=list(bad)):
                        self.assertTrue((await client.call_tool("comfy_generate", {**submit, **bad})).is_error)
            self.assertEqual(backend.requests, [])
            self.assertEqual(list(Path(root).iterdir()), [])

    async def test_receipt_recovery_and_graph_from_daisy_template(self):
        with TemporaryDirectory() as root, simulated_backend() as (backend, url):
            args = ("--edit-root", root, "--comfy-url", url, "--enable-text-to-image")
            submit = {
                "action": "submit", "submission_key": str(uuid4()), "workflow_id": "text_to_image",
                "prompt": "A teal ceramic cube", "width": 256, "height": 320, "steps": 20, "seed": 2**64 - 1,
            }
            status = {"action": "status", "submission_key": submit["submission_key"]}
            backend.lose_prompt_response = True
            async with self.session(*args) as client:
                ambiguous = await self.call(client, "comfy_generate", submit)
                self.assertEqual(ambiguous["status"], "ambiguous")
                self.assertEqual(await self.call(client, "comfy_generate", submit), ambiguous)
                self.assertEqual(ambiguous["inputs"], [])
                self.assertEqual(ambiguous["backend"]["comfyui_version"], "0.47.0")
                self.assertEqual(ambiguous["readiness"], "resolved")
                self.assertEqual(ambiguous["recipe_version"], "flux2_klein_9b_v1")
            graph, prompt_id = ambiguous["graph"], ambiguous["prompt_id"]
            self.assertEqual(backend.prompts, [{"prompt": graph, "prompt_id": prompt_id}])
            self.assertEqual(graph_hash(graph), ambiguous["graph_sha256"])
            prefix = f'character-mcp-comfy-{submit["submission_key"]}'
            fixed = json.loads(json.dumps(graph))
            for node, field, submitted, original in (
                ("9", "filename_prefix", prefix, "Flux2-Klein"),
                ("75:68", "value", 256, 1024), ("75:69", "value", 320, 1024),
                ("75:62", "steps", 20, 20), ("75:73", "noise_seed", 2**64 - 1, 145965955694731),
                ("75:74", "text", submit["prompt"], ""), ("75:63", "cfg", 5.0, 5),
            ):
                self.assertEqual(fixed[node]["inputs"][field], submitted)
                fixed[node]["inputs"][field] = original
            self.assertEqual(graph_hash(fixed), TEMPLATE_SHA256)
            filename = f"{prefix}_00001_.png"
            image = {"filename": filename, "type": "output", "subfolder": ""}
            backend.history[prompt_id] = {
                "status": {"status_str": "success", "completed": True},
                "prompt": [0, prompt_id, fixed, {}, ["9"]],
                "outputs": {"9": {"images": [image]}},
            }
            async with self.session(*args) as client:
                wrong_graph = await self.call(client, "comfy_generate", status)
                self.assertEqual(wrong_graph["status"], "output_error")
                self.assertFalse(any(path == "/view" for path, _ in backend.requests))
                backend.history[prompt_id]["prompt"][2] = graph
                backend.png = png_bytes(256, 256)
                wrong_size = await self.call(client, "comfy_generate", status)
                self.assertEqual(wrong_size["code"], "failed_validation")
                self.assertIn("dimensions", wrong_size["error"])
                backend.png = png_bytes(256, 320)
                output_path = Path(root) / prefix / filename
                output_path.write_bytes(b"existing file")
                conflict = await self.call(client, "comfy_generate", status)
                self.assertEqual(conflict["status"], "output_error")
                self.assertEqual(output_path.read_bytes(), b"existing file")
                output_path.write_bytes(backend.png)  # Simulate a stop after PNG commit and before receipt commit.
                done = await self.call(client, "comfy_generate", status)
                self.assertEqual(done["status"], "completed")
                self.assertEqual(done["readiness"], "runtime_validated")
                self.assertEqual(done["outputs"], [{
                    "path": f"{prefix}/{filename}", "sha256": sha256(backend.png).hexdigest(),
                }])
                self.assertEqual((Path(root) / done["outputs"][0]["path"]).read_bytes(), backend.png)
                receipt = (Path(root) / done["record_path"]).read_bytes()
                self.assertEqual(json.loads(receipt), done)
                verified = await self.call(client, "artifact_verify_replay", {
                    "task_id": "synthetic-flux", "check_kind": "live_receipt", "check_history": True,
                    "expected_prompt_id": prompt_id,
                    "receipt_ref": {"path": done["record_path"], "sha256": sha256(receipt).hexdigest()},
                })
                self.assertEqual(verified["blockers"], [])
                self.assertTrue(verified["live_history"]["graph_match"])
                backend.history.clear()
                self.assertEqual(await self.call(client, "comfy_generate", submit), done)
                changed = await client.call_tool("comfy_generate", {**submit, "seed": 0})
                self.assertTrue(changed.is_error)
                self.assertEqual(len(backend.prompts), 1)
            backend.lose_prompt_response = False
            async with self.session("--edit-root", root, "--comfy-url", url) as client:
                self.assertEqual(await self.call(client, "comfy_generate", status), done)
                probe = await self.call(client, "comfy_generate", {"action": "submit", "submission_key": str(uuid4())})
                self.assertEqual(probe["prompt_id"], "legacy-prompt")
                self.assertEqual(probe["graph"]["1"]["class_type"], "EmptyImage")

    async def test_preflight_and_terminal_failure(self):
        with TemporaryDirectory() as root, simulated_backend() as (backend, url):
            args = ("--edit-root", root, "--comfy-url", url, "--enable-text-to-image")
            request = {"action": "submit", "submission_key": str(uuid4()), "workflow_id": "text_to_image",
                       "prompt": "Synthetic test"}
            async with self.session(*args) as client:
                original = backend.nodes.pop("Flux2Scheduler")
                self.assertEqual((await self.call(client, "comfy_generate", request))["code"], "node_missing")
                backend.nodes["Flux2Scheduler"] = original
                selector = backend.nodes["UNETLoader"]["input"]["required"]["unet_name"]
                weights = selector[0]
                selector[0] = ["replacement.safetensors"]
                self.assertEqual((await self.call(client, "comfy_generate", request))["code"], "model_missing")
                selector[0] = "STRING"
                result = await self.call(client, "comfy_generate", request)
                self.assertEqual(result["code"], "incompatible_runtime")
                self.assertEqual(result["status"], "dependency_error")
                self.assertEqual(list(Path(root).iterdir()), [])
                self.assertEqual(backend.prompts, [])
                selector[0] = weights
                backend.reject_prompt = True
                failed = await self.call(client, "comfy_generate", request)
                self.assertEqual(failed["status"], "failed")
                self.assertEqual(failed["code"], "failed_validation")
                self.assertEqual(await self.call(client, "comfy_generate", request), failed)
                self.assertEqual(len(backend.prompts), 1)
                self.assertEqual(failed["settings"]["width"], 512)
                self.assertEqual(failed["settings"]["height"], 512)
                self.assertEqual(failed["settings"]["steps"], 12)
                self.assertEqual(failed["settings"]["seed"], 0)
                backend.reject_prompt = False
                request["submission_key"] = str(uuid4())
                submitted = await self.call(client, "comfy_generate", request)
                self.assertEqual(submitted["status"], "submitted")
                self.assertEqual(submitted["prompt_id"], backend.prompts[1]["prompt_id"])
                backend.history[submitted["prompt_id"]] = {
                    "status": {"status_str": "error", "completed": False},
                    "prompt": [1, submitted["prompt_id"], submitted["graph"], {}, ["9"]],
                }
                failed = await self.call(client, "comfy_generate", {
                    "action": "status", "submission_key": request["submission_key"],
                })
                self.assertEqual((failed["status"], failed["code"]), ("failed", "failed_validation"))
                self.assertEqual(len(backend.prompts), 2)
