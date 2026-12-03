"""Verify gate 4 against exact native synthetic evidence."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from PIL import Image

from pixel_digest import decoded_pixel_sha256
from prepare_donor import register_prepare_donor
from protected_edit import register_protected_edit
from receipt_evidence import JobReceiptPin, receipt_edges


class StrandDiagnosticsTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.size = (12, 9)
        self.server = MCPServer("Strand fixture")
        register_protected_edit(self.server, self.root)
        register_prepare_donor(self.server, self.root)

    def pin(self, name, image):
        path = self.root / name
        image.save(path)
        return {"path": name, "sha256": sha256(path.read_bytes()).hexdigest()}

    def mask(self, name, points=(), fill=0):
        image = Image.new("L", self.size, fill)
        for point in points:
            image.putpixel(point, 255)
        return self.pin(name, image)

    async def call(self, tool, args, error=None):
        if error is not None:
            with self.assertRaisesRegex(ToolError, error):
                await self.server.call_tool(tool, args)
            return
        reply = await self.server.call_tool(tool, args)
        self.assertFalse(reply.is_error, reply)
        return json.loads(json.dumps(reply.structured_content))

    def crop_points(self, preview, name):
        artifact = next(item for item in preview["artifacts"] if item["role"] == f"coverage-{name}-mask")
        path = self.root / artifact["path"]
        self.assertEqual(sha256(path.read_bytes()).hexdigest(), artifact["sha256"])
        left, top, right, bottom = artifact["box"]
        with Image.open(path) as image:
            self.assertEqual(decoded_pixel_sha256(image), artifact["pixel_sha256"])
            self.assertEqual(image.size, (right - left, bottom - top))
            return {(x, y) for x in range(left, right) for y in range(top, bottom)
                    if image.getpixel((x - left, y - top))}

    async def test_native_findings_guarded_repairs_and_review_binding(self):
        incoming = {(x, 2) for x in range(2, 8)} | {(2, 6), (3, 6), (5, 6), (6, 6)}
        outgoing = {(x, 2) for x in range(1, 5)} | {(8, 2), (9, 2), (8, 5)}
        excluded = {(7, 2), (9, 2)}
        keep = {(8, 5)}
        missed = {(1, 2), (8, 2)}
        clipped = {(5, 2), (6, 2)}
        contamination = (9, 4)
        donor = Image.new("RGBA", self.size, (200, 100, 50, 128))
        donor.putpixel(contamination, (0, 240, 0, 255))
        self.pin("donor.png", donor)
        base = Image.new("RGB", self.size, (0, 0, 0))
        for point in outgoing:
            base.putpixel(point, (31, 31, 31))
        self.pin("base.png", base)
        self.mask("permission.png", (incoming - clipped) | excluded | {contamination})
        self.mask("exclude.png", excluded)
        self.mask("keep.png", keep)
        source = self.mask("source.png", outgoing)
        destination = self.mask("incoming.png", incoming)
        roi = self.mask("roi.png", fill=255)
        blend = self.mask("blend.png", [(3, 2)])
        breaks = self.mask("breaks.png", [(4, 6)])
        self.pin("opacity.png", donor.getchannel("A"))
        args = {
            "stage": "preview", "base_path": "base.png", "mask_path": "permission.png",
            "donor_path": "donor.png", "opacity_path": "opacity.png", "exclusions_path": "exclude.png",
            "source_feature_path": source["path"], "donor_feature_path": destination["path"],
            "preserve_feature_path": "keep.png", "include_overlay": False,
            "coverage_inspection": {
                "roi": roi, "outgoing_sha256": source["sha256"], "incoming_sha256": destination["sha256"],
                "suspected_selector": {"kind": "exact", "color": [0, 240, 0]},
                "strands": {"samples": [(3, 2), (5, 2), contamination],
                            "deliberate_blend": blend, "intentional_breaks": breaks},
            },
        }
        preview = await self.call("protected_edit", args | {"save_review_receipt": True})
        independent = preview["feature_coverage"]["independent"]
        for name, points in {
            "incoming_clipping": clipped | {(7, 2)}, "incoming_exclusion_overlap": {(7, 2)},
            "unresolved_outgoing": missed | {(9, 2)},
            "incoming_permission_additions": clipped,
            "outgoing_repair_needs_restoration": missed,
            "background_drift": {contamination},
            "suspected_background_contamination": {contamination},
        }.items():
            self.assertEqual(self.crop_points(preview, name), points, name)
        report = independent["strands"]
        self.assertEqual(report["suggested_permission_additions"]["incoming_permission_additions"]["points"],
                         [[5, 2], [6, 2]])
        self.assertEqual(report["heuristic"]["one_pixel_gap"]["pixels"], 0)
        self.assertEqual(report["verified"]["deliberate_partial_blend"]["pixels"], 1)
        self.assertEqual(self.crop_points(preview, "abrupt_termination"), {(4, 2)})
        deliberate, clipped_sample, background = report["samples"]
        self.assertEqual(deliberate["weight"], {"numerator": 16384, "denominator": 65025})
        self.assertEqual(deliberate["proposed"], [74, 48, 36])
        self.assertEqual(deliberate["repeated_attenuation"], [["applied_alpha", "opacity"]])
        self.assertEqual(clipped_sample["weight"]["numerator"], 0)
        self.assertEqual(clipped_sample["repeated_attenuation"], [])
        self.assertEqual(background["proposed"], [0, 240, 0])
        self.assertFalse(list(self.root.glob("character-mcp-edit-*")))
        apply = args | {"stage": "apply", "review_id": preview["review_id"],
                        "review_receipt": preview["review_receipt"], "apply_key": preview["apply_key"]}
        await self.call("protected_edit", apply, "explicit owner approval")
        approval = {"scope": "reviewed_protected_edit", "review_sha256": preview["review_receipt"]["sha256"],
                    "evidence": "Synthetic owner attestation"}
        applied = await self.call("protected_edit", apply | {"confirmed": True, "owner_approval": approval})
        self.assertEqual(applied["status"], "verified")
        self.assertEqual(applied["counts"]["changed_pixels_outside"], 0)
        def read(path, digest, limit):
            raw = (self.root / path).read_bytes()
            self.assertLessEqual(len(raw), limit)
            self.assertEqual(sha256(raw).hexdigest(), digest)
            return raw

        edges = receipt_edges(read, JobReceiptPin(**preview["review_receipt"]),
                              JobReceiptPin(**applied["apply_receipt"]))
        self.assertEqual(edges["deliberate_blend"].model_dump(), blend)
        self.assertEqual(edges["intentional_breaks"].model_dump(), breaks)
        self.assertIn("coverage-abrupt_termination-mask", edges)
        without_break = args["coverage_inspection"] | {"strands": {"samples": [(4, 6)]}}
        alternate = await self.call("protected_edit", args | {"coverage_inspection": without_break})
        self.assertEqual(self.crop_points(alternate, "one_pixel_gap"), {(4, 6)})
        stale = args["coverage_inspection"] | {"strands": {"deliberate_blend": blend | {"sha256": "0" * 64}}}
        await self.call("protected_edit", args | {"coverage_inspection": stale}, "SHA-256 differs")

    async def test_prepared_opacity_restores_exterior_at_full_weight(self):
        incoming, exterior = (3, 2), (4, 2)
        donor = Image.new("RGBA", self.size, (200, 100, 50, 128))
        factor = self.pin("factor.png", donor.getchannel("A"))
        args = {
            "base": self.pin("base.png", Image.new("RGB", self.size, (0, 0, 0))),
            "donor": self.pin("donor.png", donor),
            "permission": self.mask("permission.png", [incoming, exterior]),
            "source_feature": self.mask("source.png", [exterior]),
            "donor_feature": self.mask("incoming.png", [incoming]),
            "matte": factor, "restoration": "solid_color", "solid_color": "#102030",
            "external_restoration": self.mask("exterior.png", [exterior]),
            "incoming_opacity": factor, "samples": [incoming, exterior], "strict": True,
        }
        prepared = await self.call("prepare_donor", args)
        strand, restored = prepared["opacity_diagnostics"]["samples"]
        self.assertEqual((strand["raw_alpha"], strand["alpha_after_matte"], strand["incoming_alpha"]), (128, 64, 32))
        self.assertEqual(strand["proposed"], [25, 13, 6])
        self.assertEqual(strand["weight"], {"numerator": 8160, "denominator": 65025})
        self.assertEqual(strand["repeated_attenuation"], [
            ["raw_alpha", "matte"], ["raw_alpha", "incoming_opacity"], ["matte", "incoming_opacity"],
        ])
        self.assertEqual(restored["proposed"], [16, 32, 48])
        self.assertEqual(restored["weight"]["numerator"], 65025)
        self.assertEqual(restored["repeated_attenuation"], [])
        next_call = prepared["next_call"]
        preview = await self.call("protected_edit", next_call["arguments"])
        self.assertEqual(preview["proposed_pixel_sha256"], next_call["proposed_pixel_sha256"])
        zero = await self.call("prepare_donor", args | {"incoming_opacity": self.mask("zero.png")})
        zero_strand, zero_restored = zero["opacity_diagnostics"]["samples"]
        self.assertEqual(zero_strand["weight"]["numerator"], 0)
        self.assertEqual(zero_strand["proposed"], [0, 0, 0])
        self.assertEqual(zero_restored["proposed"], restored["proposed"])
        self.assertEqual(zero_restored["weight"], restored["weight"])
        unmix = await self.call("prepare_donor", args | {
            "matte_mode": "unmix_only", "donor_background": "#000000", "incoming_opacity": None,
        })
        evidence = unmix["opacity_diagnostics"]["samples"][0]
        self.assertEqual(evidence["alpha_after_matte"], 128)
        self.assertEqual(evidence["repeated_attenuation"], [])

        # Equal samples on maps that differ elsewhere are insufficient evidence of reuse.
        other = donor.getchannel("A")
        other.putpixel((0, 0), 127)
        different = self.pin("different.png", other)
        result = await self.call("prepare_donor", args | {"matte": different, "incoming_opacity": None})
        self.assertEqual(result["opacity_diagnostics"]["samples"][0]["repeated_attenuation"], [])
