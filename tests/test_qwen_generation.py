from email import policy
from email.parser import BytesParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from PIL import Image

from comfy_generation import register_comfy
from test_comfy_generation import CaptureTools, ClientSocket, FakeComfy, FakeComfyHandler, ServerSocket


class QwenHandler(FakeComfyHandler):
    def do_POST(self):
        if self.path != "/upload/image":
            return super().do_POST()
        self.server.requests.append((self.path, {}))
        body = self.rfile.read(int(self.headers["Content-Length"]))
        mime = f'Content-Type: {self.headers["Content-Type"]}\r\n\r\n'.encode() + body
        form = {
            part.get_param("name", header="content-disposition"): part
            for part in BytesParser(policy=policy.default).parsebytes(mime).iter_parts()
        }
        name = form["image"].get_filename()
        self.server.uploads.append((name, form["image"].get_content_type(), form["image"].get_payload(decode=True)))
        if self.server.after_upload:
            self.server.after_upload()
        self.send({"name": name, "type": form["type"].get_content(), "subfolder": self.server.upload_subfolder})


class QwenSocket(ClientSocket):
    def makefile(self, mode, buffering=None):
        self.request.seek(0)
        response = BytesIO()
        QwenHandler(ServerSocket(self.request, response), ("127.0.0.1", 0), self.server)
        response.seek(0)
        return response


class QwenTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.http = FakeComfy()
        self.http.uploads = []
        self.http.after_upload = None
        self.http.upload_subfolder = ""
        self.enterContext(patch("http.client.socket.create_connection", lambda *args: QwenSocket(self.http)))
        self.url = "http://127.0.0.1:8188"
        self.key = str(uuid4())
        self.paths = ["canvas.png", "primary.png", "secondary.png"]
        for index, name in enumerate(self.paths):
            Image.new("RGB", (4 + index, 5), (index, 0, 0)).save(self.root / name)
        Image.new("P", (6, 5)).save(self.root / self.paths[2], bits=1)
        self.originals = [(self.root / name).read_bytes() for name in self.paths]
        self.options = {
            "workflow_id": "qwen_reference", "target_path": self.paths[0],
            "reference_paths": self.paths[1:], "prompt": "Make the object green.",
        }
        self.call = self.register()

    def register(self, enabled=True):
        tools = CaptureTools()
        register_comfy(tools, self.root, self.url, enable_qwen_reference=enabled)
        return lambda *args, **kwargs: tools.function(*args, **kwargs).structured_content

    def submit(self, **overrides):
        return self.call("submit", self.key, **{**self.options, **overrides})

    def test_exact_snapshot_and_graph_provenance(self):
        def replace_secondary():
            Image.new("RGB", (4, 5), "blue").save(self.root / self.paths[2])

        self.http.after_upload = replace_secondary
        result = self.submit()
        self.assertEqual(result["status"], "submitted")
        self.assertEqual(result["prompt_id"], "prompt-1")
        self.assertEqual(result["settings"], {**self.options, "steps": 25, "seed": 0})
        graph = result["graph"]
        self.assertEqual(self.http.prompts, [{"prompt": graph}])
        self.assertEqual(graph["model"]["inputs"]["unet_name"], "qwen_image_2.1_int8_convrot.safetensors")
        self.assertEqual(graph["clip"]["inputs"]["clip_name"], "qwen3vl_8b_w4a8.safetensors")
        self.assertEqual(graph["vae"]["inputs"]["vae_name"], "qwen_image_2.1_vae_bf16.safetensors")
        self.assertEqual(graph["condition"]["inputs"]["prompt"], self.options["prompt"])
        self.assertEqual(graph["sample"]["inputs"]["latent_image"], ["condition", 2])
        self.assertEqual(graph["save"]["inputs"]["images"], ["decode", 0])
        self.assertEqual(len({name for name, _, _ in self.http.uploads}), 3)
        self.assertEqual([path for path, _ in self.http.requests], ["/queue", *["/upload/image"] * 3, "/prompt"])
        roles = ["target_canvas", "primary_reference", "secondary_reference"]
        for slot, (item, upload) in enumerate(zip(result["inputs"], self.http.uploads, strict=True), 1):
            name, mime_type, raw = upload
            self.assertEqual(mime_type, "image/png")
            self.assertEqual(raw, self.originals[slot - 1])
            self.assertEqual(item, {"slot": slot, "role": roles[slot - 1], "path": self.paths[slot - 1],
                                    "sha256": sha256(raw).hexdigest(), "upload_name": name})
            self.assertRegex(name, r"^character-mcp-comfy-[0-9a-f-]+-\d\.png$")
            self.assertEqual(graph[f"image{slot}"]["inputs"]["image"], name)
            self.assertEqual(graph["condition"]["inputs"][f"images.image_{slot}"], [f"image{slot}", 0])
        self.assertEqual(json.loads((self.root / result["record_path"]).read_text()), result)
        with self.assertRaisesRegex(ValueError, "original PNG bytes"):
            self.submit()
        self.assertEqual(len(self.http.prompts), 1)

    def test_upload_error_retry_stays_bound_and_status_does_not_upload(self):
        self.http.queue["queue_pending"] = [["busy"]]
        self.assertEqual(self.submit()["status"], "busy")
        self.assertEqual(self.http.uploads, [])
        self.http.queue["queue_pending"] = []
        self.http.upload_subfolder = "../elsewhere"
        result = self.submit()
        self.assertEqual(result["status"], "upload_error")
        self.assertEqual(self.call("status", self.key), result)
        self.assertEqual(len(self.http.uploads), 1)
        self.assertEqual(self.http.prompts, [])
        with self.assertRaisesRegex(ValueError, "original settings"):
            self.submit(seed=1)
        self.http.upload_subfolder = ""
        self.assertEqual(self.submit()["status"], "submitted")
        self.assertEqual(len({name for name, _, _ in self.http.uploads}), 4)
        self.assertEqual(len(self.http.prompts), 1)

    def test_lost_prompt_response_with_restart(self):
        self.http.lose_prompt_response = True
        result = self.submit(seed=2**64 - 1, steps=50)
        self.assertEqual(result["status"], "ambiguous")
        self.assertEqual(result["graph"]["sample"]["inputs"]["seed"], 2**64 - 1)
        self.assertEqual(result["graph"]["sample"]["inputs"]["steps"], 50)
        self.call = self.register()
        self.assertEqual(self.submit(seed=2**64 - 1, steps=50), result)
        for name in self.paths:
            (self.root / name).unlink()
        request_count = len(self.http.requests)
        self.assertEqual(self.call("status", self.key), result)
        self.assertEqual(len(self.http.requests), request_count)
        self.assertEqual(len(self.http.prompts), 1)

    def test_status_rejects_hostile_descriptors_and_saves_raw_candidate(self):
        job = self.submit()
        name = job["graph"]["save"]["inputs"]["filename_prefix"] + "_00001_.png"
        self.http.png = self.originals[1]
        image = {"filename": name, "type": "output", "subfolder": ""}
        history = {"status": {"status_str": "success", "completed": True}, "outputs": {}}
        self.http.history = {"prompt-1": history}
        for node, descriptor in [
            ("2", image), ("save", {**image, "filename": "../" + name}),
            ("save", {**image, "type": "input"}), ("save", {**image, "subfolder": "foreign"}),
        ]:
            history["outputs"] = {node: {"images": [descriptor]}}
            self.assertEqual(self.call("status", self.key)["status"], "output_error")
        self.assertFalse(any(path == "/view" for path, _ in self.http.requests))
        history["outputs"] = {"save": {"images": [image]}}
        complete = self.call("status", self.key)
        self.assertEqual(complete["status"], "completed")
        output, = complete["outputs"]
        self.assertEqual(output["sha256"], sha256(self.http.png).hexdigest())
        self.assertEqual((self.root / output["path"]).read_bytes(), self.http.png)
        self.assertEqual(len(self.http.prompts), 1)

    def test_invalid_options_and_paths_stop_before_network(self):
        (self.root / "link.png").symlink_to(self.root / self.paths[0])
        (self.root / "bad.png").write_bytes(b"bad")
        (self.root / "large.png").write_bytes(b"x" * 100)
        subdir = self.root / "nested"
        subdir.mkdir()
        (self.root / "nested-link").symlink_to(subdir, target_is_directory=True)
        for overrides in (
            {"target_path": "../canvas.png"}, {"target_path": "link.png"},
            {"target_path": "nested-link/canvas.png"}, {"target_path": "bad.png"},
            {"reference_paths": self.paths}, {"prompt": " "}, {"width": 64},
            {"seed": -1}, {"seed": 2**64}, {"seed": True}, {"steps": 51},
        ):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                self.submit(**overrides)
        with patch("comfy_generation.MAX_BYTES", 90), self.assertRaisesRegex(ValueError, "size limit"):
            self.submit(target_path="large.png")
        with self.assertRaisesRegex(ValueError, "enabled"):
            self.register(enabled=False)("submit", self.key, **self.options)
        self.assertEqual(self.http.requests, [])
        self.assertFalse(list(self.root.glob("character-mcp-comfy-*")))


class QwenSchemaTests(unittest.IsolatedAsyncioTestCase):
    async def test_graph_and_job_overrides_rejected_at_mcp_boundary(self):
        with TemporaryDirectory() as root:
            server = MCPServer("test")
            register_comfy(server, root, "http://127.0.0.1:8188", enable_qwen_reference=True)
            tool, = await server.list_tools()
            self.assertFalse(tool.input_schema["additionalProperties"])
            self.assertEqual(tool.input_schema["properties"]["workflow_id"]["enum"], ["solid_color", "qwen_reference"])
            for override in ("graph", "job", "job_path", "checkpoint", "comfy_url"):
                with self.subTest(override=override), self.assertRaisesRegex(ToolError, "extra_forbidden"):
                    await server.call_tool("comfy_generate", {
                        "action": "submit", "submission_key": str(uuid4()), override: {},
                    })
