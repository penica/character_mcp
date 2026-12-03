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
from governance_fixture import APPROVALS, CANDIDATE, DECISION_LOG, QC, REGISTRY, RELEASE, provision_governance_fixture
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
                self.assertEqual(set(schema["discriminator"]["mapping"]), set(calls))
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
