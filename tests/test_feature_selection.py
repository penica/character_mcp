"""Verify native feature selection and its job artifacts with disposable pixels."""

import asyncio
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from jsonschema import Draft202012Validator
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from PIL import Image, ImageDraw

from feature_selection import register_feature_selection
from pixel_digest import decoded_pixel_sha256
from prepare_donor import register_prepare_donor
from protected_edit import register_protected_edit


def rectangle(left, top, right, bottom):
    return [{"polygon": [[left, top], [right, top], [right, bottom], [left, bottom]]}]


class FeatureSelectionTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.server = MCPServer("Selection fixture")
        register_feature_selection(self.server, self.root)
        register_prepare_donor(self.server, self.root)
        register_protected_edit(self.server, self.root)

    def pin(self, name, image):
        path = self.root / name
        image.save(path)
        return {"path": name, "sha256": sha256(path.read_bytes()).hexdigest()}

    def png(self, ref):
        path = self.root / ref["path"]
        self.assertEqual(sha256(path.read_bytes()).hexdigest(), ref["sha256"])
        with Image.open(path) as image:
            self.assertEqual(decoded_pixel_sha256(image), ref["pixel_sha256"])
            return image.copy()

    def points(self, report, role="mask"):
        image = self.png(report["artifacts"][role])
        self.assertEqual(image.mode, "L")
        self.assertLessEqual(set(image.tobytes()), {0, 255})
        return {(x, y) for y in range(image.height) for x in range(image.width) if image.getpixel((x, y))}

    async def call(self, args, *, error=None):
        reply = await self.server.call_tool("select_native_feature", args)
        if error:
            self.assertTrue(reply.is_error)
            self.assertIn(error, reply.structured_content["message"])
        else:
            self.assertFalse(reply.is_error, reply)
        return json.loads(reply.content[0].text)

    def request(self, source, selector, **options):
        return {"source": source, "roi": rectangle(1, 1, 8, 8), "exclusions": [], "selector": selector, **options}

    async def test_hair_seeds_keep_disjoint_components_and_embroidery_is_independent(self):
        image = Image.new("RGB", (10, 10), (200, 190, 185))
        hair = {(1, 1), (2, 1), (2, 2), (6, 2), (6, 3), (3, 3), (8, 8), (9, 8)}
        embroidery = {(3, 7), (4, 7), (4, 8)}
        for point in hair:
            image.putpixel(point, (20, 30, 40))
        for point in embroidery:
            image.putpixel(point, (110, 125, 140))
        source = self.pin("base.png", image)
        args = self.request(source, {"kind": "exact", "color": [20, 30, 40]},
                            refinements=[{"operation": "keep_seeded", "seeds": [[2, 2], [6, 3], [2, 1]]}])
        first, retry = await asyncio.gather(self.call(args), self.call(args))
        self.assertEqual(first, retry)
        self.assertEqual(self.points(first, "base_selection"), hair - {(9, 8)})
        self.assertEqual(self.points(first), {(1, 1), (2, 1), (2, 2), (6, 2), (6, 3)})
        self.assertEqual(first["bbox"], [1, 1, 7, 4])
        self.assertEqual(first["count"], 5)

        ranged = await self.call(self.request(source, {
            "kind": "range", "minimum": [109, 125, 139], "maximum": [110, 126, 140],
        }))
        self.assertEqual(self.points(ranged), embroidery)
        self.assertEqual(sha256((self.root / "base.png").read_bytes()).hexdigest(), source["sha256"])

    async def test_openings_exclusions_and_gaps_are_distinct(self):
        image = Image.new("RGB", (10, 10), "white")
        ImageDraw.Draw(image).rectangle((1, 1, 7, 7), fill="black")
        for point in [(3, 3), (6, 4), (7, 5)]:
            image.putpixel(point, (255, 255, 255))
        image.putpixel((8, 8), (0, 0, 0))
        result = await self.call(self.request(
            self.pin("openings.png", image), {"kind": "exact", "color": [0, 0, 0]},
            exclusions=[{"stroke": [[6, 3], [6, 3]], "width_px": 1}],
            refinements=[{"operation": "remove_small", "minimum_pixels": 2},
                         {"operation": "fill_holes", "maximum_pixels": 2}],
        ))
        self.assertEqual(self.points(result), {(x, y) for y in range(1, 8) for x in range(1, 8)}
                         - {(6, 3), (6, 4), (7, 5)})

    async def test_native_alpha_difference_and_distance(self):
        image = Image.new("RGBA", (10, 10), (3, 4, 0, 0))
        image.putpixel((2, 2), (3, 4, 0, 127))
        image.putpixel((3, 2), (3, 4, 0, 128))
        image.putpixel((4, 2), (6, 8, 0, 0))
        source = self.pin("rgba.png", image)
        compare = image.copy()
        compare.putpixel((4, 2), (2, 8, 0, 0))
        compare.putpixel((3, 2), (3, 4, 0, 125))
        comparison = self.pin("aligned.png", compare)
        result = await self.call(self.request(source, {"kind": "alpha", "minimum": 127, "maximum": 128},
            refinements=[{"operation": "intersect", "selector": {"kind": "exact", "color": [3, 4, 0, 128]}},
                         {"operation": "union", "selector": {"kind": "difference", "comparison": comparison,
                                                            "tolerance": 3}}]))
        self.assertEqual(self.points(result), {(3, 2), (4, 2)})
        self.assertEqual([item["path"] for item in result["inputs"]], ["rgba.png", "aligned.png"])
        distance = await self.call(self.request(source, {"kind": "distance", "color": [0, 0, 0], "max_distance": 5}))
        self.assertEqual(distance["count"], 63)
        self.assertNotIn((4, 2), self.points(distance))

    async def test_each_dilation_pass_is_clamped_across_exclusion_barrier(self):
        image = Image.new("RGB", (10, 10), "white")
        image.putpixel((3, 4), (0, 0, 0))
        source = self.pin("barrier.png", image)
        result = await self.call(self.request(source, {"kind": "exact", "color": [0, 0, 0]},
            exclusions=[{"stroke": [[4, 1], [4, 8]], "width_px": 1}],
            refinements=[{"operation": "dilate", "radius_px": 4}], feather_px=3))
        self.assertEqual(self.points(result), {(x, y) for x in range(1, 4) for y in range(1, 9)})
        matte = self.png(result["artifacts"]["matte"])
        self.assertEqual(matte.getpixel((1, 1)), 85)
        self.assertEqual(matte.getpixel((2, 3)), 170)
        self.assertEqual(matte.getpixel((4, 4)), 0)
        self.assertEqual(matte.getpixel((0, 0)), 0)

    async def test_ordered_refinements_evidence_and_downstream_calls(self):
        source = self.pin("source.png", Image.new("RGB", (10, 10), "red"))
        donor = self.pin("donor.png", Image.new("RGB", (10, 10), "blue"))
        args = self.request(source, {"kind": "roi"}, exclusions=rectangle(7, 7, 8, 8), feather_px=2,
                            refinements=[
                                {"operation": "subtract", "selector": {"kind": "roi"}},
                                {"operation": "invert"},
                                {"operation": "subtract_marks", "marks": rectangle(1, 1, 2, 8)},
                                {"operation": "erode", "radius_px": 1},
                                {"operation": "add_marks", "marks": [{"stroke": [[0, 8], [9, 8]], "width_px": 1}]},
                            ])
        result = await self.call(args)
        expected = ({(x, y) for x in range(4, 8) for y in range(2, 8)}
                    - {(6, 6), (7, 6), (6, 7), (7, 7)}) | {(x, 8) for x in range(1, 7)}
        self.assertEqual(self.points(result), expected)
        self.assertEqual(result["recipe"], args)
        evidence = (self.root / result["evidence"]["path"]).read_bytes()
        self.assertEqual(sha256(evidence).hexdigest(), result["evidence"]["sha256"])
        self.assertEqual(json.loads(evidence)["recipe"], args)
        self.png(result["artifacts"]["overlay"])
        tool = next(tool for tool in await self.server.list_tools() if tool.name == "select_native_feature")
        Draft202012Validator(tool.input_schema).validate(args)
        Draft202012Validator(tool.output_schema).validate(result)

        handoff = result["handoff"]
        prepared = await self.server.call_tool("prepare_donor", {
            "base": source, "donor": donor,
            **handoff["review_as_permission"]["prepare_donor"],
            **handoff["source_feature"]["prepare_donor"],
            **handoff["donor_feature"]["prepare_donor"],
            **handoff["optional_matte"]["prepare_donor"],
        })
        self.assertFalse(prepared.is_error, prepared)
        preview = await self.server.call_tool("protected_edit", {
            "stage": "preview", "base_path": source["path"], "donor_path": donor["path"], "donor_blend": "alpha",
            **handoff["review_as_permission"]["protected_edit"],
            **handoff["source_feature"]["protected_edit"],
            **handoff["donor_feature"]["protected_edit"],
            **handoff["optional_matte"]["protected_edit"],
        })
        self.assertFalse(preview.is_error, preview)

    async def test_invalid_requests_publish_nothing_and_tampered_packets_fail_retry(self):
        source = self.pin("base.png", Image.new("RGB", (10, 10), "red"))
        args = self.request(source, {"kind": "roi"})
        await self.call({**args, "source": {**source, "sha256": "0" * 64}}, error="SHA-256")
        await self.call({**args, "roi": []}, error="Leave at least one pixel")
        await self.call({**args, "refinements": [{"operation": "keep_seeded", "seeds": [[0, 0]]}]},
                        error="currently selected")
        await self.call({**args, "selector": {"kind": "alpha"}}, error="requires RGBA")
        wrong = self.pin("wrong.png", Image.new("RGB", (9, 10), "red"))
        await self.call({**args, "selector": {"kind": "difference", "comparison": wrong}},
                        error="mode and dimensions")
        self.assertFalse((self.root / "artifact-packets").exists())

        empty = await self.call({**args, "selector": {"kind": "exact", "color": [0, 0, 0]}})
        self.assertEqual((empty["status"], empty["count"], empty["bbox"], empty["handoff"]), ("empty", 0, None, {}))
        (self.root / empty["artifacts"]["mask"]["path"]).write_bytes(b"tampered")
        await self.call({**args, "selector": {"kind": "exact", "color": [0, 0, 0]}}, error="packet conflicts")

    async def test_independent_coverage_pins_missed_strands_restoration_and_drift(self):
        size = (300, 4)
        background, hair, new_hair = (220, 210, 200), (20, 30, 40), (60, 70, 80)
        base = Image.new("RGB", size, background)
        for x in (2, 4, 6, 8, 290):
            base.putpixel((x, 1), hair)
        donor = Image.new("RGBA", size, (*background, 255))
        for x in (1, 2):
            donor.putpixel((x, 1), (*new_hair, 255))
        donor.putpixel((10, 1), (*hair, 255))
        donor.putpixel((11, 1), (12, 13, 14, 128))
        base_ref = self.pin("coverage-base.png", base)
        donor_ref = self.pin("coverage-donor.png", donor)
        roi_marks = rectangle(1, 0, 298, 2)
        outgoing = await self.call({"source": base_ref, "roi": roi_marks, "exclusions": [],
                                    "selector": {"kind": "exact", "color": list(hair)}})
        incoming = await self.call({"source": donor_ref, "roi": roi_marks, "exclusions": [],
                                    "selector": {"kind": "exact", "color": list(new_hair)}})

        def mask(name, xs):
            image = Image.new("L", size)
            for x in xs:
                image.putpixel((x, 1), 255)
            return self.pin(name, image)

        roi = outgoing["artifacts"]["roi"]
        inspection = {
            "roi": {key: roi[key] for key in ("path", "sha256")},
            "outgoing_sha256": outgoing["artifacts"]["mask"]["sha256"],
            "incoming_sha256": incoming["artifacts"]["mask"]["sha256"],
            "suspected_selector": {"kind": "exact", "color": list(hair)},
        }
        opacity = Image.new("L", size, 255)
        opacity.putpixel((11, 1), 127)
        arguments = {
            "base_path": base_ref["path"], "donor_path": donor_ref["path"], "donor_blend": "alpha",
            "mask_path": mask("coverage-permission.png", (2, 4, 8, 10, 11))["path"],
            "exclusions_path": mask("coverage-exclusions.png", (2,))["path"],
            "preserve_feature_path": mask("coverage-preservation.png", (6,))["path"],
            "restoration_path": mask("coverage-restoration.png", (4,))["path"],
            "opacity_path": self.pin("coverage-opacity.png", opacity)["path"],
            **outgoing["handoff"]["source_feature"]["protected_edit"],
            **incoming["handoff"]["donor_feature"]["protected_edit"],
            "coverage_inspection": inspection,
        }

        async def edit(stage, **overrides):
            return await self.server.call_tool("protected_edit", {**arguments, "stage": stage, **overrides})

        reply = await edit("preview", save_review_receipt=True)
        self.assertFalse(reply.is_error, reply)
        preview = reply.structured_content
        report = preview["feature_coverage"]["independent"]
        self.assertEqual(report["inputs"]["inspection_roi"], inspection["roi"])
        self.assertEqual(report["geometry"]["roi"]["bbox"], (1, 0, 299, 3))
        self.assertEqual(report["geometry"]["restoration"]["bbox"], (4, 1, 5, 2))
        self.assertEqual(report["geometry"]["preservation"]["pixels"], 1)
        self.assertEqual(report["geometry"]["outgoing"]["pixels"], 5)
        self.assertEqual(report["geometry"]["incoming"]["pixels"], 2)
        self.assertEqual(report["geometry"]["effective_permission"]["pixels"], 4)

        def check(group, name, xs):
            observation = report[group][name]
            self.assertEqual(observation["finding"]["pixels"], len(xs))
            self.assertEqual(observation["finding"]["bbox"], (min(xs), 1, max(xs) + 1, 2))
            expected = Image.new("L", size)
            for x in xs:
                expected.putpixel((x, 1), 255)
            self.assertEqual(observation["finding"]["pixel_sha256"], decoded_pixel_sha256(expected))

        check("verified", "incoming_clipping", (1, 2))
        check("verified", "incoming_exclusion_overlap", (2,))
        check("verified", "outgoing_exclusion_overlap", (2,))
        check("verified", "unresolved_outgoing", (8, 290))
        check("verified", "unchanged_outgoing_samples", (290,))
        check("verified", "background_drift", (10, 11))
        check("suspected", "color_remnants", (10,))

        weight = Image.new("I;16", size)
        for x, value in ((4, 65025), (8, 65025), (10, 65025), (11, 128 * 127)):
            weight.putpixel((x, 1), value)
        self.assertEqual(report["compositor_weight"]["pixel_sha256"], decoded_pixel_sha256(weight))
        artifacts = {artifact["role"]: artifact for artifact in preview["artifacts"]}
        crop = artifacts["coverage-unresolved_outgoing-mask"]
        self.assertEqual(crop["box"], (8, 1, 264, 2))
        self.assertEqual(self.png(crop).tobytes(), bytes([255]) + bytes(255))
        proposed_crop = self.png(artifacts["coverage-background_drift-proposed"])
        self.assertEqual(proposed_crop.getpixel((0, 0)), hair)
        proposed = self.png(artifacts["proposed"])
        self.assertEqual(proposed.getpixel((4, 1)), background)
        self.assertEqual(proposed.getpixel((6, 1)), hair)
        self.assertEqual(proposed.getpixel((290, 1)), hair)

        receipt_ref = preview["review_receipt"]
        raw = (self.root / receipt_ref["path"]).read_bytes()
        self.assertEqual(sha256(raw).hexdigest(), receipt_ref["sha256"])
        receipt = json.loads(raw)
        self.assertEqual(receipt["coverage"]["features"]["independent"], json.loads(json.dumps(report)))
        self.assertEqual(receipt["preview_artifacts"][crop["role"]]["sha256"], crop["sha256"])
        apply_args = {
            "confirmed": True, "review_id": preview["review_id"],
            "review_receipt": receipt_ref, "apply_key": preview["apply_key"],
            "owner_approval": {"scope": "reviewed_protected_edit", "review_sha256": receipt_ref["sha256"],
                               "evidence": "Synthetic fixture acceptance"},
        }
        applied = await edit("apply", **apply_args)
        self.assertFalse(applied.is_error, applied)
        self.assertEqual(applied.structured_content["output_pixel_sha256"], report["proposed_pixel_sha256"])
        self.assertEqual((await edit("apply", **apply_args)).content[0].text, applied.content[0].text)

        with self.assertRaisesRegex(ToolError, "donor_feature SHA-256"):
            await edit("preview", coverage_inspection={**inspection, "incoming_sha256": "0" * 64})
        empty_roi = mask("empty-roi.png", ())
        empty = await edit("preview", coverage_inspection={**inspection, "roi": empty_roi})
        self.assertFalse(empty.is_error, empty)
        zero = empty.structured_content["feature_coverage"]["independent"]
        empty_pin = {"pixels": 0, "bbox": None, "pixel_sha256": decoded_pixel_sha256(Image.new("L", size))}
        self.assertEqual(zero["inputs"]["inspection_roi"], empty_roi)
        self.assertEqual(zero["verified"]["background_drift"], {"scope": empty_pin, "finding": empty_pin})
        self.assertEqual(zero["suspected"]["color_remnants"]["scope"], empty_pin)
        self.assertFalse(any(item["role"].startswith("coverage-") for item in empty.structured_content["artifacts"]))
