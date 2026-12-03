from hashlib import sha256
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
import unittest
from uuid import UUID, uuid4
from zlib import crc32

from jsonschema import Draft202012Validator
from PIL import Image, PngImagePlugin

import test_native_inpaint as native
from test_flux_text_to_image import graph_hash
import test_streamable_http as http
import upscale_detail as upscale


MODEL_PIN = "37f9a931c215f040aa6d50f711f2cb115f713c46df1d0d6469a8bd7bfe9a60bb"
MODEL = b"synthetic stand-in for the approved model bytes"


class UpscaleDetailMCPTest(unittest.IsolatedAsyncioTestCase):
    session = http.StreamableHTTPTest.session
    server_url = http.StreamableHTTPTest.server_url
    wait_for_listener = http.StreamableHTTPTest.wait_for_listener
    call = native.NativeInpaintTests.call

    def fixture_entrypoint(self, directory):
        # Keep the production pin immutable. Change only expected bytes in this disposable process.
        self.assertEqual(upscale.MODEL_SHA256, MODEL_PIN)
        entrypoint = Path(directory) / "fixture_server.py"
        entrypoint.write_text(
            "import runpy, sys\n"
            f"sys.path.insert(0, {str(http.SERVER.parent)!r})\n"
            "import upscale_detail\n"
            f"upscale_detail.MODEL_BYTES = {len(MODEL)}\n"
            f"upscale_detail.MODEL_SHA256 = {sha256(MODEL).hexdigest()!r}\n"
            f"runpy.run_path({str(http.SERVER)!r}, run_name='__main__')\n",
            encoding="utf-8",
        )
        return entrypoint

    async def test_pins_geometry_and_typed_readiness(self):
        with TemporaryDirectory() as directory, native.synthetic_backend() as (backend, binding):
            root = Path(directory)
            model = root / upscale.MODEL_NAME
            source = native.save(root, "canvas.png", Image.new("RGB", (37, 19), "purple"))
            rgba = native.save(root, "rgba.png", Image.new("RGBA", (37, 19), (11, 22, 33, 255)))
            wide = native.save(root, "wide.png", Image.new("RGB", (1025, 1)))
            area = native.save(root, "area.png", Image.new("RGB", (1000, 501)))
            gamma = PngImagePlugin.PngInfo()
            gamma.add(b"gAMA", pack(">I", 100000))
            Image.new("RGB", (37, 19)).save(root / "gamma.png", pnginfo=gamma)
            tagged = native.pin("gamma.png", (root / "gamma.png").read_bytes())
            # Insert the public cICP chunk after IHDR, independent of Pillow's encoder support.
            chunk = b"cICP" + bytes((9, 16, 0, 1))
            source_bytes = (root / source["path"]).read_bytes()
            hdr_bytes = source_bytes[:33] + pack(">I", 4) + chunk + pack(">I", crc32(chunk)) + source_bytes[33:]
            (root / "cicp.png").write_bytes(hdr_bytes)
            hdr = native.pin("cicp.png", hdr_bytes)
            args = ("--edit-root", directory, *binding)
            canvas_request = {"action": "upscale", "source": source, "method": "model_based"}
            submit = {"action": "submit", "submission_key": str(uuid4()), "workflow_id": "upscale_detail",
                      "source": source}
            async with self.session(*args) as client:
                unavailable = await self.call(client, "canvas_geometry", {"request": canvas_request})
                self.assertEqual(unavailable["model_state"], "operator_enable_required")
                await self.call(client, "comfy_generate", submit, "solid_color")
            entrypoint = self.fixture_entrypoint(directory)
            async with self.session(
                *args, "--enable-upscale-detail", "--upscale-model-path", str(model), entrypoint=entrypoint,
            ) as client:
                tools = {tool.name: tool for tool in (await client.list_tools()).tools}
                self.assertEqual(set(tools), http.ROOT_TOOLS | {"comfy_generate"})
                for name in ("comfy_generate", "canvas_geometry"):
                    Draft202012Validator.check_schema(tools[name].input_schema)
                    Draft202012Validator.check_schema(tools[name].output_schema)
                context = await self.call(client, "get_context", {"detail": "full"})
                recipe = context["workflows"]["upscale_detail"]
                self.assertEqual(recipe["runtime_state"], "unchecked")
                self.assertEqual(recipe["model"]["revision"], "ea19b4cd14f85a5b914eee8aa7ff77bc371039a0")
                staged = await self.call(client, "canvas_geometry", {"request": canvas_request})
                self.assertEqual(staged["model_state"], "ready_for_submit")
                self.assertEqual(staged["transform"], {"source_size": [37, 19], "output_size": [148, 76], "scale": 4})
                self.assertEqual(staged["generation_arguments"], {
                    name: submit[name] for name in ("action", "workflow_id", "source")
                })
                await self.call(client, "canvas_geometry", {"request": {**canvas_request, "scale": 2}}, "scale 4")
                for bad, error in (
                    (rgba, "required mode"), (wide, "per side"), (area, "total pixels"), (tagged, "sRGB"), (hdr, "sRGB"),
                    ({**source, "sha256": "0" * 64}, "SHA-256"),
                ):
                    await self.call(client, "comfy_generate", {**submit, "source": bad}, error)
                await self.call(client, "comfy_generate", {**submit, "width": 148}, "only the pinned RGB PNG")
                self.assertEqual(backend.requests, [])
                self.assertEqual((await self.call(client, "comfy_generate", submit))["code"], "model_missing")
                model.write_bytes(bytes(len(MODEL)))
                mismatch = await self.call(client, "comfy_generate", submit)
                self.assertEqual((mismatch["status"], mismatch["code"]), ("dependency_error", "model_mismatch"))
                Draft202012Validator(tools["comfy_generate"].output_schema).validate(mismatch)
                model.write_bytes(MODEL)
                stats = backend.stats
                backend.stats = {}
                self.assertEqual((await self.call(client, "comfy_generate", submit))["code"], "incompatible_runtime")
                backend.stats = stats
                self.assertEqual((await self.call(client, "comfy_generate", submit))["code"], "node_missing")
                backend.nodes.update({"SaveImage": {}, "ImageUpscaleWithModel": {}, "UpscaleModelLoader": {
                    "input": {"required": {"model_name": [["other.safetensors"], {}]}},
                }})
                self.assertEqual((await self.call(client, "comfy_generate", submit))["code"], "model_missing")
                self.assertEqual(backend.uploads, [])
                self.assertEqual(backend.prompts, [])
                self.assertEqual(list(root.glob("character-mcp-comfy-*")), [])

    async def test_lost_response_restart_and_independent_verification(self):
        with TemporaryDirectory() as directory, native.synthetic_backend() as (backend, binding):
            root = Path(directory)
            model = root / upscale.MODEL_NAME
            model.write_bytes(MODEL)
            source_path = root / "canvas.png"
            metadata = PngImagePlugin.PngInfo()
            metadata.add(b"sRGB", b"\x00")
            metadata.add_text("fixture", "Exact source bytes must retain this chunk.")
            Image.new("RGB", (29, 13), "purple").save(source_path, pnginfo=metadata)
            original = source_path.read_bytes()
            source = native.pin(source_path.name, original)
            backend.nodes.update({
                "SaveImage": {}, "ImageUpscaleWithModel": {},
                "UpscaleModelLoader": {"input": {"required": {"model_name": [[model.name], {}]}}},
            })
            args = ("--edit-root", directory, *binding, "--enable-upscale-detail", "--upscale-model-path", str(model))
            entrypoint = self.fixture_entrypoint(directory)
            status = {"action": "status", "submission_key": str(uuid4())}
            submit = {**status, "action": "submit", "workflow_id": "upscale_detail", "source": source}
            async with self.session(*args, entrypoint=entrypoint) as client:
                backend.upload_subfolder = "unexpected"
                failed = await self.call(client, "comfy_generate", submit)
                self.assertEqual(failed["status"], "upload_error")
                self.assertEqual(backend.prompts, [])
                backend.upload_subfolder = ""
                backend.lose_prompt_response = True
                ambiguous = await self.call(client, "comfy_generate", submit)
                self.assertEqual((ambiguous["status"], ambiguous["readiness"]), ("ambiguous", "resolved"))
                self.assertEqual(ambiguous["model"]["sha256"], sha256(MODEL).hexdigest())
                self.assertEqual(ambiguous["graph_sha256"], graph_hash(ambiguous["graph"]))
                self.assertEqual(ambiguous["output_size"], [116, 52])
                self.assertEqual(ambiguous["source_size"], [29, 13])
                self.assertEqual(len({name for name, _, _ in backend.uploads}), 2)
                name, mime_type, uploaded = backend.uploads[-1]
                self.assertEqual((mime_type, uploaded), ("image/png", original))
                prompt_id = ambiguous["prompt_id"]
                self.assertEqual(str(UUID(prompt_id)), prompt_id)
                prefix = "character-mcp-comfy-" + status["submission_key"]
                graph = {
                    "1": {"class_type": "LoadImage", "inputs": {"image": name}},
                    "2": {"class_type": "UpscaleModelLoader", "inputs": {"model_name": model.name}},
                    "3": {"class_type": "ImageUpscaleWithModel", "inputs": {"image": ["1", 0], "upscale_model": ["2", 0]}},
                    "4": {"class_type": "SaveImage", "inputs": {"images": ["3", 0], "filename_prefix": prefix}},
                }
                self.assertEqual(backend.prompts, [{"prompt": graph, "prompt_id": prompt_id}])
                self.assertEqual((await self.call(client, "comfy_generate", submit))["status"], "ambiguous")

            history, image = native.finish(backend, native.png_bytes(Image.new("RGB", (115, 52))))
            image.update(filename=prefix + "_00001_.png", type="output")
            history["outputs"] = {"4": {"images": [image]}}
            async with self.session(*args, entrypoint=entrypoint) as client:
                history["prompt"][2] = {}
                wrong_graph = await self.call(client, "comfy_generate", status)
                self.assertEqual(wrong_graph["status"], "output_error")
                self.assertIn("did not confirm the submitted graph", wrong_graph["error"])
                history["prompt"][2] = graph
                wrong = await self.call(client, "comfy_generate", status)
                self.assertEqual((wrong["status"], wrong["code"]), ("output_error", "failed_validation"))
                self.assertIn("unexpected dimensions", wrong["error"])
                backend.png = native.png_bytes(Image.new("RGBA", (116, 52)))
                self.assertEqual((await self.call(client, "comfy_generate", status))["status"], "output_error")
                self.assertFalse((root / prefix / "raw.png").exists())
                expected = Image.new("RGB", (116, 52), "navy")
                backend.png = native.png_bytes(expected)
                complete = await self.call(client, "comfy_generate", status)
                self.assertEqual((complete["status"], complete["readiness"]), ("completed", "runtime_validated"))
                self.assertEqual(complete, await self.call(client, "comfy_generate", submit))
                self.assertEqual(len(backend.prompts), 1)
                self.assertEqual(complete["record_ref"]["path"], prefix + "/job.json")
                self.assertEqual(native.pin(complete["record_ref"]["path"], (root / prefix / "job.json").read_bytes()),
                                 complete["record_ref"])
                output = complete["outputs"][0]
                output_path = root / output["path"]
                self.assertEqual(output_path.read_bytes(), backend.png)
                with Image.open(output_path) as saved:
                    self.assertEqual((saved.size, saved.mode, saved.tobytes()), (expected.size, "RGB", expected.tobytes()))
                self.assertEqual(source_path.read_bytes(), original)
                verify = {"task_id": "upscale-detail", "check_kind": "live_receipt",
                          "receipt_ref": complete["record_ref"], "expected_prompt_id": prompt_id, "check_history": True}
                checked = await self.call(client, "artifact_verify_replay", verify)
                self.assertEqual(checked["blockers"], [])
                self.assertTrue(checked["live_history"]["graph_match"])
                verified = checked["metrics"]["receipt_files"]
                for role, pin, size in (("inputs", source, (29, 13)), ("outputs", output, (116, 52))):
                    item, = verified[role]
                    self.assertEqual((item["path"], item["sha256"]), (pin["path"], pin["sha256"]))
                    self.assertEqual((item["width"], item["height"]), size)
                for path, replacement in ((source_path, native.png_bytes(Image.new("RGB", (29, 13)))),
                                          (output_path, native.png_bytes(Image.new("RGB", (116, 52))))):
                    retained = path.read_bytes()
                    path.write_bytes(replacement)
                    rejected = await self.call(client, "artifact_verify_replay", verify)
                    self.assertTrue(rejected["blockers"])
                    path.write_bytes(retained)
