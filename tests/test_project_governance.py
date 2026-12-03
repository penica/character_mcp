import asyncio
import json
import os
import socket
import subprocess
import sys
import unittest
from contextlib import asynccontextmanager
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import TypeAdapter, ValidationError

import project_governance as governance
from governance_fixture import (
    APPROVALS, CANDIDATE, DECISION_LOG, QC, REGISTRY, RELEASE, provision_controlled_fixture, provision_governance_fixture,
)
from project_config import load_project_config
from project_export import project_directory_lock

SERVER = Path(__file__).resolve().parents[1] / "server.py"


def snapshot(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob("*") if path.is_file()}


class GovernanceTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.binding, self.job, self.project, self.calls = provision_governance_fixture(Path(temporary.name) / "fixture")
        self.config = load_project_config(self.binding, self.job)

    def call(self, args):
        args = dict(args)
        args["operation"] = TypeAdapter(governance.Operation).validate_python(args["operation"])
        if "review" in args:
            args["review"] = governance.Review.model_validate(args["review"])
        return governance.run_governance(self.config, **args)

    def test_all_operations_preserve_other_files_and_historical_bytes(self):
        for kind, args in self.calls.items():
            with self.subTest(kind=kind):
                before = snapshot(self.project)
                job_before = snapshot(self.job)
                plan = self.call(args)
                self.assertEqual(snapshot(self.project), before)
                self.assertEqual(snapshot(self.job), job_before)
                target = args["operation"]["target"]
                self.assertEqual(plan["before_sha256"], sha256(before[target]).hexdigest())
                result = self.call(plan["write_arguments"])
                receipt = result["receipt"]
                self.assertEqual(receipt["sha256"], sha256((self.job / receipt["path"]).read_bytes()).hexdigest())
                after = snapshot(self.project)
                self.assertEqual(set(before), set(after))
                self.assertEqual([path for path in before if before[path] != after[path]], [target])
                self.assertEqual(sha256(after[target]).hexdigest(), plan["after_sha256"])
                if kind != "update_registry":
                    self.assertEqual(after[target], before[target] + plan["change"]["append"].encode())
                else:
                    old_rows, new_rows = json.loads(before[target]), json.loads(after[target])
                    approved_row = before[target][before[target].index(b'  {\n    "asset_id": "example-face"'):]
                    self.assertTrue(after[target].endswith(approved_row))
                    old_rows[0]["known_limitations"] = args["operation"]["known_limitations"]
                    self.assertEqual(new_rows, old_rows)
                self.assertEqual(self.call(plan["write_arguments"]), result)
                self.assertEqual(snapshot(self.project), after)

    def test_stale_evidence_target_conflict_and_tampered_review(self):
        args = self.calls["register_qc"]
        write = self.call(args)["write_arguments"]
        tampered = deepcopy(write)
        tampered["operation"]["outcome"] = "inconclusive"
        with self.assertRaisesRegex(ValueError, "arguments differ"):
            self.call(tampered)
        qc_file = self.project / QC
        original = qc_file.read_bytes()
        qc_file.write_bytes(b'{"changed_pixels_outside":1}')
        with self.assertRaisesRegex(ValueError, "Evidence changed"):
            self.call(write)
        qc_file.write_bytes(original)
        (self.project / args["operation"]["target"]).write_text("# Changed by another review\n")
        before = snapshot(self.project)
        with self.assertRaisesRegex(ValueError, "target changed"):
            self.call(write)
        self.assertEqual(snapshot(self.project), before)
        self.assertEqual(list(self.job.iterdir()), [])

    def test_duplicate_entries_and_approval_scope(self):
        args = deepcopy(self.calls["decision"])
        args["operation"]["entry_id"] = "d-01"
        with self.assertRaisesRegex(ValueError, "entry ID already exists"):
            self.call(args)
        args["operation"]["entry_id"] = "D-99"
        args["operation"]["subject"] = "<img onerror=abc> & **panel**"
        plan = self.call(args)
        self.assertNotIn("<img", plan["change"]["append"])
        self.call(plan["write_arguments"])
        args["operation"]["entry_id"] = "d-99"
        with self.assertRaisesRegex(ValueError, "entry ID already exists"):
            self.call(args)
        candidate = deepcopy(self.calls["register_candidate"])
        self.call(self.call(candidate)["write_arguments"])
        candidate["operation"]["entry_id"] = "other-id"
        with self.assertRaisesRegex(ValueError, "evidence already"):
            self.call(candidate)
        registry = self.project / REGISTRY
        rows = json.loads(registry.read_bytes())
        rows[0]["approved_scope"] = ["rear only"]
        registry.write_text(json.dumps(rows))
        with self.assertRaisesRegex(ValueError, "empty approval"):
            self.call(self.calls["update_registry"])
        rows[0]["approved_scope"] = []
        rows.append(dict(rows[0]))
        registry.write_text(json.dumps(rows))
        with self.assertRaisesRegex(ValueError, "duplicate registry"):
            self.call(self.calls["update_registry"])

    def test_exact_grants_and_paths(self):
        args = deepcopy(self.calls["decision"])
        for path in ["../Decision_Log.md", DECISION_LOG.lower(), APPROVALS, "unrelated.md"]:
            args["operation"]["target"] = path
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "exact target"):
                self.call(args)
        original = json.loads(self.binding.read_bytes())
        for path in [APPROVALS, f"{RELEASE}/SET_MANIFEST.json", "90_Archive/Historical_Documentation/Decision_Log.md",
                     f"{RELEASE}/Other.md", "governance/../Decision_Log.md"]:
            data = deepcopy(original)
            data["governance"]["targets"]["decision"] = [path]
            self.binding.write_text(json.dumps(data))
            with self.subTest(path=path), self.assertRaises(ValueError):
                load_project_config(self.binding, self.job)
        data = deepcopy(original)
        data["candidate_dirs"] = [RELEASE]
        self.binding.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "working directories"):
            load_project_config(self.binding, self.job)
        target = self.project / DECISION_LOG
        target.unlink()
        target.symlink_to(self.project / APPROVALS)
        with self.assertRaisesRegex(ValueError, "without links"):
            self.call(self.calls["decision"])
        candidate = self.project / CANDIDATE
        candidate.unlink()
        candidate.symlink_to(self.project / APPROVALS)
        with self.assertRaisesRegex(ValueError, "without symbolic links"):
            self.call(self.calls["register_candidate"])
        candidate.unlink()
        os.link(self.project / APPROVALS, candidate)
        with self.assertRaisesRegex(ValueError, "hard links"):
            self.call(self.calls["register_candidate"])

    def test_lock_and_recovery_before_and_after_installation(self):
        args = self.calls["decision"]
        write = self.call(args)["write_arguments"]
        with self.config.project_root.open() as fd, project_directory_lock(fd):
            with self.assertRaisesRegex(ValueError, "project lock"):
                self.call(write)
        save = governance._save
        target = self.project / DECISION_LOG
        original = target.read_bytes()

        def fail_target(folder, name, data, mode=0o600):
            if name == target.name:
                raise OSError("Interrupted before installation")
            save(folder, name, data, mode)

        with patch.object(governance, "_save", side_effect=fail_target):
            with self.assertRaisesRegex(OSError, "before installation"):
                self.call(write)
        self.assertEqual(target.read_bytes(), original)
        other = deepcopy(args)
        other["operation"]["entry_id"] = "D-03"
        other_write = self.call(other)["write_arguments"]
        with self.assertRaisesRegex(ValueError, "interrupted governance"):
            self.call(other_write)

        def fail_receipt(folder, name, data, mode=0o600):
            if name == f"{write['review']['plan_sha256']}.json":
                raise OSError("Interrupted after installation")
            save(folder, name, data, mode)

        with patch.object(governance, "_save", side_effect=fail_receipt):
            with self.assertRaisesRegex(OSError, "after installation"):
                self.call(write)
        installed = target.read_bytes()
        self.assertTrue(installed.startswith(original))
        self.config = load_project_config(self.binding, self.job)
        completed = self.call(write)
        self.assertEqual(target.read_bytes(), installed)
        fresh = self.call(other)["write_arguments"]
        self.call(fresh)
        target.unlink()
        self.assertEqual(self.call(write), completed)
        self.assertFalse(target.exists())

    def test_receipt_survives_interrupted_cleanup_and_next_write(self):
        args = self.calls["decision"]
        write = self.call(args)["write_arguments"]
        unlink = os.unlink

        def fail_cleanup(path, **kwargs):
            if path.endswith(".pending"):
                raise OSError("Interrupted after recording the receipt")
            return unlink(path, **kwargs)

        with patch.object(governance.os, "unlink", side_effect=fail_cleanup):
            with self.assertRaisesRegex(OSError, "after recording"):
                self.call(write)
        later = deepcopy(args)
        later["operation"]["entry_id"] = "D-03"
        self.call(self.call(later)["write_arguments"])
        self.assertEqual(self.call(write)["status"], "verified")
        self.assertEqual(list((self.job / governance.STATE_DIR).glob("*.pending")), [])

    def test_validation_rejects_patch_fields_and_wrong_kind(self):
        args = deepcopy(self.calls["update_registry"])
        args["operation"]["approval_status"] = "APPROVED"
        with self.assertRaises(ValidationError):
            self.call(args)
        args = deepcopy(self.calls["decision"])
        args["operation"]["subject"] = "first\n## second"
        with self.assertRaises(ValidationError):
            self.call(args)


class GovernanceHTTPTest(unittest.IsolatedAsyncioTestCase):
    @asynccontextmanager
    async def session(self, *args):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        with subprocess.Popen([sys.executable, str(SERVER), "--port", str(port), *map(str, args)],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as process:
            try:
                async with asyncio.timeout(12):
                    while True:
                        if process.poll() is not None:
                            self.fail(f"Governance server exited with {process.returncode}")
                        try:
                            _, writer = await asyncio.open_connection("127.0.0.1", port)
                        except ConnectionRefusedError:
                            await asyncio.sleep(0.025)
                        else:
                            writer.close()
                            await writer.wait_closed()
                            break
                    async with streamable_http_client(f"http://127.0.0.1:{port}/mcp") as streams:
                        async with ClientSession(*streams) as session:
                            await session.initialize()
                            yield session
            finally:
                process.terminate()
                process.wait(timeout=5)

    async def test_default_cli_advertises_only_baseline_discovery(self):
        async with self.session() as session:
            self.assertEqual({tool.name for tool in (await session.list_tools()).tools},
                             {"get_context", "get_tool_guide"})

    async def test_opt_in_and_disposable_round_trip(self):
        with TemporaryDirectory() as temporary:
            binding, job, _, calls = provision_governance_fixture(Path(temporary) / "fixture")
            without_grants = Path(temporary) / "without-grants.json"
            disabled = json.loads(binding.read_bytes())
            disabled.pop("governance")
            without_grants.write_text(json.dumps(disabled))
            async with self.session("--edit-root", job, "--project-config", without_grants) as session:
                baseline = {tool.name for tool in (await session.list_tools()).tools}
                self.assertNotIn("govern_project", baseline)
            async with self.session("--edit-root", job, "--project-config", binding) as session:
                tools = {tool.name: tool for tool in (await session.list_tools()).tools}
                self.assertEqual(set(tools) - baseline, {"govern_project"})
                schema = tools["govern_project"].input_schema["properties"]["operation"]
                self.assertEqual(set(schema["discriminator"]["mapping"]), set(calls) | governance.NEW_OPERATIONS)
                context = (await session.call_tool("get_context", {})).structured_content
                self.assertTrue(context["capabilities"]["governance"]["available"])
                guide = (await session.call_tool("get_tool_guide", {"tool_name": "govern_project"})).structured_content
                self.assertEqual(guide["status"], "available")
                for args in calls.values():
                    response = await session.call_tool("govern_project", args)
                    self.assertFalse(response.is_error, response.content)
                    plan = response.structured_content
                    self.assertIsNotNone(plan, response.content)
                    self.assertEqual(plan["status"], "planned", plan)
                    result = (await session.call_tool("govern_project", plan["write_arguments"])).structured_content
                    self.assertEqual(result["status"], "verified", result)
            async with self.session("--edit-root", job, "--project-config", binding) as session:
                retry = (await session.call_tool("govern_project", plan["write_arguments"])).structured_content
                self.assertEqual(retry, result)
                pin = result["receipt"]
                inspection = (await session.call_tool("inspect_file", {
                    "root": "job",
                    "path": pin["path"], "expected_sha256": pin["sha256"],
                })).structured_content
                self.assertEqual(inspection.get("sha256"), pin["sha256"], inspection)


    async def test_controlled_documents_over_http(self):
        with TemporaryDirectory() as temporary:
            binding, job, _, calls = provision_controlled_fixture(Path(temporary) / "fixture")
            async with self.session("--edit-root", job, "--project-config", binding) as session:
                for kind, args in calls.items():
                    with self.subTest(kind=kind):
                        plan = (await session.call_tool("govern_project", args)).structured_content
                        self.assertEqual(plan["status"], "planned", plan)
                        result = (await session.call_tool("govern_project", plan["write_arguments"])).structured_content
                        self.assertEqual(result["status"], "verified", result)
                        pin = result["readback"]
                        readback = await session.call_tool("inspect_file", {
                            "root": pin["root"], "path": pin["path"], "expected_sha256": pin["sha256"],
                        })
                        self.assertFalse(readback.is_error, readback.content)
                        self.assertEqual(readback.structured_content["sha256"], pin["sha256"])
                        if kind == "update_checksum":
                            self.assertIn("text", readback.structured_content)
            async with self.session("--edit-root", job, "--project-config", binding) as session:
                retry = (await session.call_tool("govern_project", plan["write_arguments"])).structured_content
                self.assertEqual(retry, result)

class ControlledGovernanceTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def provision(self, case="supersession"):
        self.binding, self.job, self.project, self.calls = provision_controlled_fixture(
            self.root / case, release_case=case,
        )
        self.config = load_project_config(self.binding, self.job)

    call = GovernanceTest.call

    def target(self, kind):
        return self.project / self.calls[kind]["operation"]["target"]

    def test_exact_patches_receipts_and_unrelated_files(self):
        self.provision()
        for kind, args in self.calls.items():
            with self.subTest(kind=kind):
                before = snapshot(self.project)
                job_before = snapshot(self.job)
                plan = self.call(args)
                self.assertEqual(snapshot(self.project), before)
                self.assertEqual(snapshot(self.job), job_before)
                result = self.call(plan["write_arguments"])
                self.assertEqual(self.call(plan["write_arguments"]), result)
                path = args["operation"]["target"]
                after = snapshot(self.project)
                self.assertEqual({key: value for key, value in after.items() if key != path},
                                 {key: value for key, value in before.items() if key != path})
                self.assertEqual(result["readback"], {
                    "path": path, "root": "project", "sha256": sha256(after[path]).hexdigest(),
                })
                receipt = result["receipt"]
                self.assertEqual(receipt["sha256"], sha256((self.job / receipt["path"]).read_bytes()).hexdigest())
                if kind == "update_markdown_section":
                    self.assertEqual(after[path], before[path].replace(b"Pending.", b"Committed as v1&#46;2&#46;"))
                if kind == "append_historical_mapping":
                    self.assertEqual(json.loads(before[path]), json.loads(after[path])[:-1])
                    self.assertTrue(after[path].startswith(before[path].split(b"}")[0] + b"}"))
                if kind == "update_checksum":
                    self.assertEqual(after[path], before[path].replace(
                        b"1" * 64, args["operation"]["artifact"]["sha256"].encode(), 1))
                if kind == "decision":
                    self.assertTrue(after[path].startswith(before[path]))
                if kind == "record_release_transition":
                    previous, member, unrelated = json.loads(after[path])
                    self.assertEqual(previous["approval_status"], "SUPERSEDED")
                    self.assertEqual(previous["superseded_by"], member["asset_id"])
                    self.assertEqual(member["supersedes"], [previous["asset_id"]])
                    self.assertEqual(previous["approval_evidence"], json.loads(before[path])[0]["approval_evidence"])
                    self.assertEqual(member["approval_status"], "APPROVED_WITH_LIMITATIONS")
                    self.assertEqual(member["approved_scope"], ["body turnaround"])
                    self.assertEqual(unrelated, {"unrelated": "byte for byte"})
                    self.assertIn(b'"custom": {\n      "untouched": [\n        1,\n        2\n      ]', after[path])

    def test_first_release_and_carry_forward(self):
        for case in ("first", "carry_forward"):
            with self.subTest(case=case):
                self.provision(case)
                plan = self.call(self.calls["record_release_transition"])
                self.call(plan["write_arguments"])
                member, unrelated = json.loads(self.target("record_release_transition").read_bytes())
                self.assertEqual(member["version"], "v1.2")
                self.assertEqual(member["supersedes"], [])
                self.assertEqual(member["approval_evidence"][0]["relative_path"],
                                 "Old_Proof.md" if case == "carry_forward" else f"{RELEASE}/SET_MANIFEST.json")

    def test_ambiguity_stale_pins_protected_paths_and_lock(self):
        self.provision()
        args = deepcopy(self.calls["update_markdown_section"])
        target = self.target("update_markdown_section")
        plan = self.call(args)
        with self.config.project_root.open() as fd, project_directory_lock(fd):
            with self.assertRaisesRegex(ValueError, "project lock"):
                self.call(plan["write_arguments"])
        target.write_bytes(target.read_bytes() + b"\r\n## publication\r\n")
        with self.assertRaisesRegex(ValueError, "Expected old SHA-256"):
            self.call(args)
        with self.assertRaisesRegex(ValueError, "target changed"):
            self.call(plan["write_arguments"])
        args["expected_before_sha256"] = sha256(target.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.call(args)
        args["operation"]["heading"] = "Validation"
        with self.assertRaisesRegex(ValueError, "allowlisted Markdown"):
            self.call(args)
        args = deepcopy(self.calls["record_release_transition"])
        plan = self.call(args)
        (self.project / args["operation"]["manifest"]["path"]).write_text("{}")
        with self.assertRaisesRegex(ValueError, "Evidence changed"):
            self.call(plan["write_arguments"])
        args["operation"]["manifest"]["path"] = APPROVALS
        with self.assertRaisesRegex(ValueError, "configured release root"):
            self.call(args)

    def test_creation_interruption_retry_and_lost_response(self):
        self.provision()
        args = self.calls["create_markdown"]
        target = self.target("create_markdown")
        plan = self.call(args)
        self.assertIsNone(plan["before_sha256"])
        write = plan["write_arguments"]
        save = governance._save

        def interrupted(folder, name, data, mode=0o600, **options):
            save(folder, name, data, mode, **options)
            if name == target.name:
                raise OSError("interrupted after install")

        with patch.object(governance, "_save", side_effect=interrupted):
            with self.assertRaisesRegex(OSError, "interrupted"):
                self.call(write)
        installed = target.read_bytes()
        self.config = load_project_config(self.binding, self.job)
        result = self.call(write)
        self.assertEqual(self.call(write), result)
        self.assertEqual(target.read_bytes(), installed)
        self.assertEqual(list((self.job / governance.STATE_DIR).glob("*.pending")), [])

    def test_exclusive_create_does_not_replace_a_racing_file(self):
        self.provision()
        target = self.target("create_markdown")
        write = self.call(self.calls["create_markdown"])["write_arguments"]
        rename = governance._rename_new

        def race(*args):
            target.write_bytes(b"Concurrent document")
            rename(*args)

        with patch.object(governance, "_rename_new", side_effect=race):
            with self.assertRaises(FileExistsError):
                self.call(write)
        self.assertEqual(target.read_bytes(), b"Concurrent document")
        with self.assertRaisesRegex(ValueError, "target changed"):
            self.call(write)

    def test_checksum_append_and_conflicting_entry(self):
        self.provision()
        args = deepcopy(self.calls["update_checksum"])
        target = self.target("update_checksum")
        artifact = self.target("update_markdown_section")
        path = artifact.relative_to(self.project).as_posix()
        digest = sha256(artifact.read_bytes()).hexdigest()
        args["operation"].update(artifact={"path": path, "sha256": digest}, previous_sha256=None)
        original = target.read_bytes()
        plan = self.call(args)
        result = self.call(plan["write_arguments"])
        self.assertEqual(self.call(plan["write_arguments"]), result)
        self.assertEqual(target.read_bytes(), original + f"{digest}  {path}\r\n".encode())
        target.write_bytes(target.read_bytes() + f"{digest}  {path.lower()}\r\n".encode())
        args["expected_before_sha256"] = sha256(target.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "case-aliased"):
            self.call(args)

    def test_section_update_preserves_appended_decision_record(self):
        self.provision()
        args = deepcopy(self.calls["update_markdown_section"])
        target = self.target("update_markdown_section")
        decision = deepcopy(self.calls["decision"])
        decision["operation"]["target"] = args["operation"]["target"]
        decision["expected_before_sha256"] = args["expected_before_sha256"]
        binding = json.loads(self.binding.read_bytes())
        binding["governance"]["targets"]["decision"].append(args["operation"]["target"])
        self.binding.write_text(json.dumps(binding))
        self.config = load_project_config(self.binding, self.job)
        decision_plan = self.call(decision)
        self.call(decision_plan["write_arguments"])
        target.write_bytes(target.read_bytes().replace(b"## Validation\r\n\r\nOpen.\r\n", b""))
        content = target.read_bytes()
        marker = content[content.index(b"<!-- governance-entry:"):]
        args["expected_before_sha256"] = sha256(content).hexdigest()
        self.call(self.call(args)["write_arguments"])
        self.assertTrue(target.read_bytes().endswith(marker))

    def test_explicit_new_registry_row_preserves_existing_entries(self):
        self.provision()
        args = deepcopy(self.calls["record_release_transition"])
        member = args["operation"]["member"]
        target = self.target("record_release_transition")
        previous, candidate, unrelated = json.loads(target.read_bytes())
        original = json.dumps([previous, unrelated], indent=2).encode()
        target.write_bytes(original)
        args["expected_before_sha256"] = sha256(original).hexdigest()
        with self.assertRaisesRegex(ValueError, "existing canonical registry row"):
            self.call(args)
        policy = json.loads(self.binding.read_bytes())
        grant = policy["governance"]["release_registries"][REGISTRY]
        grant["new_rows"] = {member["asset_id"]: {
            "category": "character_master", "companion_documentation": ["PROJECT_STATUS.md"],
        }}
        self.binding.write_text(json.dumps(policy))
        self.config = load_project_config(self.binding, self.job)
        plan = self.call(args)
        result = self.call(plan["write_arguments"])
        self.assertEqual(self.call(plan["write_arguments"]), result)
        archived, unchanged, appended = json.loads(target.read_bytes())
        self.assertEqual(unchanged, unrelated)
        self.assertEqual(archived["superseded_by"], candidate["asset_id"])
        self.assertEqual(plan["change"]["append_record"], appended)
        self.assertEqual(appended["supersedes"], [previous["asset_id"]])
        self.assertEqual(appended["companion_documentation"], ["PROJECT_STATUS.md"])
        self.assertEqual((appended["width"], appended["height"]), (4, 4))
        self.assertEqual(appended["file_size_bytes"], (self.project / member["artifact"]["path"]).stat().st_size)
