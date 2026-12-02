"""Public MCP coverage for project export preflight, receipts and recovery."""

import asyncio
import base64
import json
import unittest
from hashlib import sha256
from io import BytesIO
from threading import Event
from unittest.mock import patch

from mcp.types import ImageContent
from PIL import Image

import project_export
from test_project_stage import ProjectSession


class ProjectExportTest(ProjectSession, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.image = self.job / "Overlay č.png"
        Image.new("RGBA", (900, 600), (6, 12, 24, 127)).save(self.image)
        self.image_bytes = self.image.read_bytes()
        self.image_pin = sha256(self.image_bytes).hexdigest()
        self.report = self.job / "report.json"
        self.report_bytes = b'{"ok": true}\n'
        self.report.write_bytes(self.report_bytes)
        self.report_pin = sha256(self.report_bytes).hexdigest()
        self.destination = "Release/Candidates/A č.png"
        self.report_destination = "QC/Rear view/report.json"
        self.image_row = {
            "role": "candidate", "job_path": self.image.name, "expected_sha256": self.image_pin,
            "destination": self.destination,
        }
        self.report_row = {"role": "report", "job_path": self.report.name, "destination": self.report_destination}
        self.export = {
            "project_id": "character", "job_id": "test-edit", "preview_role": "candidate",
            "outputs": [self.image_row, self.report_row],
        }

    async def call(self, session, args=None):
        response = await session.call_tool("export_job_results", args if args is not None else self.export)
        self.assertFalse(response.is_error, response)
        self.assertNotIn(str(self.root), json.dumps(response.structured_content))
        return response

    async def plan(self, session, args=None):
        response = await self.call(session, args)
        result = response.structured_content
        self.assertEqual(result["status"], "planned", result)
        self.assertFalse(any(isinstance(block, ImageContent) for block in response.content))
        return result

    async def test_receipt_preview_and_discovered_report_pin(self):
        async with self.session() as session:
            self.assertIn("export_job_results", {tool.name for tool in (await session.list_tools()).tools})
            plan = await self.plan(session)
            self.assertEqual(plan["write_arguments"]["outputs"][1]["expected_sha256"], self.report_pin)
            self.assertFalse((self.project / "QC").exists())
            unpinned = await self.call(session, {**self.export, "execution": "write", "expected_plan_sha256": plan["plan_sha256"]})
            self.assertEqual(unpinned.structured_content["status"], "blocked")

            response = await self.call(session, plan["write_arguments"])
            receipt = response.structured_content
            self.assertEqual(receipt["status"], "complete")
            self.assertEqual([row["state"] for row in receipt["outputs"]], ["verified", "verified"])
            self.assertEqual([row["destination_sha256"] for row in receipt["outputs"]], [self.image_pin, self.report_pin])
            self.assertEqual(receipt["preview"], {
                "role": "candidate", "project_path": self.destination, "sha256": self.image_pin,
                "width": 512, "height": 341, "reduced": True,
            })
            images = [item for item in response.content if isinstance(item, ImageContent)]
            self.assertEqual(len(images), 1)
            self.assertEqual(images[0].mime_type, "image/png")
            with Image.open(BytesIO(base64.b64decode(images[0].data))) as thumbnail:
                self.assertEqual(thumbnail.size, (512, 341))
            with Image.open(self.project / receipt["preview"]["project_path"]) as full_size:
                self.assertEqual(full_size.size, (900, 600))
            self.assertEqual((self.project / self.destination).read_bytes(), self.image_bytes)
            self.assertEqual((self.project / self.report_destination).read_bytes(), self.report_bytes)
            self.assertEqual(await self.call(session, plan["write_arguments"]), response)
            self.assertEqual((await self.plan(session))["plan_sha256"], plan["plan_sha256"])
        async with self.session(configured=False) as session:
            self.assertNotIn("export_job_results", {tool.name for tool in (await session.list_tools()).tools})

    async def test_late_conflict_and_stale_sources_precede_any_copy(self):
        async with self.session() as session:
            plan = await self.plan(session)
            target = self.project / self.report_destination
            target.parent.mkdir(parents=True)
            different = b'{"ok": false}\n'
            target.write_bytes(different)
            conflict = (await self.call(session, plan["write_arguments"])).structured_content
            self.assertEqual(conflict["status"], "conflict")
            self.assertEqual(conflict["plan_sha256"], plan["plan_sha256"])
            self.assertEqual([row["state"] for row in conflict["outputs"]], ["missing", "conflict"])
            self.assertEqual(conflict["blockers"][0]["actual_sha256"], sha256(different).hexdigest())
            self.assertEqual(target.read_bytes(), different)
            self.assertFalse((self.project / self.destination).exists())

            target.unlink()
            self.report.write_bytes(different)
            stale = (await self.call(session, plan["write_arguments"])).structured_content
            self.assertEqual(stale["status"], "blocked")
            self.assertEqual(stale["blockers"][0]["job_path"], self.report.name)
            self.assertEqual(stale["blockers"][0]["code"], "stale_source")
            self.assertEqual(stale["blockers"][0]["actual_sha256"], sha256(different).hexdigest())
            self.assertFalse((self.project / self.destination).exists())

    async def test_partial_install_with_verified_first_file_resumes(self):
        async with self.session() as session:
            plan = await self.plan(session)
            install = project_export._atomic_file

            def interrupt(folder, name, data):
                if name == "report.json":
                    raise OSError("fixture interruption")
                install(folder, name, data)

            with patch.object(project_export, "_atomic_file", side_effect=interrupt):
                interrupted = await self.call(session, plan["write_arguments"])
            partial = interrupted.structured_content
            self.assertEqual(partial["status"], "partial")
            self.assertEqual(partial["write_arguments"], plan["write_arguments"])
            self.assertEqual([row["state"] for row in partial["outputs"]], ["verified", "missing"])
            self.assertEqual((self.project / self.destination).read_bytes(), self.image_bytes)
            self.assertFalse((self.project / self.report_destination).exists())
        async with self.session() as session:
            resumed = await self.call(session, partial["write_arguments"])
            self.assertEqual(resumed.structured_content["status"], "complete")
            self.assertEqual(await self.call(session, partial["write_arguments"]), resumed)

    async def test_interruption_after_rename_rechecks_installed_bytes(self):
        async with self.session() as session:
            plan = await self.plan(session)
            install = project_export._atomic_file

            def interrupt(folder, name, data):
                install(folder, name, data)
                raise OSError("fixture interruption after rename")

            with patch.object(project_export, "_atomic_file", side_effect=interrupt):
                partial = (await self.call(session, plan["write_arguments"])).structured_content
            self.assertEqual(partial["status"], "partial")
            self.assertEqual([row["state"] for row in partial["outputs"]], ["present_unverified", "missing"])
            self.assertEqual((await self.call(session, partial["write_arguments"])).structured_content["status"], "complete")

    async def test_concurrent_competing_destination_is_locked_then_conflicts(self):
        other = self.job / "different.png"
        Image.new("RGB", (4, 3), "orange").save(other)
        alternate = {**self.image_row, "job_path": other.name, "expected_sha256": sha256(other.read_bytes()).hexdigest()}
        async with self.session() as session:
            first = (await self.plan(session))["write_arguments"]
            second = (await self.plan(session, {**self.export, "outputs": [alternate]}))["write_arguments"]
            entered, release = Event(), Event()
            install = project_export._atomic_file

            def pause(folder, name, data):
                entered.set()
                if not release.wait(5):
                    raise OSError("test never released install")
                install(folder, name, data)

            with patch.object(project_export, "_atomic_file", side_effect=pause):
                pending = asyncio.create_task(self.call(session, first))
                try:
                    while not entered.is_set() and not pending.done():
                        await asyncio.sleep(0.01)
                    busy = (await self.call(session, second)).structured_content
                finally:
                    release.set()
                winner = (await pending).structured_content
            self.assertEqual(busy["blockers"][0]["code"], "project_busy")
            self.assertEqual(winner["status"], "complete")
            conflict = (await self.call(session, second)).structured_content
            self.assertEqual(conflict["status"], "conflict")
            self.assertEqual(conflict["blockers"][0]["actual_sha256"], self.image_pin)

    async def test_foreign_binding_protected_paths_aliases_and_links(self):
        self.write_config(qc_dirs=["QC", "Approved", "Archive"])
        (self.project / "QC").mkdir()
        (self.project / "QC" / "Café").mkdir()
        (self.project / "QC" / "link").symlink_to(self.job, target_is_directory=True)
        async with self.session() as session:
            with patch.object(project_export, "_prepare_request", side_effect=AssertionError("Resolved foreign job")):
                foreign = (await self.call(session, {**self.export, "job_id": "foreign"})).structured_content
            self.assertEqual(foreign["blockers"][0]["code"], "binding_mismatch")
            for destination in (
                "Approved/sub/evidence.json", "Archive/sub/evidence.json", "QC/_For_Approval/report.json",
                "QC/nested/SET_MANIFEST.json", "QC/Review_manifest.json/report.json",
                "QC/nested/2026-03-01-12-00/report.json", "QC/Cafe\u0301/report.json", "QC/link/report.json",
                "Release/Candidates/report.json",
            ):
                with self.subTest(destination=destination):
                    response = await self.call(session, {
                        **self.export, "outputs": [self.image_row, {**self.report_row, "destination": destination}],
                    })
                    self.assertEqual(response.structured_content["status"], "blocked")
            conflicting_dirs = [
                {**self.report_row, "destination": "QC/Absent/a.json"},
                {**self.report_row, "role": "extra", "destination": "QC/absent/b.json"},
            ]
            response = await self.call(session, {**self.export, "outputs": [self.image_row, *conflicting_dirs]})
            self.assertEqual(response.structured_content["status"], "blocked")
        self.assertFalse((self.project / self.destination).exists())

    async def test_markdown_opt_in_and_format_validation(self):
        markdown = self.job / "notes.md"
        markdown.write_text("# Fixture\n", encoding="utf-8")
        args = {
            **self.export, "preview_role": None,
            "outputs": [{"role": "notes", "job_path": markdown.name, "destination": "QC/notes.md"}],
        }
        async with self.session() as session:
            self.assertEqual((await self.call(session, args)).structured_content["status"], "blocked")
            opted_in = {**args, "allow_markdown": True}
            self.assertEqual((await self.call(session, opted_in)).structured_content["status"], "blocked")
        self.write_config(allow_markdown=True)
        async with self.session() as session:
            self.assertEqual((await self.call(session, args)).structured_content["status"], "blocked")
            plan = await self.plan(session, opted_in)
            self.assertEqual((await self.call(session, plan["write_arguments"])).structured_content["status"], "complete")
            self.report.write_bytes(b"not JSON")
            invalid = (await self.call(session)).structured_content
            self.assertEqual(invalid["blockers"][0]["code"], "invalid_format")
            self.assertFalse((self.project / self.destination).exists())

    async def test_roles_are_scoped_to_candidate_or_qc(self):
        async with self.session() as session:
            for role, destination in (
                ("candidate", "QC/candidate.png"),
                ("comparison", self.destination),
                ("Candidate", "QC/candidate.png"),
            ):
                with self.subTest(role=role, destination=destination):
                    response = await self.call(session, {
                        **self.export, "preview_role": None,
                        "outputs": [{**self.image_row, "role": role, "destination": destination}],
                    })
                    self.assertEqual(response.structured_content["status"], "blocked")
            response = await self.call(session, {
                **self.export, "preview_role": None,
                "outputs": [{**self.report_row, "role": "candidate"}],
            })
            self.assertEqual(response.structured_content["status"], "blocked")
            await self.plan(session, {
                **self.export, "preview_role": None,
                "outputs": [{**self.image_row, "role": "overlay", "destination": "QC/overlay.png"}],
            })
