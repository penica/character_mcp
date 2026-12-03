"""Disposable public MCP fixtures for pilot T15, T16, and T18."""

import base64
import json
import unittest
from hashlib import sha256
from io import BytesIO
from unittest.mock import patch

from mcp.types import ImageContent
from PIL import Image

import project_export
from test_project_stage import ProjectSession


class EditRecordBundleFixture(ProjectSession):
    def setUp(self):
        super().setUp()
        self.bundles = {
            "qc_root": "QC/Bundles", "groups": {"review": "Review", "trace": "Traces"},
            "generated_markdown": True,
        }
        self.write_config(evidence_bundles=self.bundles)
        self.binding = {"project_id": "character", "job_id": "test-edit"}
        self.candidate = self.png("candidate.png", (21, 42, 63, 128))
        self.comparison = self.png("comparison.png", (5, 10, 15, 255))
        self.verification = self.file("verify.json", b'{"protected_changes":0}')
        self.instruction = "I approve the candidate shown."
        self.owner = self.file("owner.md", f"# Owner message\n\n{self.instruction}\n".encode())
        self.base = dict(self.binding, record_id="fixture-edit", version=1, provenance={
            "phase": "drafted",
            "sources": [{
                "role": "base", "ref": {"root": "project", "path": "Source.png", "sha256": self.pin},
                "authority": "fixture author", "scope": "base image", "status": "supplied",
            }],
            "next_action": {"action": "verify-candidate", "instruction": "Inspect native protected pixels."},
        })

    def file(self, path, data):
        (self.job / path).write_bytes(data)
        return {"root": "job", "path": path, "sha256": sha256(data).hexdigest()}

    def png(self, path, color):
        stream = BytesIO()
        Image.new("RGBA", (4, 3), color).save(stream, format="PNG")
        return self.file(path, stream.getvalue())

    async def call(self, session, tool, args, *, error=False):
        result = await session.call_tool(tool, args)
        self.assertEqual(bool(result.is_error), error, result)
        self.assertNotIn(str(self.root), json.dumps(result.structured_content))
        return result

    async def inspect(self, session, ref, **kwargs):
        result = await self.call(session, "inspect_file", {
            "root": ref["root"], "path": ref["path"], "expected_sha256": ref["sha256"], **kwargs,
        })
        self.assertEqual(result.structured_content["sha256"], ref["sha256"])
        return result.structured_content

    async def record(self, session, args):
        plan = (await self.call(session, "record_edit", args)).structured_content
        self.assertEqual(plan["status"], "planned", plan)
        result = (await self.call(session, "record_edit", plan["write_arguments"])).structured_content
        self.assertEqual(result["status"], "written", result)
        self.assertEqual(result["record_ref"], plan["record_ref"])
        return result

    def bundle(self, record):
        return dict(self.binding, bundle={
            "bundle_id": "take-one", "record_ref": record, "generate_markdown": True,
        }, preview_roles=["comparison", "candidate"], outputs=[
            {
                "role": "candidate", "job_path": self.candidate["path"],
                "destination": "Release/Candidates/result.png", "expected_sha256": self.candidate["sha256"],
            }, {
                "role": "comparison", "job_path": self.comparison["path"],
                "destination": "QC/Bundles/take-one/Review/comparison.png", "group": "review",
            }, {
                "role": "verification", "job_path": self.verification["path"],
                "destination": "QC/Bundles/take-one/Traces/verify.json", "group": "trace",
            },
        ])


class EditRecordBundleTest(EditRecordBundleFixture, unittest.IsolatedAsyncioTestCase):
    async def test_t15_reopen_immutable_versions_and_owner_evidence(self):
        async with self.session() as session:
            tools = {tool.name: tool for tool in (await session.list_tools()).tools}
            self.assertIn("provenance", tools["record_edit"].input_schema["properties"])
            self.assertIn("record_ref", tools["record_edit"].output_schema["properties"])
            self.assertIn("preview_roles", tools["export_job_results"].input_schema["properties"])
            context = (await self.call(session, "get_context", {"detail": "full"})).structured_content
            self.assertEqual(context["authorized_destinations"]["evidence_bundles"], self.bundles)
            guide = await self.call(session, "get_tool_guide", {"tool_name": "record_edit"})
            self.assertEqual(guide.structured_content["status"], "available")
            planned = (await self.call(session, "record_edit", self.base)).structured_content
            self.assertFalse((self.job / "edit-records").exists())
            altered = {**planned["write_arguments"], "provenance": {
                **self.base["provenance"], "next_action": {"action": "other", "instruction": "Different."},
            }}
            rejected = (await self.call(session, "record_edit", altered)).structured_content
            self.assertEqual(rejected["blockers"][0]["code"], "plan_mismatch")
            first = await self.record(session, self.base)

        async with self.session() as session:
            saved = (await self.inspect(session, first["record_ref"]))["json"]
            self.assertEqual(saved["provenance"]["next_action"], self.base["provenance"]["next_action"])
            second = dict(self.base, version=2, previous_sha256=first["record_ref"]["sha256"])
            second["provenance"] = dict(saved["provenance"], phase="verified", candidate=self.candidate, technical={
                "state": "passed", "candidate": self.candidate, "independent_verification": self.verification,
            }, artistic={"state": "approved"})
            await self.call(session, "record_edit", second, error=True)
            decision = {
                "owner": "Fixture owner", "caller_attested": True, "instruction": self.instruction,
                "reviewed_candidate": self.candidate, "evidence": self.owner,
            }
            second["provenance"]["artistic"]["owner_decision"] = decision
            for field, value in (("caller_attested", False), ("reviewed_candidate", self.comparison)):
                decision[field] = value
                await self.call(session, "record_edit", second, error=True)
                decision.update(caller_attested=True, reviewed_candidate=self.candidate)
            decision["evidence"] = self.verification
            denied = (await self.call(session, "record_edit", second)).structured_content
            self.assertEqual(denied["blockers"][0]["code"], "owner_instruction_missing")
            decision["evidence"] = self.owner
            denied = (await self.call(session, "record_edit", {**second, "previous_sha256": "0" * 64})).structured_content
            self.assertEqual(denied["blockers"][0]["code"], "stale_predecessor")

            # Technical failure and a genuine artistic approval can coexist.
            second["provenance"]["phase"] = "applied"
            second["provenance"]["technical"]["state"] = "failed"
            second["provenance"]["next_action"] = {
                "action": "fix-protection", "instruction": "Repair protected pixels and request review of revised bytes.",
            }
            plan = (await self.call(session, "record_edit", second)).structured_content
            self.assertEqual(plan["status"], "planned")
            owner_path = self.job / self.owner["path"]
            owner_bytes = owner_path.read_bytes()
            owner_path.write_bytes(owner_bytes + b"\n")
            stale = (await self.call(session, "record_edit", plan["write_arguments"])).structured_content
            self.assertEqual(stale["blockers"][0]["code"], "unverified_reference")
            self.assertFalse((self.job / plan["record_ref"]["path"]).exists())
            owner_path.write_bytes(owner_bytes)
            latest = await self.record(session, second)
            second["provenance"]["next_action"]["instruction"] = "Replace this version."
            conflict = (await self.call(session, "record_edit", second)).structured_content
            self.assertEqual(conflict["status"], "conflict")
            self.assertEqual(conflict["blockers"][0]["actual_sha256"], latest["record_ref"]["sha256"])
            self.assertEqual((await self.inspect(session, first["record_ref"]))["json"], saved)
        async with self.session() as session:
            recovered = (await self.inspect(session, latest["record_ref"]))["json"]["provenance"]
            self.assertEqual(recovered["next_action"]["action"], "fix-protection")
            self.assertEqual((recovered["technical"]["state"], recovered["artistic"]["state"]), ("failed", "approved"))
            self.assertIn(self.instruction, (await self.inspect(session, self.owner))["markdown"])

    async def test_t16_bundle_index_previews_and_independent_readback(self):
        async with self.session() as session:
            applied = {**self.base, "provenance": {
                **self.base["provenance"], "phase": "applied", "candidate": self.candidate,
            }}
            record = (await self.record(session, applied))["record_ref"]
            args = self.bundle(record)
            wrong = {**args, "outputs": [
                {**args["outputs"][0], "job_path": self.comparison["path"], "expected_sha256": self.comparison["sha256"]},
                *args["outputs"][1:],
            ]}
            mismatch = (await self.call(session, "export_job_results", wrong)).structured_content
            self.assertEqual(mismatch["blockers"][0]["code"], "bundle_candidate_mismatch")
            plan = (await self.call(session, "export_job_results", args)).structured_content
            self.assertEqual(plan["status"], "planned", plan)
            self.assertFalse((self.project / "QC").exists())
            self.assertTrue(all(row["state"] == "missing" for row in plan["outputs"]))
            result = await self.call(session, "export_job_results", plan["write_arguments"])
            receipt = result.structured_content
            self.assertEqual(receipt["status"], "complete")
            self.assertEqual([row["role"] for row in receipt["previews"]], args["preview_roles"])
            blocks = [block for block in result.content if isinstance(block, ImageContent)]
            self.assertEqual(len(blocks), 2)
            for block, expected in zip(blocks, [(5, 10, 15, 255), (21, 42, 63, 128)]):
                with Image.open(BytesIO(base64.b64decode(block.data))) as image:
                    self.assertEqual(image.getpixel((0, 0)), expected)

        async with self.session() as session:
            readback = {}
            for row in receipt["outputs"]:
                path, pin = row["destination"], row["destination_sha256"]
                independent_hash = sha256((self.project / path).read_bytes()).hexdigest()
                self.assertEqual(pin, independent_hash)
                self.assertEqual(row["expected_sha256"], independent_hash)
                readback[row["role"]] = await self.inspect(session, {
                    "path": path, "root": "project", "sha256": independent_hash,
                }, preview=False)
            indexed = readback["bundle-index"]["json"]["members"]
            self.assertEqual(len(indexed), len(receipt["outputs"]) - 1)
            for member in indexed:
                self.assertEqual(readback[member["role"]]["path"], member["path"])
                self.assertEqual(readback[member["role"]]["sha256"], member["sha256"])
            self.assertEqual(readback["edit-record"]["sha256"], record["sha256"])
            self.assertIn("Next action: `verify-candidate`", readback["edit-summary"]["markdown"])
            exported = {
                **readback["edit-record"]["json"]["provenance"], "phase": "exported",
                "export_pins": [
                    {"root": "project", "path": item["path"], "sha256": item["sha256"]}
                    for item in readback.values()
                ],
                "next_action": {"action": "present-review", "instruction": "Show the exact candidate to the owner."},
            }
            successor = await self.record(session, {
                **applied, "version": 2, "previous_sha256": record["sha256"], "provenance": exported,
            })
            reopened = (await self.inspect(session, successor["record_ref"]))["json"]
            self.assertEqual(reopened["provenance"]["export_pins"], exported["export_pins"])
            self.assertEqual(reopened["provenance"]["artistic"]["state"], "pending")

    async def test_t18_resume_after_index_install_and_reject_competing_bundle(self):
        async with self.session() as session:
            record = (await self.record(session, self.base))["record_ref"]
            args = self.bundle(record)
            plan = (await self.call(session, "export_job_results", args)).structured_content
            write = plan["write_arguments"]
            real_install = project_export._atomic_file

            def interrupt(folder, name, data):
                real_install(folder, name, data)
                if name == "result.png":
                    raise OSError("Fixture interruption after rename")

            with patch.object(project_export, "_atomic_file", side_effect=interrupt):
                partial = (await self.call(session, "export_job_results", write)).structured_content
            self.assertEqual(partial["status"], "partial")
            index = next(row for row in partial["outputs"] if row["role"] == "bundle-index")
            await self.inspect(session, {"root": "project", "path": index["destination"], "sha256": index["destination_sha256"]})
            competing = {**args, "outputs": [
                {**args["outputs"][0], "destination": "Release/Candidates/other.png"}, *args["outputs"][1:],
            ]}
            conflict = (await self.call(session, "export_job_results", competing)).structured_content
            self.assertEqual(conflict["status"], "conflict")
            self.assertFalse((self.project / "Release/Candidates/other.png").exists())

            comparison = self.project / args["outputs"][1]["destination"]
            comparison.parent.mkdir(parents=True)
            comparison.write_bytes(b"conflicting fixture")
            blocked = (await self.call(session, "export_job_results", write)).structured_content
            self.assertEqual(blocked["status"], "conflict")
            self.assertEqual(comparison.read_bytes(), b"conflicting fixture")
            self.assertFalse((self.project / args["outputs"][2]["destination"]).exists())
            comparison.unlink()

        async with self.session() as session:
            complete = await self.call(session, "export_job_results", write)
            self.assertEqual(complete.structured_content["status"], "complete")
            self.assertEqual(await self.call(session, "export_job_results", write), complete)

    async def test_markdown_policy_and_bundle_group_scope(self):
        self.write_config(evidence_bundles={**self.bundles, "generated_markdown": False}, allow_markdown=True)
        async with self.session() as session:
            record = (await self.record(session, self.base))["record_ref"]
            args = self.bundle(record)
            args["bundle"]["portable"] = True
            blocked = (await self.call(session, "export_job_results", args)).structured_content
            self.assertEqual(blocked["status"], "blocked")

            legacy = dict(self.binding, allow_markdown=True, outputs=[{
                "role": "note", "job_path": "owner.md", "destination": "QC/loose.md",
            }])
            plan = (await self.call(session, "export_job_results", legacy)).structured_content
            self.assertEqual(plan["status"], "planned")
            complete = (await self.call(session, "export_job_results", plan["write_arguments"])).structured_content
            self.assertEqual(complete["status"], "complete")
            legacy["outputs"][0]["destination"] = "QC/Bundles/take-one/record.md"
            blocked = (await self.call(session, "export_job_results", legacy)).structured_content
            self.assertEqual(blocked["status"], "blocked")

            args["bundle"]["generate_markdown"] = False
            args["outputs"][1]["group"] = "trace"
            blocked = (await self.call(session, "export_job_results", args)).structured_content
            self.assertEqual(blocked["status"], "blocked")
            args["outputs"][1]["group"] = "review"
            args["outputs"].append({**legacy["outputs"][0], "destination": "QC/Bundles/take-one/Traces/owner.md", "group": "trace"})
            args["allow_markdown"] = True
            blocked = (await self.call(session, "export_job_results", args)).structured_content
            self.assertEqual(blocked["status"], "blocked")

    async def test_portable_bundle_reconciles_64_exports_without_job(self):
        base = dict(self.base, provenance={
            **self.base["provenance"], "phase": "applied", "candidate": self.candidate,
            "review_evidence": [self.verification, self.file("notes.txt", b"Retained job note.")],
        })
        async with self.session() as session:
            record = (await self.record(session, base))["record_ref"]
            args = self.bundle(record)
            args["bundle"]["portable"] = True
            for index in range(61):
                role = f"sample-{index:02}"
                job_path = f"{role}.json"
                self.file(job_path, json.dumps({"sample": index}).encode())
                args["outputs"].append({
                    "role": role, "job_path": job_path, "group": "trace",
                    "destination": f"QC/Bundles/take-one/Traces/{job_path}",
                })
            export = (await self.call(session, "export_job_results", args)).structured_content
            self.assertEqual(export["status"], "planned", export)
            written = await self.call(session, "export_job_results", export["write_arguments"])
            receipt = written.structured_content
            self.assertEqual(receipt["status"], "complete", receipt)
            self.assertEqual(len(receipt["outputs"]), 67)
            self.assertEqual(receipt["bundle_ref"], export["bundle_ref"])
            self.assertEqual(written, await self.call(session, "export_job_results", export["write_arguments"]))
            lookup = dict(self.binding, bundle_ref=receipt["bundle_ref"])
            exported_record = dict(base, version=2, previous_sha256=record["sha256"], provenance={
                **base["provenance"], "phase": "exported", "bundle_refs": [receipt["bundle_ref"]],
            })
            successor = await self.record(session, exported_record)
            evidence = await self.inspect(session, successor["record_ref"])
            self.assertEqual(evidence["json"]["provenance"]["bundle_refs"], [receipt["bundle_ref"]])

        async with self.session() as session:
            self.assertIn("bundle_ref", next(
                tool.input_schema["properties"] for tool in (await session.list_tools()).tools
                if tool.name == "export_job_results"
            ))
            self.job.rename(self.root / "offline-job")
            recovered = (await self.call(session, "export_job_results", lookup)).structured_content
            self.assertEqual(recovered["status"], "complete", recovered)
            self.assertEqual(recovered["recovery"]["record"]["version"], 1)
            self.assertEqual(recovered["recovery"]["unmapped_dependencies"], [base["provenance"]["review_evidence"][1]])
            mappings = {row["source"]["path"]: row["project_paths"] for row in recovered["recovery"]["dependencies"]}
            self.assertEqual(mappings["Source.png"], ["Source.png"])
            self.assertEqual(mappings["verify.json"], ["QC/Bundles/take-one/Traces/verify.json"])
            self.assertEqual(len(recovered["outputs"]), 68)
            for row in recovered["outputs"]:
                path = self.project / row["destination"]
                self.assertEqual(sha256(path.read_bytes()).hexdigest(), row["destination_sha256"])

            source = self.project / "Source.png"
            source_bytes = source.read_bytes()
            source.write_bytes(b"changed project dependency")
            stale_source = (await self.call(session, "export_job_results", lookup)).structured_content
            self.assertEqual(stale_source["status"], "conflict")
            self.assertEqual(stale_source["outputs"][-1]["destination"], "Source.png")
            source.write_bytes(source_bytes)

            original_index = self.project / receipt["bundle_ref"]["index"]["path"]
            index_bytes = original_index.read_bytes()
            first, second = [self.project / row["destination"] for row in args["outputs"][-2:]]
            first_bytes, second_bytes = first.read_bytes(), second.read_bytes()
            first.write_bytes(b'{"changed":true}')
            second.unlink()
            conflict = (await self.call(session, "export_job_results", lookup)).structured_content
            self.assertEqual(conflict["status"], "conflict")
            self.assertEqual({row["state"] for row in conflict["outputs"]}, {"verified", "conflict", "missing"})
            first.write_bytes(first_bytes)
            partial = (await self.call(session, "export_job_results", lookup)).structured_content
            self.assertEqual(partial["status"], "partial")
            self.assertFalse(second.exists())
            second.write_bytes(second_bytes)
            original_index.write_bytes(b"{}")
            invalid = (await self.call(session, "export_job_results", lookup)).structured_content
            self.assertEqual(invalid["status"], "conflict")
            self.assertEqual(len(invalid["outputs"]), 1)
            original_index.unlink()
            absent = (await self.call(session, "export_job_results", lookup)).structured_content
            self.assertEqual((absent["status"], absent["outputs"][0]["state"]), ("blocked", "missing"))
            original_index.write_bytes(index_bytes)
            self.assertEqual(recovered, (await self.call(session, "export_job_results", lookup)).structured_content)
