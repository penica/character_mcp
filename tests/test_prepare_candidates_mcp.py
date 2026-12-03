"""Exercise candidate preparation through native Streamable HTTP on disposable roots."""

import asyncio
from contextlib import asynccontextmanager, suppress
from datetime import datetime
from hashlib import sha256
import json
from itertools import count
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from mcp.server.mcpserver import MCPServer
import httpx2

import prepare_candidates as tool
from project_config import load_project_config
from project_export import project_directory_lock
from server import create_server


class CandidateMCPTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.release = self.root / "Release"
        self.release.mkdir()
        self.sources = {
            "front_v1.1-r02.png": b"approved front",
            "mesh_v1.1.glb": b"approved mesh",
        }
        for name, data in self.sources.items():
            (self.release / name).write_bytes(data)
        self.manifest = self.release / tool.MANIFEST
        self.manifest.write_text(
            json.dumps(
                {
                    "release_version": "v1.1",
                    "status": "approved_active",
                    "members": [
                        {"published_filename": name, "sha256": sha256(data).hexdigest()}
                        for name, data in self.sources.items()
                    ],
                }
            )
        )
        self.manifest_bytes = self.manifest.read_bytes()
        self.work = self.release / "Candidates"
        self.message_ids = count(1)
        self.request = {
            "release_root": "Release",
            "mappings": {"front_v1.1-r02.png": "front_v.1.2-r02.png"},
        }

    @staticmethod
    async def poll_thread_callbacks():
        # The in-process HTTP transport has no network I/O to wake the event loop
        # on runners that restrict cross-thread wakeups.
        while True:
            await asyncio.sleep(0.02)

    @asynccontextmanager
    async def session(self, server=None):
        if server is None:
            server = MCPServer("Candidate fixture")
            tool.register_prepare_candidates(server, self.root)
        app = server.streamable_http_app(json_response=True, stateless_http=False)
        async with (
            asyncio.timeout(10),
            app.router.lifespan_context(app),
            httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=app),
                base_url="http://127.0.0.1:8876",
                headers={"Accept": "application/json, text/event-stream"},
            ) as client,
        ):
            version = "2025-11-25"
            info = await self.rpc(
                client,
                "initialize",
                {
                    "protocolVersion": version,
                    "capabilities": {},
                    "clientInfo": {"name": "fixture", "version": "1"},
                },
            )
            client.headers["MCP-Protocol-Version"] = info["protocolVersion"]
            response = await client.post(
                "/mcp",
                json={
                    "jsonrpc": "2.0",
                    "method": "notifications/initialized",
                },
            )
            self.assertEqual(response.status_code, 202)
            callbacks = asyncio.create_task(self.poll_thread_callbacks())
            try:
                yield client
            finally:
                callbacks.cancel()
                with suppress(asyncio.CancelledError):
                    await callbacks
                await client.delete("/mcp")

    async def rpc(self, client, method, params=None):
        response = await client.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "id": next(self.message_ids),
                "method": method,
                "params": params or {},
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        if method == "initialize":
            client.headers["Mcp-Session-Id"] = response.headers["Mcp-Session-Id"]
        message = response.json()
        self.assertIn("result", message, message)
        return message["result"]

    async def call(self, session, arguments, error=None):
        response = await self.rpc(
            session,
            "tools/call",
            {
                "name": "prepare_candidates",
                "arguments": arguments,
            },
        )
        if error is not None:
            self.assertTrue(response.get("isError"), response)
            self.assertIn(error, response["content"][0]["text"])
            self.assertNotIn(str(self.root), response["content"][0]["text"])
            return
        self.assertFalse(response.get("isError"), response)
        self.assertIn("structuredContent", response, response)
        return response["structuredContent"]

    async def test_result_schema_and_binding_mismatch_channels(self):
        async with self.session() as session:
            inventory = await self.rpc(session, "tools/list")
            schema = next(row["outputSchema"] for row in inventory["tools"] if row["name"] == "prepare_candidates")
            self.assertEqual(schema["type"], "object")
            self.assertEqual(schema["required"], ["status"])
            self.assertEqual(
                schema["properties"]["status"]["enum"], ["planned", "resume_required", "completed", "blocked"],
            )
            self.assertEqual(schema["properties"]["seeds"]["type"], "array")
            self.assertEqual(schema["properties"]["verified_manifest"]["type"], "boolean")
            response = await self.rpc(session, "tools/call", {
                "name": "prepare_candidates",
                "arguments": {"release_root": "unused", "project_id": "wrong-project"},
            })
            self.assertTrue(response["isError"])
            result = response["structuredContent"]
            self.assertEqual(result["status"], "blocked")
            blocker, = result["blockers"]
            self.assertEqual(blocker["code"], "binding_mismatch")
            self.assertEqual(blocker["next_call"], {"name": "get_context", "arguments": {}})
            self.assertEqual(response["content"], [{"type": "text", "text": blocker["message"]}])

    def previous(self):
        self.work.mkdir(parents=True)
        for name in ("old.png", "old.png.xmp", "._old.png", "notes.md"):
            (self.work / name).write_bytes(name.encode())

    def assert_sources_preserved(self):
        self.assertEqual(self.manifest.read_bytes(), self.manifest_bytes)
        for name, data in self.sources.items():
            self.assertEqual((self.release / name).read_bytes(), data)

    def project_fixture(self):
        project = self.root / "project"
        job = self.root / "job"
        job.mkdir()
        release_name = "Prop Sets/Travel Kit"
        work_name = "Working Sets/Travel Kit"
        release, work = project / release_name, project / work_name
        release.mkdir(parents=True)
        work.mkdir(parents=True)
        self.release, self.work = release, work
        self.sources = {
            "Case v1.1.glb": b"approved case",
            "Strap v.1.1.obj": b"approved strap",
            "Latch master.glb": b"approved latch",
        }
        for name, data in self.sources.items():
            (release / name).write_bytes(data)
        self.manifest = release / tool.MANIFEST
        self.manifest_bytes = tool.json_bytes({
            "release_version": "v1.1", "status": "approved_active",
            "members": [
                {"published_filename": name, "sha256": sha256(data).hexdigest()}
                for name, data in self.sources.items()
            ],
        })
        self.manifest.write_bytes(self.manifest_bytes)
        for name in ("Old Case.glb", "Old Case.glb.json", "._Old Case.glb", "notes.md"):
            (work / name).write_bytes(name.encode())
        config_path = self.root / "project.json"
        fields = {
            "project_id": "sample-project", "job_id": "revision",
            "project_root": str(project),
            "revision_roots": [release_name], "qc_dirs": [],
            "candidate_dirs": [work_name],
        }
        config_path.write_text(json.dumps(fields))
        request = {
            "project_id": fields["project_id"], "release_root": release_name,
            "candidates_root": work_name,
            "mappings": {"Latch master.glb": "Latch v.1.2.glb"},
            "archive_names": ["Old Case.glb"],
        }
        return project, job, config_path, fields, request

    async def test_project_rollover_collisions_and_interrupted_recovery(self):
        project, job, config_path, _, request = self.project_fixture()
        config = load_project_config(config_path, job)
        server = create_server(job, project_config=config_path)
        copy_verified = tool.copy_verified
        zone = ZoneInfo(tool.ZONE)

        def interrupt(src, dst, digest, size):
            if dst.name == "Old Case.glb.json":
                raise OSError("fixture interruption")
            copy_verified(src, dst, digest, size)

        with patch.object(tool, "datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime(2026, 12, 3, 12, 59, tzinfo=zone)
            async with self.session(server) as session:
                tools = (await self.rpc(session, "tools/list"))["tools"]
                self.assertEqual(sum(row["name"] == "prepare_candidates" for row in tools), 1)
                self.assertIn("export_job_results", {row["name"] for row in tools})
                before = set(project.rglob("*"))
                plan = await self.call(session, request)
                self.assertEqual(set(project.rglob("*")), before)
                self.assertEqual(plan["archive_timestamp"], "2026-12-03-12-59")
                self.assertEqual(plan["project_id"], request["project_id"])
                self.assertEqual((plan["archive_count"], plan["seed_count"]), (3, 3))
                write = plan["write_arguments"]
                self.assertEqual(write["project_id"], request["project_id"])
                self.assertEqual(write["candidates_path"], request["candidates_root"])
                self.assertNotIn(str(project), json.dumps(plan))
                self.assertNotIn("project_scope", write)
                clock.now.return_value = datetime(2026, 12, 3, 13, 0, tzinfo=zone)
                reviewed_folder = project / plan["archive_path"]
                reviewed_folder.mkdir(parents=True)
                await self.call(session, write, "archive timestamp already exists")
                reviewed_folder.rmdir()
                seed = self.work / "Case v.1.2.glb"
                seed.write_bytes(b"later operator edit")
                await self.call(session, write, "seed destination already exists")
                self.assertEqual(seed.read_bytes(), b"later operator edit")
                seed.unlink()
                with config.project_root.open() as fd, project_directory_lock(fd):
                    await self.call(session, write, "holds the project lock")
                with tool.apply_lock(self.work):
                    await self.call(session, write, "cannot acquire candidate apply lock")
                with patch.object(tool, "copy_verified", side_effect=interrupt):
                    await self.call(session, write, "Retry the same reviewed write")
                self.assertTrue((reviewed_folder / "Old Case.glb").exists())
                retry = await self.call(session, write)
                self.assertEqual(retry["status"], "resume_required")
        resume = retry["write_arguments"]
        self.assertEqual(resume, {**write, "action": "resume"})
        async with self.session(create_server(job, project_config=config_path)) as session:
            completed = await self.call(session, resume)
            self.assertEqual(await self.call(session, write), completed)
        self.assertEqual(completed["project_id"], request["project_id"])
        self.assertEqual(completed["archive_timestamp"], "2026-12-03-12-59")
        self.assertEqual(completed["verification"], "verified")
        self.assertEqual(completed["release_manifest_sha256"], sha256(self.manifest_bytes).hexdigest())
        self.assertEqual(
            {Path(row["seed_path"]).name for row in completed["seeds"]},
            {"Case v.1.2.glb", "Strap v.1.2.obj", "Latch v.1.2.glb"},
        )
        for row in completed["seeds"]:
            self.assertEqual(sha256((project / row["seed_path"]).read_bytes()).hexdigest(), row["sha256"])
        for row in completed["files"]:
            self.assertEqual(sha256((project / row["archived_path"]).read_bytes()).hexdigest(), row["source_sha256"])
            self.assertFalse((project / row["source_path"]).exists())
        self.assertEqual((self.work / "notes.md").read_bytes(), b"notes.md")
        self.assertEqual(list(job.iterdir()), [])
        self.assert_sources_preserved()

    async def test_project_policy_and_plan_scope(self):
        project, job, config_path, fields, request = self.project_fixture()
        default = f"{request['release_root']}/Candidates"
        implicit = {key: value for key, value in request.items() if key != "candidates_root"}
        implicit.pop("archive_names")
        before = set(project.rglob("*"))
        async with self.session(create_server()) as session:
            tools = (await self.rpc(session, "tools/list"))["tools"]
            self.assertEqual({row["name"] for row in tools}, {"get_context", "get_tool_guide"})
        async with self.session(create_server(job)) as session:
            await self.call(session, request, "requires an operator project configuration")
        async with self.session(create_server(job, project_config=config_path)) as session:
            for overrides, error in (
                ({"project_id": "another", "release_root": "../escape"}, "project_id assigned"),
                ({"release_root": "prop Sets/Travel Kit"}, "revision_roots"),
                ({"release_root": "../escape"}, "revision_roots"),
                ({"candidates_root": "Working Sets/travel kit"}, "candidate_dirs"),
                ({"candidates_root": "/tmp"}, "candidate_dirs"),
                ({"candidates_path": default}, "only one"),
                ({"project_id": None}, "Supply project_id"),
            ):
                await self.call(session, {**request, **overrides}, error)
            await self.call(session, implicit, "candidate_dirs")
            plan = await self.call(session, request)
        self.assertEqual(set(project.rglob("*")), before)

        fields["candidate_dirs"].append(default)
        config_path.write_text(json.dumps(fields))
        copytree(project, job, dirs_exist_ok=True)
        write = plan["write_arguments"]
        async with self.session(create_server(job, project_config=config_path)) as session:
            default_plan = await self.call(session, implicit)
            self.assertEqual(default_plan["candidates_path"], default)
            await self.call(session, {**write, "project_id": None}, "reviewed plan is stale")
            self.assertEqual((await self.call(session, default_plan["write_arguments"]))["verification"], "verified")
            legacy = await self.call(session, {**implicit, "project_id": None})
            self.assertNotIn("project_id", legacy)
        self.assertFalse((job / request["candidates_root"] / "Archive").exists())

        alternate = self.root / "alternate"
        copytree(project, alternate)
        config_path.write_text(json.dumps({**fields, "project_root": str(alternate)}))
        async with self.session(create_server(job, project_config=config_path)) as session:
            await self.call(session, write, "reviewed plan is stale")
        config_path.write_text(json.dumps({**fields, "project_id": "another"}))
        async with self.session(create_server(job, project_config=config_path)) as session:
            await self.call(session, {**write, "project_id": "another"}, "reviewed plan is stale")
        self.assertFalse((self.work / "Archive").exists())
        self.assertFalse((alternate / request["candidates_root"] / "Archive").exists())

        config_path.write_text(json.dumps(fields))
        server = create_server(job, project_config=config_path)
        self.work.rename(self.work.with_name("Moved"))
        self.work.symlink_to(job, target_is_directory=True)
        async with self.session(server) as session:
            await self.call(session, write, "non-symlink directory")
        self.assert_sources_preserved()

    async def test_plan_write_rollover_and_restart_with_later_drift(self):
        self.previous()
        zone = ZoneInfo(tool.ZONE)
        with patch.object(tool, "datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime(2026, 12, 3, 0, 59, tzinfo=zone)
            async with self.session() as session:
                self.assertEqual(
                    [
                        entry["name"]
                        for entry in (await self.rpc(session, "tools/list"))["tools"]
                    ],
                    ["prepare_candidates"],
                )
                before = set(self.root.rglob("*"))
                plan = await self.call(session, self.request)
                self.assertEqual(set(self.root.rglob("*")), before)
                self.assertEqual(plan["status"], "planned")
                self.assertEqual(plan["archive_timestamp"], "2026-12-03-00-59")
                self.assertEqual((plan["archive_count"], plan["seed_count"]), (3, 2))
                self.assertEqual(plan["candidates_path"], "Release/Candidates")
                self.assertNotIn(str(self.root), json.dumps(plan))
                self.assertEqual(plan, await self.call(session, self.request))
                clock.now.return_value = datetime(2026, 12, 3, 1, 0, tzinfo=zone)
                write = plan["write_arguments"]
                result = await self.call(session, write)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["verification"], "verified")
        self.assertEqual(result["archive_timestamp"], plan["archive_timestamp"])
        self.assertEqual(result["plan_sha256"], plan["plan_sha256"])
        self.assertEqual(result["verified_archive_count"], 3)
        self.assertEqual(result["verified_seed_count"], 2)
        index = self.root / result["archive_index_path"]
        self.assertEqual(
            sha256(index.read_bytes()).hexdigest(), result["archive_index_sha256"]
        )
        self.assertEqual(
            json.loads((index.parent / tool.COMPLETE).read_text()),
            {
                "archive_index_sha256": result["archive_index_sha256"],
            },
        )
        for row in result["files"]:
            self.assertFalse((self.root / row["source_path"]).exists())
            self.assertEqual(
                (self.root / row["archived_path"]).read_bytes(),
                row["filename"].encode(),
            )
        for row in result["seeds"]:
            self.assertEqual(
                (self.root / row["seed_path"]).read_bytes(),
                self.sources[row["published_filename"]],
            )
        self.assertEqual((self.work / "notes.md").read_bytes(), b"notes.md")
        self.assert_sources_preserved()
        async with self.session() as session:
            self.assertEqual(await self.call(session, write), result)
            changed = self.work / "front_v.1.2-r02.png"
            changed.write_bytes(b"later operator edit")
            drift = await self.call(session, write)
            self.assertEqual(drift["verification"], "completed_with_drift")
            self.assertEqual(
                drift["drift_paths"], ["Release/Candidates/front_v.1.2-r02.png"]
            )
            self.assertEqual(drift["verified_seed_count"], 1)
            self.assertEqual(changed.read_bytes(), b"later operator edit")
            await self.call(
                session,
                {**write, "no_archive": True},
                "does not match the reviewed batch",
            )
            (index.parent / tool.COMPLETE).unlink()
            await self.call(
                session, write, "archive index has neither a completion marker"
            )
        self.assertEqual(list((self.work / "Archive").iterdir()), [index.parent])
        self.assert_sources_preserved()

    async def test_separate_working_root_collisions_and_invalid_paths(self):
        self.work = self.root / "Working"
        self.previous()
        request = {**self.request, "candidates_path": "Working", "no_archive": True}
        async with self.session() as session:
            plan = await self.call(session, request)
            self.assertFalse((self.work / tool.LOCK).exists())
            self.assertEqual(plan["archive_count"], 0)
            for path in ("/tmp", "../Working", "Release/../Working"):
                await self.call(
                    session, {**request, "candidates_path": path}, "project-relative"
                )
            await self.call(
                session, {**request, "candidates_path": "."}, "cannot equal or contain"
            )
            link = self.root / "Linked"
            link.symlink_to(self.work)
            await self.call(
                session,
                {**request, "candidates_path": link.name},
                "non-symlink directory",
            )
            await self.call(
                session, {**request, "candidates_path": "working"}, "path alias"
            )
            (self.root / "Café").mkdir()
            await self.call(
                session, {**request, "candidates_path": "Cafe\u0301"}, "path alias"
            )
            historic = self.release / "Approved" / "v1.1"
            historic.mkdir(parents=True)
            (historic / tool.MANIFEST).write_bytes(self.manifest_bytes)
            for basename, data in self.sources.items():
                (historic / basename).write_bytes(data)
            await self.call(
                session,
                {**request, "release_root": "Release/Approved/v1.1"},
                "protected",
            )
            await self.call(
                session, {**request, "archive_names": ["old.png"]}, "choose only one"
            )
            source = self.release / "mesh_v1.1.glb"
            source.write_bytes(b"bad")
            await self.call(
                session, plan["write_arguments"], "SHA-256 or size mismatch"
            )
            source.write_bytes(self.sources[source.name])
            seed = self.work / "mesh_v.1.2.glb"
            seed.write_bytes(self.sources[source.name])
            await self.call(
                session, plan["write_arguments"], "seed destination already exists"
            )
            seed.unlink()
            reviewed_folder = self.root / plan["archive_path"]
            reviewed_folder.mkdir(parents=True)
            await self.call(
                session, plan["write_arguments"], "archive timestamp already exists"
            )
            reviewed_folder.rmdir()
            result = await self.call(session, plan["write_arguments"])
            self.assertEqual(result["verification"], "verified")
            self.assertEqual(seed.read_bytes(), source.read_bytes())
            self.assertEqual((self.work / "old.png").read_bytes(), b"old.png")
        self.assert_sources_preserved()

    async def test_reject_escaping_completed_receipt(self):
        async with self.session() as session:
            plan = await self.call(session, self.request)
            self.assertFalse(self.work.exists())
            write = plan["write_arguments"]
            result = await self.call(session, write)
            self.assertEqual(result["verified_seed_count"], 2)
            index = self.root / result["archive_index_path"]
            content = json.loads(index.read_bytes())
            content["seeds"][0]["seed_path"] = "../../../outside.png"
            forged = tool.json_bytes(content)
            index.write_bytes(forged)
            (index.parent / tool.COMPLETE).write_bytes(
                tool.json_bytes(
                    {
                        "archive_index_sha256": sha256(forged).hexdigest(),
                    }
                )
            )
            await self.call(
                session,
                {
                    **write,
                    "expected_plan_sha256": tool.reviewed_digest(content),
                },
                "invalid or escaping seed row",
            )
        self.assert_sources_preserved()

    async def test_stale_selection_and_competing_writes(self):
        self.previous()
        entered = Event()
        release_gate = Event()
        copy_verified = tool.copy_verified

        def pause(src, dst, digest, size):
            if not entered.is_set():
                entered.set()
                if not release_gate.wait(5):
                    raise OSError("fixture copy timed out")
            copy_verified(src, dst, digest, size)

        async with self.session() as session:
            plan = await self.call(session, self.request)
            write = plan["write_arguments"]
            old = self.work / "old.png"
            old.write_bytes(b"changed")
            await self.call(session, write, "reviewed plan is stale")
            self.assertFalse((self.work / "Archive").exists())
            old.write_bytes(b"old.png")
            with patch.object(tool, "copy_verified", side_effect=pause):
                first = asyncio.create_task(self.call(session, write))
                try:
                    async with asyncio.timeout(5):
                        while not entered.is_set():
                            await asyncio.sleep(0.02)
                    await self.call(
                        session, write, "cannot acquire candidate apply lock"
                    )
                finally:
                    release_gate.set()
                    result = await first
            self.assertEqual(result["status"], "completed")
            self.assertEqual(await self.call(session, write), result)
        self.assert_sources_preserved()

    async def test_recovery_after_archive_copy_during_seed_and_after_marker(self):
        self.previous()
        copy_verified = tool.copy_verified
        publish_json = tool.publish_json

        def stop_before(basename):
            def copy(src, dst, digest, size):
                if dst.name == basename:
                    raise OSError("fixture interruption")
                copy_verified(src, dst, digest, size)

            return copy

        def stop_after_marker(path, value):
            result = publish_json(path, value)
            if path.name == tool.COMPLETE:
                raise OSError("lost completion response")
            return result

        async with self.session() as session:
            plan = await self.call(session, self.request)
            write = plan["write_arguments"]
            index = self.root / plan["archive_index_path"]
            active = index.parent.parent / tool.ACTIVE
            with patch.object(
                tool, "copy_verified", side_effect=stop_before("old.png.xmp")
            ):
                await self.call(session, write, "Retry the same reviewed write")
            self.assertTrue((index.parent / "old.png").exists())
            self.assertTrue((self.work / "old.png").exists())
            self.assertFalse((index.parent / tool.COMPLETE).exists())
        async with self.session() as session:
            retry = await self.call(session, write)
            self.assertEqual(retry["status"], "resume_required")
            self.assertEqual(retry["plan_sha256"], plan["plan_sha256"])
            resume = retry["write_arguments"]
            self.assertEqual(resume["action"], "resume")
            await self.call(
                session,
                {**resume, "expected_plan_sha256": "0" * 64},
                "different identity",
            )
            original_index = index.read_bytes()
            index.unlink()
            index.write_bytes(b"corrupt")
            await self.call(session, resume, "SHA-256 or size mismatch")
            self.assertTrue((self.work / "old.png").exists())
            index.write_bytes(original_index)
            with patch.object(
                tool, "copy_verified", side_effect=stop_before("mesh_v.1.2.glb")
            ):
                await self.call(session, resume, "Retry the same reviewed write")
            self.assertFalse((self.work / "old.png").exists())
            first_seed = self.work / "front_v.1.2-r02.png"
            first_seed.write_bytes(b"corrupt seed")
            await self.call(session, resume, "SHA-256 or size mismatch")
            first_seed.write_bytes(self.sources["front_v1.1-r02.png"])
            with patch.object(tool, "publish_json", side_effect=stop_after_marker):
                await self.call(session, resume, "Retry the same reviewed write")
            self.assertTrue(active.exists())
            self.assertTrue((index.parent / tool.COMPLETE).exists())
            self.assertEqual(
                await self.call(session, {**resume, "execution": "plan"}),
                await self.call(session, resume),
            )
            self.assertFalse(active.exists())
            self.assertEqual(
                (self.work / "mesh_v.1.2.glb").read_bytes(), b"approved mesh"
            )
        self.assert_sources_preserved()
