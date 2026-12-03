"""Disposable Streamable HTTP acceptance for immutable exported sets."""

import json
import unittest
from copy import deepcopy
from io import BytesIO

from PIL import Image

from test_edit_record_bundles import EditRecordBundleFixture


class ExportedSetProvenanceTest(EditRecordBundleFixture, unittest.IsolatedAsyncioTestCase):
    async def export_member(self, session, candidate, name):
        plan = (await self.call(session, "export_job_results", dict(self.binding, outputs=[{
            "role": "candidate", "job_path": candidate["path"], "expected_sha256": candidate["sha256"],
            "destination": f"Release/Candidates/{name}.png",
        }]))).structured_content
        self.assertEqual(plan["status"], "planned", plan)
        receipt = (await self.call(session, "export_job_results", plan["write_arguments"])).structured_content
        self.assertEqual(receipt["status"], "complete", receipt)
        row = receipt["outputs"][0]
        return {"root": "project", "path": row["destination"], "sha256": row["destination_sha256"]}

    async def verify_member(self, session, export, name, expected):
        image = (await self.inspect(session, export, pixels=[[0, 0]], preview=False))["image"]
        actual = image["samples"][0]["value"]
        passed = actual == expected
        evidence = self.file(f"{name}-check.json", json.dumps({
            "export": export, "point": [0, 0], "expected": expected, "actual": actual, "passed": passed,
        }).encode())
        return {"image_verification": "passed" if passed else "failed", "verification_evidence": evidence}

    async def exported_set(self, session, count):
        project_source = {"root": "project", "path": "Source.png", "sha256": self.pin}
        jpeg = BytesIO()
        Image.new("RGB", (3, 5), (86, 7, 9)).save(jpeg, format="JPEG")
        job_source = self.file("reference.jpg", jpeg.getvalue())
        members = []
        for index in range(count):
            member_id = f"view-{45 * index:03}"
            source = job_source if index % 2 else project_source
            if index == 0:
                staged = self.file("carry-forward.png", self.original)
                candidate = project_source
            else:
                candidate = staged = self.png(f"{member_id}.png", (index, 40, 90, 255))
            export = await self.export_member(session, staged, member_id)
            expected = [10, 20, 30, 128] if index == 0 else [index, 40, 90, 255]
            if index == count - 1:
                expected = [90, 89, 88, 255]
            members.append({
                "member_id": member_id, "source": source, "candidate": candidate, "export": export,
                **await self.verify_member(session, export, member_id, expected),
            })
        return dict(self.binding, record_id=self.base["record_id"], version=1, provenance={
            "phase": "exported", "members": members, "aggregate_outcome": "failed",
            "owner_scope": {
                "owner": "Fixture owner", "scope": f"Review of these {count} exported views",
                "evidence": self.file("scope.json", b'{"responsibility":"Review exported fixture views"}'),
            },
            "outstanding_actions": [{"action": "correct-view", "instruction": "Check the last view again."}],
        })

    async def test_eight_view_correction_and_portable_readback(self):
        self.write_config(evidence_bundles={
            **self.bundles, "automatic": True,
            "groups": {group: group for group in ("sources", "masks", "donor", "protected", "verification", "records")},
        })
        async with self.session() as session:
            legacy = await self.record(session, self.base)
            args = await self.exported_set(session, 8)
            args.update(version=2, previous_sha256=legacy["record_ref"]["sha256"])
            first = await self.record(session, args)
            saved = (await self.inspect(session, first["record_ref"]))["json"]
            self.assertEqual(saved["provenance"]["aggregate_outcome"], "failed")

            corrected = deepcopy(args)
            corrected.update(version=3, previous_sha256=first["record_ref"]["sha256"])
            provenance = corrected["provenance"]
            last = provenance["members"][-1]
            candidate = self.png("corrected.png", (90, 89, 88, 255))
            export = await self.export_member(session, candidate, "corrected")
            last.update(candidate=candidate, export=export)
            last.update(await self.verify_member(session, export, "corrected", [90, 89, 88, 255]))
            provenance["aggregate_outcome"] = "passed"
            provenance["outstanding_actions"] = [{"action": "seek-review", "instruction": "Present all eight views."}]
            latest = await self.record(session, corrected)
            document = (await self.inspect(session, latest["record_ref"]))["json"]
            self.assertEqual(document["previous_sha256"], first["record_ref"]["sha256"])
            self.assertEqual(document["provenance"]["phase"], "exported")
            for key, value in provenance.items():
                self.assertEqual(document["provenance"][key], value)
            self.assertNotIn("artistic", document["provenance"])
            self.assertNotIn("apply_receipt", document["provenance"])
            self.assertEqual((await self.inspect(session, first["record_ref"]))["json"], saved)
            self.assertEqual((await self.inspect(session, legacy["record_ref"]))["json"]["provenance"]["phase"], "drafted")
            resume = (await self.call(session, "resume_protected_workflow", {
                **self.binding, "record_ref": latest["record_ref"],
            })).structured_content
            self.assertEqual(resume["blockers"][0]["code"], "exported_set_record")
            self.assertEqual(resume["next_call"]["name"], "inspect_file")

            bundle = (await self.call(session, "export_job_results", dict(self.binding, bundle={
                "bundle_id": "exported-set", "record_ref": latest["record_ref"],
                "automatic": True, "portable": True, "generate_markdown": True,
            }))).structured_content
            self.assertEqual(bundle["status"], "planned", bundle)
            complete = (await self.call(session, "export_job_results", bundle["write_arguments"])).structured_content
            self.assertEqual(complete["status"], "complete", complete)
            self.assertEqual(complete, (
                await self.call(session, "export_job_results", bundle["write_arguments"])
            ).structured_content)
            summary = next(row for row in complete["outputs"] if row["role"] == "edit-summary")
            note = (self.project / summary["destination"]).read_text()
            self.assertIn("Aggregate image verification: `passed`", note)
            self.assertNotIn("Artistic", note)

        async with self.session() as session:
            path = self.job / candidate["path"]
            data = path.read_bytes()
            path.unlink()
            try:
                retry = (await self.call(session, "record_edit", latest["write_arguments"])).structured_content
                self.assertEqual(retry, latest)
            finally:
                path.write_bytes(data)
            self.job.rename(self.root / "offline-job")
            recovered = (await self.call(session, "export_job_results", {
                **self.binding, "bundle_ref": complete["bundle_ref"],
            })).structured_content
            self.assertEqual(recovered["status"], "complete", recovered)
            self.assertEqual(recovered["recovery"]["record"], document)
            dependencies = {row["source"]["path"]: row["project_paths"] for row in recovered["recovery"]["dependencies"]}
            self.assertEqual(dependencies[last["export"]["path"]], [last["export"]["path"]])
            self.assertEqual(dependencies[first["record_ref"]["path"]], ["QC/Bundles/exported-set/records/record-000002.json"])

    async def test_reject_invalid_set_and_stale_or_missing_pins(self):
        async with self.session() as session:
            args = await self.exported_set(session, 2)
            for mutation in ("duplicate", "mismatched_export", "missing_pin", "aggregate", "artistic", "applied"):
                with self.subTest(mutation=mutation):
                    bad = deepcopy(args)
                    provenance = bad["provenance"]
                    member = provenance["members"][1]
                    if mutation == "duplicate":
                        member["member_id"] = "VIEW-000"
                    elif mutation == "mismatched_export":
                        member["export"]["sha256"] = "0" * 64
                    elif mutation == "missing_pin":
                        del member["source"]["sha256"]
                    elif mutation == "aggregate":
                        provenance["aggregate_outcome"] = "passed"
                    elif mutation == "artistic":
                        provenance["artistic"] = {"state": "approved"}
                    else:
                        provenance["phase"] = "applied"
                    await self.call(session, "record_edit", bad, error=True)

            first = args["provenance"]["members"][0]
            args["provenance"]["members"][1]["image_verification"] = "pending"
            args["provenance"]["aggregate_outcome"] = "pending"
            stale = (await self.call(session, "record_edit", args)).structured_content
            self.assertEqual(stale["status"], "planned")
            destination = self.project / first["export"]["path"]
            self.assertEqual(destination.read_bytes(), self.original)
            for altered in (None, b"wrong bytes"):
                if altered is None:
                    destination.unlink()
                else:
                    destination.write_bytes(altered)
                blocked = (await self.call(session, "record_edit", stale["write_arguments"])).structured_content
                self.assertEqual(blocked["blockers"][0]["code"], "unverified_reference")
                self.assertEqual(blocked["blockers"][0]["path"], first["export"]["path"])
                self.assertFalse((self.job / stale["record_ref"]["path"]).exists())
            destination.write_bytes(self.original)

            invalid = deepcopy(args)
            invalid["provenance"]["members"][1]["source"] = self.file("invalid.jpg", b"not an image")
            blocked = (await self.call(session, "record_edit", invalid)).structured_content
            self.assertEqual(blocked["blockers"][0]["code"], "invalid_member_image")
            written = await self.record(session, args)
            next_args = dict(args, version=2, previous_sha256="0" * 64)
            blocked = (await self.call(session, "record_edit", next_args)).structured_content
            self.assertEqual(blocked["blockers"][0]["code"], "stale_predecessor")
            self.assertFalse((self.job / written["record_ref"]["path"]).with_name("000002.json").exists())
