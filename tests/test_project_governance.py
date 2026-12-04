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
from PIL import Image
from pydantic import TypeAdapter, ValidationError

import project_governance as governance
from artifact_io import canonical_json, plan_sha256
from governance_fixture import (
    APPROVALS, CANDIDATE, DECISION_LOG, QC, REGISTRY, RELEASE, provision_controlled_fixture, provision_governance_fixture,
)
from lifecycle_validation_fixture import provision_lifecycle_fixture
from project_config import load_project_config
from project_export import _destination_parts, project_directory_lock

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
                self.assertEqual(set(schema["discriminator"]["mapping"]), set(calls) | governance.NEW_OPERATIONS | governance.SCOPED_MARKDOWN_KINDS | {"verify_checksum"})
                context = (await session.call_tool("get_context", {"detail": "full"})).structured_content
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

    async def test_scoped_markdown_over_fresh_http(self):
        def digest(data):
            return sha256(data).hexdigest()

        with TemporaryDirectory() as temporary:
            binding, job, project, _ = provision_controlled_fixture(Path(temporary) / "fixture")
            config = json.loads(binding.read_bytes())
            workstream = f"{RELEASE}/DEVELOPMENT_PLAN.md"
            second = "10_Development/REVIEW.md"
            template = "10_Development/PLAN_TEMPLATE.md"
            instructions = "10_Development/AGENTS.md"
            original = (
                b"---\r\nstate: blocked\r\n---\r\n# Plan\r\n## Develop\n"
                b"### Review\r\n| Stage | State |\r\n| --- | --- |\r\n| QC | waiting |\r\n"
                b"- [ ] Review [source](../source.md)\r\nResume: fix seam\r\n"
            )
            instruction_bytes = b"# Instructions\nAlways review the seam.\n"
            instruction_result = instruction_bytes.replace(b"seam", b"seam and lighting")
            (project / workstream).write_bytes(original)
            (project / instructions).write_bytes(instruction_bytes)
            policy = config["governance"]
            policy.update(
                markdown_workstreams=[{"roots": [RELEASE, "10_Development"],
                                        "basenames": ["DEVELOPMENT_PLAN.md", "REVIEW.md"]}],
                markdown_exact=[template],
                markdown_instructions={instructions: {"before_sha256": digest(instruction_bytes),
                                                      "after_sha256": digest(instruction_result)}},
            )
            policy["checksum_entries"]["SHA256SUMS.txt"].append(workstream)
            binding.write_text(json.dumps(config))
            baseline = snapshot(project)
            ids = {key: config[key] for key in ("project_id", "job_id")}

            def request(kind, target, before, **fields):
                return {**ids, "expected_before_sha256": before, "operation": {"kind": kind, "target": target, **fields}}

            async def tool(name, args):
                reply = await session.call_tool(name, args)
                self.assertFalse(reply.is_error, reply.content)
                return reply.structured_content

            async def plan_write(args):
                plan = await tool("govern_project", args)
                self.assertEqual(plan["status"], "planned", plan)
                write = dict(plan["write_arguments"])
                if plan.get("resubmit_operation"):
                    write["operation"] = args["operation"]
                result = await tool("govern_project", write)
                self.assertEqual(result["status"], "verified", result)
                return plan, write, result

            async with self.session("--edit-root", job, "--project-config", binding) as session:
                tools = {item.name for item in (await session.list_tools()).tools}
                self.assertIn("govern_project", tools)
                context = await tool("get_context", {"detail": "full"})
                capability = context["capabilities"]["governance"]
                self.assertEqual(capability["limits"]["scoped_markdown_field_characters"], 65_536)
                for key in ("markdown_workstreams", "markdown_exact", "markdown_instructions"):
                    self.assertEqual(capability["allowlists"][key], policy[key])
                guide = await tool("get_tool_guide", {"tool_name": "govern_project"})
                self.assertIn('"kind":"replace_markdown_text"', json.dumps(guide).replace(r'\"', '"'))

                patch_args = request(
                    "replace_markdown_text", workstream, digest(original),
                    anchor="state: blocked\r\n---\r\n# Plan\r\n## Develop\n### Review",
                    replacement="state: in progress\r\n---\r\n# Plan\r\n## Develop\n### Review",
                )
                for target in (f"{RELEASE}/Undeclared/REVIEW.md", f"{RELEASE}/review.md",
                               f"{RELEASE}/PLAN_TEMPLATE.md", APPROVALS, DECISION_LOG,
                               f"{RELEASE}/Archive/REVIEW.md", "../REVIEW.md", f"{RELEASE}/SET_MANIFEST.json"):
                    denied = {**patch_args, "operation": {**patch_args["operation"], "target": target}}
                    self.assertEqual((await tool("govern_project", denied))["status"], "blocked", denied)
                self.assertEqual(snapshot(project), baseline)
                self.assertEqual(list(job.iterdir()), [])

                before = await tool("inspect_file", {"root": "project", "path": workstream})
                self.assertEqual(before["markdown"].encode(), original)
                stale = await tool("govern_project", patch_args)
                self.assertEqual(stale["status"], "planned", stale)
                (project / workstream).write_bytes(original + b"\n")
                self.assertEqual((await tool("govern_project", {
                    **stale["write_arguments"], "operation": patch_args["operation"],
                }))["status"], "blocked")
                self.assertEqual((await tool("govern_project", patch_args))["status"], "blocked")
                (project / workstream).write_bytes(original)
                _, write, result = await plan_write(patch_args)
                self.assertEqual(await tool("govern_project", write), result)
                changed = original.replace(b"state: blocked", b"state: in progress")
                anchor = "| QC | waiting |\r\n- [ ] Review [source](../source.md)\r\nResume: fix seam\r\n"
                update = "| QC | reviewed |\r\n- [x] Review [source](../source.md)\r\nResume: compare lighting\r\n"
                await plan_write(request("replace_markdown_text", workstream, digest(changed),
                                         anchor=anchor, replacement=update))
                changed = changed.replace(anchor.encode(), update.encode())
                await plan_write(request("append_markdown_text", workstream, digest(changed),
                                         anchor="Resume: compare lighting\r\n", content="Blocker: missing reference\r\n"))
                changed += b"Blocker: missing reference\r\n"
                self.assertEqual((project / workstream).read_bytes(), changed)
                for anchor in ("missing anchor", "\r\n"):
                    invalid = request("replace_markdown_text", workstream, digest(changed), anchor=anchor, replacement="x")
                    self.assertEqual((await tool("govern_project", invalid))["status"], "blocked")

                body = "# Template\r\n" + "🧪" * (65_536 - len("# Template\r\n"))
                body_hash = digest(body.encode())
                create = request("create_scoped_markdown", template, None, content=body, content_sha256=body_hash)
                invalid = {**create, "operation": {**create["operation"], "content_sha256": "0" * 64}}
                self.assertEqual((await tool("govern_project", invalid))["status"], "blocked")
                plan, large_write, large_result = await plan_write(create)
                for response in (plan, large_result):
                    self.assertLess(len(json.dumps(response)), 4096)
                inspect = await tool("inspect_file", {"root": "project", "path": template, "expected_sha256": body_hash})
                page_args = {"root": "project", "path": template, "expected_sha256": body_hash}
                page = await tool("inspect_file", {**page_args, "markdown_offset": 0})
                self.assertEqual(page["markdown_page"], {"offset": 0, "total": 65_536, "next_offset": 32_768})
                remainder = await tool("inspect_file", {**page_args, "markdown_offset": page["markdown_page"]["next_offset"]})
                self.assertIsNone(remainder["markdown_page"]["next_offset"])
                self.assertEqual(page["markdown"] + remainder["markdown"], body)
                self.assertEqual(inspect["markdown"], body)
                self.assertEqual((await tool("govern_project", create))["status"], "blocked")
                for fields in ({"replacement": "no review"}, {"anchor": ""}, {"replacement": "bad\x00"},
                               {"replacement": "☀" * 65_537}, {"unexpected": True}):
                    invalid_edit = request("replace_markdown_text", instructions, digest(instruction_bytes),
                                           anchor="seam", replacement="seam and lighting")
                    invalid_edit["operation"].update(fields)
                    reply = await session.call_tool("govern_project", invalid_edit)
                    self.assertTrue(reply.is_error or reply.structured_content["status"] == "blocked")
                await plan_write(request("replace_markdown_text", instructions, digest(instruction_bytes),
                                         anchor="seam", replacement="seam and lighting"))
                self.assertEqual((project / instructions).read_bytes(), instruction_result)

                content = "# Review\n\nResume: inspect.\n\n<!-- governance-entry: " + "1" * 64 + " -->\n"
                content += "## Development decision (D-01)\n\n- Rationale: Keep evidence.\n"
                (project / second).write_bytes(content.encode())
                for anchor, replacement in (
                    ("Keep evidence.", "Discard evidence."), ("Resume: inspect.", "<!--"),
                    ("Resume: inspect.", "~~~"), ("Resume: inspect.", "D-02: Fake decision"),
                ):
                    denied = request("replace_markdown_text", second, digest(content.encode()),
                                     anchor=anchor, replacement=replacement)
                    self.assertEqual((await tool("govern_project", denied))["status"], "blocked")
                await plan_write(request("replace_markdown_text", second, digest(content.encode()),
                                         anchor="Resume: inspect.", replacement="Resume: review."))
                self.assertEqual((project / second).read_bytes(),
                                 content.replace("Resume: inspect.", "Resume: review.").encode())
                self.assertEqual((await tool("govern_project", request(
                    "append_markdown_text", workstream, digest(changed), anchor="Blocker:",
                    content="\n<!-- publication-status: " + "0" * 64 + " -->",
                )))["status"], "blocked")

                inventory = "SHA256SUMS.txt"
                prior_inventory = baseline[inventory]
                artifact = {"path": workstream, "sha256": digest(changed)}
                await plan_write(request("update_checksum", inventory, digest(prior_inventory),
                                         previous_sha256=None, artifact=artifact))
                actual_inventory = (project / inventory).read_bytes()
                verify = request("verify_checksum", inventory, digest(actual_inventory), artifact=artifact)
                for args in ({**verify, "expected_before_sha256": digest(prior_inventory)},
                             {**verify, "operation": {**verify["operation"], "target": "other.txt"}},
                             {**verify, "operation": {**verify["operation"], "artifact": {**artifact, "path": second}}}):
                    self.assertEqual((await tool("govern_project", args))["status"], "blocked")
                self.assertEqual((await tool("govern_project", verify))["status"], "verified")
                (project / workstream).write_bytes(changed + b"stale evidence")
                self.assertEqual((await tool("govern_project", verify))["status"], "blocked")
                (project / workstream).write_bytes(changed)
                unauthorized_update = request("update_checksum", inventory, digest(actual_inventory),
                                              previous_sha256=None, artifact={"path": template, "sha256": body_hash})
                self.assertEqual((await tool("govern_project", unauthorized_update))["status"], "blocked")
                self.assertTrue(actual_inventory.startswith(prior_inventory))
                self.assertEqual(snapshot(project), {
                    **baseline, workstream: changed, template: body.encode(), instructions: instruction_result,
                    second: content.replace("Resume: inspect.", "Resume: review.").encode(), inventory: actual_inventory,
                })
            async with self.session("--edit-root", job, "--project-config", binding) as session:
                self.assertEqual(await tool("govern_project", large_write), large_result)
                receipt = large_result["receipt"]
                stored = await tool("inspect_file", {"root": "job", "path": receipt["path"],
                                                     "expected_sha256": receipt["sha256"]})
                self.assertLess(stored["byte_count"], 4096)

    async def test_manifest_backed_first_release_registry_over_http(self):
        async def call(tool, args):
            reply = await session.call_tool(tool, args)
            self.assertFalse(reply.is_error, reply.content)
            return reply.structured_content

        with TemporaryDirectory() as temporary:
            fixture = Path(temporary)
            provision_lifecycle_fixture(fixture, fixture, "manifest-grants")
            config_path, project = fixture / "project.json", fixture / "project"
            config = json.loads(config_path.read_bytes())
            datasets = json.loads((fixture / "fixture.json").read_bytes())["sets"]
            kit = datasets["kit"]
            review = kit["review"]
            release = review["release_root"]
            registry = kit["registry"]["path"]
            metadata = {"category": "regional_master", "companion_documentation": [kit["status"]["path"]]}
            destinations = {}
            for row in review["selection"]:
                row["published_filename"] = row["published_filename"].replace("v.1.0", "v.1.2")
                destinations[f"{release}/{row['published_filename']}"] = metadata
            review["release_version"] = "v1.2"
            grant = config["governance"]["release_registries"][registry]
            grant.clear()
            grant.update(release_root=release, manifest_release_version="v1.2", manifest_new_rows=destinations)
            config_path.write_text(json.dumps(config))
            registry_file = project / registry
            legacy_path = f"{release}/Legacy_v.1.1.png"
            legacy_png = project / legacy_path
            Image.new("RGB", (4, 4), (5, 6, 7)).save(legacy_png)
            legacy_bytes = legacy_png.read_bytes()
            legacy = {"asset_id": "legacy", "sha256": sha256(legacy_bytes).hexdigest(),
                      "relative_path": legacy_path, "approval_status": "APPROVED"}
            original = json.dumps([legacy], indent=2).encode()
            registry_file.write_bytes(original)

            def config_rejected(edit, message):
                invalid = deepcopy(config)
                edit(invalid)
                invalid_path = fixture / "invalid.json"
                invalid_path.write_text(json.dumps(invalid))
                with self.assertRaisesRegex(ValueError, message):
                    load_project_config(invalid_path, fixture / "job")

            target_path = next(iter(destinations))
            config_rejected(lambda invalid: invalid.pop("publication_asset_id_policy"), "asset ID policy")
            alias = f"{release}/{Path(target_path).name.upper()}"
            config_rejected(lambda invalid: invalid["governance"]["release_registries"][registry].update(
                rows={"static": [alias]},
            ), "overlapping static")
            config_rejected(lambda invalid: invalid["governance"]["release_registries"][registry].update(
                manifest_new_rows={target_path.replace("v.1.2", "v.1.3"): metadata},
            ), "canonical")

            async with self.session("--edit-root", fixture / "job", "--project-config", config_path) as session:
                sealed_plan = await call("prepare_approval_set", review)
                sealed = await call("prepare_approval_set", sealed_plan["write_arguments"])
                selector = {"project_id": config["project_id"], "release_root": release}
                publication = {key: sealed[key] for key in ("review_manifest_path", "review_manifest_sha256")}
                publication.update(release_version="v1.2", publication_kind="first")
                intent_args = {**selector, "publication": publication}
                smaller_review = {**review, "selection": review["selection"][:1],
                                  "expected_member_ids": review["expected_member_ids"][:1],
                                  "overview": [], "native_overview_member_ids": None}
                foreign_review = {**review, "candidates_path": datasets["turnaround"]["review"]["candidates_path"],
                                  "overview": [], "native_overview_member_ids": None, "selection": []}
                for row in review["selection"]:
                    source_path = f"{foreign_review['candidates_path']}/{Path(row['source_path']).name}"
                    (project / source_path).write_bytes((project / row["source_path"]).read_bytes())
                    foreign_review["selection"].append({**row, "source_path": source_path})
                for invalid_review, message in (
                    (smaller_review, "every configured manifest-backed registry destination"),
                    (foreign_review, "own working directory"),
                ):
                    invalid_plan = await call("prepare_approval_set", invalid_review)
                    invalid_packet = await call("prepare_approval_set", invalid_plan["write_arguments"])
                    bad_publication = {**publication, **{key: invalid_packet[key] for key in
                                       ("review_manifest_path", "review_manifest_sha256")}}
                    denied = await session.call_tool("plan_publication_intent", {
                        **selector, "publication": bad_publication,
                    })
                    self.assertTrue(denied.is_error)
                    self.assertIn(message, denied.content[0].text)
                intent = await call("plan_publication_intent", intent_args)
                decision = await call("record_project_owner_decision", {
                    **intent_args, "request_id": "regional",
                    "publication_intent_sha256": intent["publication_intent_sha256"],
                    "attestation": {"mode": "caller_attested", "decision": "approve", "owner": "Fixture owner",
                                    "scope": "release", "date": "2026-01-03",
                                    "instruction": "Synthetic approval for these exact bytes."},
                })
                publish = {**selector, **publication, "decision_ref": decision["decision_ref"]}
                planned = await call("publish_approved_set", publish)
                member = planned["members"][0]
                path = f"{release}/{member['published_filename']}"
                asset_id = config["publication_asset_id_policy"]["prefix"] + member["sha256"]
                self.assertEqual(member["asset_id"], asset_id)
                self.assertEqual(intent["publication_intent"]["policy"]["registry_grants"][registry][path], {
                    "asset_id": asset_id, "manifest_new_row": metadata,
                })
                manifest_path = project / planned["manifest_path"]
                for conflict in (
                    {"asset_id": asset_id, "sha256": member["sha256"], "relative_path": review["selection"][0]["source_path"]},
                    {**legacy, "relative_path": path.upper()},
                ):
                    registry_file.write_text(json.dumps([legacy, conflict]))
                    reply = await session.call_tool("publish_approved_set", planned["write_arguments"])
                    self.assertTrue(reply.is_error, reply.content)
                    self.assertFalse(manifest_path.exists())
                    self.assertFalse((project / path).exists())
                registry_file.write_bytes(original)
                source = project / member["source_candidate_path"]
                source_bytes = source.read_bytes()
                source.write_bytes(legacy_bytes)
                reply = await session.call_tool("publish_approved_set", planned["write_arguments"])
                self.assertTrue(reply.is_error, reply.content)
                self.assertFalse(manifest_path.exists())
                source.write_bytes(source_bytes)

                operation = {
                    "kind": "record_release_transition", "target": registry,
                    "manifest": {"path": planned["manifest_path"], "sha256": planned["new_manifest_sha256"]},
                    "member": {"asset_id": asset_id, "artifact": {"path": path, "sha256": member["sha256"]}},
                    "publication_plan_sha256": planned["plan_sha256"],
                }
                governance = {"project_id": config["project_id"], "job_id": config["job_id"],
                              "expected_before_sha256": sha256(original).hexdigest()}

                async def govern(**changes):
                    return await call("govern_project", {**governance, "operation": {**operation, **changes}})

                self.assertEqual((await govern())["status"], "blocked")
                completed = await call("publish_approved_set", planned["write_arguments"])
                self.assertEqual(completed["state"], "completed")
                self.assertEqual(await call("publish_approved_set", planned["write_arguments"]), completed)
                receipt = project / completed["receipt_path"]
                receipt_bytes = receipt.read_bytes()
                receipt.unlink()
                self.assertEqual((await govern())["status"], "blocked")
                receipt.write_bytes(receipt_bytes)

                async def validate():
                    result = await call("validate_project", {**kit["validation"], "persist": False})
                    return [entry["code"] for entry in result["findings"]]

                self.assertIn("registry_registration_pending", await validate())
                for changes in ({"publication_plan_sha256": None}, {"publication_plan_sha256": "0" * 64},
                                {"manifest": {**operation["manifest"], "path": "Other/SET_MANIFEST.json"}},
                                {"member": {**operation["member"], "asset_id": "wrong"}},
                                {"member": {**operation["member"], "artifact": {"path": path, "sha256": "0" * 64}}}):
                    self.assertEqual((await govern(**changes))["status"], "blocked")
                self.assertEqual(registry_file.read_bytes(), original)
                plan = await govern()
                self.assertEqual(plan["status"], "planned", plan)
                appended = plan["change"]["append_record"]
                self.assertEqual(appended["category"], metadata["category"])
                self.assertEqual(appended["companion_documentation"], metadata["companion_documentation"])
                result = await call("govern_project", plan["write_arguments"])
                self.assertEqual(await call("govern_project", plan["write_arguments"]), result)
                self.assertEqual(json.loads(registry_file.read_bytes()), [legacy, appended])
                self.assertEqual(legacy_png.read_bytes(), legacy_bytes)
                duplicate = {**governance, "expected_before_sha256": sha256(registry_file.read_bytes()).hexdigest(),
                             "operation": operation}
                self.assertEqual((await call("govern_project", duplicate))["status"], "blocked")
                self.assertNotIn("registry_identity_conflict", await validate())
                registry_file.write_text(json.dumps([legacy, {**appended, "approval_evidence": []}]))
                self.assertIn("registry_identity_conflict", await validate())

    async def test_publication_backed_governance_over_http(self):
        def digest(data):
            return sha256(data).hexdigest()

        async def call(tool, args):
            reply = await session.call_tool(tool, args)
            self.assertFalse(reply.is_error, reply.content)
            return reply.structured_content

        with TemporaryDirectory() as temporary:
            fixture = Path(temporary)
            provision_lifecycle_fixture(fixture, fixture, "test")
            config_path, project = fixture / "project.json", fixture / "project"
            config = json.loads(config_path.read_bytes())
            datasets = json.loads((fixture / "fixture.json").read_bytes())["sets"]
            dataset = datasets["turnaround"]
            review = dataset["review"]
            root = review["release_root"]
            active_path = project / dataset["prior_manifest"]["path"]
            legacy = json.loads(active_path.read_bytes())
            for key in ("schema_version", "status", "release_root"):
                del legacy[key]
            legacy["approval"] = {"approval_status": "APPROVED"}
            old_derivative = legacy.pop("derived_files")[0]
            legacy["derived_overview"] = {"path": old_derivative["published_path"], "sha256": old_derivative["sha256"]}
            # The legacy manifest uses view in place of member_id and includes spaces in its labels.
            views = {name: "back" if name == "rear" else name.replace("-", " ")
                     for name in review["expected_member_ids"]}
            for row in legacy["members"]:
                row["view"] = views[row.pop("member_id")]
            for row in review["selection"] + review["overview"]:
                row["member_id"] = views[row["member_id"]]
            for field in ("expected_member_ids", "native_overview_member_ids"):
                review[field] = [views[value] for value in review[field]]
            active_path.write_text(json.dumps(legacy))
            prior = digest(active_path.read_bytes())
            review["expected_current_manifest_sha256"] = prior
            approval = "Docs/Approval_Registry.md"
            inventory = "SHA256SUMS.txt"
            original = b"# Approval Registry\r\n\r\n## Earlier approval\r\n\r\nKeep these bytes.\r\n"
            (project / approval).write_bytes(original)
            old_overview = dataset["prior_overview"]
            new_overview = dataset["expected_native_overview"]
            retired = f"{old_overview['sha256'].upper()} *{old_overview['path']}\r\n".encode()
            unrelated = b"0" * 64 + b"  elsewhere.png\n"
            (project / inventory).write_bytes(unrelated + retired + unrelated)
            grants = config["governance"]
            grants["targets"].update(record_publication_approval=[approval], remove_retired_checksum=[inventory],
                                     update_checksum=[inventory])
            grants["approval_registries"] = {approval: [root]}
            agents = "01_Character_Masters/AGENTS.md"
            progress = "99_Reconstruction/RECONSTRUCTION_PROGRESS.md"
            status_originals = {agents: b"# Existing instructions\r\nKeep these.\r\n",
                                progress: "# Earlier progress\nNo final newline ç".encode()}
            for target, content in status_originals.items():
                (project / target).parent.mkdir(exist_ok=True)
                (project / target).write_bytes(content)
            grants["targets"]["record_publication_status"] = [agents, progress]
            grants["publication_status_releases"] = {target: [root] for target in status_originals}
            grants["checksum_retirement_releases"] = {inventory: [root]}
            grants["checksum_entries"] = {inventory: [old_overview["path"], new_overview["path"]]}
            config_path.write_text(json.dumps(config))
            endpoint = ("--edit-root", fixture / "job", "--project-config", config_path)
            ids = {key: config[key] for key in ("project_id", "job_id")}

            def request(target, before, **fields):
                return {**ids, "expected_before_sha256": digest(before), "operation": {"target": target, **fields}}

            async with self.session(*endpoint) as session:
                sealed_plan = await call("prepare_approval_set", review)
                sealed = await call("prepare_approval_set", sealed_plan["write_arguments"])
                overview = sealed["manifest"]["native_overview"]
                publication = {
                    "review_manifest_path": sealed["review_manifest_path"],
                    "review_manifest_sha256": sealed["review_manifest_sha256"],
                    "release_version": review["release_version"], "publication_kind": "supersession",
                    "expected_current_manifest_sha256": prior, "derived_files": [{
                        "review_path": overview["path"], "published_path": dataset["expected_native_overview"]["path"],
                        "sha256": overview["sha256"], "role": "native overview",
                    }],
                }
                selector = {"project_id": ids["project_id"], "release_root": root}
                preflight = await call("plan_publication_intent", {**selector, "publication": publication})
                decision_args = {
                    **selector, "publication": publication, "request_id": "fixture",
                    "publication_intent_sha256": preflight["publication_intent_sha256"],
                    "attestation": {"mode": "caller_attested", "decision": "approve", "owner": "Fixture owner",
                                    "scope": "release_and_derivatives", "date": "2026-01-03",
                                    "instruction": "Synthetic approval for these exact bytes."},
                }
                rejected = await call("record_project_owner_decision", {
                    **decision_args, "request_id": "rejected",
                    "attestation": {**decision_args["attestation"], "decision": "reject"},
                })
                refused = await session.call_tool("publish_approved_set", {
                    **selector, **publication, "decision_ref": rejected["decision_ref"],
                })
                self.assertTrue(refused.is_error)
                self.assertIn("does not authorize publication", refused.content[0].text)
                decision = await call("record_project_owner_decision", decision_args)
                plan = await call("publish_approved_set", {**selector, **publication,
                                                           "decision_ref": decision["decision_ref"]})
                manifest = {"path": plan["manifest_path"], "sha256": plan["new_manifest_sha256"]}
                proof = {"manifest": manifest, "publication_plan_sha256": plan["plan_sha256"]}
                approval_args = request(approval, original, kind="record_publication_approval", **proof)
                self.assertEqual((await call("govern_project", approval_args))["status"], "blocked")
                completed = await call("publish_approved_set", plan["write_arguments"])
                self.assertEqual(completed["state"], "completed")
                receipt = project / completed["receipt_path"]
                decision_path = project / decision["decision_path"]
                receipt_pin = {"path": completed["receipt_path"], "sha256": completed["receipt_sha256"]}
                self.assertEqual(receipt_pin["sha256"], digest(receipt.read_bytes()))
                status_args = request(agents, status_originals[agents], kind="record_publication_status",
                                      receipt=receipt_pin, **proof)
                status_op = status_args["operation"]

                async def blocked_status(**changes):
                    args = {**status_args, "operation": {**status_op, **changes}}
                    self.assertEqual((await call("govern_project", args))["status"], "blocked")

                kit = datasets["kit"]
                kit_review = await call("prepare_approval_set", kit["review"])
                kit_sealed = await call("prepare_approval_set", kit_review["write_arguments"])
                kit_selector = {**selector, "release_root": kit["review"]["release_root"]}
                kit_publication = {
                    "review_manifest_path": kit_sealed["review_manifest_path"],
                    "review_manifest_sha256": kit_sealed["review_manifest_sha256"],
                    "release_version": kit["review"]["release_version"],
                    "publication_kind": kit["publication_kind"],
                }
                kit_intent = await call("plan_publication_intent", {
                    **kit_selector, "publication": kit_publication,
                })
                kit_decision = await call("record_project_owner_decision", {
                    **kit_selector, "publication": kit_publication, "request_id": "kit",
                    "publication_intent_sha256": kit_intent["publication_intent_sha256"],
                    "attestation": decision_args["attestation"],
                })
                kit_plan = await call("publish_approved_set", {
                    **kit_selector, **kit_publication, "decision_ref": kit_decision["decision_ref"],
                })
                kit_result = await call("publish_approved_set", kit_plan["write_arguments"])
                self.assertEqual(kit_result["state"], "completed")
                kit_manifest = {"path": kit_result["manifest_path"], "sha256": kit_result["new_manifest_sha256"]}
                kit_receipt = {"path": kit_result["receipt_path"], "sha256": kit_result["receipt_sha256"]}
                unchanged = snapshot(project)
                await blocked_status(manifest=kit_manifest, receipt=kit_receipt,
                                     publication_plan_sha256=kit_result["plan_sha256"])
                await blocked_status(receipt=kit_receipt)
                await blocked_status(receipt=kit_receipt, publication_plan_sha256=kit_result["plan_sha256"])

                for target in (agents.lower(), agents.replace("/", "/./"), progress.upper(), approval, "AGENTS.md"):
                    await blocked_status(target=target)
                await blocked_status(manifest={**manifest, "path": "Releases/Kit/SET_MANIFEST.json"})
                await blocked_status(manifest={**manifest, "sha256": prior})
                await blocked_status(publication_plan_sha256=preflight["publication_intent_sha256"])
                await blocked_status(receipt={**receipt_pin, "sha256": "0" * 64})
                await blocked_status(receipt={**receipt_pin, "path": receipt_pin["path"].replace("/", "/./", 1)})
                for target in status_originals:
                    args = request(target, status_originals[target], kind="update_markdown_section",
                                   heading="Existing instructions", body="Replace protected content")
                    self.assertEqual((await call("govern_project", args))["status"], "blocked")
                reply = await session.call_tool("govern_project", {
                    **status_args, "operation": {**status_op, "instruction": "Caller supplied instruction"},
                })
                self.assertTrue(reply.is_error)

                saved_decision = decision_path.read_bytes()
                for mismatched in (rejected, kit_decision):
                    decision_path.write_bytes((project / mismatched["decision_path"]).read_bytes())
                    await blocked_status()
                decision_path.write_bytes(saved_decision)
                saved_receipt = receipt.read_bytes()
                receipt.unlink()
                await blocked_status()
                receipt.write_bytes(b"{}")
                await blocked_status(receipt={**receipt_pin, "sha256": digest(b"{}")})
                receipt.write_bytes(saved_receipt)

                (project / agents).rename((project / agents).with_name("agents.md"))
                await blocked_status()
                (project / agents).with_name("agents.md").rename(project / agents)
                saved_agents = (project / agents).read_bytes()
                (project / agents).unlink()
                (project / agents).symlink_to(project / progress)
                await blocked_status()
                (project / agents).unlink()
                (project / agents).write_bytes(saved_agents)
                self.assertEqual(snapshot(project), unchanged)
                for args in (
                    request(approval, original, kind="decision", entry_id="test", disposition="recorded",
                            subject="test", rationale="test"),
                    request(approval, original, kind="record_publication_approval",
                            **{**proof, "manifest": {**manifest, "sha256": prior}}),
                    request(approval, original, kind="record_publication_approval",
                            **{**proof, "manifest": {**manifest, "path": "Releases/Kit/SET_MANIFEST.json"}}),
                    {**approval_args, "expected_before_sha256": "0" * 64},
                ):
                    self.assertEqual((await call("govern_project", args))["status"], "blocked")
                for extra in ({"scope": "release"}, {"statement": "Caller supplied"}, {"publication_plan_sha256": "000"}):
                    reply = await session.call_tool("govern_project", {
                        **approval_args, "operation": {**approval_args["operation"], **extra},
                    })
                    self.assertTrue(reply.is_error)
                for path in (receipt, decision_path):
                    saved = path.read_bytes()
                    path.write_bytes(b"{}")
                    self.assertEqual((await call("govern_project", approval_args))["status"], "blocked")
                    path.write_bytes(saved)
                self.assertEqual(snapshot(project), unchanged)

                approval_plan = await call("govern_project", approval_args)
                self.assertEqual(approval_plan["status"], "planned", approval_plan)
                saved_manifest = active_path.read_bytes()
                active_path.write_bytes(b"{}")
                self.assertEqual((await call("govern_project", approval_plan["write_arguments"]))["status"], "blocked")
                active_path.write_bytes(saved_manifest)
                approval_result = await call("govern_project", approval_plan["write_arguments"])
                self.assertEqual(approval_result["status"], "verified", approval_result)
                self.assertEqual((project / approval).read_bytes(), original + approval_plan["change"]["append"].encode())
                self.assertIn(b"Synthetic approval for these exact bytes", (project / approval).read_bytes())
                duplicate = {**approval_args, "expected_before_sha256": approval_result["after_sha256"]}
                self.assertEqual((await call("govern_project", duplicate))["status"], "blocked")

                status_results = {}
                for target, content in status_originals.items():
                    args = request(target, content, kind="record_publication_status", receipt=receipt_pin, **proof)
                    planned = await call("govern_project", args)
                    self.assertEqual(planned["status"], "planned", planned)
                    self.assertEqual(await call("govern_project", args), planned)
                    (project / target).write_bytes(content + b"stale")
                    self.assertEqual((await call("govern_project", planned["write_arguments"]))["status"], "blocked")
                    (project / target).write_bytes(content)
                    active_path.write_bytes(b"{}")
                    self.assertEqual((await call("govern_project", planned["write_arguments"]))["status"], "blocked")
                    active_path.write_bytes(saved_manifest)
                    result = await call("govern_project", planned["write_arguments"])
                    self.assertEqual(result["status"], "verified", result)
                    self.assertEqual(await call("govern_project", planned["write_arguments"]), result)
                    appended = planned["change"]["append"].encode()
                    self.assertEqual((project / target).read_bytes(), content + appended)
                    for fact in (root, review["release_version"], manifest["path"], manifest["sha256"],
                                 proof["publication_plan_sha256"], receipt_pin["path"], receipt_pin["sha256"]):
                        self.assertIn(governance._inline(fact).encode(), appended)
                    for text in (b"Synthetic approval", b"Fixture owner", b"Caller supplied"):
                        self.assertNotIn(text, appended)
                    duplicate = {**args, "expected_before_sha256": result["after_sha256"]}
                    self.assertEqual((await call("govern_project", duplicate))["status"], "blocked")
                    status_results[target] = (planned, result)

                registry = dataset["registry"]
                for transition in dataset["registry_transitions"]:
                    target = registry["path"]
                    update = await call("govern_project", request(
                        target, (project / target).read_bytes(), kind="record_release_transition",
                        manifest=manifest, **transition,
                    ))
                    self.assertEqual(update["status"], "planned", update)
                    registry_result = await call("govern_project", update["write_arguments"])
                    self.assertEqual(registry_result["status"], "verified", registry_result)
                current = json.loads((project / registry["path"]).read_bytes())
                self.assertEqual(sum(row.get("approval_status") == "APPROVED" for row in current), 8)
                self.assertEqual(sum(row.get("approval_status") == "SUPERSEDED" for row in current), 5)
                self.assertIn({"unrelated": "preserve"}, current)

                checksum_args = request(inventory, unrelated + retired + unrelated, kind="remove_retired_checksum",
                                        artifact={key: old_overview[key] for key in ("path", "sha256")}, **proof)
                for artifact in ({"path": "elsewhere.png", "sha256": "0" * 64},
                                 {"path": old_overview["path"], "sha256": "0" * 64}):
                    blocked = {**checksum_args, "operation": {**checksum_args["operation"], "artifact": artifact}}
                    self.assertEqual((await call("govern_project", blocked))["status"], "blocked")
                archived = project / completed["archive"]["archived_files"][old_overview["path"]]["archived_path"]
                saved_archive = archived.read_bytes()
                archived.write_bytes(b"changed")
                self.assertEqual((await call("govern_project", checksum_args))["status"], "blocked")
                archived.write_bytes(saved_archive)
                checksum_plan = await call("govern_project", checksum_args)
                self.assertEqual(checksum_plan["status"], "planned", checksum_plan)
                checksum_result = await call("govern_project", checksum_plan["write_arguments"])
                self.assertEqual(checksum_result["status"], "verified", checksum_result)
                self.assertEqual((project / inventory).read_bytes(), unrelated + unrelated)
                added = await call("govern_project", request(
                    inventory, unrelated + unrelated, kind="update_checksum", previous_sha256=None,
                    artifact={key: new_overview[key] for key in ("path", "sha256")},
                ))
                self.assertEqual(added["status"], "planned", added)
                self.assertEqual((await call("govern_project", added["write_arguments"]))["status"], "verified")
                new_line = f"{new_overview['sha256']}  {new_overview['path']}\n".encode()
                self.assertEqual((project / inventory).read_bytes(), unrelated + unrelated + new_line)
                final = snapshot(project)
                self.assertEqual({name for name in final if final[name] != unchanged[name]},
                                 {approval, inventory, registry["path"], *status_originals})

            # Simulate interruption after the document replacement and before receipt installation.
            recovery = status_results[progress][1]
            receipt_file = fixture / "job" / recovery["receipt"]["path"]
            pending_file = receipt_file.with_name(plan_sha256({"target": progress}) + ".pending")
            pending = json.loads(receipt_file.read_bytes())
            del pending["status"], pending["verified"]
            pending_file.write_bytes(canonical_json(pending))
            receipt_file.unlink()
            async with self.session(*endpoint) as session:
                for plan, expected in ((approval_plan, approval_result), (checksum_plan, checksum_result),
                                       *status_results.values()):
                    self.assertEqual(await call("govern_project", plan["write_arguments"]), expected)
                    for key in (("receipt",) if expected == checksum_result else ("receipt", "readback")):
                        pin = expected[key]
                        reopened = await call("inspect_file", {"root": pin["root"], "path": pin["path"],
                                                               "expected_sha256": pin["sha256"]})
                        self.assertEqual(reopened["sha256"], pin["sha256"])
                self.assertFalse(pending_file.exists())
                self.assertEqual(snapshot(project), final)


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

    def test_protected_status_grant_validation(self):
        self.provision()
        original = json.loads(self.binding.read_bytes())
        operation = "record_publication_status"
        agents = "01_Character_Masters/AGENTS.md"
        release = original["revision_roots"][0]
        for target, releases in (
            (agents, {}),
            (agents, {agents: []}),
            (agents, {agents: [release.upper()]}),
            (agents, {agents: [release, release]}),
            ("AGENTS.md", {"AGENTS.md": [release]}),
            (agents.lower(), {agents.lower(): [release]}),
        ):
            with self.subTest(target=target, releases=releases):
                config = deepcopy(original)
                config["governance"]["targets"][operation] = [target]
                config["governance"]["publication_status_releases"] = releases
                self.binding.write_text(json.dumps(config))
                with self.assertRaises(ValueError):
                    load_project_config(self.binding, self.job)
        for target in governance.PUBLICATION_STATUS_TARGETS:
            with self.assertRaisesRegex(ValueError, "protected|Governance paths"):
                governance._safe_parts(target)
            with self.assertRaisesRegex(ValueError, "Protected publication status"):
                _destination_parts(self.config, target.lower(), "report", True)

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

    def test_scoped_markdown_protected_grants_and_linked_targets(self):
        self.provision()
        binding, job, project = self.binding, self.job, self.project
        original = json.loads(binding.read_bytes())
        protected = (APPROVALS, DECISION_LOG, f"{RELEASE}/Approved/NOTES.md",
                     f"{RELEASE}/Example_Back_v.1.1.md", f"{RELEASE}/SET_MANIFEST.md",
                     "90_Archive/Historical_Documentation/NOTES.md", "AGENTS.md", "SECURITY.md")
        for path in protected:
            with self.subTest(path=path):
                data = deepcopy(original)
                data["governance"]["markdown_exact"] = [path]
                binding.write_text(json.dumps(data))
                with self.assertRaises(ValueError):
                    load_project_config(binding, job)
        data = deepcopy(original)
        data["governance"]["markdown_workstreams"] = [{"roots": [RELEASE], "basenames": ["PLAN_TEMPLATE.md"]}]
        binding.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "independent exact path"):
            load_project_config(binding, job)
        target = f"{RELEASE}/WORKING_NOTES.md"
        data = deepcopy(original)
        data["governance"]["markdown_exact"] = [target]
        binding.write_text(json.dumps(data))
        config = load_project_config(binding, job)
        path = project / target
        payload = b"# Notes"
        operation = governance.ReplaceMarkdownText(
            kind="replace_markdown_text", target=target, anchor="Notes", replacement="Updated",
        )

        def plan():
            return governance.run_governance(config, config.project_id, config.job_id, operation,
                                             expected_before_sha256=sha256(payload).hexdigest())

        elsewhere = project / "notes.md"
        elsewhere.write_bytes(payload)
        os.link(elsewhere, path)
        with self.assertRaisesRegex(ValueError, "without links"):
            plan()
        path.unlink()
        path.symlink_to(elsewhere)
        with self.assertRaisesRegex(ValueError, "without links"):
            plan()
        path.unlink()
        path.write_bytes(payload)
        path.with_suffix(".PNG").touch()
        with self.assertRaisesRegex(ValueError, "artwork companion"):
            plan()

    def test_scoped_receipt_retry_after_installation(self):
        self.provision()
        binding, job, project = self.binding, self.job, self.project
        target = f"{RELEASE}/WORKING_NOTES.md"
        data = json.loads(binding.read_bytes())
        data["governance"]["markdown_exact"] = [target]
        binding.write_text(json.dumps(data))
        config = load_project_config(binding, job)
        operation = governance.AppendMarkdownText(
            kind="append_markdown_text", target=target, anchor="# Notes", content="\n" + "🧪" * 65_535,
        )
        original = b"# Notes"
        path = project / target
        path.write_bytes(original)
        before = snapshot(project)
        plan = governance.run_governance(config, config.project_id, config.job_id, operation,
                                         expected_before_sha256=sha256(original).hexdigest())
        review = governance.Review.model_validate(plan["write_arguments"]["review"])

        def write(candidate=operation):
            return governance.run_governance(config, config.project_id, config.job_id, candidate,
                                             execution="write", review=review)

        save = governance._save

        def fail_receipt(folder, name, data, *args, **kwargs):
            if name == f"{review.plan_sha256}.json":
                raise OSError("synthetic receipt failure")
            return save(folder, name, data, *args, **kwargs)

        with patch.object(governance, "_save", side_effect=fail_receipt):
            with self.assertRaisesRegex(OSError, "synthetic receipt failure"):
                write()
        expected = original + operation.content.encode()
        self.assertEqual(snapshot(project), {**before, target: expected})
        pending, = (job / governance.STATE_DIR).iterdir()
        self.assertLess(pending.stat().st_size, 4096)
        with self.assertRaisesRegex(ValueError, "arguments differ"):
            write(operation.model_copy(update={"content": "tampered"}))
        result = write()
        self.assertEqual(write(), result)
        self.assertFalse(pending.exists())
        self.assertEqual(snapshot(project), {**before, target: expected})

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
