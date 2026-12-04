from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from http.server import BaseHTTPRequestHandler
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from PIL import Image

from comfy_generation import register_comfy


class FakeComfyHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, value, status=200):
        raw = value if isinstance(value, bytes) else json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        target = urlsplit(self.path)
        self.server.requests.append((target.path, parse_qs(target.query)))
        if target.path == "/queue":
            if self.server.redirect_queue:
                self.send_response(302)
                self.send_header("Location", "/redirect-target")
                self.end_headers()
            else:
                self.send(self.server.queue, self.server.queue_status)
        elif target.path == "/history/prompt-1":
            self.send(self.server.history)
        elif target.path == "/view":
            self.send(self.server.png)
        else:
            self.send({}, 404)

    def do_POST(self):
        self.server.requests.append((self.path, {}))
        self.server.prompts.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        if self.server.lose_prompt_response:
            self.close_connection = True
        else:
            self.send({"prompt_id": "prompt-1"})


class ServerSocket:
    def __init__(self, request, response):
        self.request = request
        self.sendall = response.write

    def makefile(self, mode, buffering=None):
        return self.request


class FakeComfy:
    def __init__(self):
        self.requests = []
        self.prompts = []
        self.queue = {"queue_running": [], "queue_pending": []}
        self.queue_status = 200
        self.redirect_queue = False
        self.lose_prompt_response = False
        self.history = {}
        self.png = b""

    def connect(self, address, timeout, source_address):
        return ClientSocket(self)


class ClientSocket:
    """Feed raw HTTP through the standard-library client and server parsers."""

    def __init__(self, server):
        self.server = server
        self.request = BytesIO()

    def setsockopt(self, *args):
        pass

    def sendall(self, data):
        self.request.write(data)

    def makefile(self, mode, buffering=None):
        self.request.seek(0)
        response = BytesIO()
        FakeComfyHandler(ServerSocket(self.request, response), ("127.0.0.1", 0), self.server)
        response.seek(0)
        return response

    def close(self):
        pass


class CaptureTools:
    def tool(self):
        def register(function):
            self.function = function
            return function

        return register


class ComfyGenerationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.http = FakeComfy()
        self.enterContext(patch("http.client.socket.create_connection", self.http.connect))
        self.url = "http://127.0.0.1:8188"
        self.call = self.register()
        self.key = str(uuid4())

    def register(self):
        tools = CaptureTools()
        register_comfy(tools, self.root, self.url)
        return lambda *args, **kwargs: tools.function(*args, **kwargs).structured_content

    def finish_prompt(self, filename, *, output_type="output", subfolder=""):
        self.http.history = {"prompt-1": {
            "status": {"status_str": "success", "completed": True},
            "outputs": {"2": {"images": [{"filename": filename, "type": output_type, "subfolder": subfolder}]}},
        }}

    def test_busy_and_unavailable_allow_same_key_retry(self):
        self.assertEqual(self.call("status", self.key)["status"], "unknown")
        for queue_name in ("queue_running", "queue_pending"):
            self.http.queue[queue_name] = [["other-job"]]
            self.assertEqual(self.call("submit", self.key)["status"], "busy")
            self.http.queue[queue_name] = []
        self.http.queue_status = 503
        self.assertEqual(self.call("submit", self.key)["status"], "unavailable")
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(self.http.prompts, [])
        self.http.queue_status = 200
        self.assertEqual(self.call("submit", self.key)["status"], "submitted")
        self.assertEqual(self.call("submit", self.key)["status"], "submitted")
        self.assertEqual(len(self.http.prompts), 1)

    def test_concurrent_retries_submit_once(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(self.call, "submit", self.key) for _ in range(2)]
            self.assertEqual([job.result()["status"] for job in jobs], ["submitted", "submitted"])
        self.assertEqual(len(self.http.prompts), 1)

    def test_lost_post_response_is_durable_and_never_resubmitted(self):
        self.http.lose_prompt_response = True
        result = self.call("submit", self.key)
        self.assertEqual(result["status"], "ambiguous")
        self.assertIsNone(result["prompt_id"])
        self.assertEqual(json.loads((self.root / result["record_path"]).read_text()), result)
        recovered = self.register()
        self.assertEqual(recovered("status", self.key), result)
        self.assertEqual(recovered("submit", self.key), result)
        self.assertEqual(len(self.http.prompts), 1)

    def test_provenance_and_raw_png_survive_service_history_cleanup(self):
        job = self.call("submit", self.key, width=4, height=3, color="#12AB00")
        self.assertEqual(job["settings"], {
            "workflow_id": "solid_color", "width": 4, "height": 3, "color": "#12ab00",
        })
        self.assertEqual(job["prompt_id"], "prompt-1")
        self.assertEqual(job["inputs"], [])
        self.assertIsNone(job["seed"])
        self.assertEqual(self.http.prompts, [{"prompt": job["graph"]}])
        self.assertEqual(job["graph"]["1"], {"class_type": "EmptyImage", "inputs": {
            "width": 4, "height": 3, "batch_size": 1, "color": 0x12AB00,
        }})
        prefix = job["graph"]["2"]["inputs"]["filename_prefix"]
        filename = f"{prefix}_00001_.png"
        self.finish_prompt(filename)
        buffer = BytesIO()
        Image.new("RGB", (4, 3), "#12ab00").save(buffer, format="PNG")
        self.http.png = buffer.getvalue()

        result = self.call("status", self.key)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["outputs"], [{
            "path": f"{prefix}/{filename}", "sha256": sha256(self.http.png).hexdigest(),
        }])
        self.assertEqual((self.root / result["outputs"][0]["path"]).read_bytes(), self.http.png)
        self.assertEqual(json.loads((self.root / result["record_path"]).read_text()), result)
        self.assertIn(("/view", {"filename": [filename], "type": ["output"]}), self.http.requests)
        request_count = len(self.http.requests)
        self.http.history = {}
        self.assertEqual(self.register()("submit", self.key, width=4, height=3, color="#12ab00"), result)
        self.assertEqual(len(self.http.requests), request_count)
        with self.assertRaisesRegex(ValueError, "original settings"):
            self.call("submit", self.key)

    def test_terminal_failure_is_retained(self):
        self.call("submit", self.key)
        self.http.history = {"prompt-1": {"status": {"status_str": "error", "completed": False}}}
        result = self.call("status", self.key)
        self.assertEqual(result["status"], "failed")
        self.http.history = {}
        self.assertEqual(self.register()("status", self.key), result)
        self.assertEqual([path.name for path in (self.root / result["record_path"]).parent.iterdir()], ["job.json"])

    def test_rejects_foreign_outputs_and_invalid_png(self):
        job = self.call("submit", self.key)
        prefix = job["graph"]["2"]["inputs"]["filename_prefix"]
        valid_name = f"{prefix}_00001_.png"
        for filename, output_type, subfolder in [
            ("foreign_00001_.png", "output", ""),
            (f"../{valid_name}", "output", ""),
            (valid_name, "temp", ""),
            (valid_name, "output", "foreign"),
            (f"{prefix}_00001_.jpg", "output", ""),
        ]:
            with self.subTest(filename=filename, output_type=output_type, subfolder=subfolder):
                self.finish_prompt(filename, output_type=output_type, subfolder=subfolder)
                self.assertEqual(self.call("status", self.key)["status"], "output_error")
        self.assertFalse(any(path == "/view" for path, _ in self.http.requests))
        self.finish_prompt(valid_name)
        self.http.png = b"not a PNG"
        self.assertEqual(self.call("status", self.key)["status"], "output_error")
        self.assertEqual(list(self.root.glob("*/*.png")), [])

    def test_rejects_redirect_and_non_loopback_config(self):
        for url in ("http://192.0.2.1:8188", "http://127.0.0.1@example.org", "file:///tmp", "http://"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                register_comfy(CaptureTools(), self.root, url)
        self.http.redirect_queue = True
        self.assertEqual(self.call("submit", self.key)["status"], "unavailable")
        self.assertEqual(self.http.requests, [("/queue", {})])
        self.assertEqual(self.http.prompts, [])

    def test_rejects_invalid_settings_and_symlinked_job(self):
        with self.assertRaisesRegex(ValueError, "UUID"):
            self.call("submit", "../outside")
        for dimensions in ({"width": 0}, {"height": 513}):
            with self.assertRaisesRegex(ValueError, "1 to 512"):
                self.call("submit", self.key, **dimensions)
        with self.assertRaisesRegex(ValueError, "#RRGGBB"):
            self.call("submit", self.key, color="red")
        (self.root / f"character-mcp-comfy-{self.key}").symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "symlink"):
            self.call("submit", self.key)
        self.assertEqual(self.http.requests, [])


class RegistrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_mcp_registration_and_structured_result(self):
        with TemporaryDirectory() as root:
            server = MCPServer("test")
            register_comfy(server, Path(root), "http://127.0.0.1:8188")
            self.assertEqual([tool.name for tool in await server.list_tools()], ["comfy_generate"])
            key = str(uuid4())
            async def run_inline(function):
                return function()

            with patch("anyio.to_thread.run_sync", run_inline):
                result = await server.call_tool("comfy_generate", {"action": "status", "submission_key": key})
            self.assertEqual(result.structured_content["status"], "unknown")
            self.assertEqual(result.structured_content["submission_key"], key)

    async def test_mcp_omission_uses_utility_for_submit_and_stored_recipe_for_status(self):
        async def run_inline(function):
            return function()

        backend = FakeComfy()
        with (
            TemporaryDirectory() as directory,
            patch("anyio.to_thread.run_sync", run_inline),
            patch("http.client.socket.create_connection", backend.connect),
        ):
            root = Path(directory)
            server = MCPServer("test")
            register_comfy(server, root, "http://127.0.0.1:8188", enable_text_to_image=True)
            key = str(uuid4())
            submit = {"action": "submit", "submission_key": key}
            with self.assertRaisesRegex(ToolError, "Choose an explicit workflow_id"):
                await server.call_tool("comfy_generate", {**submit, "prompt": "A cube"})
            self.assertEqual(backend.requests, [])
            self.assertEqual(list(root.iterdir()), [])

            result = (await server.call_tool("comfy_generate", submit)).structured_content
            self.assertEqual(result["status"], "submitted")
            self.assertEqual(result["settings"], {
                "workflow_id": "solid_color", "width": 64, "height": 64, "color": "#000000",
            })
            retry = (await server.call_tool("comfy_generate", {
                **submit, "workflow_id": "solid_color",
            })).structured_content
            self.assertEqual(retry["settings"], result["settings"])
            self.assertEqual(len(backend.prompts), 1)

            recipe_key = str(uuid4())
            job = root / f"character-mcp-comfy-{recipe_key}"
            job.mkdir()
            receipt = {
                "status": "failed", "submission_key": recipe_key, "inputs": [],
                "settings": {
                    "workflow_id": "text_to_image", "prompt": "A cube",
                    "width": 256, "height": 256, "steps": 6, "seed": 0,
                },
            }
            (job / "job.json").write_text(json.dumps(receipt), encoding="utf-8")
            prior_requests = backend.requests.copy()
            status = {"action": "status", "submission_key": recipe_key}
            for args in (status, {**status, "workflow_id": "solid_color"}):
                recovered = (await server.call_tool("comfy_generate", args)).structured_content
                self.assertEqual(recovered, receipt)
            with self.assertRaisesRegex(ToolError, "submission key alone"):
                await server.call_tool("comfy_generate", {**status, "workflow_id": "text_to_image"})
            self.assertEqual(backend.requests, prior_requests)
