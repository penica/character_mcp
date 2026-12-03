"""Fresh-session workflow resumption through MCP on disposable bindings."""

from hashlib import sha256
import shutil
import unittest
from unittest.mock import patch

from PIL import Image

import protected_edit
from test_edit_record_bundles import EditRecordBundleFixture


class WorkflowResumeTest(EditRecordBundleFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        Image.new("L", (4, 3), 255).save(self.job / "mask.png")

    async def preview(self, session):
        response = await self.call(session, "protected_edit", {
            "stage": "preview", "base_path": "candidate.png", "mask_path": "mask.png",
            "color": "#00aaff", "save_review_receipt": True,
        })
        return response.structured_content["review_receipt"]

    async def resume(self, session, **kwargs):
        response = await self.call(session, "resume_protected_workflow", {**self.binding, **kwargs})
        return response.structured_content

    async def follow(self, session, state):
        next_call = state["next_call"]
        return (await self.call(session, next_call["name"], next_call["arguments"])).structured_content

    def snapshot(self):
        return {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    async def test_pending_rejected_and_exact_authorized_apply(self):
        async with self.session() as session:
            review = await self.preview(session)
            prior = self.snapshot()
            state = await self.resume(session, review_receipt=review)
            self.assertEqual(state["status"], "awaiting_owner_review", state)
            self.assertEqual(state["owner_decisions"], {})
            wrong_binding = await self.resume(session, job_id="unrelated-job", review_receipt=review)
            self.assertEqual(wrong_binding["blockers"][0]["code"], "binding_mismatch")
            self.assertEqual(wrong_binding["evidence"], {})
            self.assertEqual(wrong_binding["next_call"], {"name": "get_context", "arguments": {}})
            proposed = state["evidence"]["review_dependencies"]["proposed"]
            self.assertEqual((await self.follow(session, state))["sha256"], proposed["sha256"])
            self.assertEqual(self.snapshot(), prior)
            context = (await self.call(session, "get_context", {"detail": "full"})).structured_content
            self.assertTrue(context["capabilities"]["workflow_resume"]["available"])
            guide = await self.call(session, "get_tool_guide", {"tool_name": "resume_protected_workflow"})
            self.assertEqual(guide.structured_content["status"], "available")
            instruction = "Reject this fixture proposal."
            owner = self.file("reject.md", instruction.encode())
            candidate = {"root": "job", **proposed}
            provenance = {
                **self.base["provenance"], "phase": "reviewed", "candidate": candidate,
                "review_receipt": review, "artistic": {
                    "state": "rejected", "owner_decision": {
                        "caller_attested": True, "owner": "Fixture owner", "instruction": instruction,
                        "evidence": owner, "reviewed_candidate": candidate,
                    },
                },
            }
            pending_record = (await self.record(session, {**self.base, "provenance": {
                **provenance, "artistic": {"state": "pending"},
            }}))["record_ref"]
            record = (await self.record(session, {
                **self.base, "version": 2, "previous_sha256": pending_record["sha256"],
                "provenance": provenance,
            }))["record_ref"]
        async with self.session() as fresh:
            prior = self.snapshot()
            previous = await self.resume(fresh, record_ref=pending_record)
            self.assertEqual(previous["blockers"][0]["code"], "newer_record", previous)
            self.assertEqual(previous["next_call"]["arguments"]["record_ref"], record)
            state = await self.follow(fresh, previous)
            self.assertEqual(state["status"], "rejected", state)
            self.assertIsNone(state["next_call"])
            self.assertEqual(state["owner_decisions"]["artistic"]["owner_decision"]["instruction"], instruction)
            rejected = await self.resume(fresh, record_ref=record, owner_approval={
                "scope": "reviewed_protected_edit", "review_sha256": review["sha256"],
                "evidence": "Earlier fixture attestation for the sealed review.",
            })
            self.assertEqual(rejected["status"], "rejected", rejected)
            self.assertIsNone(rejected["next_call"])
            self.assertEqual(self.snapshot(), prior)

    async def test_interrupted_apply_lost_response_and_stale_input(self):
        async with self.session() as session:
            review = await self.preview(session)
            attestation = {
                "scope": "reviewed_protected_edit", "review_sha256": review["sha256"],
                "evidence": "Fixture owner approved the sealed preview.",
            }
            invalid = await self.resume(session, review_receipt=review,
                                        owner_approval={**attestation, "review_sha256": "0" * 64})
            self.assertEqual(invalid["status"], "blocked", invalid)
            self.assertIsNone(invalid["next_call"])
            ready = await self.resume(session, review_receipt=review, owner_approval=attestation)
            self.assertEqual(ready["status"], "ready_to_apply", ready)
            original_publish = protected_edit.publish_packet

            def interrupt(root, family, *args, **kwargs):
                if family == "protected-edit-apply":
                    raise ValueError("fixture interruption after reservation")
                return original_publish(root, family, *args, **kwargs)

            with patch("protected_edit.publish_packet", side_effect=interrupt):
                next_call = ready["next_call"]
                await self.call(session, next_call["name"], next_call["arguments"], error=True)

        async with self.session() as fresh:
            before = self.snapshot()
            interrupted = await self.resume(fresh, review_receipt=review)
            self.assertEqual(interrupted["status"], "apply_interrupted", interrupted)
            self.assertEqual(interrupted["next_call"], ready["next_call"])
            self.assertEqual(self.snapshot(), before)
            await self.follow(fresh, interrupted)  # Simulate the client losing the apply response.

        async with self.session() as fresh:
            result = await self.resume(fresh, review_receipt=review)
            self.assertEqual(result["status"], "applied", result)
            self.assertIn("apply_verified", result["completed"])
            replay = await self.follow(fresh, result)
            self.assertEqual(replay["status"], "verified", replay)
            self.assertEqual((await self.follow(fresh, interrupted))["apply_receipt"], result["evidence"]["apply_receipt"])
            (self.job / "mask.png").write_bytes(b"stale")
            stale = await self.resume(fresh, review_receipt=review)
            self.assertEqual(stale["status"], "blocked")
            self.assertIn("apply_verified", stale["completed"])
            self.assertEqual(stale["blockers"][0]["role"], "mask")
            self.assertEqual(stale["next_call"]["name"], "inspect_file")

    async def test_recoverable_preview_contract(self):
        async with self.session() as session:
            tool = next(item for item in (await session.list_tools()).tools if item.name == "protected_edit")
            recoverable = "request_id" in tool.input_schema["properties"]
            request_id = "fixture-review"
            prior = self.snapshot()
            state = await self.resume(session, preview_request_id=request_id)
            self.assertEqual(self.snapshot(), prior)
            if not recoverable:
                self.assertEqual(state["blockers"][0]["code"], "preview_recovery_unavailable")
                self.assertIsNone(state["next_call"])
                return
            self.assertEqual(state["status"], "preview_lookup_required")
            self.assertEqual((await self.follow(session, state))["recovery_status"], "missing")
            await self.call(session, "protected_edit", {
                "stage": "preview", "request_id": request_id, "preview_mode": "metadata",
                "base_path": "candidate.png", "mask_path": "mask.png", "color": "#00aaff",
            })
        async with self.session() as fresh:
            result = await self.follow(fresh, state)
            self.assertEqual(result["recovery_status"], "completed")
            prior = self.snapshot()
            resumed = await self.resume(fresh, review_receipt=result["review_receipt"])
            self.assertEqual(resumed["status"], "awaiting_owner_review", resumed)
            self.assertEqual(self.snapshot(), prior)
            ready = await self.resume(fresh, review_receipt=result["review_receipt"], owner_approval={
                "scope": "reviewed_protected_edit", "review_sha256": result["review_receipt"]["sha256"],
                "evidence": "Fixture owner approved the recovered preview.",
            })
            self.assertEqual(ready["status"], "ready_to_apply", ready)
            applied = await self.follow(fresh, ready)
            self.assertEqual(applied["status"], "verified", applied)

    async def test_sealed_strand_preview_resumes_with_exact_apply_arguments(self):
        def pin_mask(name, pixels):
            image = Image.new("L", (4, 3))
            for point in pixels:
                image.putpixel(point, 255)
            image.save(self.job / name)
            return {"path": name, "sha256": sha256((self.job / name).read_bytes()).hexdigest()}

        feature = pin_mask("feature.png", [(0, 0), (2, 0)])
        coverage = {
            "roi": {"path": "mask.png", "sha256": sha256((self.job / "mask.png").read_bytes()).hexdigest()},
            "outgoing_sha256": feature["sha256"],
            "incoming_sha256": feature["sha256"],
            "strands": {
                "samples": [[0, 0], [1, 0]],
                "deliberate_blend": pin_mask("blend.png", [(0, 0)]),
                "intentional_breaks": pin_mask("breaks.png", [(1, 0)]),
            },
        }
        inputs = {
            "base_path": "candidate.png", "mask_path": "mask.png", "donor_path": "donor.png",
            "source_feature_path": feature["path"], "donor_feature_path": feature["path"],
            "coverage_inspection": coverage,
        }
        self.png("donor.png", (200, 100, 50, 128))
        async with self.session() as session:
            preview = (await self.call(session, "protected_edit", {
                **inputs, "stage": "preview", "save_review_receipt": True,
            })).structured_content
            review = preview["review_receipt"]

        async with self.session() as fresh:
            ready = await self.resume(fresh, review_receipt=review, owner_approval={
                "scope": "reviewed_protected_edit", "review_sha256": review["sha256"],
                "evidence": "Fixture owner approved the sealed strand preview.",
            })
            self.assertEqual(ready["status"], "ready_to_apply", ready)
            next_call = ready["next_call"]
            self.assertEqual(next_call["name"], "protected_edit")
            tool = next(tool for tool in (await fresh.list_tools()).tools if tool.name == next_call["name"])
            keys = set(next_call["arguments"])
            self.assertEqual(keys - tool.input_schema["properties"].keys(), set())
            self.assertEqual(keys, inputs.keys() | {
                "color", "donor_blend", "coverage_threshold", "required_clear", "stage",
                "confirmed", "apply_key", "review_id", "review_receipt", "owner_approval",
            })
            self.assertEqual(next_call["arguments"]["coverage_inspection"], coverage)
            applied = await self.follow(fresh, ready)
            self.assertEqual(applied["status"], "verified", applied)
            resumed = await self.resume(fresh, review_receipt=review)
            self.assertEqual(resumed["status"], "applied", resumed)
            self.assertEqual(resumed["evidence"]["apply_receipt"], applied["apply_receipt"])

    async def test_project_only_recovery_and_stale_member(self):
        self.bundles["automatic"] = True
        self.bundles["groups"] = {
            "sources": "Sources", "masks": "Masks", "donor": "Donor",
            "protected": "Protected_Edit", "verification": "Verification", "records": "Records",
        }
        self.write_config(evidence_bundles=self.bundles)
        async with self.session() as session:
            review = await self.preview(session)
            ready = await self.resume(session, review_receipt=review, owner_approval={
                "scope": "reviewed_protected_edit", "review_sha256": review["sha256"],
                "evidence": "Fixture owner approved the exact preview.",
            })
            apply = await self.follow(session, ready)
            candidate = {"root": "job", "path": apply["output_path"], "sha256": apply["output_sha256"]}
            record = (await self.record(session, {**self.base, "provenance": {
                **self.base["provenance"], "phase": "verified", "candidate": candidate,
                "review_receipt": review, "apply_receipt": apply["apply_receipt"],
                "technical": {"state": "passed", "candidate": candidate,
                              "independent_verification": self.verification},
            }}))["record_ref"]
            ready_to_export = await self.resume(session, record_ref=record, export_bundle_id="portable")
            plan = await self.follow(session, ready_to_export)
            self.assertEqual(plan["status"], "planned", plan)
            exported = (await self.call(session, "export_job_results", plan["write_arguments"])).structured_content
            self.assertEqual(exported["status"], "complete", exported)
        shutil.rmtree(self.job)
        self.job.mkdir()
        async with self.session() as fresh:
            self.job.rmdir()
            prior = self.snapshot()
            result = await self.resume(fresh, bundle_ref=exported["bundle_ref"])
            self.assertEqual(result["status"], "project_evidence_verified", result)
            self.assertIn("copied_record_verified", result["completed"])
            self.assertIn("copied_apply_evidence_verified", result["completed"])
            self.assertEqual(self.snapshot(), prior)
            self.assertFalse(self.job.exists())
            portable = result["evidence"]["portable_candidate"]
            member = self.project / portable["path"]
            member.write_bytes(b"stale member")
            blocked = await self.resume(fresh, bundle_ref=exported["bundle_ref"])
            self.assertEqual(blocked["status"], "blocked")
            self.assertEqual(blocked["next_call"]["name"], "export_job_results")
            self.assertNotEqual(sha256(member.read_bytes()).hexdigest(), portable["sha256"])
