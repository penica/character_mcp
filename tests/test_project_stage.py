"""Exercise the bound staging tool and source-packet workflow over Streamable HTTP."""

import asyncio
import json
import subprocess
import sys
import unittest
from contextlib import asynccontextmanager, suppress
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from PIL import Image

import artifact_io
import project_stage
from project_config import load_project_config
from server import create_server


class ProjectFixture:
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = self.root / "project"
        self.job = self.root / "job"
        self.project.mkdir()
        self.job.mkdir()
        self.config = self.root / "binding.json"
        self.fields = {
            "project_id": "character", "job_id": "test-edit", "project_root": str(self.project),
            "candidate_dirs": ["Release/Candidates"], "qc_dirs": ["QC"], "revision_roots": ["Release"],
        }
        self.source = self.project / "Source.png"
        self.profile = b"synthetic ICC bytes"
        Image.new("RGBA", (4, 3), (10, 20, 30, 128)).save(self.source, icc_profile=self.profile)
        self.original = self.source.read_bytes()
        self.pin = sha256(self.original).hexdigest()
        self.args = {
            "project_id": "character", "job_id": "test-edit",
            "inputs": [{"role": "original", "project_path": "Source.png", "expected_sha256": self.pin}],
        }
        self.write_config()

    def write_config(self, **overrides):
        self.config.write_text(json.dumps({**self.fields, **overrides}), encoding="utf-8")


class ProjectConfigTest(ProjectFixture, unittest.TestCase):
    def test_cli_requires_edit_root(self):
        server = Path(__file__).resolve().parents[1] / "server.py"
        result = subprocess.run(
            [sys.executable, str(server), "--project-config", str(self.config)],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("--project-config requires --edit-root", result.stderr)
        self.assertNotIn(str(self.root), result.stderr)

    def test_rejects_overlapping_roots_in_both_directions(self):
        inner = self.project / "nested"
        inner.mkdir()
        for job in (self.project, inner, self.root):
            with self.subTest(job=job), self.assertRaisesRegex(ValueError, "disjoint"):
                load_project_config(self.config, job)

    def test_rejects_configuration_inside_either_bound_root(self):
        for root in (self.project, self.job):
            config = root / self.config.name
            config.write_bytes(self.config.read_bytes())
            with self.subTest(root=root), self.assertRaisesRegex(ValueError, "outside both"):
                load_project_config(config, self.job)

    def test_rejects_aliases_and_symlinks_in_operator_paths(self):
        (self.root / "ProjectAlias").symlink_to(self.project, target_is_directory=True)
        (self.root / "BindingAlias.json").symlink_to(self.config)
        (self.project / "linked").symlink_to(self.job, target_is_directory=True)
        self.write_config(project_root=str(self.root / "ProjectAlias"))
        with self.assertRaisesRegex(ValueError, "symlinks"):
            load_project_config(self.config, self.job)
        self.write_config()
        with self.assertRaisesRegex(ValueError, "symlinks"):
            load_project_config(self.root / "BindingAlias.json", self.job)
        self.write_config(qc_dirs=["linked/subdir"])
        with self.assertRaisesRegex(ValueError, "symlinks"):
            load_project_config(self.config, self.job)
        self.write_config(candidate_dirs=["Release/candidates"], qc_dirs=["release/QC"])
        with self.assertRaisesRegex(ValueError, "one spelling"):
            load_project_config(self.config, self.job)
        self.write_config()
        (self.root / "PROJECT").mkdir()
        with self.assertRaisesRegex(ValueError, "collision"):
            load_project_config(self.config, self.job)

    def test_rejects_missing_fields_duplicate_keys_and_invalid_paths(self):
        for overrides in (
            {"revision_roots": None}, {"unknown_field": "oops"}, {"project_root": "relative"},
            {"qc_dirs": ["../escape"]}, {"candidate_dirs": ["Release/COM1"]},
            {"job_id": "bad/job"}, {"allow_markdown": "true"},
        ):
            with self.subTest(overrides=overrides):
                self.write_config(**overrides)
                with self.assertRaises(ValueError):
                    load_project_config(self.config, self.job)
        self.config.write_text(json.dumps(self.fields)[:-1] + ', "job_id": "other"}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "JSON fields"):
            load_project_config(self.config, self.job)


class ProjectSession(ProjectFixture):
    @staticmethod
    async def poll_thread_callbacks():
        # Wake the loop on runners that restrict cross-thread wakeups.
        while True:
            await asyncio.sleep(0.02)

    @asynccontextmanager
    async def session(self, *, configured=True):
        server = create_server(self.job, project_config=self.config if configured else None)
        app = server.streamable_http_app(json_response=True)
        callbacks = asyncio.create_task(self.poll_thread_callbacks())
        try:
            async with (
                asyncio.timeout(10), app.router.lifespan_context(app),
                httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app)) as client,
                streamable_http_client("http://127.0.0.1:8876/mcp", http_client=client) as (read, write),
                ClientSession(read, write) as session,
            ):
                info = await session.initialize()
                self.assertEqual(info.server_info.name, "Character MCP")
                yield session
        finally:
            callbacks.cancel()
            with suppress(asyncio.CancelledError):
                await callbacks


class ProjectStageTest(ProjectSession, unittest.IsolatedAsyncioTestCase):
    async def call(self, session, args=None, *, tool="stage_project_inputs"):
        response = await session.call_tool(tool, args if args is not None else self.args)
        self.assertFalse(response.is_error, response)
        self.assertNotIn(str(self.root), json.dumps(response.structured_content))
        return response.structured_content

    async def test_stage_to_source_packet_and_equal_bytes_keep_distinct_provenance(self):
        (self.project / "Second.png").write_bytes(self.original)
        self.write_config(assets={"second-id": {
            "project_path": "Second.png", "sha256": self.pin,
            "authority": {"record": "fixture-item"}, "authority_scope": "stills", "authority_status": "pinned",
        }})
        args = {**self.args, "inputs": [*self.args["inputs"], {
            "role": "second", "asset_id": "second-id", "expected_sha256": self.pin,
        }]}
        async with self.session() as session:
            tools = {tool.name: tool for tool in (await session.list_tools()).tools}
            schema = tools["stage_project_inputs"].output_schema
            self.assertEqual(schema["type"], "object")
            self.assertEqual(set(schema["required"]), {"status", "blockers"})
            self.assertEqual(schema["properties"]["status"]["enum"], ["planned", "verified", "blocked"])
            self.assertEqual(schema["properties"]["inputs"]["type"], "array")
            self.assertEqual(schema["properties"]["plan_sha256"]["type"], "string")
            plan = await self.call(session, args)
            self.assertEqual(plan["status"], "planned")
            self.assertEqual(list(self.job.iterdir()), [])
            self.assertEqual(await self.call(session, args), plan)
            reversed_plan = await self.call(session, {**args, "inputs": args["inputs"][::-1]})
            self.assertNotEqual(reversed_plan["plan_sha256"], plan["plan_sha256"])
            first, second = await asyncio.gather(*(self.call(session, plan["write_arguments"]) for _ in range(2)))
            self.assertEqual(first, second)
            self.assertEqual(first["status"], "verified")
            self.assertTrue(first["byte_exact"])
            self.assertEqual(first["inputs"], plan["inputs"])
            original, mapped = first["inputs"]
            self.assertEqual([original["project_path"], mapped["project_path"]], ["Source.png", "Second.png"])
            self.assertEqual([original["role"], mapped["role"]], ["original", "second"])
            self.assertEqual(mapped["asset_id"], "second-id")
            self.assertEqual(mapped["ref"]["authority"], {"record": "fixture-item"})
            self.assertNotEqual(original["job_path"], mapped["job_path"])
            for row in first["inputs"]:
                self.assertEqual((self.job / row["job_path"]).read_bytes(), self.original)
                self.assertEqual(row["bytes"], len(self.original))
                self.assertEqual((row["mode"], row["format"], row["size"], row["has_alpha"]), ("RGBA", "PNG", [4, 3], True))
                self.assertEqual(row["icc_profile"], {"bytes": len(self.profile), "sha256": sha256(self.profile).hexdigest()})
            evidence = (self.job / first["evidence"]["path"]).read_bytes()
            self.assertEqual(sha256(evidence).hexdigest(), first["evidence"]["sha256"])
            self.assertEqual(json.loads(evidence)["inputs"][1]["project_path"], "Second.png")
            seal = json.loads((self.job / first["packet_path"] / ".seal.json").read_bytes())
            self.assertEqual(seal["plan_sha256"], plan["plan_sha256"])
            self.assertEqual(seal["files"]["evidence.json"], first["evidence"]["sha256"])

            packet_args = {
                "task_id": "from-project", "originals": [original["ref"], mapped["ref"]], "piece_ids": ["coat"],
                "observations": [{
                    "feature_id": "trim", "piece_id": "coat", "view": "front", "purpose": "inspect trim",
                    "certainty": "observed", "limitations": [], "source_path": original["job_path"], "box": [1, 0, 3, 2],
                }],
            }
            source_plan = await self.call(session, packet_args, tool="artifact_source_packet")
            self.assertEqual(source_plan["status"], "planned")
            self.assertEqual(source_plan["metrics"]["original_count"], 2)
            self.assertEqual(source_plan["inputs"]["originals"][1]["role"], "second")
            packet = await self.call(session, {
                **packet_args, "execution": "write", "expected_plan_sha256": source_plan["plan_sha256"],
            }, tool="artifact_source_packet")
            self.assertEqual(packet["status"], "written")
            with Image.open(self.job / packet["artifacts"]["crops"][0]["path"]) as crop:
                self.assertEqual(crop.size, (2, 2))
                self.assertEqual(crop.getpixel((0, 0)), (10, 20, 30, 128))
        self.assertEqual(self.source.read_bytes(), self.original)

    async def test_path_shaped_asset_and_sealed_retry_with_project_unavailable(self):
        asset_id = "characters/body/reference/side.png"
        self.write_config(assets={asset_id: {"project_path": "Source.png", "sha256": self.pin}})
        mapped = {"role": "original", "asset_id": asset_id, "expected_sha256": self.pin}
        async with self.session() as session:
            plan = await self.call(session, {**self.args, "inputs": [mapped]})
            write = plan["write_arguments"]
            completed = await self.call(session, write)
            self.assertEqual(completed["status"], "verified")
            self.assertEqual(completed["inputs"][0]["asset_id"], asset_id)
            self.project.rename(self.root / "moved-project")
            self.assertEqual(await self.call(session, write), completed)
            for changed in (
                self.args["inputs"], [{**mapped, "role": "changed"}], [{**mapped, "expected_sha256": "0" * 64}],
            ):
                retry = await self.call(session, {**write, "inputs": changed})
                self.assertEqual(retry["blockers"][0]["code"], "plan_mismatch")
            seal = self.job / completed["packet_path"] / ".seal.json"
            original_seal = seal.read_bytes()
            seal.write_bytes(b"{}")
            self.assertEqual((await self.call(session, write))["blockers"][0]["code"], "packet_unverified")
            seal.write_bytes(original_seal)
            evidence = self.job / completed["evidence"]["path"]
            evidence.write_bytes(evidence.read_bytes() + b" ")
            corrupted = await self.call(session, write)
            self.assertEqual(corrupted["blockers"][0]["code"], "packet_unverified")

    async def test_binding_validation_precedes_resolution_and_legacy_opt_out(self):
        async with self.session() as session:
            with patch.object(project_stage, "_stage", side_effect=AssertionError("Unexpected filesystem access")):
                for field in ("project_id", "job_id"):
                    response = await self.call(session, {**self.args, field: "another"})
                    self.assertEqual(response["blockers"][0]["code"], "binding_mismatch")
                    self.assertEqual(
                        response["blockers"][0]["next_call"],
                        {"name": "get_context", "arguments": {}},
                    )
        async with self.session(configured=False) as session:
            names = {tool.name for tool in (await session.list_tools()).tools}
            self.assertNotIn("stage_project_inputs", names)
            self.assertIn("artifact_source_packet", names)
            (self.job / "legacy.png").write_bytes(self.original)
            packet = await self.call(session, {
                "task_id": "legacy", "originals": [{"path": "legacy.png", "sha256": self.pin}],
                "piece_ids": ["coat"], "observations": [],
            }, tool="artifact_source_packet")
            self.assertEqual(packet["status"], "planned")

    async def test_invalid_assets_paths_links_aliases_and_limits_leave_job_empty(self):
        (self.project / "Link.png").symlink_to(self.source)
        (self.project / "LinkedDir").symlink_to(self.project, target_is_directory=True)
        (self.project / "source.png").write_bytes(self.original)
        async with self.session() as session:
            for row, expected in (
                ({"asset_id": "unknown"}, "unmapped_asset"),
                ({"project_path": str(self.source)}, "invalid_path"),
                ({"project_path": "../Source.png"}, "invalid_path"),
                ({"project_path": "C:host.png"}, "invalid_path"),
                ({"project_path": "NUL.png"}, "invalid_path"),
                ({"project_path": "Alias./Source.png"}, "invalid_path"),
                ({"project_path": "Link.png"}, "invalid_source"),
                ({"project_path": "LinkedDir/Source.png"}, "unreadable_source"),
                ({"project_path": "Source.png"}, "invalid_source"),
                ({"project_path": "Source.png", "asset_id": "unknown"}, "invalid_input"),
            ):
                with self.subTest(row=row):
                        result = await self.call(session, {**self.args, "inputs": [{"role": "input", "expected_sha256": self.pin, **row}]})
                        self.assertEqual(result["blockers"][0]["code"], expected)
        (self.project / "source.png").unlink()
        async with self.session() as session:
            twin = {**self.args["inputs"][0], "role": "ORIGINAL"}
            result = await self.call(session, {**self.args, "inputs": [*self.args["inputs"], twin]})
            self.assertEqual(result["blockers"][0]["code"], "duplicate_role")
            with patch.object(project_stage, "MAX_TOTAL_BYTES", len(self.original) - 1):
                result = await self.call(session)
                self.assertIn("size limit", result["blockers"][0]["message"])
            with patch.object(project_stage, "MAX_PIXELS", 11):
                result = await self.call(session)
                self.assertEqual(result["blockers"][0]["code"], "invalid_image")
        self.assertEqual(list(self.job.iterdir()), [])

    async def test_preflight_all_members_and_use_the_exact_asset_pin(self):
        second = self.project / "Second.png"
        second.write_bytes(self.original)
        self.write_config(assets={"second-id": {"project_path": "Second.png", "sha256": self.pin}})
        mapped = {"role": "second", "asset_id": "second-id", "expected_sha256": self.pin}
        async with self.session() as session:
            args = {**self.args, "inputs": [*self.args["inputs"], mapped]}
            bad_pin = await self.call(session, {**args, "inputs": [{**mapped, "expected_sha256": "0" * 64}]})
            self.assertEqual(bad_pin["blockers"][0]["code"], "asset_pin_mismatch")
            plan = await self.call(session, args)
            second.unlink()
            stale = (await self.call(session, plan["write_arguments"]))["blockers"][0]
            self.assertEqual(stale["code"], "stale_source")
            self.assertEqual((stale["role"], stale["asset_id"], stale["project_path"]), ("second", "second-id", "Second.png"))
            self.assertEqual(list(self.job.iterdir()), [])

    async def test_stale_source_packet_conflict_and_final_byte_verification(self):
        async with self.session() as session:
            plan = await self.call(session)
            write = plan["write_arguments"]
            changed = b"changed project bytes"
            self.source.write_bytes(changed)
            stale = (await self.call(session, write))["blockers"][0]
            self.assertEqual(stale["code"], "stale_source")
            self.assertEqual((stale["role"], stale["project_path"]), ("original", "Source.png"))
            self.assertEqual(stale["actual_sha256"], sha256(changed).hexdigest())
            self.source.write_bytes(self.original)
            wrong_plan = await self.call(session, {**write, "expected_plan_sha256": "0" * 64})
            self.assertEqual(wrong_plan["blockers"][0]["code"], "plan_mismatch")
            self.assertEqual(list(self.job.iterdir()), [])
            rename = artifact_io._rename_new
            staged = self.job / plan["inputs"][0]["job_path"]

            def corrupt_after_publish(*args):
                rename(*args)
                staged.write_bytes(b"corrupt")

            with patch.object(artifact_io, "_rename_new", side_effect=corrupt_after_publish):
                failed_readback = await self.call(session, write)
            self.assertEqual(failed_readback["blockers"][0]["code"], "packet_unverified")
            conflict = await self.call(session, write)
            self.assertEqual(conflict, failed_readback)
            self.assertIn("Inspect the packet", conflict["blockers"][0]["message"])
            self.assertEqual(staged.read_bytes(), b"corrupt")

    async def test_rejects_substituted_roots_and_packet_control_alias(self):
        async with self.session() as session:
            plan = await self.call(session)
            (self.job / "Artifact-Packets").mkdir()
            result = await self.call(session, plan["write_arguments"])
            self.assertEqual(result["blockers"][0]["code"], "packet_unverified")
            self.assertFalse((self.job / "artifact-packets").exists())
            self.project.rename(self.root / "old_project")
            self.project.mkdir()
            self.source.write_bytes(self.original)
            replaced = await self.call(session)
            self.assertEqual(replaced["blockers"][0]["code"], "root_unavailable")
