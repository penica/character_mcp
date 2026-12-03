"""Verify native feature selection and its job artifacts with disposable pixels."""

import asyncio
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from jsonschema import Draft202012Validator
from mcp.server.mcpserver import MCPServer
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
