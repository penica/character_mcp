from contextlib import contextmanager
from http.server import HTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from uuid import uuid4

from PIL import Image, ImageDraw

from artifact_replay import FileRef, register_verify_replay
from comfy_generation import register_comfy
from protected_edit import register_protected_edit
from protected_receipts import Approval
from regional_generation import pin, png_bytes, prepare, restore
from test_artifact_replay import ToolRegistry
from test_comfy_generation import CaptureTools, FakeComfy
from test_qwen_generation import QwenHandler, QwenSocket


def seed_public_fixture(root):
    images = {
        "base": Image.new("RGBA", (40, 30), (25, 50, 75, 120)),
        "permission": Image.new("L", (40, 30)),
        "exclusions": Image.new("L", (40, 30)),
        "primary": Image.new("RGB", (16, 16), "green"),
        "secondary": Image.new("RGB", (16, 16), "blue"),
    }
    ImageDraw.Draw(images["permission"]).rectangle((0, 0, 8, 6), fill=255)
    images["permission"].putpixel((3, 3), 0)
    images["exclusions"].putpixel((0, 0), 255)
    pins = {}
    for name, image in images.items():
        path = f"{name}.png"
        raw = png_bytes(image)
        (root / path).write_bytes(raw)
        pins[name] = pin(path, raw)
    return {
        "action": "prepare", "base": pins["base"], "permission": pins["permission"],
        "exclusions": pins["exclusions"], "references": [pins["primary"], pins["secondary"]],
    }


class RegionalFixtureHandler(QwenHandler):
    def do_GET(self):
        if self.path == "/history/prompt-1":
            graph = self.server.prompts[-1]["prompt"]
            node = "save" if "save" in graph else "2"
            prefix = graph[node]["inputs"]["filename_prefix"]
            self.server.history = {"prompt-1": {
                "status": {"status_str": "success", "completed": True},
                "outputs": {node: {"images": [
                    {"filename": f"{prefix}_00001_.png", "subfolder": "", "type": "output"},
                ]}},
            }}
        super().do_GET()


@contextmanager
def regional_fixture_backend():
    """Serve a deterministic fake ComfyUI for a single disposable client."""
    with HTTPServer(("127.0.0.1", 0), RegionalFixtureHandler) as backend:
        backend.__dict__.update(vars(FakeComfy()))
        backend.uploads = []
        backend.after_upload = None
        backend.upload_subfolder = ""
        backend.png = png_bytes(Image.new("RGB", (512, 512), "lime"))
        thread = Thread(target=backend.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{backend.server_port}"
        finally:
            backend.shutdown()
            thread.join()


class RegionalGenerationTest(unittest.TestCase):
    def test_qwen_job_to_reviewed_candidate(self):
        root = Path(self.enterContext(TemporaryDirectory()))

        def save(name, image):
            raw = png_bytes(image)
            (root / name).write_bytes(raw)
            return pin(name, raw)

        original = Image.new("RGBA", (80, 60), (25, 50, 75, 120))
        original.info["srgb"] = 0
        original.putpixel((0, 0), (25, 50, 75, 13))
        base = save("base.png", original)
        base_bytes = (root / base["path"]).read_bytes()
        mask = Image.new("L", original.size)
        ImageDraw.Draw(mask).polygon([(0, 0), (13, 0), (17, 7), (0, 9)], fill=255)
        mask.putpixel((4, 4), 0)
        permission = save("permission.png", mask)
        exclusion = Image.new("L", original.size)
        exclusion.putpixel((0, 0), 255)
        exclusions = save("exclusions.png", exclusion)
        references = [save(f"ref-{n}.png", Image.new("RGB", (32, 32), color))
                      for n, color in enumerate(("green", "blue"))]
        prepared = prepare(root, base, permission, references, exclusions)
        self.assertEqual(prepared, prepare(root, base, permission, references, exclusions))
        transform = prepared["transform"]
        self.assertEqual(transform["requested_crop"], [-16, -16, 34, 26])
        self.assertEqual(transform["native_crop"], [0, 0, 34, 26])
        self.assertEqual(transform["working_content"], [0, 60, 512, 452])
        self.assertIsNone(json.loads((root / prepared["plan"]["path"]).read_bytes())["generation_mask"])

        backend = FakeComfy()
        backend.uploads = []
        backend.after_upload = None
        backend.upload_subfolder = ""
        self.enterContext(patch("http.client.socket.create_connection", lambda *args: QwenSocket(backend)))
        tools = CaptureTools()
        register_comfy(tools, root, "http://127.0.0.1:8188", enable_qwen_reference=True)
        key = str(uuid4())
        submitted = tools.function("submit", key, prompt="Make the synthetic patch green.",
                                   **prepared["generation"]).structured_content
        self.assertEqual(submitted["status"], "submitted")
        self.assertNotIn("mask", submitted["graph"])
        self.assertEqual(len(backend.uploads), 3)
        backend.history["prompt-1"] = {
            "status": {"status_str": "success", "completed": True},
            "outputs": {"save": {"images": [{"filename": f"character-mcp-comfy-{key}_00001_.png",
                                             "subfolder": "", "type": "output"}]}},
        }
        backend.png = png_bytes(Image.new("RGB", (511, 512), "lime"))
        wrong = tools.function("status", key).structured_content
        job_path = wrong["record_path"]
        wrong_pin = pin(job_path, (root / job_path).read_bytes())
        with self.assertRaisesRegex(ValueError, "working dimensions"):
            restore(root, prepared["plan"], wrong_pin)

        # Use a second disposable result because completed generation records are immutable.
        key = str(uuid4())
        tools.function("submit", key, prompt="Make the synthetic patch green.", **prepared["generation"])
        backend.history["prompt-1"]["outputs"]["save"]["images"][0]["filename"] = (
            f"character-mcp-comfy-{key}_00001_.png"
        )
        generated = Image.new("RGB", (512, 512), "red")
        generated.paste((0, 255, 0), transform["working_content"])
        backend.png = png_bytes(generated)
        completed = tools.function("status", key).structured_content
        job_path = completed["record_path"]
        job_pin = pin(job_path, (root / job_path).read_bytes())
        restored = restore(root, prepared["plan"], job_pin)
        self.assertEqual(restored, restore(root, prepared["plan"], job_pin))

        register_protected_edit(tools, root)
        preview = tools.function(**restored["preview"], include_difference=True).structured_content
        apply = {**restored["preview"], "stage": "apply", "confirmed": True, "review_id": preview["review_id"],
                 "review_receipt": preview["review_receipt"], "apply_key": preview["apply_key"]}
        apply.pop("save_review_receipt")
        with self.assertRaisesRegex(ValueError, "explicit owner approval"):
            tools.function(**apply)
        apply["owner_approval"] = Approval.model_validate({
            "scope": "reviewed_protected_edit", "review_sha256": preview["review_receipt"]["sha256"],
            "evidence": "Disposable test fixture only.",
        })
        changed_mask = mask.copy()
        changed_mask.putpixel((4, 4), 255)
        save("permission.png", changed_mask)
        with self.assertRaises(ValueError):
            tools.function(**apply)
        save("permission.png", mask)
        applied = tools.function(**apply).structured_content
        self.assertEqual(applied, tools.function(**apply).structured_content)
        with Image.open(root / applied["output_path"]) as candidate:
            self.assertEqual(candidate.size, original.size)
            self.assertEqual(candidate.mode, original.mode)
            self.assertEqual(candidate.info.get("srgb"), 0)
            for y in range(original.height):
                for x in range(original.width):
                    prior = original.getpixel((x, y))
                    editable = mask.getpixel((x, y)) and not exclusion.getpixel((x, y))
                    self.assertEqual(candidate.getpixel((x, y)), (0, 255, 0, prior[3]) if editable else prior)
        self.assertEqual((root / base["path"]).read_bytes(), base_bytes)

        registry = ToolRegistry()
        register_verify_replay(registry, root)
        replay = registry.call(
            task_id="regional-fixture", check_kind="offline_fixture", recipe_id="protected_composite_v1",
            base_ref=FileRef(**base), mask_ref=FileRef(**permission), exclusions_ref=FileRef(**exclusions),
            patch_ref=FileRef(**restored["donor"]),
            expected_ref=FileRef(path=applied["output_path"], sha256=applied["output_sha256"]),
            donor_blend="alpha",
        )
        self.assertEqual(replay["status"], "verified", replay["blockers"])
        self.assertTrue(replay["metrics"]["file_match"])
        self.assertTrue(replay["metrics"]["pixel_match"])
