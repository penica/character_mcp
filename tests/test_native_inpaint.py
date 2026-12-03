from contextlib import contextmanager
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from uuid import UUID, uuid4

from jsonschema import Draft202012Validator
from PIL import Image, ImageDraw

from regional_generation import pin, png_bytes
from test_comfy_generation import FakeComfy
from test_flux_text_to_image import FluxComfyHandler, graph_hash
from test_qwen_generation import QwenHandler
from test_regional_generation import seed_public_fixture
import test_streamable_http as streamable_http


class NativeComfyHandler(QwenHandler, FluxComfyHandler):
    pass


@contextmanager
def synthetic_backend():
    with ThreadingHTTPServer(("127.0.0.1", 0), NativeComfyHandler) as backend:
        backend.__dict__.update(vars(FakeComfy()))
        backend.stats = {"system": {"comfyui_version": "0.47.0"},
                         "devices": [{"name": "Synthetic XPU"}]}
        backend.uploads = []
        backend.after_upload = None
        backend.upload_subfolder = ""
        backend.reject_prompt = False
        backend.nodes = {name: {} for name in (
            "LoadImage", "ImageToMask", "QwenImage21Cache", "TextEncodeQwenImage21",
            "VAEEncode", "SetLatentNoiseMask", "KSampler", "VAEDecode", "PreviewImage",
        )}
        for name, selector, model in (
            ("UNETLoader", "unet_name", "qwen_image_2.1_int8_convrot.safetensors"),
            ("CLIPLoader", "clip_name", "qwen3vl_8b_w4a8.safetensors"),
            ("VAELoader", "vae_name", "qwen_image_2.1_vae_bf16.safetensors"),
        ):
            backend.nodes[name] = {"input": {"required": {selector: ["COMBO", {"options": [model]}]}}}
        thread = Thread(target=backend.serve_forever, kwargs={"poll_interval": 0.05})
        thread.start()
        try:
            yield backend, ("--comfy-url", f"http://127.0.0.1:{backend.server_port}")
        finally:
            backend.shutdown()
            thread.join()


def save(root, name, image):
    raw = png_bytes(image)
    (root / name).write_bytes(raw)
    return pin(name, raw)


def finish(backend, png):
    request = backend.prompts[-1]
    prompt_id = request["prompt_id"]
    image = {"filename": "ComfyUI_temp_abcde_00001_.png", "subfolder": "", "type": "temp"}
    job = {
        "prompt": [0, prompt_id, request["prompt"]],
        "status": {"status_str": "success", "completed": True},
        "outputs": {"preview": {"images": [image]}},
    }
    backend.history[prompt_id] = job
    backend.png = png
    return job, image


class NativeInpaintTests(unittest.IsolatedAsyncioTestCase):
    session = streamable_http.StreamableHTTPTest.session
    server_url = streamable_http.StreamableHTTPTest.server_url
    wait_for_listener = streamable_http.StreamableHTTPTest.wait_for_listener

    async def call(self, client, tool, args, error=None):
        result = await client.call_tool(tool, args)
        if error is not None:
            self.assertTrue(result.is_error, result.content)
            self.assertIn(error, result.content[0].text)
        else:
            self.assertFalse(result.is_error, result.content)
        return result.structured_content

    async def test_native_validation_dependency_and_upload_retry(self):
        with TemporaryDirectory() as directory, synthetic_backend() as (backend, binding):
            root = Path(directory)
            base = save(root, "canvas.png", Image.new("RGB", (64, 32), "white"))
            valid = save(root, "mask.png", Image.new("L", (64, 32), 255))
            gray = save(root, "gray.png", Image.new("L", (64, 32), 128))
            wrong_size = save(root, "wrong.png", Image.new("L", (32, 32)))
            rgba = save(root, "rgba.png", Image.new("RGBA", (64, 32)))
            invalid_edge = save(root, "edge.png", Image.new("RGB", (64, 31)))
            args = ("--edit-root", directory, *binding)
            submit = {"action": "submit", "submission_key": str(uuid4()), "workflow_id": "masked_inpaint",
                      "target_path": base["path"], "generation_mask": valid, "prompt": "Make the swatch orange."}
            async with self.session(*args) as client:
                self.assertEqual((await self.call(client, "get_context", {"detail": "full"}))["generation_workflows"], ["solid_color"])
                await self.call(client, "comfy_generate", submit, "solid_color")
            async with self.session(*args, "--enable-native-inpaint", "--enable-text-to-image") as client:
                tools = {tool.name: tool for tool in (await client.list_tools()).tools}
                self.assertEqual(set(tools), streamable_http.ROOT_TOOLS | {"comfy_generate", "regional_generation", "generate_variations"})
                Draft202012Validator.check_schema(tools["comfy_generate"].input_schema)
                context = await self.call(client, "get_context", {"detail": "full"})
                self.assertEqual(context["generation_workflows"],
                                 ["solid_color", "text_to_image", "masked_inpaint", "reference_inpaint"])
                for workflow, count in (("masked_inpaint", 0), ("reference_inpaint", 1)):
                    recipe = context["workflows"][workflow]
                    self.assertEqual(recipe["runtime_state"], "unchecked")
                    self.assertEqual(recipe["limits"]["reference_count"], count)
                    self.assertEqual(recipe["limits"]["mask_denoise_value"], 255)
                self.assertNotEqual(context["workflows"]["masked_inpaint"]["template_sha256"],
                                    context["workflows"]["reference_inpaint"]["template_sha256"])
                for patch, error in (
                    ({"reference_paths": []}, "Omit reference_paths"),
                    ({"workflow_id": "reference_inpaint"}, "exactly one"),
                    ({"workflow_id": "reference_inpaint", "reference_paths": ["ref.png", "canvas.png"]}, "exactly one"),
                    ({"workflow_id": "reference_inpaint", "reference_paths": ["canvas.png"]}, "distinct"),
                    ({"workflow_id": "text_to_image"}, "only when submitting"),
                    ({"workflow_id": "solid_color"}, "only when submitting"),
                    ({"width": 64}, "Omit width"),
                    ({"generation_mask": gray}, "binary"),
                    ({"generation_mask": wrong_size}, "working size"),
                    ({"generation_mask": None}, "Supply target_path and generation_mask"),
                    ({"generation_mask": {**valid, "polarity": "inverted"}}, "extra_forbidden"),
                    ({"generation_mask": {**valid, "sha256": "0" * 64}}, "SHA-256"),
                    ({"target_path": rgba["path"]}, "required mode"),
                    ({"target_path": invalid_edge["path"]}, "multiples of 32"),
                    ({"workflow_id": "reference_inpaint", "reference_paths": [invalid_edge["path"]]},
                     "multiples of 32"),
                ):
                    with self.subTest(patch=patch):
                        await self.call(client, "comfy_generate", {**submit, **patch}, error)
                self.assertEqual(backend.requests, [])
                node = backend.nodes.pop("SetLatentNoiseMask")
                blocked = await self.call(client, "comfy_generate", submit)
                self.assertEqual((blocked["status"], blocked["code"]), ("dependency_error", "node_missing"))
                backend.nodes["SetLatentNoiseMask"] = node
                selector = backend.nodes["CLIPLoader"]["input"]["required"]["clip_name"][1]["options"]
                model = selector.pop()
                blocked = await self.call(client, "comfy_generate", submit)
                self.assertEqual(blocked["code"], "model_missing")
                selector.append(model)
                self.assertEqual(backend.uploads, [])
                backend.queue["queue_pending"] = [["busy"]]
                self.assertEqual((await self.call(client, "comfy_generate", submit))["status"], "busy")
                backend.queue["queue_pending"] = []
                backend.upload_subfolder = "unexpected"
                failed = await self.call(client, "comfy_generate", submit)
                self.assertEqual(failed["status"], "upload_error")
                self.assertEqual(backend.prompts, [])

            async with self.session(*args, "--enable-native-inpaint") as client:
                backend.upload_subfolder = ""
                submitted = await self.call(client, "comfy_generate", submit)
                self.assertEqual(submitted["status"], "submitted")
                retried = await self.call(client, "comfy_generate", submit)
                self.assertEqual(retried["status"], "submitted")
                self.assertEqual(retried["prompt_id"], submitted["prompt_id"])
                self.assertEqual(retried["graph_sha256"], submitted["graph_sha256"])
                self.assertEqual(len({name for name, _, _ in backend.uploads}), 3)
                self.assertEqual(len(backend.prompts), 1)
                self.assertEqual(submitted["graph"]["condition"]["inputs"]["images.image_1"], ["target", 0])
                self.assertNotIn("images.image_2", submitted["graph"]["condition"]["inputs"])
                self.assertNotIn("reference", submitted["graph"])
                self.assertEqual([item["role"] for item in submitted["inputs"]], ["target_canvas", "generation_mask"])
                finish(backend, png_bytes(Image.new("RGB", (64, 32), "black")))
                done = await self.call(client, "comfy_generate",
                                       {"action": "status", "submission_key": submit["submission_key"]})
                self.assertEqual(done["status"], "completed")
                self.assertEqual(done["working_size"], [64, 32])
                backend.reject_prompt = True
                rejected = await self.call(client, "comfy_generate", {**submit, "submission_key": str(uuid4())})
                self.assertEqual((rejected["status"], rejected["readiness"], rejected["code"]),
                                 ("failed", "failed_validation", "failed_validation"))

    async def test_reference_inpaint_from_prepare_to_approved_replay(self):
        with TemporaryDirectory() as directory, synthetic_backend() as (backend, binding):
            root = Path(directory)
            fixture = seed_public_fixture(root)
            prepare = {key: value for key, value in fixture.items() if key != "references"}
            mask = Image.new("L", (40, 30))
            ImageDraw.Draw(mask).rectangle((0, 0, 12, 6), fill=255)
            mask.putpixel((3, 3), 0)
            opacity = Image.new("L", mask.size, 255)
            opacity.putpixel((1, 1), 128)
            opacity.putpixel((2, 2), 0)
            prepare.update(
                workflow_id="reference_inpaint", context=0, generation_mask=save(root, "native.png", mask),
                references=[save(root, "ref.png", Image.new("RGB", (32, 64), "green"))],
                opacity=save(root, "opacity.png", opacity),
            )
            args = ("--edit-root", directory, *binding)
            async with self.session(*args, "--enable-native-inpaint") as client:
                async def regional(request):
                    return await self.call(client, "regional_generation", {"request": request})

                await self.call(client, "regional_generation", {"request": {**prepare, "crop_box": [0, 0, 9, 7],
                                                                             "context": None}}, "generation-mask pixels")
                prepared = await regional(prepare)
                self.assertEqual(prepared, await regional(prepare))
                self.assertEqual(prepared["transform"]["native_crop"], [0, 0, 13, 7])
                work_mask = prepared["generation"]["generation_mask"]
                with Image.open(root / work_mask["path"]) as working:
                    left, top, right, bottom = prepared["transform"]["working_content"]
                    self.assertEqual((working.mode, working.size), ("L", (512, 512)))
                    self.assertEqual(working.getpixel((left, top)), 255)
                    self.assertEqual(working.getpixel((0, 0)), 0)
                    self.assertEqual(working.getpixel((round((right - left) * 3.5 / 13),
                                                       top + round((bottom - top) * 3.5 / 7))), 0)
                submit = {**prepared["generation"], "action": "submit", "submission_key": str(uuid4()),
                          "prompt": "Use the green reference."}
                reference_path = root / submit["reference_paths"][0]
                original = reference_path.read_bytes()
                replacement = png_bytes(Image.new("RGB", (32, 64), "orange"))
                backend.after_upload = lambda: reference_path.write_bytes(replacement)
                backend.lose_prompt_response = True
                ambiguous = await self.call(client, "comfy_generate", submit)
                self.assertEqual(ambiguous["status"], "ambiguous")
                self.assertEqual(ambiguous["readiness"], "resolved")
                self.assertEqual(ambiguous["prompt_id"], str(UUID(ambiguous["prompt_id"])))
                self.assertEqual(backend.uploads[-1][2], original)
                self.assertEqual(ambiguous["graph"]["condition"]["inputs"]["images.image_2"], ["reference", 0])
                self.assertEqual(ambiguous["graph"]["sample"]["inputs"]["latent_image"], ["masked", 0])
                self.assertEqual(ambiguous["graph_sha256"], graph_hash(backend.prompts[-1]["prompt"]))
                for slot, (item, upload) in enumerate(zip(ambiguous["inputs"], backend.uploads, strict=True), 1):
                    self.assertEqual((slot, item["role"]), (item["slot"],
                                     ("target_canvas", "generation_mask", "visual_reference")[slot - 1]))
                    self.assertEqual(item["upload_name"], upload[0])
                    immutable = original if slot == 3 else (root / item["path"]).read_bytes()
                    self.assertEqual(upload[2], immutable)
                    self.assertEqual(item["sha256"], pin(item["path"], immutable)["sha256"])
                await self.call(client, "comfy_generate", submit, "original PNG bytes")
                reference_path.write_bytes(original)

            # A new server can poll a retained key with both recipe flags off.
            async with self.session(*args) as client:
                status = {"action": "status", "submission_key": submit["submission_key"]}
                self.assertEqual(await self.call(client, "comfy_generate", status), ambiguous)
                history, image = finish(backend, png_bytes(Image.new("RGB", (511, 512), "lime")))
                history["prompt"][2] = {}
                self.assertEqual((await self.call(client, "comfy_generate", status))["status"], "output_error")
                history["prompt"][2] = backend.prompts[-1]["prompt"]
                image["subfolder"] = "../"
                view_count = sum(path == "/view" for path, _ in backend.requests)
                self.assertEqual((await self.call(client, "comfy_generate", status))["status"], "output_error")
                self.assertEqual(sum(path == "/view" for path, _ in backend.requests), view_count)
                image["subfolder"] = ""
                self.assertEqual((await self.call(client, "comfy_generate", status))["status"], "output_error")
                backend.png = png_bytes(Image.new("RGBA", (512, 512), (0, 255, 0, 252)))
                output_path = root / f"character-mcp-comfy-{submit['submission_key']}" / "raw.png"
                output_path.write_bytes(b"unexpected occupant")
                conflict = await self.call(client, "comfy_generate", status)
                self.assertEqual(conflict["status"], "output_error")
                self.assertEqual(output_path.read_bytes(), b"unexpected occupant")
                # Simulate the receipt write being interrupted after a durable raw PNG write.
                output_path.write_bytes(backend.png)
                completed = await self.call(client, "comfy_generate", status)
                self.assertEqual(completed["status"], "completed")
                self.assertEqual(completed["readiness"], "runtime_validated")
                self.assertEqual(completed["record_path"], f"character-mcp-comfy-{submit['submission_key']}/job.json")
                raw, = completed["outputs"]
                self.assertEqual((root / raw["path"]).read_bytes(), backend.png)
                record = completed["record_ref"]
                self.assertEqual(record, pin(record["path"], (root / record["path"]).read_bytes()))
                self.assertEqual(backend.requests[-1][1]["type"], ["temp"])
                self.assertEqual(len(backend.prompts), 1)
                self.assertEqual(len(backend.uploads), 3)

            async with self.session(*args, "--enable-native-inpaint") as client:
                self.assertEqual(completed, await self.call(client, "comfy_generate", status))
                self.assertEqual(completed, await self.call(client, "comfy_generate", submit))
                request = {"action": "restore", "plan_pin": prepared["plan"], "job_pin": completed["record_ref"]}
                await self.call(client, "regional_generation", {"request": {
                    **request, "job_pin": {**record, "sha256": "0" * 64},
                }}, "SHA-256")
                changed_plan = await self.call(client, "regional_generation", {"request": {**prepare, "context": 1}})
                await self.call(client, "regional_generation", {"request": {
                    **request, "plan_pin": changed_plan["plan"],
                }}, "staged regional inputs")
                source_mask_path = root / prepare["generation_mask"]["path"]
                source_png = source_mask_path.read_bytes()
                source_mask_path.write_bytes(b"stale")
                await self.call(client, "regional_generation", {"request": request}, "SHA-256")
                source_mask_path.write_bytes(source_png)
                restored = await self.call(client, "regional_generation", {"request": request})
                self.assertEqual(restored, await self.call(client, "regional_generation", {"request": request}))
                preview = await self.call(client, "protected_edit", {**restored["preview"], "include_proposed": True})
                self.assertEqual(preview["input_sha256"]["mask"], prepare["permission"]["sha256"])
                self.assertEqual(preview["input_sha256"]["opacity"], prepare["opacity"]["sha256"])
                apply = {k: v for k, v in restored["preview"].items() if k != "save_review_receipt"}
                apply.update(stage="apply", confirmed=True, review_id=preview["review_id"],
                             apply_key=preview["apply_key"], review_receipt=preview["review_receipt"])
                await self.call(client, "protected_edit", apply, "explicit owner approval")
                apply["owner_approval"] = {
                    "scope": "reviewed_protected_edit", "review_sha256": preview["review_receipt"]["sha256"],
                    "evidence": "Disposable synthetic fixture only.",
                }
                candidate = await self.call(client, "protected_edit", apply)
                self.assertEqual(candidate, await self.call(client, "protected_edit", apply))
                with Image.open(root / candidate["output_path"]) as image, Image.open(root / "base.png") as original:
                    with Image.open(root / "permission.png") as permission, Image.open(root / "exclusions.png") as excluded:
                        for y in range(image.height):
                            for x in range(image.width):
                                point = (x, y)
                                actual = image.getpixel(point)
                                expected = original.getpixel(point)
                                if permission.getpixel(point) and not excluded.getpixel(point):
                                    weight = opacity.getpixel(point)
                                    expected = (*(round((a * (255 - weight) + b * weight) / 255)
                                                  for a, b in zip(expected[:3], (0, 255, 0), strict=True)), expected[3])
                                self.assertEqual(actual, expected, point)
                replay = await self.call(client, "artifact_verify_replay", {
                    "task_id": "native-inpaint-public", "check_kind": "offline_fixture",
                    "recipe_id": "protected_composite_v1", "base_ref": prepare["base"],
                    "mask_ref": prepare["permission"], "exclusions_ref": prepare["exclusions"],
                    "opacity_ref": prepare["opacity"], "patch_ref": restored["donor"], "donor_blend": "alpha",
                    "expected_ref": {"path": candidate["output_path"], "sha256": candidate["output_sha256"]},
                })
                self.assertTrue(replay["metrics"]["file_match"])
                self.assertTrue(replay["metrics"]["pixel_match"])
                (root / raw["path"]).write_bytes(b"stale")
                await self.call(client, "regional_generation", {"request": request}, "exact SHA-256 for receipt outputs[0]")
                self.assertEqual(json.loads((root / record["path"]).read_bytes())["prompt_id"], completed["prompt_id"])
