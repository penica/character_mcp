import asyncio
import fcntl
import json
import os
import unittest
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver import MCPServer
from PIL import Image, ImageCms, PngImagePlugin

from approval_set import register_prepare_approval_set
from native_overview import verify_native_overview


class ApprovalSetTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.working = self.root / "release" / "Candidates"
        self.working.mkdir(parents=True)
        self.mcp = MCPServer("Approval set tests")
        register_prepare_approval_set(self.mcp, self.root)
        self.selection = [
            self.candidate("front", "v2.0-r02"),
            self.candidate("side", "v2.0-r04", color="blue"),
        ]
        self.candidate("front", "v2.0-r03", color="green")

    def candidate(self, member_id, revision, color="red"):
        path = self.working / f"{member_id}_{revision}.png"
        Image.new("RGB", (20, 10), color).save(path)
        return self.member(member_id, revision, path, "png")

    def member(self, member_id, revision, path, extension, **values):
        return {
            "member_id": member_id,
            "source_path": path.relative_to(self.root).as_posix(),
            "source_revision": revision,
            "sha256": sha256(path.read_bytes()).hexdigest(),
            "published_filename": f"{member_id}_v.2.0.{extension}",
            **values,
        }

    def invoke(self, **overrides):
        async def run_inline(callback):
            return callback()

        async def call():
            with patch("anyio.to_thread.run_sync", side_effect=run_inline):
                return await self.mcp.call_tool("prepare_approval_set", {
                    "release_root": "release",
                    "release_version": "v2.0",
                    "expected_member_ids": ["side", "front"],
                    "selection": self.selection,
                    **overrides,
                })

        return asyncio.run(call())

    def success(self, **arguments):
        reply = self.invoke(**arguments)
        self.assertFalse(reply.is_error, reply.content)
        return reply.structured_content

    def failure(self, message, **arguments):
        with self.assertRaises(ToolError) as raised:
            self.invoke(**arguments)
        self.assertIn(message, str(raised.exception))

    def test_native_overview_rejects_bad_selection_and_pins(self):
        for ids in ([], ["front", "front"], ["outside"]):
            self.failure("unique selected member IDs", native_overview_member_ids=ids)
        ordered = ["side", "front"]
        missing = [dict(row) for row in self.selection]
        del missing[1]["sha256"]
        self.failure("sha256", native_overview_member_ids=ordered, selection=missing)
        plan = self.success(native_overview_member_ids=ordered)
        self.failure("plan changed", **{**plan["write_arguments"], "native_overview_member_ids": ordered[::-1]})
        source = self.root / self.selection[0]["source_path"]
        original = source.read_bytes()
        source.write_bytes(b"tampered candidate")
        self.failure("SHA-256 mismatch", **plan["write_arguments"])
        source.write_bytes(original)
        sealed = self.success(**plan["write_arguments"])
        reviewed_copy = self.root / sealed["packet_path"] / "members" / source.name
        reviewed_copy.unlink()
        self.failure("packet conflicts", **plan["write_arguments"])

    def test_native_overview_rejects_incompatible_panels_and_size_limit(self):
        side = self.selection[1]
        path = self.root / side["source_path"]
        profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        cases = [
            ("RGBA", (20, 10), {}, "equal canvas, mode and color declarations"),
            ("RGB", (20, 11), {}, "equal canvas, mode and color declarations"),
            ("RGB", (20, 10), {"icc_profile": profile}, "equal canvas, mode and color declarations"),
            ("RGB", (20, 10), {"transparency": (0, 0, 0)}, "without color keys"),
            ("P", (20, 10), {}, "requires 8-bit RGB or RGBA"),
        ]
        for mode, size, metadata, message in cases:
            with self.subTest(mode=mode, size=size, metadata=metadata.keys()):
                Image.new(mode, size).save(path, **metadata)
                side["sha256"] = sha256(path.read_bytes()).hexdigest()
                self.failure(message, native_overview_member_ids=["front", "side"])

        with patch("native_overview.MAX_STRIP_PIXELS", 199):
            self.failure("decoded pixel limit", native_overview_member_ids=["front"])

    def test_native_overview_preserves_color_declarations_and_verifies_pixels(self):
        metadata = PngImagePlugin.PngInfo()
        metadata.add(b"sRGB", b"\x00")
        metadata.add(b"gAMA", (45455).to_bytes(4, "big"))
        row = self.selection[0]
        source = self.root / row["source_path"]
        Image.new("RGB", (20, 10), (12, 34, 56)).save(source, pnginfo=metadata)
        data = source.read_bytes()
        row["sha256"] = sha256(data).hexdigest()
        plan = self.success(native_overview_member_ids=["front"])
        evidence = plan["manifest"]["native_overview"]
        self.assertEqual(evidence["color"]["srgb_intent"], 0)
        self.assertEqual(evidence["color"]["gamma"], 0.45455)

        output = BytesIO()
        Image.new("RGB", (20, 10), (12, 34, 57)).save(output, format="PNG", pnginfo=metadata)
        with self.assertRaisesRegex(ValueError, "pixel mismatch for 'front'"):
            verify_native_overview(output.getvalue(), [(plan["manifest"]["members"][0], data)])

    def test_explicit_mixed_revisions_and_subset_overview(self):
        panels = [{"member_id": "side", "label": "Side • r04"}]
        before = list(self.root.rglob("*"))
        plan = self.success(overview=panels)
        self.assertEqual(list(self.root.rglob("*")), before)
        self.assertEqual(plan, self.success(overview=panels, expected_member_ids=["front", "side"]))
        self.assertNotEqual(plan["selection_id"], self.success()["selection_id"])
        self.assertNotEqual(
            plan["selection_id"],
            self.success(overview=panels, selection=list(reversed(self.selection)))["selection_id"],
        )

        result = self.success(**plan["write_arguments"])
        self.assertEqual(result["state"], "completed")
        packet = self.root / result["packet_path"]
        self.assertEqual(
            packet,
            self.working / "_For_Approval" / "v2.0" / result["selection_id"],
        )
        manifest_bytes = (self.root / result["review_manifest_path"]).read_bytes()
        self.assertEqual(sha256(manifest_bytes).hexdigest(), result["review_manifest_sha256"])
        manifest = json.loads(manifest_bytes)
        self.assertEqual(manifest, result["manifest"])
        self.assertEqual(manifest["schema_version"], 1)
        self.assertEqual(manifest["state"], "pending_owner_review")
        for item, member in zip(self.selection, manifest["members"], strict=True):
            original = self.root / item["source_path"]
            self.assertEqual(member["review_copy_path"], f"members/{original.name}")
            self.assertEqual(member["source_revision"], item["source_revision"])
            self.assertEqual((packet / member["review_copy_path"]).read_bytes(), original.read_bytes())
            self.assertEqual(member["size_bytes"], original.stat().st_size)
        self.assertEqual(len(list((packet / "members").iterdir())), 2)
        overview = manifest["overview"]
        self.assertEqual(overview["panels"], panels)
        self.assertEqual(sha256((packet / overview["path"]).read_bytes()).hexdigest(), overview["sha256"])
        with Image.open(packet / overview["path"]) as image:
            self.assertEqual(image.size, (overview["width"], overview["height"]))
            self.assertEqual(image.getpixel((128, 125)), (0, 0, 255))
        self.assertEqual(self.success(**plan["write_arguments"]), result)
        (packet / overview["path"]).write_bytes(b"tampered")
        self.failure("packet conflicts", **plan["write_arguments"])

    def test_single_non_image_with_separate_working_root(self):
        working = self.root / "work"
        working.mkdir()
        path = working / "selected.bin"
        path.write_bytes(b"\x00\xff")
        options = {
            "expected_member_ids": ["mesh"],
            "selection": [self.member("mesh", "draft_4", path, "bin")],
            "candidates_path": "work",
        }
        plan = self.success(**options)
        self.assertNotIn("overview", plan["manifest"])
        self.success(**plan["write_arguments"])
        self.failure("readable PNG", **options, overview=[{"member_id": "mesh", "label": "Mesh"}])

    def test_carry_forward_requires_exact_active_path_and_pin(self):
        active_path = self.root / "release" / "side_v1.9.png"
        Image.new("RGB", (3, 4), "blue").save(active_path)
        carried = self.member("side", "published v1.9", active_path, "png", carry_forward=True)
        for id_field in ("member_id", "view", "member"):
            current = {
                "release_version": "v1.9",
                "status": "approved_active",
                "members": [{
                    id_field: "side",
                    "published_filename": active_path.name,
                    "sha256": carried["sha256"],
                }],
            }
            manifest = active_path.parent / "SET_MANIFEST.json"
            content = json.dumps(current).encode()
            manifest.write_bytes(content)
            pin = sha256(content).hexdigest()
            options = {"selection": [self.selection[0], carried], "expected_current_manifest_sha256": pin}
            plan = self.success(**options)
            result = self.success(**plan["write_arguments"])
            self.assertEqual(result["manifest"]["members"][1]["carry_forward_proof"], {
                "manifest_path": "release/SET_MANIFEST.json",
                "manifest_sha256": pin,
                "published_filename": active_path.name,
                "sha256": carried["sha256"],
            })
            self.assertEqual(manifest.read_bytes(), content)
            self.assertEqual(sha256(active_path.read_bytes()).hexdigest(), carried["sha256"])

        self.failure("Pin expected_current_manifest_sha256", selection=[self.selection[0], carried])
        self.failure("SHA-256 mismatch", **{**options, "expected_current_manifest_sha256": "0" * 64})
        for change in (
            {"source_path": f"release/Approved/v1.9/{active_path.name}"},
            {"sha256": "1" * 64},
            {"member_id": "someone else"},
        ):
            candidate = {**carried, **change}
            self.failure(
                "exact published path", **{
                    **options,
                    "selection": [self.selection[0], candidate],
                    "expected_member_ids": ["front", candidate["member_id"]],
                },
            )
        current["active"] = False
        manifest.write_text(json.dumps(current))
        self.failure("active, approved", **{
            **options, "expected_current_manifest_sha256": sha256(manifest.read_bytes()).hexdigest(),
        })

    def test_completed_retry_after_candidate_archive_and_active_manifest_change(self):
        release = self.working.parent
        active = release / "side_v1.9.png"
        Image.new("RGB", (3, 4), "blue").save(active)
        carried = self.member("side", "published v1.9", active, "png", carry_forward=True)
        current = release / "SET_MANIFEST.json"
        current.write_text(json.dumps({
            "release_version": "v1.9",
            "status": "approved_active",
            "members": [{
                "member_id": "side", "published_filename": active.name, "sha256": carried["sha256"],
            }],
        }))
        plan = self.success(
            selection=[self.selection[0], carried],
            expected_current_manifest_sha256=sha256(current.read_bytes()).hexdigest(),
            overview=[{"member_id": "front", "label": "Front"}],
        )
        arguments = plan["write_arguments"]
        result = self.success(**arguments)

        archive = self.working / "Archive"
        archive.mkdir()
        source = self.root / self.selection[0]["source_path"]
        source.rename(archive / source.name)
        active.unlink()
        current.write_text(json.dumps({"release_version": "v2.0"}))
        self.assertEqual(self.success(**arguments), result)
        self.failure("packet conflicts", **{**arguments, "expected_plan_sha256": "0" * 64})

        packet = self.root / result["packet_path"]
        member = packet / result["manifest"]["members"][0]["review_copy_path"]
        manifest = self.root / result["review_manifest_path"]
        extra = packet / "extra"
        for path, content in (
            (member, b"x" * member.stat().st_size),
            (manifest, manifest.read_bytes() + b"\n"),
            (extra, b"unexpected entry"),
        ):
            with self.subTest(path=path.name):
                original = path.read_bytes() if path.exists() else None
                path.write_bytes(content)
                self.failure("packet conflicts", **arguments)
                self.assertEqual(path.read_bytes(), content)
                if original is None:
                    path.unlink()
                else:
                    path.write_bytes(original)

    def test_invalid_names_ids_and_sources(self):
        invalid = (
            ({"published_filename": "front_v2.0.png"}, "canonical"),
            ({"published_filename": "front_v.1.9.png"}, "canonical"),
            ({"published_filename": "front_v.2.0_v.1.9.png"}, "canonical"),
            ({"published_filename": "front_v.2.0.1.png"}, "canonical"),
            ({"published_filename": "../front_v.2.0.png"}, "safe"),
            ({"source_path": "release/Candidates/Archive/prior.png"}, "outside archives"),
            ({"source_path": "release/Candidates/_For_Approval/prior.png"}, "outside archives"),
            ({"source_path": "release/Candidates/../selected.png"}, "safe"),
            ({"source_path": "release/selected.png"}, "outside archives"),
            ({"source_path": "release/Candidates"}, "outside archives"),
            ({"member_id": "side"}, "unique"),
        )
        for updates, error in invalid:
            with self.subTest(updates=updates):
                selection = deepcopy(self.selection)
                selection[0].update(updates)
                self.failure(error, selection=selection)
        self.failure("exactly match", expected_member_ids=["front", "bad"])
        self.failure("canonical vX.Y", release_version="v02.0")
        self.failure("distinct release", candidates_path="release")
        self.failure("unique selected member IDs", overview=[{"member_id": "bad", "label": "Bad"}])
        self.failure("unique selected member IDs", overview=[{"member_id": "front", "label": "Front"}] * 2)

    def test_case_unicode_aliases_and_symlinks(self):
        original = self.root / self.selection[0]["source_path"]
        alias = original.with_name(original.name.upper())
        alias.write_bytes(original.read_bytes())
        self.failure("collision")
        alias.unlink()
        link = original.with_name("link.png")
        link.symlink_to(original)
        self.failure("without symbolic links", selection=[
            {**self.selection[0], "source_path": link.relative_to(self.root).as_posix()},
            self.selection[1],
        ])
        self.failure("unique published basenames", selection=[
            {**self.selection[0], "published_filename": "Café_v.2.0.png"},
            {**self.selection[1], "published_filename": "CAFE\u0301_v.2.0.PNG"},
        ])
        duplicate = self.working / "other" / original.name.upper()
        duplicate.parent.mkdir()
        duplicate.write_bytes(original.read_bytes())
        self.failure("unique review-copy basenames", selection=[
            self.selection[0],
            {**self.selection[1], "source_path": duplicate.relative_to(self.root).as_posix()},
        ])

    def test_same_basename_in_separate_namespaces(self):
        item = self.selection[0]
        source = self.root / item["source_path"]
        renamed = source.with_name(item["published_filename"])
        source.rename(renamed)
        plan = self.success(selection=[
            {**item, "source_path": renamed.relative_to(self.root).as_posix()},
            self.selection[1],
        ])
        member = self.success(**plan["write_arguments"])["manifest"]["members"][0]
        self.assertEqual(member["review_copy_path"], f"members/{member['published_filename']}")

    def test_failed_publication_is_retryable_and_exclusive(self):
        plan = self.success()
        arguments = plan["write_arguments"]
        packet = self.root / plan["packet_path"]
        with patch("approval_set._rename_new", side_effect=OSError("interrupted")):
            self.failure("atomic rename support", **arguments)
        self.assertFalse(packet.exists())
        self.assertFalse(list(packet.parent.iterdir()))
        packet.mkdir()
        self.failure("packet conflicts", **arguments)
        self.assertFalse(list(packet.iterdir()))
        packet.rmdir()
        self.success(**arguments)

    def test_stale_writes_and_folder_lock_leave_no_packet(self):
        plan = self.success()
        arguments = plan["write_arguments"]
        self.failure("SHA-256", **{**arguments, "expected_plan_sha256": None})
        self.failure("plan changed", **{**arguments, "expected_plan_sha256": "0" * 64})
        fd = os.open(self.working, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertEqual(self.success(), plan)
            self.failure("Another approval write", **arguments)
        finally:
            os.close(fd)
        original = self.root / self.selection[0]["source_path"]
        original.write_bytes(b"changed")
        self.failure("SHA-256 mismatch", **arguments)
        self.assertFalse((self.working / "_For_Approval").exists())
