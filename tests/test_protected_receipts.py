"""Gate 3 receipt pins, retries and process interruption on fixture storage."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import multiprocessing
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

import artifact_io
from protected_edit import register_protected_edit
from protected_receipts import APPLY_FAMILY, INTENT_FAMILY, Approval, apply_identity


class ToolCapture:
    def tool(self):
        def capture(function):
            self.call = function
            return function
        return capture


def stop_at_rename(call, args, identity, *, after):
    rename = artifact_io._rename_new

    def interrupt(parent, staging, destination):
        # The intent and apply packets share an identity. Interrupt only the candidate publication.
        if destination == identity and os.path.exists(f"/proc/self/fd/{parent}/{staging}/result.png"):
            if after:
                rename(parent, staging, destination)
            os._exit(79)
        rename(parent, staging, destination)

    with patch("artifact_io._rename_new", side_effect=interrupt):
        call(**args)
    os._exit(0)


class ProtectedReceiptTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.tool = ToolCapture()
        register_protected_edit(self.tool, self.root, server_version="fixture-build")
        self.base = Image.new("RGBA", (3, 1), (10, 20, 30, 40))
        self.base.save(self.root / "base.png")
        mask = Image.new("L", self.base.size, 255)
        mask.putpixel((0, 0), 0)
        mask.save(self.root / "mask.png")
        self.arguments = {"base_path": "base.png", "mask_path": "mask.png", "color": "#00AAFF"}

    def read(self, ref):
        raw = (self.root / ref["path"]).read_bytes()
        self.assertEqual(sha256(raw).hexdigest(), ref["sha256"])
        return json.loads(raw)

    def preview(self):
        result = self.tool.call(stage="preview", save_review_receipt=True, **self.arguments).structured_content
        args = {
            **self.arguments, "stage": "apply", "confirmed": True, "review_id": result["review_id"],
            "review_receipt": result["review_receipt"], "apply_key": result["apply_key"],
            "owner_approval": {"scope": "reviewed_protected_edit", "review_sha256": result["review_receipt"]["sha256"],
                               "evidence": "Fixture owner accepted the exact proposed pixels."},
        }
        args["owner_approval"] = Approval.model_validate(args["owner_approval"])
        return result, args

    def packets(self, family):
        return list((self.root / "artifact-packets" / family).glob("*"))

    def test_receipt_pins_and_legacy_calls(self):
        legacy = self.tool.call(stage="preview", **self.arguments).structured_content
        self.assertNotIn("review_receipt", legacy)
        self.assertEqual({entry.name for entry in self.root.iterdir()}, {"base.png", "mask.png"})
        preview, args = self.preview()
        self.assertEqual(legacy["review_id"], preview["review_id"])
        review = self.read(preview["review_receipt"])
        self.assertEqual(review["build"], {"server_version": "fixture-build", "contract_version": "1.0"})
        self.assertEqual(set(review["preview_artifacts"]), {"original", "proposed", "overlay", "comparison"})
        self.assertEqual(review["edit_arguments"]["color"], "#00aaff")
        applied = self.tool.call(**args).structured_content
        receipt = self.read(applied["apply_receipt"])
        self.assertEqual(receipt["review_receipt"], preview["review_receipt"])
        self.assertEqual(receipt["owner_approval"], args["owner_approval"].model_dump())
        self.assertEqual(receipt["candidate"]["sha256"], applied["output_sha256"])
        self.assertEqual(applied["output_pixel_sha256"], review["preview_artifacts"]["proposed"]["pixel_sha256"])
        with Image.open(self.root / receipt["candidate"]["path"]) as candidate:
            self.assertEqual([candidate.getpixel((x, 0)) for x in range(3)], [(10, 20, 30, 40), (0, 170, 255, 40), (0, 170, 255, 40)])
        old_args = {**self.arguments, "stage": "apply", "confirmed": True, "review_id": legacy["review_id"]}
        one = self.tool.call(**old_args).structured_content
        two = self.tool.call(**old_args).structured_content
        self.assertNotIn("apply_receipt", one)
        self.assertNotEqual(one["output_path"], two["output_path"])
        self.assertEqual(one["output_sha256"], applied["output_sha256"])

    def test_donor_receipt_pins_geometry_and_enforces_required_coverage(self):
        donor = Image.new("RGBA", self.base.size, (25, 50, 75, 128))
        donor.save(self.root / "donor.png")
        masks = {
            "exclusions": [0, 0, 255], "opacity": [255, 128, 255],
            "donor_feature": [255, 255, 0], "source_feature": [0, 255, 255],
            "preserve_feature": [0, 0, 0], "restoration": [0, 0, 255],
        }
        for role, samples in masks.items():
            mask = Image.new("L", self.base.size)
            mask.putdata(samples)
            mask.save(self.root / f"{role}.png")
        self.arguments = {
            "base_path": "base.png", "mask_path": "mask.png", "donor_path": "donor.png",
            **{f"{role}_path": f"{role}.png" for role in masks},
            "required_clear": ["incoming_outside_effective_permission"],
            "include_difference": True, "review_boxes": [(0, 0, 2, 1)],
        }
        preview, args = self.preview()
        review = self.read(preview["review_receipt"])
        self.assertEqual(set(review["inputs"]), {"base", "mask", "donor", *masks})
        for ref in review["inputs"].values():
            self.assertEqual(sha256((self.root / ref["path"]).read_bytes()).hexdigest(), ref["sha256"])
        self.assertEqual(review["preview_artifacts"]["detail-1-proposed"]["box"], [0, 0, 2, 1])
        self.assertIn("coverage_overlay", review["preview_artifacts"])
        self.assertIn("difference", review["preview_artifacts"])
        self.assertIn("donor_outside_permission", review["warnings"])
        self.assertIn("required_clear:incoming_outside_effective_permission", review["warnings"])
        self.assertEqual(review["coverage"]["donor"]["outside_permission"]["pixels"], 1)
        with self.assertRaisesRegex(ValueError, "Required coverage conditions failed"):
            self.tool.call(**args)
        self.assertEqual(self.packets(INTENT_FAMILY) + self.packets(APPLY_FAMILY), [])

    def test_rejects_stale_preview_and_input_pins_wrong_keys_and_missing_approval(self):
        preview, args = self.preview()
        review = self.read(preview["review_receipt"])
        proposed = self.root / review["preview_artifacts"]["proposed"]["path"]
        original = proposed.read_bytes()
        proposed.write_bytes(b"stale")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.tool.call(**args)
        proposed.write_bytes(original)
        for override, error in (
            ({"apply_key": "0" * 64}, "returned together"),
            ({"owner_approval": None}, "explicit owner approval"),
            ({"confirmed": False}, "explicit owner approval"),
            ({"color": "#ffffff"}, "exact edit arguments"),
            ({"review_receipt": {**args["review_receipt"], "sha256": "0" * 64}}, "exact review receipt"),
            ({"owner_approval": args["owner_approval"].model_copy(update={"review_sha256": "0" * 64}),
              "review_receipt": {**args["review_receipt"], "sha256": "0" * 64}}, "input SHA-256"),
        ):
            with self.subTest(override=override), self.assertRaisesRegex(ValueError, error):
                self.tool.call(**{**args, **override})
        self.base.putpixel((0, 0), (0, 0, 0, 0))
        self.base.save(self.root / "base.png")
        with self.assertRaisesRegex(ValueError, "reviewed inputs or composite changed"):
            self.tool.call(**args)
        self.assertEqual(self.packets(INTENT_FAMILY) + self.packets(APPLY_FAMILY), [])

    def test_concurrent_retries_and_conflicting_attestation(self):
        _, args = self.preview()
        with ThreadPoolExecutor(max_workers=8) as pool:
            responses = list(pool.map(lambda _: self.tool.call(**args).structured_content, range(16)))
        self.assertTrue(all(result == responses[0] for result in responses))
        self.assertEqual(len(self.packets(INTENT_FAMILY)), 1)
        self.assertEqual(len(self.packets(APPLY_FAMILY)), 1)
        changed = args["owner_approval"].model_copy(update={"evidence": "Another attestation."})
        with self.assertRaisesRegex(ValueError, "already bound"):
            self.tool.call(**{**args, "owner_approval": changed})

    def test_process_exit_after_reservation_and_after_commit(self):
        for after in (False, True):
            with self.subTest(after_commit=after):
                _, args = self.preview()
                identity = apply_identity(args["apply_key"])
                child = multiprocessing.get_context("fork").Process(
                    target=stop_at_rename, args=(self.tool.call, args, identity), kwargs={"after": after},
                )
                child.start()
                self.addCleanup(child.close)
                child.join(10)
                if child.is_alive():
                    child.kill()
                    child.join()
                self.assertEqual(child.exitcode, 79)
                packet = self.root / "artifact-packets" / APPLY_FAMILY / identity
                self.assertEqual(packet.exists(), after)
                changed = args["owner_approval"].model_copy(update={"evidence": "Conflicting attestation."})
                with self.assertRaisesRegex(ValueError, "reserve this apply key|already bound"):
                    self.tool.call(**{**args, "owner_approval": changed})
                if after:
                    # Lose the source and review as well as the response. The committed bytes suffice.
                    (self.root / "base.png").unlink()
                    (self.root / args["review_receipt"]["path"]).unlink()
                result = self.tool.call(**args).structured_content
                self.assertEqual(result, self.tool.call(**args).structured_content)
                self.assertFalse(any(path.name.startswith(".pending-") for path in self.packets(APPLY_FAMILY)))
                (self.root / result["output_path"]).write_bytes(b"tampered result")
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    self.tool.call(**args)
