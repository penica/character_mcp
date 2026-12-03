"""Race reviewed writes and recover interrupted transactions over MCP."""

import argparse
import asyncio
from contextlib import asynccontextmanager
from functools import partial
from hashlib import sha256
import json
import os
import socket
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

import httpx2
import uvicorn

import project_governance as governance
import publish_approved_set as publication
from lifecycle_validation_fixture import provision_lifecycle_fixture
from project_config import ConfigFields
from server import create_server
from validation_server import create_validation_app

if __name__ != "__main__":
    import test_streamable_http
    import test_validation_server

PUBLISH = "publish_approved_set"
GOVERN = "govern_project"
CRASH_EXIT = 71
STRICT_AVAILABLE = "guide_acknowledgment" in ConfigFields.model_fields
ACK_REQUIRED = "GUIDE_ACKNOWLEDGMENT_REQUIRED"


def run_fault_server():
    """Run one disposable replica with a barrier or a process-exit failpoint."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("storage", type=Path)
    parser.add_argument("marker", type=Path)
    parser.add_argument("run_id")
    parser.add_argument("path")
    parser.add_argument("target")
    parser.add_argument("phase", choices=("before", "after"))
    args = parser.parse_args()
    atomic_file, save = publication._atomic_file, governance._save

    def stop():
        if args.phase == "after":
            os._exit(CRASH_EXIT)
        args.marker.touch()
        deadline = time.monotonic() + 10
        while not args.marker.with_suffix(".release").exists():
            if time.monotonic() >= deadline:
                raise TimeoutError("The contender did not release the write barrier")
            time.sleep(0.01)

    def intercept(writer, folder, name, data, *parameters, **options):
        matches = name == args.target
        if matches and args.phase == "before":
            stop()
        writer(folder, name, data, *parameters, **options)
        if matches and args.phase == "after":
            stop()

    publication._atomic_file = partial(intercept, atomic_file)
    governance._save = partial(intercept, save)
    if args.phase == "before":
        # The bootstrap intentionally holds a storage lock. Bind this test-only
        # contender directly to the existing fixture without running a second bootstrap.
        folder = args.storage / args.run_id
        mcp = create_server(folder / "job", project_config=folder / "project.json",
                            environment="validation", lifecycle_validation=True)
        app = mcp.streamable_http_app(streamable_http_path=args.path, json_response=True)
    else:
        app = create_validation_app(args.storage, fixture_mode="lifecycle")
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False, log_level="warning")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


class WriteRecoveryTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.harness = test_validation_server.ValidationServiceTest()
        self.storage = Path(self.enterContext(TemporaryDirectory()))
        self.harness.storage = self.storage
        self.marker = self.storage / ".write-barrier"

    def enable_strict_fixture(self):
        def provision(staging, final, run_id):
            provision_lifecycle_fixture(staging, final, run_id)
            config_path = staging / "project.json"
            config = json.loads(config_path.read_bytes())
            config["guide_acknowledgment"] = {tool: tool for tool in (PUBLISH, GOVERN)}
            config_path.write_text(json.dumps(config))

        self.enterContext(patch("validation_server.provision_lifecycle_fixture", provision))

    async def with_ack(self, call, tool, args, blocker=None):
        before = self.snapshot()
        if blocker is None:
            blocker = await call(tool, args)
        self.assertEqual(blocker.get("code"), ACK_REQUIRED, blocker)
        next_call = blocker["next_call"]
        guide = await call(next_call["name"], next_call["arguments"])
        self.assertTrue(guide["markdown"])
        self.assertEqual(self.snapshot(), before)
        return {**args, "guide_ack": guide["guide_ack"]}

    def transport(self):
        return self.harness.transport(fixture_mode="lifecycle")

    async def session(self, client):
        headers = await self.harness.connect(client, self.path)
        return partial(self.harness.call, client, self.path, headers)

    async def prepare(self, client):
        run, self.path, headers = await self.harness.open_run(client)
        self.folder = self.storage / run["run_id"]
        self.project = self.folder / "project"
        self.job = self.folder / "job"
        call = partial(self.harness.call, client, self.path, headers)
        fixture = await call("get_fixture_manifest")
        self.dataset = fixture["sets"]["turnaround"]
        review = self.dataset["review"]
        self.selector = {key: review[key] for key in ("project_id", "release_root")}
        self.release = self.project / review["release_root"]
        self.control = self.release / publication.CONTROL
        self.active = self.release / publication.CURRENT_MANIFEST

        plan = await call("prepare_approval_set", review)
        sealed = await call("prepare_approval_set", plan["write_arguments"])
        native = sealed["manifest"]["native_overview"]
        approved = {
            "review_manifest_path": sealed["review_manifest_path"],
            "review_manifest_sha256": sealed["review_manifest_sha256"],
            "release_version": review["release_version"],
            "publication_kind": self.dataset["publication_kind"],
            "expected_current_manifest_sha256": self.dataset["prior_manifest"]["sha256"],
            "derived_files": [{"review_path": native["path"], "sha256": native["sha256"],
                               "published_path": self.dataset["expected_native_overview"]["path"],
                               "role": "native overview"}],
        }
        request = {**self.selector, "publication": approved}
        intent = await call("plan_publication_intent", request)
        self.decision = await call("record_project_owner_decision", {
            **request, "publication_intent_sha256": intent["publication_intent_sha256"],
            "request_id": "write-recovery", "attestation": {
                "mode": "caller_attested", "decision": "approve", "scope": "release_and_derivatives",
                "owner": "Synthetic fixture owner", "date": "2026-01-03",
                "instruction": "Approve the exact reviewed disposable lifecycle fixture intent.",
            },
        })
        return await call(PUBLISH, {**self.selector, **approved, "decision_ref": self.decision["decision_ref"]})

    async def registry_plan(self, call, published, index, *, before_sha=None):
        context = await call("get_context")
        ids = {key: context["binding"][key] for key in ("project_id", "job_id")}
        plan = await call(GOVERN, {
            **ids, "expected_before_sha256": before_sha or self.dataset["registry"]["sha256"],
            "operation": {
                "kind": "record_release_transition", "target": self.dataset["registry"]["path"],
                "manifest": {"path": published["manifest_path"], "sha256": published["new_manifest_sha256"]},
                **self.dataset["registry_transitions"][index],
            },
        })
        self.assertEqual(plan["status"], "planned", plan)
        return plan

    @asynccontextmanager
    async def replica(self, target, phase):
        with socket.socket() as reserve:
            reserve.bind(("127.0.0.1", 0))
            port = reserve.getsockname()[1]
        entrypoint = "import runpy; runpy.run_path('tests/test_write_recovery.py', run_name='__main__')"
        command = [sys.executable, "-c", entrypoint, "--port", str(port),
                   str(self.storage), str(self.marker), self.folder.name, self.path, target, phase]
        with subprocess.Popen(command, cwd=Path(__file__).resolve().parents[1]) as process:
            try:
                await test_streamable_http.StreamableHTTPTest().wait_for_listener(process, port)
                yield f"http://127.0.0.1:{port}", process
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()

    async def wait_for_barrier(self):
        async with asyncio.timeout(5):
            while not self.marker.exists():
                await asyncio.sleep(0.01)

    def snapshot(self):
        return {file.relative_to(self.folder): (file.stat().st_ino, digest(file))
                for file in self.folder.rglob("*") if file.is_file()}

    async def rejected(self, call, tool, args, message):
        if tool == PUBLISH:
            result = await call(tool, args, error=True)
            self.assertIn(message, result["content"][0]["text"])
        else:
            result = await call(tool, args)
            self.assertEqual(result["status"], "blocked")
            self.assertIn(message, result["message"])

    async def race(self, contender, tool, plan, conflict, target, conflict_message, *, strict):
        args = plan["write_arguments"]
        competing_args = await self.with_ack(contender, tool, args) if strict else args
        destination, prior_sha = (
            (self.active, plan["previous_manifest_sha256"]) if tool == PUBLISH
            else (self.project / plan["operation"]["target"], plan["before_sha256"])
        )
        self.assertEqual(digest(destination), prior_sha)
        original_inode = destination.stat().st_ino
        async with self.replica(target, "before") as (url, _):
            async with httpx2.AsyncClient(base_url=url, timeout=15) as client:
                writer = await self.session(client)
                winning_args = await self.with_ack(writer, tool, args) if strict else args
                if strict:
                    self.assertNotEqual(winning_args["guide_ack"], competing_args["guide_ack"])
                async with asyncio.TaskGroup() as tasks:
                    winning = tasks.create_task(writer(tool, winning_args))
                    try:
                        await self.wait_for_barrier()
                        self.assertEqual(digest(destination), prior_sha)
                        self.assertEqual(destination.stat().st_ino, original_inode)
                        before = self.snapshot()
                        await self.rejected(contender, tool, competing_args, "holds the project lock")
                        await self.rejected(contender, tool, conflict, "holds the project lock")
                        self.assertEqual(self.snapshot(), before)
                    finally:
                        self.marker.with_suffix(".release").touch()
        self.marker.unlink()
        self.marker.with_suffix(".release").unlink()
        self.assertNotEqual(destination.stat().st_ino, original_inode)
        committed = self.snapshot()
        if strict and tool == GOVERN:
            blocked = await contender(tool, {**conflict, "guide_ack": competing_args["guide_ack"]})
            conflict = await self.with_ack(contender, tool, conflict, blocked)
        await self.rejected(contender, tool, conflict, conflict_message)
        self.assertEqual(await contender(tool, args), winning.result())
        self.assertEqual(self.snapshot(), committed)
        return winning.result()

    async def crash_without_response(self, tool, args, target, *, strict):
        async with self.replica(target, "after") as (url, process):
            async with httpx2.AsyncClient(base_url=url, timeout=15) as client:
                writer = await self.session(client)
                if strict:
                    args = await self.with_ack(writer, tool, args)
                with self.assertRaises((httpx2.RemoteProtocolError, httpx2.ReadError)):
                    await writer(tool, args)
            self.assertEqual(await asyncio.to_thread(process.wait, 5), CRASH_EXIT)

    async def verify_publication(self, read, plan, published):
        self.assertEqual(published["state"], "completed")
        self.assertEqual(published["plan_sha256"], plan["plan_sha256"])
        self.assertEqual(published["verification"], {"active_files": True, "prior_archive": True, "retirement": True})
        intent_path = self.control / f"{plan['plan_sha256']}.intent.json"
        receipt_path = self.project / published["receipt_path"]
        self.assertEqual(set(self.control.iterdir()), {intent_path, receipt_path})
        self.assertEqual(digest(intent_path), plan["plan_sha256"])
        self.assertEqual(published["publication_review_sha256"],
                         self.decision["record"]["publication_intent_sha256"])
        self.assertEqual(digest(self.project / plan["write_arguments"]["review_manifest_path"]),
                         plan["write_arguments"]["review_manifest_sha256"])
        self.assertEqual(digest(receipt_path), published["receipt_sha256"])
        self.assertEqual(json.loads(receipt_path.read_bytes()), {
            key: value for key, value in published.items() if key not in {"receipt_path", "receipt_sha256"}
        })
        decision_file = self.project / self.decision["decision_path"]
        self.assertEqual(list(decision_file.parent.iterdir()), [decision_file])
        self.assertEqual(digest(decision_file), self.decision["decision_ref"]["sha256"])
        self.assertEqual(await read("get_project_owner_decision", {**self.selector, "request_id": "write-recovery"}),
                         self.decision)

        async def inspect(path, pin):
            self.assertEqual(digest(self.project / path), pin)
            return await read("inspect_file", {"root": "project", "path": path, "expected_sha256": pin})

        active = (await inspect(published["manifest_path"], published["new_manifest_sha256"]))["json"]
        self.assertEqual(active, json.loads(intent_path.read_bytes())["manifest"])
        self.assertEqual(active["decision_ref"], self.decision["decision_ref"])
        self.assertEqual(active["status"], "approved_active")
        for member in active["members"]:
            await inspect(f"{active['release_root']}/{member['published_filename']}", member["sha256"])
        for item in active["derived_files"]:
            await inspect(item["published_path"], item["sha256"])
        archive = published["archive"]
        index = self.project / archive["archive_path"] / publication.ARCHIVE_INDEX
        self.assertEqual(list(index.parent.parent.iterdir()), [index.parent])
        self.assertEqual(json.loads(index.read_bytes()), {"plan_sha256": plan["plan_sha256"], **archive})
        self.assertEqual(len(archive["archived_files"]), 9)
        self.assertEqual(archive["archived_manifest_sha256"], self.dataset["prior_manifest"]["sha256"])
        await inspect(archive["archived_manifest_path"], archive["archived_manifest_sha256"])
        for path, entry in archive["archived_files"].items():
            await inspect(entry["archived_path"], entry["sha256"])
            self.assertFalse((self.project / path).exists())

    async def verify_governance(self, read, plan, result, *, pending=None):
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["plan_sha256"], plan["plan_sha256"])
        pin = result["receipt"]
        receipt = self.job / pin["path"]
        expected = {receipt} if pending is None else {receipt, pending}
        self.assertEqual(set(receipt.parent.iterdir()), expected)
        self.assertEqual(digest(receipt), pin["sha256"])
        self.assertEqual(json.loads(receipt.read_bytes()), {
            key: value for key, value in result.items() if key not in {"receipt", "readback"}
        })
        target = result["readback"]
        self.assertEqual(digest(self.project / target["path"]), plan["after_sha256"])
        rows = (await read("inspect_file", {
            "root": target["root"], "path": target["path"], "expected_sha256": target["sha256"],
        }))["json"]
        by_id = {row["asset_id"]: row for row in rows if "asset_id" in row}
        transition = plan["operation"]
        member, previous = transition["member"], transition["previous"]
        self.assertEqual(by_id[member["asset_id"]]["relative_path"], member["artifact"]["path"])
        self.assertEqual(by_id[previous["asset_id"]]["superseded_by"], member["asset_id"])
        self.assertIn({"unrelated": "preserve"}, rows)
        report = await read("validate_project", {**self.dataset["validation"], "persist": False})
        self.assertEqual(report["status"], "pass_with_warnings", report)
        self.assertEqual(sum(f["code"] == "registry_registration_pending" for f in report["findings"]),
                         len(self.dataset["registry_transitions"]) - 1)

    async def test_concurrent_publication_and_governance(self):
        await self.check_concurrent_writes(strict=False)

    @unittest.skipUnless(STRICT_AVAILABLE, "Requires the integrated #107 guide gate")
    async def test_strict_concurrent_publication_and_governance(self):
        self.enable_strict_fixture()
        await self.check_concurrent_writes(strict=True)

    async def check_concurrent_writes(self, *, strict):
        async with self.transport() as client:
            plan = await self.prepare(client)
            contender = await self.session(client)
            published = await self.race(
                contender, PUBLISH, plan, {**plan["write_arguments"], "derived_files": []},
                self.active.name, "conflicts with the supplied write arguments", strict=strict,
            )
            governed = await self.registry_plan(contender, published, 0)
            changed = await self.registry_plan(contender, published, 1)
            result = await self.race(
                contender, GOVERN, governed, changed["write_arguments"],
                Path(self.dataset["registry"]["path"]).name, "target changed", strict=strict,
            )
            read = await self.session(client)
            await self.verify_publication(read, plan, published)
            await self.verify_governance(read, governed, result)

    async def test_restart_after_unfinished_commit_and_lost_response(self):
        await self.check_restart_recovery(strict=False)

    @unittest.skipUnless(STRICT_AVAILABLE, "Requires the integrated #107 guide gate")
    async def test_strict_restart_after_unfinished_commit_and_lost_response(self):
        self.enable_strict_fixture()
        await self.check_restart_recovery(strict=True)

    async def check_restart_recovery(self, *, strict):
        async with self.transport() as client:
            plan = await self.prepare(client)

        args = plan["write_arguments"]
        await self.crash_without_response(PUBLISH, args, self.active.name, strict=strict)
        self.assertEqual(digest(self.active), plan["new_manifest_sha256"])
        self.assertEqual([p.name for p in self.control.iterdir()], [f"{plan['plan_sha256']}.intent.json"])
        committed = self.active.stat().st_ino
        await self.crash_without_response(PUBLISH, args, f"{plan['plan_sha256']}.receipt.json", strict=strict)
        self.assertEqual(self.active.stat().st_ino, committed)

        async with self.transport() as client:
            read = await self.session(client)
            before = self.snapshot()
            published = await read(PUBLISH, args)
            await self.verify_publication(read, plan, published)
            self.assertEqual(self.snapshot(), before)
            governed = await self.registry_plan(read, published, 0)

        args = governed["write_arguments"]
        target = self.project / self.dataset["registry"]["path"]
        await self.crash_without_response(GOVERN, args, target.name, strict=strict)
        self.assertEqual(digest(target), governed["after_sha256"])
        state = self.job / governance.STATE_DIR
        self.assertEqual([p.suffix for p in state.iterdir()], [".pending"])
        committed = target.stat().st_ino
        await self.crash_without_response(GOVERN, args, governed["plan_sha256"] + ".json", strict=strict)
        self.assertEqual(target.stat().st_ino, committed)
        self.assertEqual({p.suffix for p in state.iterdir()}, {".json", ".pending"})
        before = self.snapshot()
        pending = next(state.glob("*.pending"))

        async with self.transport() as client:
            read = await self.session(client)
            result = await read(GOVERN, args)
            # A read-only recovery can retain the journal whose matching receipt already exists.
            retained = pending if pending.exists() else None
            if retained is None:
                del before[pending.relative_to(self.folder)]
            self.assertEqual(self.snapshot(), before)
            await self.verify_governance(read, governed, result, pending=retained)
            self.assertEqual(await read(GOVERN, args), result)
            self.assertEqual(self.snapshot(), before)
            if retained is not None:
                successor = await self.registry_plan(read, published, 1, before_sha=governed["after_sha256"])
                successor_args = successor["write_arguments"]
                if strict:
                    successor_args = await self.with_ack(read, GOVERN, successor_args)
                self.assertEqual((await read(GOVERN, successor_args))["status"], "verified")
                self.assertEqual(digest(target), successor["after_sha256"])
                self.assertFalse(pending.exists())


if __name__ == "__main__":
    run_fault_server()
