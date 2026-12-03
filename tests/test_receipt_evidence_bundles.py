"""Gate 6 through public Streamable HTTP calls on disposable roots."""

from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from PIL import Image

import project_export
from artifact_io import canonical_json
from pixel_digest import decoded_pixel_sha256
from test_edit_record_bundles import EditRecordBundleFixture


class ReceiptBundleTest(EditRecordBundleFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.bundles["automatic"] = True
        self.bundles["groups"] = {
            "sources": "Sources", "masks": "Masks", "donor": "Donor",
            "protected": "Protected_Edit", "verification": "Verification", "records": "Records",
        }
        self.write_config(evidence_bundles=self.bundles)
        Image.new("L", (4, 3), 255).save(self.job / "mask.png")

    async def receipts(self, session, *, independent=False):
        edit = {
            "base_path": "candidate.png", "mask_path": "mask.png", "opacity_path": "mask.png", "color": "#00AAFF",
        }
        if independent:
            roi = self.file("roi.png", (self.job / "mask.png").read_bytes())
            donor = self.png("donor.png", (51, 60, 75, 127))
            feature = Image.new("L", (4, 3))
            feature.putpixel((0, 0), 255)
            feature.save(self.job / "feature.png")
            feature_hash = sha256((self.job / "feature.png").read_bytes()).hexdigest()
            edit.pop("color")
            edit.update(
                donor_path=donor["path"], donor_blend="alpha",
                source_feature_path="feature.png", donor_feature_path="feature.png",
                coverage_inspection={
                    "roi": {key: roi[key] for key in ("path", "sha256")},
                    "outgoing_sha256": feature_hash, "incoming_sha256": feature_hash,
                },
            )
        preview = (await self.call(session, "protected_edit", {
            **edit, "stage": "preview", "save_review_receipt": True,
            "include_difference": True, "review_boxes": [[0, 0, 2, 1]],
        })).structured_content
        applied = (await self.call(session, "protected_edit", {
            **edit, "stage": "apply", "confirmed": True, "apply_key": preview["apply_key"],
            "review_id": preview["review_id"], "review_receipt": preview["review_receipt"],
            "owner_approval": {
                "scope": "reviewed_protected_edit", "review_sha256": preview["review_receipt"]["sha256"],
                "evidence": "Approved the fixture edit. An unrelated path token is owner.md.",
            },
        })).structured_content
        return {
            "review_receipt": preview["review_receipt"], "apply_receipt": applied["apply_receipt"],
            "candidate": {"root": "job", "path": applied["output_path"], "sha256": applied["output_sha256"]},
        }

    async def test_independent_coverage_pins_in_record_and_bundle(self):
        async with self.session() as session:
            refs = await self.receipts(session, independent=True)
            args = self.record_args(refs)
            review = json.loads((self.job / refs["review_receipt"]["path"]).read_bytes())
            pins = {
                "inspection_roi": review["inputs"]["inspection_roi"],
                **{role: review["preview_artifacts"][role] for role in (
                    "compositor_weight", "detail-1-original", "detail-1-proposed",
                    "coverage-background_drift-mask", "coverage-background_drift-proposed",
                )},
            }
            weight = pins["compositor_weight"]
            with Image.open(self.job / weight["path"]) as saved:
                self.assertEqual(saved.mode, "I;16")
                self.assertEqual(saved.getextrema(), (127 * 255, 127 * 255))
                self.assertEqual(decoded_pixel_sha256(saved), weight["pixel_sha256"])
            review_path = self.job / refs["review_receipt"]["path"]
            original_review = review_path.read_bytes()
            review_only = {**self.base, "provenance": dict(self.base["provenance"])}
            crop_role = "coverage-background_drift-mask"
            for role, field, value, reason in (
                ("compositor_weight", "pixel_sha256", "0" * 64, "compositor weight"),
                (crop_role, "box", [0, 0, 300, 300], "bounded native crop"),
            ):
                with self.subTest(role=role):
                    artifact = review["preview_artifacts"][role]
                    original = artifact[field]
                    artifact[field] = value
                    raw = canonical_json(review)
                    review_path.write_bytes(raw)
                    try:
                        review_only["provenance"]["review_receipt"] = {
                            "path": refs["review_receipt"]["path"], "sha256": sha256(raw).hexdigest(),
                        }
                        result = (await self.call(session, "record_edit", review_only)).structured_content
                        blocker = result["blockers"][0]
                        self.assertEqual(blocker["code"], "invalid_protected_evidence")
                        self.assertIn(reason, blocker["message"])
                    finally:
                        artifact[field] = original
                        review_path.write_bytes(original_review)
            record_plan = (await self.call(session, "record_edit", args)).structured_content
            for role, pin in pins.items():
                with self.subTest(stage="record", role=role):
                    path = self.job / pin["path"]
                    raw = path.read_bytes()
                    path.write_bytes(b"stale")
                    try:
                        result = (await self.call(session, "record_edit", record_plan["write_arguments"])).structured_content
                        self.assertEqual(result["blockers"][0]["code"], "invalid_protected_evidence")
                        self.assertFalse((self.job / "edit-records").exists())
                    finally:
                        path.write_bytes(raw)
            record = (await self.record(session, args))["record_ref"]
            plan = (await self.call(session, "export_job_results", self.request(record))).structured_content
            self.assertEqual(plan["status"], "planned", plan)
            rows = {row["role"]: row for row in plan["outputs"]}
            self.assertEqual(rows["inspection_roi"]["expected_sha256"], rows["mask"]["expected_sha256"])
            for role, pin in pins.items():
                with self.subTest(stage="export", role=role):
                    row = rows[role]
                    group = "Masks" if role in {"inspection_roi", "compositor_weight"} else "Protected_Edit"
                    self.assertEqual(row["destination"], f"QC/Bundles/auto-evidence/{group}/{role}.png")
                    self.assertEqual((row["job_path"], row["expected_sha256"]), (pin["path"], pin["sha256"]))
                    path = self.job / pin["path"]
                    raw = path.read_bytes()
                    path.unlink()
                    try:
                        result = (await self.call(session, "export_job_results", plan["write_arguments"])).structured_content
                        self.assertEqual(result["blockers"][0]["code"], "invalid_automatic_bundle")
                        self.assertFalse((self.project / "QC/Bundles/auto-evidence").exists())
                    finally:
                        path.write_bytes(raw)
            completed = (await self.call(session, "export_job_results", plan["write_arguments"])).structured_content
            self.assertEqual(completed["status"], "complete", completed)
            for role, pin in pins.items():
                self.assertEqual(sha256((self.project / rows[role]["destination"]).read_bytes()).hexdigest(),
                                 pin["sha256"])

    def request(self, record, **kwargs):
        return {
            **self.binding, "outputs": [],
            "bundle": {
                "bundle_id": "auto-evidence", "record_ref": record, "automatic": True,
                "generate_markdown": True,
            }, **kwargs,
        }

    def record_args(self, receipts):
        return {**self.base, "provenance": {
            **self.base["provenance"], "phase": "applied", **receipts,
            "review_evidence": [self.verification],
        }}

    async def test_real_receipts_read_only_plan_index_and_retry(self):
        async with self.session() as session:
            refs = await self.receipts(session)
            prior = await self.record(session, self.base)
            args = {
                **self.record_args(refs), "version": 2, "previous_sha256": prior["record_ref"]["sha256"],
            }
            record = (await self.record(session, args))["record_ref"]
            plan_args = self.request(record, preview_roles=["comparison", "protected-candidate"])
            plan_args["bundle"]["portable"] = True
            plan = (await self.call(session, "export_job_results", plan_args)).structured_content
            self.assertEqual(plan["status"], "planned", plan)
            self.assertFalse((self.project / "QC/Bundles/auto-evidence").exists())
            self.assertEqual(plan, (await self.call(session, "export_job_results", plan_args)).structured_content)
            roles = {row["role"]: row for row in plan["outputs"]}
            self.assertTrue({
                "base", "mask", "comparison", "difference", "original", "proposed", "detail-1-original",
                "detail-1-proposed", "protected-candidate", "review_receipt", "apply_receipt",
                "review-evidence-1", "record-000001", "edit-record", "bundle-index", "edit-summary",
            } <= roles.keys(), roles)
            self.assertEqual(roles["mask"]["expected_sha256"], roles["opacity"]["expected_sha256"])
            self.assertNotEqual(roles["mask"]["destination"], roles["opacity"]["destination"])
            self.assertFalse(any(
                row.get("job_path", "").endswith(("owner.md", ".seal.json", "intent.json"))
                for row in roles.values()
            ))
            wrong = {**plan["write_arguments"], "preview_roles": ["comparison"]}
            failed = (await self.call(session, "export_job_results", wrong)).structured_content
            self.assertEqual(failed["blockers"][0]["code"], "plan_mismatch")
            self.assertFalse((self.project / "QC/Bundles/auto-evidence").exists())

            original = project_export._install_verified

            def interrupt(project_fd, destination, item, data):
                if item["role"] == "base":
                    raise OSError("fixture interruption")
                return original(project_fd, destination, item, data)

            with patch("project_export._install_verified", side_effect=interrupt):
                partial = (await self.call(session, "export_job_results", plan["write_arguments"])).structured_content
            self.assertEqual(partial["status"], "partial", partial)
        async with self.session() as session:
            result = await self.call(session, "export_job_results", plan["write_arguments"])
            complete = result.structured_content
            self.assertEqual(complete["status"], "complete", complete)
            self.assertEqual([item["role"] for item in complete["previews"]], ["comparison", "protected-candidate"])
            self.assertEqual(len(result.content), 3)
            for item in complete["outputs"]:
                path = self.project / item["destination"]
                self.assertEqual(sha256(path.read_bytes()).hexdigest(), item["expected_sha256"])
                self.assertEqual(item["destination_sha256"], item["expected_sha256"])
            index = json.loads((self.project / roles["bundle-index"]["destination"]).read_bytes())
            self.assertEqual({row["role"] for row in index["members"]}, roles.keys() - {"bundle-index"})
            recovered = (await self.call(session, "export_job_results", {
                **self.binding, "bundle_ref": complete["bundle_ref"],
            })).structured_content
            self.assertEqual(recovered["status"], "complete", recovered)
            mappings = recovered["recovery"]["dependencies"]
            for role in ("review_receipt", "apply_receipt", "record-000001"):
                self.assertIn(roles[role]["destination"], {
                    path for row in mappings for path in row["project_paths"]
                })
            report = (self.project / roles["edit-summary"]["destination"]).read_text()
            self.assertIn("Artistic: `pending`", report)
            self.assertEqual(
                complete, (await self.call(session, "export_job_results", plan["write_arguments"])).structured_content,
            )

    async def test_join_stale_cycle_and_destination_conflict(self):
        async with self.session() as session:
            refs = await self.receipts(session)
            applied_path = self.job / refs["apply_receipt"]["path"]
            original = applied_path.read_bytes()
            tampered = json.loads(original)
            tampered["owner_approval"]["review_sha256"] = "0" * 64
            raw = canonical_json(tampered)
            applied_path.write_bytes(raw)
            wrong_refs = {**refs, "apply_receipt": {
                **refs["apply_receipt"], "sha256": sha256(raw).hexdigest(),
            }}
            result = (await self.call(session, "record_edit", self.record_args(wrong_refs))).structured_content
            self.assertEqual(result["blockers"][0]["code"], "invalid_protected_evidence")
            self.assertFalse((self.job / "edit-records").exists())

            applied_path.write_bytes(original)
            record = (await self.record(session, self.record_args(refs)))["record_ref"]
            cycle_args = {
                **self.record_args(refs), "version": 2, "previous_sha256": record["sha256"],
            }
            cycle_args["provenance"]["review_evidence"] = [record]
            second = (await self.record(session, cycle_args))["record_ref"]
            blocked = (await self.call(session, "export_job_results", self.request(second))).structured_content
            self.assertEqual(blocked["blockers"][0]["code"], "invalid_automatic_bundle")
            plan = (await self.call(session, "export_job_results", self.request(record))).structured_content
            self.assertEqual(plan["status"], "planned", plan)
            mask = self.job / "mask.png"
            snapshot = mask.read_bytes()
            mask.write_bytes(b"stale")
            blocked = (await self.call(session, "export_job_results", plan["write_arguments"])).structured_content
            self.assertEqual(blocked["blockers"][0]["code"], "invalid_automatic_bundle")
            self.assertFalse((self.project / "QC/Bundles/auto-evidence").exists())
            mask.write_bytes(snapshot)
            destination = self.project / next(row["destination"] for row in plan["outputs"] if row["role"] == "mask")
            destination.parent.mkdir(parents=True)
            destination.write_bytes(b"preexisting")
            conflict = (await self.call(session, "export_job_results", plan["write_arguments"])).structured_content
            self.assertEqual(conflict["status"], "conflict", conflict)
            self.assertEqual(destination.read_bytes(), b"preexisting")
            self.assertFalse((self.project / "QC/Bundles/auto-evidence/index.json").exists())

    async def test_automatic_policy_and_missing_predecessor(self):
        async with self.session() as session:
            refs = await self.receipts(session)
            prior = (await self.record(session, self.base))["record_ref"]
            args = {
                **self.record_args(refs), "version": 2, "previous_sha256": prior["sha256"],
            }
            record = (await self.record(session, args))["record_ref"]
            (self.job / prior["path"]).unlink()
            blocked = (await self.call(session, "export_job_results", self.request(record))).structured_content
            self.assertEqual(blocked["blockers"][0]["code"], "invalid_automatic_bundle")
        self.write_config(evidence_bundles={**self.bundles, "automatic": False})
        async with self.session() as session:
            blocked = (await self.call(session, "export_job_results", self.request(record))).structured_content
            self.assertIn("operator", blocked["blockers"][0]["message"])
        self.assertFalse((self.project / "QC/Bundles/auto-evidence").exists())
