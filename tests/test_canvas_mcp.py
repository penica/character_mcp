from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from jsonschema import Draft202012Validator
from PIL import Image, ImageDraw, PngImagePlugin

from regional_generation import png_bytes
import test_native_inpaint as native
import test_streamable_http as http


class CanvasMCPTest(unittest.IsolatedAsyncioTestCase):
    session = http.StreamableHTTPTest.session
    server_url = http.StreamableHTTPTest.server_url
    wait_for_listener = http.StreamableHTTPTest.wait_for_listener
    call = native.NativeInpaintTests.call

    async def canvas(self, client, error=None, **request):
        return await self.call(client, "canvas_geometry", {"request": request}, error)

    async def complete_regional(self, client, backend, arguments, color, task_id):
        staged = await self.call(client, "regional_generation", arguments)
        submit = {
            **staged["generation"], "action": "submit", "submission_key": str(uuid4()),
            "prompt": "Fill the selected area with the fixture color.",
        }
        queued = await self.call(client, "comfy_generate", submit)
        self.assertEqual(queued["status"], "submitted")
        native.finish(backend, png_bytes(Image.new("RGB", (512, 512), color)))
        completed = await self.call(client, "comfy_generate", {
            "action": "status", "submission_key": submit["submission_key"],
        })
        self.assertEqual(completed["status"], "completed")
        restored = await self.call(client, "regional_generation", {"request": {
            "action": "restore", "plan_pin": staged["plan"], "job_pin": completed["record_ref"],
        }})
        preview = await self.call(client, "protected_edit", restored["preview"])
        request = arguments["request"]
        self.assertEqual(preview["input_sha256"]["mask"], request["permission"]["sha256"])
        apply = {key: value for key, value in restored["preview"].items() if key != "save_review_receipt"}
        apply.update(stage="apply", confirmed=True, review_id=preview["review_id"],
                     apply_key=preview["apply_key"], review_receipt=preview["review_receipt"])
        await self.call(client, "protected_edit", apply, "explicit owner approval")
        apply["owner_approval"] = {
            "scope": "reviewed_protected_edit", "review_sha256": preview["review_receipt"]["sha256"],
            "evidence": "Disposable synthetic fixture only.",
        }
        output = await self.call(client, "protected_edit", apply)
        self.assertEqual(output, await self.call(client, "protected_edit", apply))
        candidate = {"path": output["output_path"], "sha256": output["output_sha256"]}
        replay = await self.call(client, "artifact_verify_replay", {
            "task_id": task_id, "check_kind": "offline_fixture", "recipe_id": "protected_composite_v1",
            "base_ref": request["base"], "mask_ref": request["permission"], "patch_ref": restored["donor"],
            "donor_blend": "alpha", "expected_ref": candidate,
        })
        self.assertTrue(replay["metrics"]["file_match"])
        self.assertTrue(replay["metrics"]["pixel_match"])
        return candidate

    async def test_native_outpaint_protects_original_and_replays(self):
        with TemporaryDirectory() as directory, native.synthetic_backend() as (backend, binding):
            root = Path(directory)
            original = Image.new("RGBA", (16, 12), (31, 48, 73, 128))
            original.putpixel((0, 0), (12, 34, 56, 0))
            source = native.save(root, "original.png", original)
            async with self.session("--edit-root", directory, *binding, "--enable-native-inpaint") as client:
                tools = {tool.name: tool for tool in (await client.list_tools()).tools}
                Draft202012Validator.check_schema(tools["canvas_geometry"].input_schema)
                context = await self.call(client, "get_context", {"detail": "full"})
                self.assertEqual(context["path_bases"]["canvas_geometry"], "job_root")
                guide_call = context["guide_calls"]["canvas_geometry"]
                guide = await self.call(client, guide_call["name"], guide_call["arguments"])
                self.assertEqual(guide["status"], "available")
                prepare = {"action": "prepare_outpaint", "source": source, "margins": [4, 0, 0, 3],
                           "generation_overlap": 2}
                staged = await self.canvas(client, **prepare)
                self.assertEqual(staged, await self.canvas(client, **prepare))
                self.assertEqual(staged["status"], "prepared")
                self.assertEqual(staged["regional_state"], "ready_for_prepare")
                self.assertEqual(backend.prompts, [])
                arguments = staged["regional_arguments"]
                permission = staged["artifacts"]["permission_mask"]
                generation = staged["artifacts"]["generation_mask"]
                self.assertEqual(arguments["request"]["permission"], permission)
                self.assertEqual(arguments["request"]["generation_mask"], generation)
                self.assertNotEqual(permission["sha256"], generation["sha256"])
                with Image.open(root / permission["path"]) as mask, Image.open(root / generation["path"]) as overlap:
                    self.assertEqual((mask.getpixel((4, 0)), overlap.getpixel((4, 0))), (0, 255))

                mask_path = root / generation["path"]
                mask_bytes = mask_path.read_bytes()
                mask_path.write_bytes(b"stale")
                await self.call(client, "regional_generation", arguments, "SHA-256")
                mask_path.write_bytes(mask_bytes)
                candidate = await self.complete_regional(client, backend, arguments, "green", "outpaint")
                verify = {"action": "verify", "plan_pin": staged["plan"], "candidate": candidate}
                verified = await self.canvas(client, **verify)
                self.assertEqual(verified["checks"], {
                    "protected_source_match": True, "border_opaque": True, "border_changed": True,
                })
                self.assertEqual(verified["status"], "verified")
                with Image.open(root / candidate["path"]) as image:
                    self.assertEqual(image.size, (20, 15))
                    for y in range(image.height):
                        for x in range(image.width):
                            expected = (0, 128, 0, 255) if x < 4 or y >= 12 else original.getpixel((x - 4, y))
                            self.assertEqual(image.getpixel((x, y)), expected, (x, y))
                    altered = image.copy()
                altered.putpixel((4, 0), (255, 34, 56, 0))
                hidden = native.save(root, "hidden.png", altered)
                await self.canvas(client, "changed protected source pixels", **{**verify, "candidate": hidden})
                altered.putpixel((4, 0), original.getpixel((0, 0)))
                altered.putpixel((0, 0), (0, 128, 0, 0))
                transparent = native.save(root, "transparent.png", altered)
                await self.canvas(client, "border alpha must remain opaque", **{**verify, "candidate": transparent})
                await self.canvas(client, "SHA-256", **{
                    **verify, "plan_pin": {**staged["plan"], "sha256": "0" * 64},
                })
                await self.canvas(client, "SHA-256", **{
                    **verify, "candidate": {**candidate, "sha256": "0" * 64},
                })
                self.assertEqual(native.pin(source["path"], (root / source["path"]).read_bytes()), source)
                (root / source["path"]).write_bytes(b"stale")
                await self.canvas(client, "SHA-256", **verify)

    async def test_lanczos_and_separate_same_canvas_detail_pass(self):
        with TemporaryDirectory() as directory, native.synthetic_backend() as (backend, binding):
            root = Path(directory)
            original = Image.new("RGB", (10, 8), "white")
            ImageDraw.Draw(original).line((0, 0, 9, 7), fill="black")
            source = native.save(root, "original.png", original)
            async with self.session("--edit-root", directory) as client:
                unavailable = await self.canvas(client, action="upscale", source=source, method="model_based")
                self.assertEqual((unavailable["status"], unavailable["method"]), ("unavailable", "model_based"))
                self.assertIn("lanczos", unavailable["next_step"])
                self.assertFalse((root / "artifact-packets").exists())
                staged = await self.canvas(client, action="prepare_outpaint", source=source, margins=[1, 0, 0, 0])
                self.assertEqual(staged["regional_state"], "operator_enable_required")
                self.assertNotIn("regional_arguments", staged)
                await self.canvas(client, "int_type", action="upscale", source=source, method="lanczos", scale=True)
                upscale = {"action": "upscale", "source": source, "method": "lanczos", "scale": 2}
                baseline = await self.canvas(client, **upscale)
                self.assertEqual(baseline, await self.canvas(client, **upscale))
                self.assertEqual(baseline["status"], "interpolated")
                self.assertEqual(baseline["transform"]["resampling"], "lanczos")
                canvas = baseline["artifacts"]["canvas"]
                verify = {"action": "verify", "plan_pin": baseline["plan"], "candidate": canvas}
                self.assertTrue((await self.canvas(client, **verify))["checks"]["interpolation_pixels_match"])
                self.assertEqual(backend.prompts, [])

            with Image.open(root / canvas["path"]) as image:
                resized = original.resize((20, 16), Image.Resampling.LANCZOS)
                self.assertEqual(image.tobytes(), resized.tobytes())
            mask = Image.new("L", resized.size)
            ImageDraw.Draw(mask).rectangle((7, 5, 10, 8), fill=255)
            permission = native.save(root, "detail-permission.png", mask)
            ImageDraw.Draw(mask).rectangle((6, 4, 11, 9), fill=255)
            generation = native.save(root, "detail-generation.png", mask)
            request = {
                "action": "prepare", "workflow_id": "masked_inpaint", "base": canvas,
                "permission": permission, "generation_mask": generation,
            }
            async with self.session("--edit-root", directory, *binding, "--enable-native-inpaint") as client:
                gamma = PngImagePlugin.PngInfo()
                gamma.add(b"gAMA", pack(">I", 100000))
                original.save(root / "gamma.png", pnginfo=gamma)
                tagged = native.pin("gamma.png", (root / "gamma.png").read_bytes())
                prepared = await self.canvas(client, action="prepare_outpaint", source=tagged, margins=[1, 0, 0, 0])
                self.assertEqual(prepared["regional_state"], "normalize_source")
                self.assertNotIn("regional_arguments", prepared)
                candidate = await self.complete_regional(client, backend, {"request": request}, "red", "detail")
                await self.canvas(client, "pixels differ from the deterministic interpolation",
                                  **{**verify, "candidate": candidate})
            with Image.open(root / candidate["path"]) as image:
                expected = resized.copy()
                expected.paste((255, 0, 0), (7, 5, 11, 9))
                self.assertEqual(image.size, expected.size)
                self.assertEqual(image.tobytes(), expected.tobytes())
            self.assertEqual(native.pin(canvas["path"], (root / canvas["path"]).read_bytes()), canvas)
