"""Run a deterministic wardrobe edit through the public Streamable HTTP tools."""

import json
import unittest
from base64 import b64decode
from hashlib import sha256
from io import BytesIO

from mcp.types import ImageContent
from PIL import Image

from test_project_stage import ProjectSession


class ProjectRoundTripTest(ProjectSession, unittest.IsolatedAsyncioTestCase):
    async def test_stage_place_edit_review_export(self):
        candidate_dir = "Wardrobe/Working"
        qc_dir = "Wardrobe/QC/Cuff trial"
        self.write_config(candidate_dirs=[candidate_dir], qc_dirs=[qc_dir], revision_roots=[])
        approved = self.project / "Wardrobe/Approved/coat.png"
        seed = self.project / candidate_dir / "coat-seed.png"
        manifest = self.project / "Wardrobe/SET_MANIFEST.json"
        donor = self.project / "Wardrobe/References/donor.png"
        opacity = self.project / "Wardrobe/References/opacity.png"
        base = Image.new("RGBA", (11, 9), (20, 20, 20, 37))
        base.putpixel((4, 3), (20, 20, 20, 191))
        base.putpixel((4, 4), (20, 20, 20, 0))
        patch = Image.new("RGBA", (3, 2))
        patch.putdata([
            (220, 220, 220, 255), (220, 220, 220, 255), (220, 220, 220, 255),
            (220, 220, 220, 128), (12, 34, 56, 0), (220, 220, 220, 255),
        ])
        for image, path in ((base, approved), (base, seed), (patch, donor)):
            path.parent.mkdir(parents=True, exist_ok=True)
            image.save(path)
        manifest.write_bytes(b'{"version":"1.0","members":["Approved/coat.png"]}\n')
        Image.new("L", patch.size, 128).save(opacity)
        originals = {path: path.read_bytes() for path in (approved, seed, manifest, donor, opacity)}

        binding = {"project_id": "character", "job_id": "test-edit"}
        async with self.session() as session:
            tools = {tool.name for tool in (await session.list_tools()).tools}
            self.assertTrue({
                "stage_project_inputs", "artifact_source_packet", "align_reference",
                "build_edit_mask", "protected_edit", "review_images", "export_job_results",
            } <= tools)

            async def call(tool, args, status):
                response = await session.call_tool(tool, args)
                self.assertFalse(response.is_error, response)
                data = response.structured_content
                self.assertEqual(data["status"], status, data)
                return data, response

            stage, _ = await call("stage_project_inputs", {
                **binding, "inputs": [
                    {
                        "role": role, "project_path": path.relative_to(self.project).as_posix(),
                        "expected_sha256": sha256(originals[path]).hexdigest(),
                    }
                    for role, path in (("base", approved), ("donor", donor), ("opacity", opacity))
                ],
            }, "planned")
            staged, _ = await call("stage_project_inputs", stage["write_arguments"], "verified")
            base_input, donor_input, opacity_input = staged["inputs"]
            base_path = base_input["job_path"]
            for row, path in ((base_input, approved), (donor_input, donor), (opacity_input, opacity)):
                self.assertEqual((self.job / row["job_path"]).read_bytes(), originals[path])

            inventory_args = {
                "task_id": "cuff-trial", "originals": [base_input["ref"]], "piece_ids": ["coat"],
                "observations": [{
                    "feature_id": "cuff", "piece_id": "coat", "view": "front", "purpose": "inspect cuff",
                    "certainty": "observed", "limitations": [], "source_path": base_path, "box": [4, 3, 7, 5],
                }],
            }
            inventory, _ = await call("artifact_source_packet", inventory_args, "planned")
            packet, _ = await call("artifact_source_packet", {
                **inventory_args, "execution": "write", "expected_plan_sha256": inventory["plan_sha256"],
            }, "written")
            with Image.open(self.job / packet["artifacts"]["crops"][0]["path"]) as crop:
                self.assertEqual(crop.tobytes(), base.crop((4, 3, 7, 5)).tobytes())

            alignment, _ = await call("align_reference", {
                "source_path": donor_input["job_path"], "target_width": 11, "target_height": 9,
                "placement": {"crop_box": [4, 3, 7, 5], "opacity_path": opacity_input["job_path"]},
            }, "aligned")
            self.assertEqual(alignment["transform"], [[1, 0, 4], [0, 1, 3]])
            self.assertEqual(alignment["placement"]["crop_box"], [4, 3, 7, 5])
            self.assertEqual(alignment["input_sha256"], donor_input["ref"]["sha256"])
            self.assertEqual(alignment["placement"]["opacity_sha256"], opacity_input["ref"]["sha256"])
            with Image.open(self.job / alignment["output_path"]) as image:
                self.assertEqual(image.getpixel((4, 4)), (220, 220, 220, 64))
                self.assertEqual(image.getpixel((5, 4)), (12, 34, 56, 0))
                self.assertEqual(image.getpixel((7, 4)), (0, 0, 0, 0))

            mask, _ = await call("build_edit_mask", {
                "source_path": base_path,
                "editable": [{"polygon": [[4, 3], [5, 3], [5, 4], [4, 4]]}],
                "exclusions": [{"stroke": [[5, 3], [5, 4]], "width_px": 1}],
            }, "built")
            edit = {
                "base_path": base_path, "donor_path": alignment["output_path"], "donor_blend": "alpha",
                "mask_path": mask["mask_path"], "exclusions_path": mask["exclusions_path"],
            }
            preview, preview_response = await call("protected_edit", {**edit, "stage": "preview"}, "awaiting_review")
            self.assertEqual(preview_response.content[1].type, "image")
            self.assertEqual(preview["donor_coverage"]["outside_permission"]["pixels"], 3)
            self.assertEqual(preview["donor_coverage"]["over_exclusions"]["pixels"], 1)
            applied, _ = await call("protected_edit", {
                **edit, "stage": "apply", "confirmed": True, "review_id": preview["review_id"],
            }, "verified")
            expected = base.copy()
            expected.putpixel((4, 3), (120, 120, 120, 191))
            expected.putpixel((4, 4), (70, 70, 70, 0))
            with Image.open(self.job / applied["output_path"]) as output:
                self.assertEqual(output.tobytes(), expected.tobytes())
                self.assertEqual(output.getchannel("A").tobytes(), base.getchannel("A").tobytes())
                for point in ((5, 3), (5, 4), (6, 3), (6, 4), (0, 0)):
                    self.assertEqual(output.getpixel(point), base.getpixel(point))

            review, _ = await call("review_images", {
                "base_path": base_path, "result_path": applied["output_path"], "mask_path": mask["mask_path"],
            }, "complete")
            self.assertEqual(review["verification"]["changed_pixels_inside"], 2)
            self.assertEqual(review["verification"]["changed_pixels_outside"], 0)
            self.assertEqual(review["verification"]["changed_alpha_pixels"], 0)
            self.assertEqual(json.loads((self.job / review["artifacts"]["evidence_path"]).read_bytes()), review)

            outputs = [
                {
                    "role": "candidate", "job_path": applied["output_path"],
                    "destination": f"{candidate_dir}/coat-cuff.png", "expected_sha256": applied["output_sha256"],
                },
                {"role": "comparison", "job_path": review["artifacts"]["comparison"]["path"],
                 "destination": f"{qc_dir}/comparison.png"},
                {"role": "overlay", "job_path": mask["overlay_path"], "destination": f"{qc_dir}/overlay.png"},
                {"role": "report", "job_path": review["artifacts"]["evidence_path"],
                 "destination": f"{qc_dir}/evidence.json"},
            ]
            export, _ = await call("export_job_results", {**binding, "outputs": outputs, "preview_role": "comparison"}, "planned")
            self.assertTrue(all(not (self.project / row["destination"]).exists() for row in outputs))
            receipt, response = await call("export_job_results", export["write_arguments"], "complete")
            for row in receipt["outputs"]:
                source = (self.job / row["job_path"]).read_bytes()
                self.assertEqual((self.project / row["destination"]).read_bytes(), source)
                self.assertEqual(row["destination_sha256"], sha256(source).hexdigest())
                self.assertEqual(row["state"], "verified")
            images = [item for item in response.content if isinstance(item, ImageContent)]
            self.assertEqual(len(images), 1)
            self.assertEqual(images[0].mime_type, "image/png")
            chat = receipt["preview"]
            self.assertEqual(chat["project_path"], outputs[1]["destination"])
            self.assertEqual(chat["sha256"], receipt["outputs"][1]["destination_sha256"])
            self.assertFalse(chat["reduced"])
            with (
                Image.open(BytesIO(b64decode(images[0].data))) as inline,
                Image.open(self.project / chat["project_path"]) as full,
            ):
                self.assertEqual(inline.size, (chat["width"], chat["height"]))
                self.assertEqual(inline.tobytes(), full.tobytes())
            _, retry = await call("export_job_results", export["write_arguments"], "complete")
            self.assertEqual(retry, response)

        for path, data in originals.items():
            self.assertEqual(path.read_bytes(), data)
