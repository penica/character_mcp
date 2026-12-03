"""Verify the strict guide exchange with disposable project and job bindings."""

from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import guide_ack
from lifecycle_validation_fixture import provision_lifecycle_fixture
from project_config import load_project_config
import test_project_governance as governance_tests

POLICY = {name: name for name in ("publish_approved_set", "govern_project")}
REQUIRED = "GUIDE_ACKNOWLEDGMENT_REQUIRED"


def fixture(root):
    provision_lifecycle_fixture(root, root, "guide-ack")
    path = root / "project.json"
    config = json.loads(path.read_bytes())
    config["guide_acknowledgment"] = POLICY
    path.write_text(json.dumps(config))
    return path


def snapshot(root):
    return {
        path.relative_to(root).as_posix(): sha256(path.read_bytes()).hexdigest() if path.is_file() else None
        for path in root.rglob("*")
    }


class GuideAcknowledgmentTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = fixture(self.root)
        self.binding = load_project_config(self.path, self.root / "job")

    def test_receipt_scope_and_refresh(self):
        operation = "govern_project"
        before = snapshot(self.root)
        identity = "a" * 64
        with patch("guide_ack.time.monotonic", return_value=1000):
            blocker = guide_ack.write_blocker(self.binding, operation, identity, None)
            challenge = blocker["next_call"]["arguments"]["acknowledgment_challenge"]
            markdown = guide_ack.read_guide(operation)
            token = guide_ack.issue_ack(self.binding, operation, challenge, markdown)
        self.assertIsNotNone(token)
        self.assertEqual(blocker["retry_field"], "guide_ack")
        self.assertEqual(blocker["code"], REQUIRED)
        with patch("guide_ack.time.monotonic", return_value=1001):
            self.assertIsNone(guide_ack.write_blocker(self.binding, operation, identity, token))
            for binding, name, pin, supplied in (
                (self.binding, operation, identity, "malformed"),
                (self.binding, operation, identity, 123),
                (self.binding, operation, identity, "x" * 2049),
                (self.binding, operation, identity, challenge),
                (self.binding, operation, "b" * 64, token),
                (self.binding, "publish_approved_set", identity, token),
                (replace(self.binding, project_id="other-project"), operation, identity, token),
                (replace(self.binding, job_id="other-job"), operation, identity, token),
            ):
                with self.subTest(operation=name, pin=pin, job=binding.job_id):
                    self.assertEqual(guide_ack.write_blocker(binding, name, pin, supplied)["code"], REQUIRED)
            other_guide = "publish_approved_set"
            self.assertIsNone(guide_ack.issue_ack(self.binding, other_guide, challenge, guide_ack.read_guide(other_guide)))
            self.assertIsNone(guide_ack.issue_ack(replace(self.binding, job_id="other-job"), operation,
                                                  challenge, markdown))
            with patch("guide_ack.read_guide", return_value=markdown + "\nChanged version."):
                self.assertEqual(guide_ack.write_blocker(self.binding, operation, identity, token)["code"], REQUIRED)
            with patch("guide_ack.read_guide", return_value=None):
                blocked = guide_ack.write_blocker(self.binding, operation, identity, token)
                self.assertEqual(blocked["code"], "GUIDE_ACKNOWLEDGMENT_UNAVAILABLE")
                self.assertNotIn("next_call", blocked)
            with patch("guide_ack.POLICY_VERSION", guide_ack.POLICY_VERSION + 1):
                self.assertEqual(guide_ack.write_blocker(self.binding, operation, identity, token)["code"], REQUIRED)
        with patch("guide_ack.time.monotonic", return_value=1600):
            self.assertIsNone(guide_ack.issue_ack(self.binding, operation, challenge, markdown))
            renewed = guide_ack.write_blocker(self.binding, operation, identity, token)
            self.assertEqual(renewed["code"], REQUIRED)
            self.assertNotEqual(renewed["next_call"], blocker["next_call"])
            fresh = renewed["next_call"]["arguments"]["acknowledgment_challenge"]
            refreshed = guide_ack.issue_ack(self.binding, operation, fresh, markdown)
            self.assertIsNone(guide_ack.write_blocker(self.binding, operation, identity, refreshed))
            self.assertIsNone(guide_ack.write_blocker(replace(self.binding, guide_acknowledgment={}),
                                                      operation, identity, None))
        self.assertEqual(snapshot(self.root), before)

    def test_invalid_operation_mapping(self):
        config = json.loads(self.path.read_bytes())
        config["guide_acknowledgment"]["publish_approved_set"] = "govern_project"
        self.path.write_text(json.dumps(config))
        with self.assertRaisesRegex(ValueError, "project configuration") as error:
            load_project_config(self.path, self.root / "job")
        self.assertIn("canonical tool guide", str(error.exception.__cause__))


class GuideAcknowledgmentHTTPTest(unittest.IsolatedAsyncioTestCase):
    session = governance_tests.GovernanceHTTPTest.session

    async def call(self, session, name, args):
        result = await session.call_tool(name, args)
        self.assertFalse(result.is_error, result.content)
        return result.structured_content

    async def test_publication_policy_covers_default_lifecycle_route(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            config = fixture(root)
            job = root / "job"
            source = job / "release" / "Candidates" / "synthetic.bin"
            source.parent.mkdir(parents=True)
            source.write_bytes(b"synthetic release member")
            async with self.session("--edit-root", job, "--project-config", config) as session:
                plan = await self.call(session, "prepare_approval_set", {
                    "release_root": "release", "release_version": "v1.0", "expected_member_ids": ["item"],
                    "selection": [{
                        "member_id": "item", "source_path": "release/Candidates/synthetic.bin",
                        "source_revision": "r01", "published_filename": "synthetic_v.1.0.bin",
                        "sha256": sha256(source.read_bytes()).hexdigest(),
                    }],
                })
                sealed = await self.call(session, "prepare_approval_set", plan["write_arguments"])
                args = {
                    "release_root": "release", "release_version": "v1.0", "publication_kind": "first",
                    "review_manifest_path": sealed["review_manifest_path"],
                    "review_manifest_sha256": sealed["review_manifest_sha256"],
                }
                reviewed = await self.call(session, "publish_approved_set", args)
                plan = await self.call(session, "publish_approved_set", {**args, "owner_approval": {
                    "mode": "caller_attested", "review_manifest_sha256": sealed["review_manifest_sha256"],
                    "publication_review_sha256": reviewed["publication_review_sha256"], "release_version": "v1.0",
                    "date": "2026-01-03", "scope": "Synthetic fixture", "intended_use": "Disposable test",
                    "limitations": ["Fixture only"], "evidence_reference": "Disposable fixture consent",
                }})
                before = snapshot(root)
                blocked = await self.call(session, "publish_approved_set", plan["write_arguments"])
                self.assertEqual(blocked["code"], REQUIRED)
                self.assertEqual(snapshot(root), before)

    async def test_exact_publication_and_governance_retry(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            config = fixture(root)
            project, job = root / "project", root / "job"
            dataset = json.loads((root / "fixture.json").read_bytes())["sets"]["turnaround"]
            review = dataset["review"]
            selector = {key: review[key] for key in ("project_id", "release_root")}
            endpoint = ("--edit-root", job, "--project-config", config)
            async with self.session(*endpoint) as session:
                tools = {tool.name: tool.input_schema for tool in (await session.list_tools()).tools}
                for name in POLICY:
                    self.assertIn("guide_ack", tools[name]["properties"])
                    self.assertNotIn("guide_ack", tools[name].get("required", []))
                self.assertIn("acknowledgment_challenge", tools["get_tool_guide"]["properties"])
                context = await self.call(session, "get_context", {"detail": "full"})
                self.assertEqual(context["guide_acknowledgment"], POLICY)
                binding = {key: context["binding"][key] for key in ("project_id", "job_id")}

                plan = await self.call(session, "prepare_approval_set", review)
                sealed = await self.call(session, "prepare_approval_set", plan["write_arguments"])
                native = sealed["manifest"]["native_overview"]
                publication = {
                    "review_manifest_path": sealed["review_manifest_path"],
                    "review_manifest_sha256": sealed["review_manifest_sha256"],
                    "release_version": review["release_version"],
                    "publication_kind": dataset["publication_kind"],
                    "expected_current_manifest_sha256": review["expected_current_manifest_sha256"],
                    "derived_files": [{
                        "review_path": native["path"], "sha256": native["sha256"],
                        "published_path": dataset["expected_native_overview"]["path"], "role": "native overview",
                    }],
                }
                request = {**selector, "publication": publication}
                intent = await self.call(session, "plan_publication_intent", request)
                decision_args = {
                    **request, "publication_intent_sha256": intent["publication_intent_sha256"],
                    "request_id": "guide-ack-fixture", "attestation": {
                        "mode": "caller_attested", "decision": "approve", "scope": "release_and_derivatives",
                        "owner": "Synthetic fixture", "date": "2026-01-03",
                        "instruction": "Synthetic consent for this disposable fixture's exact publication intent.",
                    },
                }
                decision = await self.call(session, "record_project_owner_decision", decision_args)
                approved = {**selector, **publication, "decision_ref": decision["decision_ref"]}
                reviewed = await self.call(session, "publish_approved_set", approved)
                write = reviewed["write_arguments"]
                self.assertEqual(reviewed["publication_review_sha256"], intent["publication_intent_sha256"])
                before = snapshot(root)
                blocker = await self.call(session, "publish_approved_set", write)
                self.assertEqual(set(blocker), {"status", "code", "message", "next_call", "retry_field"})
                self.assertEqual((blocker["status"], blocker["code"], blocker["retry_field"]),
                                 ("blocked", REQUIRED, "guide_ack"))
                next_call = blocker["next_call"]
                guide = await self.call(session, next_call["name"], next_call["arguments"])
                self.assertTrue(guide["markdown"])
                token = guide["guide_ack"]
                for ref in (None, {**decision["decision_ref"], "sha256": "0" * 64}):
                    changed = dict(write, guide_ack=token)
                    if ref is None:
                        del changed["decision_ref"]
                    else:
                        changed["decision_ref"] = ref
                    denied = await session.call_tool("publish_approved_set", changed)
                    self.assertTrue(denied.is_error, denied)
                self.assertEqual(await self.call(session, "publish_approved_set", approved), reviewed)
                self.assertEqual(snapshot(root), before)
                result = await self.call(session, "publish_approved_set", {**write, "guide_ack": token})
                self.assertEqual(result["state"], "completed")
                self.assertEqual(result["plan_sha256"], reviewed["plan_sha256"])
                self.assertEqual(result["write_arguments"], write)
                receipt = project / result["receipt_path"]
                self.assertEqual(sha256(receipt.read_bytes()).hexdigest(), result["receipt_sha256"])
                self.assertNotIn(b'"guide_ack"', receipt.read_bytes())
                journal = receipt.with_name(receipt.name.replace(".receipt.json", ".intent.json"))
                self.assertEqual(sha256(journal.read_bytes()).hexdigest(), reviewed["plan_sha256"])
                self.assertNotIn(b'"guide_ack"', journal.read_bytes())
                self.assertEqual(sha256((project / result["manifest_path"]).read_bytes()).hexdigest(),
                                 result["new_manifest_sha256"])

                transition = dataset["registry_transitions"][0]
                args = {
                    **binding, "expected_before_sha256": dataset["registry"]["sha256"],
                    "operation": {
                        "kind": "record_release_transition", "target": dataset["registry"]["path"],
                        "manifest": {"path": result["manifest_path"], "sha256": result["new_manifest_sha256"]},
                        **transition,
                    },
                }
                gov_plan = await self.call(session, "govern_project", args)
                gov_write = gov_plan["write_arguments"]
                before = snapshot(root)
                blocked = await self.call(session, "govern_project", {**gov_write, "guide_ack": token})
                self.assertEqual(blocked["code"], REQUIRED)
                retry = blocked["next_call"]
                gov_guide = await self.call(session, retry["name"], retry["arguments"])
                self.assertEqual(await self.call(session, "govern_project", args), gov_plan)
                self.assertEqual(snapshot(root), before)
                gov_result = await self.call(session, "govern_project", {**gov_write, "guide_ack": gov_guide["guide_ack"]})
                self.assertEqual(gov_result["status"], "verified")
                pin = gov_result["receipt"]
                self.assertEqual(sha256((job / pin["path"]).read_bytes()).hexdigest(), pin["sha256"])
                self.assertEqual(gov_result["plan_sha256"], gov_plan["plan_sha256"])
                alternative = await self.call(session, "govern_project", {
                    **binding, "expected_before_sha256": dataset["status"]["sha256"],
                    "operation": {"kind": "update_markdown_section", "target": dataset["status"]["path"],
                                  "heading": "Publication", "body": "Published disposable fixture."},
                })
                unchanged = snapshot(root)
                self.assertEqual((await self.call(session, "govern_project", {
                    **alternative["write_arguments"], "guide_ack": gov_guide["guide_ack"],
                }))["code"], REQUIRED)
                self.assertEqual(snapshot(root), unchanged)

            after = snapshot(root)
            async with self.session(*endpoint) as session:
                self.assertEqual(await self.call(session, "publish_approved_set", write), result)
                self.assertEqual(await self.call(session, "govern_project", gov_write), gov_result)
            self.assertEqual(snapshot(root), after)

            async with self.session(*endpoint) as session:
                receipt.write_bytes(b"corrupt fixture receipt")
                corrupt = snapshot(root)
                self.assertTrue((await session.call_tool("publish_approved_set", write)).is_error)
                self.assertEqual(snapshot(root), corrupt)

                # Simulate interruption after switching the manifest but before saving the receipt.
                receipt.unlink()
                unfinished = snapshot(root)
                for supplied in ({}, {"guide_ack": token}):
                    blocked = await self.call(session, "publish_approved_set", {**write, **supplied})
                    self.assertEqual(blocked["code"], REQUIRED)
                    self.assertEqual(snapshot(root), unfinished)
                recovery = blocked["next_call"]
                fresh = await self.call(session, recovery["name"], recovery["arguments"])
                recovered = await self.call(session, "publish_approved_set", {**write, "guide_ack": fresh["guide_ack"]})
                self.assertEqual(recovered, result)
            self.assertEqual(snapshot(root), after)
