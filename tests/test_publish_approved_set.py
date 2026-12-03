import asyncio
import fcntl
import json
import os
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

import publish_approved_set as publisher
from approval_set import register_prepare_approval_set
from artifact_io import read_pinned
from lifecycle_scope import open_lifecycle_root


def digest(data):
    return sha256(data).hexdigest()


class PublishApprovedSetTests(unittest.TestCase):
    def setUp(self):
        async def run_inline(callback):
            return callback()

        self.enterContext(patch("anyio.to_thread.run_sync", side_effect=run_inline))
        self.fixture()

    def fixture(self):
        self.root = Path(self.enterContext(TemporaryDirectory(
            dir=os.environ.get("CHARACTER_MCP_PUBLICATION_FIXTURE_ROOT")
        )))
        self.release = self.root / "release"
        self.candidates = self.release / "Candidates"
        self.candidates.mkdir(parents=True)
        self.active = self.release / "SET_MANIFEST.json"
        self.mcp = MCPServer("Publication fixtures")
        register_prepare_approval_set(self.mcp, self.root)
        publisher.register_publish_approved_set(self.mcp, self.root)

    def call(self, tool, arguments):
        reply = asyncio.run(self.mcp.call_tool(tool, arguments))
        self.assertFalse(reply.is_error, reply.content)
        return reply.structured_content

    def publish(self, arguments):
        if arguments.get("execution", "plan") == "plan" and arguments.get("owner_approval"):
            draft = self.call("publish_approved_set", arguments)
            return self.call("publish_approved_set", {
                **arguments, "owner_approval": {
                    **arguments["owner_approval"], "publication_review_sha256": draft["publication_review_sha256"],
                },
            })
        return self.call("publish_approved_set", arguments)

    def error(self, match, arguments):
        with self.assertRaisesRegex(ToolError, match):
            self.publish(arguments)

    def put(self, path, data):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
        return digest(data)

    def packet(self, version="v1.0", prior=None, carry=None, members=("front", "side")):
        items = []
        for member in members:
            source = f"release/Candidates/{member}-{version}.bin"
            pin = self.put(source, f"{member}:{version}".encode())
            item = dict(member_id=member, source_path=source, source_revision="r02", sha256=pin,
                        published_filename=f"{member}_v.{version[1:]}.bin")
            if carry and member == "side":
                item.update(source_path=carry, sha256=digest((self.root / carry).read_bytes()),
                            carry_forward=True, source_revision="previous release")
            items.append(item)
        plan = self.call("prepare_approval_set", {
            "release_root": "release", "release_version": version, "selection": items,
            "expected_member_ids": list(members), "expected_current_manifest_sha256": prior,
        })
        result = self.call("prepare_approval_set", plan["write_arguments"])
        return {
            "release_root": "release",
            "review_manifest_path": result["review_manifest_path"],
            "review_manifest_sha256": result["review_manifest_sha256"],
            "release_version": version,
            "publication_kind": "supersession" if prior else "first",
            "expected_current_manifest_sha256": prior,
            "owner_approval": {
                "mode": "caller_attested", "review_manifest_sha256": result["review_manifest_sha256"],
                "release_version": version, "date": "2026-01-03", "scope": "These selected views",
                "intended_use": "Internal references", "limitations": ["Fixture only"],
                "evidence_reference": "Owner decision fixture A",
            },
        }

    def derivative(self, arguments, destination):
        source = f"staging/{arguments['release_version']}/package.bin"
        pin = self.put(source, b"package fixture")
        return {"project_path": source, "published_path": destination, "sha256": pin, "role": "package"}

    def publish_first(self):
        plan = self.publish(self.packet())
        return self.publish(plan["write_arguments"])

    def legacy(self, shape):
        first = self.publish_first()
        prior = json.loads(self.active.read_bytes())
        prior.pop("derived_files")
        prior["set_name"] = "Example set"
        prior["backdrop"] = {"space": "sRGB"}
        prior["unrecognized"] = {"path": "../../inert metadata"}
        proof = {}
        for angle, row in enumerate(prior["members"]):
            row.update(angle_degrees=angle * 90, asset_id=f"view-{angle}", source_qc_path="old-qc.json")
        if shape == "wardrobe":
            prior["set"] = prior.pop("set_name")
            for row in prior["members"]:
                row["member"] = row.pop("member_id")
        if shape in {"face", "body"}:
            for row in prior["members"]:
                row["view"] = row.pop("member_id")
        if shape == "face":
            file = "release/legacy_overview.bin"
            prior["overview"] = {"published_filename": "legacy_overview.bin",
                                 "sha256": self.put(file, b"overview")}
            proof[file] = prior["overview"]["sha256"]
            file = "release/Candidates/_For_Approval/v1.0/legacy_package.bin"
            prior["package"] = {"path": file, "contents": "Fixture archive"}
            proof[file] = self.put(file, b"legacy package")
        if shape == "body":
            file = "turnarounds/body-overview.bin"
            proof[file] = self.put(file, b"body overview")
            prior["derived_overview"] = {"path": file, "sha256": proof[file], "panels": []}
        original = (json.dumps(prior, indent=4) + "\n").encode()
        self.active.write_bytes(original)
        return first, original, proof

    def test_typed_tool_first_plan_write_and_durable_retry(self):
        tools = asyncio.run(self.mcp.list_tools())
        tool = next(t for t in tools if t.name == "publish_approved_set")
        self.assertEqual(tool.output_schema["type"], "object")
        self.assertIn("owner_approval", tool.input_schema["properties"])
        args = self.packet()
        paths = sorted(self.root.rglob("*"))
        plan = self.publish(args)
        self.assertEqual(paths, sorted(self.root.rglob("*")))
        self.assertEqual(plan, self.publish(args))
        self.assertEqual(plan["state"], "planned")
        self.assertIsNone(plan["previous_manifest_sha256"])
        self.assertFalse(self.active.exists())
        result = self.publish(plan["write_arguments"])
        self.assertEqual(result["state"], "completed")
        self.assertEqual(result["owner_approval"]["mode"], "caller_attested")
        active = read_pinned(self.root, result["manifest_path"], result["new_manifest_sha256"])
        self.assertEqual(json.loads(active)["review_packet"]["sha256"], args["review_manifest_sha256"])
        self.assertEqual(result, self.publish(plan["write_arguments"]))
        self.assertTrue((self.root / result["receipt_path"]).is_file())
        self.error("active manifest changed or already exists", args)

    def test_legacy_shapes_supersession_and_archival_mapping(self):
        for shape in ("wardrobe", "face", "body"):
            with self.subTest(shape=shape):
                self.fixture()
                _, original, proof = self.legacy(shape)
                args = self.packet("v1.1", digest(original), carry="release/side_v.1.0.bin")
                args["derived_files"] = [self.derivative(args, "exports/package_v1.1.bin")]
                if shape == "face":
                    self.error("prior_derived_pins", args)
                    path = "release/Candidates/_For_Approval/v1.0/legacy_package.bin"
                    self.error("SHA-256 mismatch", {
                        **args, "prior_derived_pins": [{"path": path, "sha256": "0" * 64}],
                    })
                    args["prior_derived_pins"] = [{"path": path, "sha256": proof[path]}]
                plan = self.publish(args)
                result = self.publish(plan["write_arguments"])
                manifest = json.loads(self.active.read_bytes())
                self.assertEqual(manifest["backdrop"], {"space": "sRGB"})
                self.assertNotIn("unrecognized", manifest)
                front, side = manifest["members"]
                self.assertTrue(side["carry_forward"])
                self.assertEqual(front["angle_degrees"], 0)
                self.assertNotIn("asset_id", front)
                self.assertEqual(side["asset_id"], "view-1")
                self.assertNotEqual(front["sha256"], json.loads(original)["members"][0]["sha256"])
                self.assertNotIn("source_qc_path", front)
                self.assertNotIn("source_qc_path", side)
                self.assertEqual(manifest["derived_files"], args["derived_files"])
                self.assertEqual((self.root / "exports/package_v1.1.bin").read_bytes(), b"package fixture")
                archive = result["archive"]
                self.assertEqual(read_pinned(self.root, archive["archived_manifest_path"], digest(original)), original)
                paths = archive["archived_files"]
                self.assertEqual(paths["release/front_v.1.0.bin"]["archived_path"],
                                 "release/Approved/v1.0/front_v.1.0.bin")
                for path, pin in proof.items():
                    self.assertEqual(digest(read_pinned(self.root, paths[path]["archived_path"], pin)), pin)
                    self.assertFalse((self.root / path).exists())
                self.assertEqual(result, self.publish(plan["write_arguments"]))

    def test_unknown_logical_member_has_no_inherited_identity(self):
        _, old, _ = self.legacy("body")
        args = self.packet("v1.1", digest(old), members=("front", "extra"))
        plan = self.publish(args)
        new = next(member for member in plan["members"] if member["member_id"] == "extra")
        self.assertNotIn("angle_degrees", new)
        self.assertNotIn("asset_id", new)
        self.assertNotIn("prior_member", new)
        self.assertEqual(new["source_candidate_path"], "release/Candidates/extra-v1.1.bin")

    def test_stale_plan_approval_and_tampered_packet(self):
        args = self.packet()
        self.error("exact review manifest", {
            **args, "owner_approval": {**args["owner_approval"], "release_version": "v1.1"},
        })
        plan = self.publish(args)
        write = plan["write_arguments"]
        self.error("plan changed", {**write, "expected_plan_sha256": "f" * 64})
        self.error("plan changed", {
            **write, "owner_approval": {**write["owner_approval"], "scope": "Modified scope"},
        })
        packet = (self.root / args["review_manifest_path"]).parent
        manifest = packet / "REVIEW_MANIFEST.json"
        original = manifest.read_bytes()
        manifest.write_bytes(original + b"\n")
        self.error("SHA-256 mismatch", write)
        manifest.write_bytes(original)
        copy = next((packet / "members").iterdir())
        data = copy.read_bytes()
        copy.write_bytes(b"edited")
        self.error("SHA-256 mismatch", write)
        copy.write_bytes(data)
        (packet / "stray.bin").write_bytes(data)
        self.error("outside its manifest", write)
        self.assertFalse((self.release / ".publication").exists())
        self.assertFalse(self.active.exists())

    def test_unsafe_derived_destinations_and_unpinned_collisions(self):
        args = self.packet()
        row = self.derivative(args, "exports/package.bin")
        args["derived_files"] = [row]
        for path in (
            "../escape.bin", "release/Candidates/escape.bin", "release/Approved/escape.bin",
            "somewhere/set_manifest.JSON", "exports/.publication/escape.bin",
        ):
            with self.subTest(path=path):
                self.error("safe|reserved", {**args, "derived_files": [{**row, "published_path": path}]})
        self.error("alias", {**args, "derived_files": [
            row, {**row, "published_path": "EXPORTS/different.bin"},
        ]})
        (self.root / "exports").symlink_to(self.release, target_is_directory=True)
        self.error("symbolic links", args)
        (self.root / "exports").unlink()
        plan = self.publish(args)
        self.put("exports/package.bin", b"package fixture")
        self.error("Unpinned collision", plan["write_arguments"])
        (self.root / "exports/package.bin").unlink()
        self.put("exports/PACKAGE.bin", b"package fixture")
        self.error("name collision", plan["write_arguments"])
        self.assertFalse((self.release / ".publication").exists())

    def test_transaction_components_are_reserved_in_publication_arguments(self):
        args = self.packet()
        row = self.derivative(args, "exports/package.bin")
        for component in (".PuBLiCaTiOn", ".PUBLICATION-stage-fixture"):
            path = f"nested/{component}/file.bin"
            cases = {
                "release_root": path,
                "review_manifest_path": path,
                "prior_derived_pins": [{"path": path, "sha256": row["sha256"]}],
            }
            for field, value in cases.items():
                with self.subTest(component=component, field=field):
                    self.error("reserved transaction state", {**args, field: value})
            for field in ("project_path", "published_path"):
                with self.subTest(component=component, field=field):
                    self.error("reserved transaction state", {
                        **args, "derived_files": [{**row, field: path}],
                    })
        self.assertFalse((self.release / ".publication").exists())

    def test_supersession_rejects_transaction_paths_declared_for_retirement(self):
        first = self.publish_first()
        active = json.loads(self.active.read_bytes())
        receipt = self.root / first["receipt_path"]
        receipt_bytes = receipt.read_bytes()
        staging = "external/.PUBLICATION-stage-fixture"
        stage_pin = self.put(staging, b"staged bytes")
        for path, pin in ((first["receipt_path"], digest(receipt_bytes)), (staging, stage_pin)):
            with self.subTest(path=path):
                active["derived_files"] = [{"published_path": path, "sha256": pin}]
                prior = json.dumps(active).encode()
                self.active.write_bytes(prior)
                self.error("reserved transaction state", self.packet("v1.1", prior=digest(prior)))
                self.assertEqual(self.active.read_bytes(), prior)
                self.assertEqual(digest((self.root / path).read_bytes()), pin)
                self.assertFalse((self.release / "Approved").exists())

    def test_retry_rejects_reserved_retirement_in_saved_intent(self):
        first = self.publish_first()
        plan = self.publish(self.packet("v1.1", prior=first["new_manifest_sha256"]))
        with patch.object(publisher, "_ensure_archive", side_effect=OSError("interrupted")):
            self.error("Retry the exact", plan["write_arguments"])
        control = self.release / ".publication"
        saved = control / f"{plan['plan_sha256']}.intent.json"
        intent = json.loads(saved.read_bytes())
        retired = first["receipt_path"]
        receipt = self.root / retired
        receipt_bytes = receipt.read_bytes()
        intent["archive"]["archived_files"][retired] = {
            "archived_path": "release/Approved/v1.0/old-receipt.json",
            "sha256": digest(receipt_bytes),
        }
        transaction = publisher.plan_sha256(intent)
        saved.rename(control / f"{transaction}.intent.json")
        (control / f"{transaction}.intent.json").write_bytes(publisher.canonical_json(intent))

        self.error("reserved transaction state", {
            **plan["write_arguments"], "expected_plan_sha256": transaction,
        })
        self.assertEqual(receipt.read_bytes(), receipt_bytes)
        self.assertEqual(digest(self.active.read_bytes()), first["new_manifest_sha256"])
        self.assertFalse((self.release / "Approved").exists())

    def test_legacy_intent_requires_review_before_recovery_and_receipt_stays_readable(self):
        for switched in (False, True):
            with self.subTest(switched=switched):
                self.fixture()
                args = self.packet()
                draft = self.call("publish_approved_set", args)
                self.assertIsNone(draft["write_arguments"])
                with open_lifecycle_root(self.root, None, "plan") as root:
                    legacy, files = publisher._plan(root, ["release"], {
                        **args, "derived_files": [], "prior_derived_pins": [],
                    }, None, None, "test")
                legacy.pop("publication_review")
                transaction = publisher.plan_sha256(legacy)
                control = self.release / publisher.CONTROL
                control.mkdir()
                journal = control / f"{transaction}.intent.json"
                journal.write_bytes(publisher.canonical_json(legacy))
                original_intent = journal.read_bytes()
                if switched:
                    for path, data in files.items():
                        self.put(path, data)
                    self.active.write_bytes(publisher.canonical_json(legacy["manifest"]))
                original_active = self.active.read_bytes() if switched else None
                legacy_write = {**args, "execution": "write", "expected_plan_sha256": transaction}
                self.error("exact publication_review_sha256", legacy_write)
                recovery_args = {**legacy_write, "execution": "plan"}
                review = self.call("publish_approved_set", recovery_args)
                self.assertTrue(review["publication_review"]["policy"]["legacy_recovery"])
                if not switched:
                    self.error("unfinished publication", self.publish(args)["write_arguments"])
                self.assertIsNone(review["write_arguments"])
                self.assertEqual(self.active.read_bytes() if self.active.exists() else None, original_active)
                self.assertEqual(journal.read_bytes(), original_intent)
                approval = {
                    **args["owner_approval"], "evidence_reference": "New recovery decision",
                    "publication_review_sha256": review["publication_review_sha256"],
                }
                recovery = self.call("publish_approved_set", {**recovery_args, "owner_approval": approval})
                completed = self.publish(recovery["write_arguments"])
                self.assertEqual(completed["new_manifest_sha256"], publisher.plan_sha256(legacy["manifest"]))
                self.assertEqual(journal.read_bytes(), original_intent)
                evidence, = control.glob("*.review.json")
                self.assertEqual(json.loads(evidence.read_bytes())["owner_approval"], approval)
                receipt = self.root / completed["receipt_path"]
                receipt_bytes = receipt.read_bytes()
                self.assertEqual(completed, self.publish(recovery["write_arguments"]))
                self.assertEqual(completed, self.publish(legacy_write))
                successor = self.packet("v1.1", completed["new_manifest_sha256"])
                self.publish(self.publish(successor)["write_arguments"])
                self.assertEqual(completed, self.publish(legacy_write))
                self.assertEqual(receipt.read_bytes(), receipt_bytes)

    def test_occupied_archive_and_third_manifest_conflict(self):
        first = self.publish_first()
        args = self.packet("v1.1", first["new_manifest_sha256"])
        plan = self.publish(args)
        archive = self.release / "Approved" / "v1.0"
        archive.mkdir(parents=True)
        self.error("already occupied", plan["write_arguments"])
        archive.rmdir()
        with patch.object(publisher, "_install", side_effect=OSError("interrupted")):
            self.error("Retry the exact", plan["write_arguments"])
        third = b'{"external":true}'
        self.active.write_bytes(third)
        self.error("different active manifest", plan["write_arguments"])
        self.assertEqual(self.active.read_bytes(), third)
        self.assertTrue((self.release / "front_v.1.0.bin").is_file())

    def test_failure_boundaries_reconcile_exact_intent(self):
        boundaries = ("intent", "archive", "stage", "switch", "retirement", "receipt")
        for boundary in boundaries:
            with self.subTest(boundary=boundary):
                self.fixture()
                first = self.publish_first()
                args = self.packet("v1.1", first["new_manifest_sha256"])
                plan = self.publish(args)
                write = plan["write_arguments"]
                atomic = publisher._atomic_file
                ensure_archive = publisher._ensure_archive
                install = publisher._install
                retire = publisher._retire

                def fail_after_atomic(folder, name, data, **kwargs):
                    atomic(folder, name, data, **kwargs)
                    match = {"intent": ".intent.json", "receipt": ".receipt.json",
                             "switch": "SET_MANIFEST.json"}.get(boundary)
                    if match and name.endswith(match):
                        raise OSError("interrupted")

                def fail_after(function, name):
                    def run(*parameters):
                        function(*parameters)
                        if boundary == name:
                            raise OSError("interrupted")
                    return run

                with (
                    patch.object(publisher, "_atomic_file", side_effect=fail_after_atomic),
                    patch.object(publisher, "_ensure_archive", side_effect=fail_after(ensure_archive, "archive")),
                    patch.object(publisher, "_install", side_effect=fail_after(install, "stage")),
                    patch.object(publisher, "_retire", side_effect=fail_after(retire, "retirement")),
                ):
                    self.error("Retry the exact", write)
                before = boundary in {"intent", "archive", "stage"}
                self.assertEqual(digest(self.active.read_bytes()),
                                 first["new_manifest_sha256"] if before else plan["new_manifest_sha256"])
                # New SDK instance simulates losing all in-memory state after the interruption.
                self.mcp = MCPServer("retry")
                publisher.register_publish_approved_set(self.mcp, self.root)
                result = self.publish(write)
                self.assertEqual(result["new_manifest_sha256"], plan["new_manifest_sha256"])
                self.assertEqual(result, self.publish(write))

    def test_concurrent_writer_and_paused_old_reader(self):
        first = self.publish_first()
        args = self.packet("v1.1", first["new_manifest_sha256"])
        plan = self.publish(args)
        reader_started = threading.Event()
        writer_retiring = threading.Event()
        reader_resume = threading.Event()
        writer_resume = threading.Event()
        retire = publisher._retire

        def reader():
            manifest = read_pinned(self.root, "release/SET_MANIFEST.json", first["new_manifest_sha256"])
            members = json.loads(manifest)["members"]
            first_member = members[0]
            contents = [read_pinned(self.root, f"release/{first_member['published_filename']}",
                                    first_member["sha256"])]
            reader_started.set()
            if not reader_resume.wait(10):
                raise TimeoutError("Reader timed out")
            archive = json.loads(self.active.read_bytes())["supersedes"]
            archived_manifest = read_pinned(self.root, archive["archived_manifest_path"], digest(manifest))
            self.assertEqual(archived_manifest, manifest)
            second = members[1]
            path = f"release/{second['published_filename']}"
            self.assertFalse((self.root / path).exists())
            contents.append(read_pinned(self.root, archive["archived_files"][path]["archived_path"],
                                        second["sha256"]))
            return contents

        def pause_retire(*parameters):
            writer_retiring.set()
            if not writer_resume.wait(10):
                raise TimeoutError("Writer timed out")
            retire(*parameters)

        with ThreadPoolExecutor(max_workers=2) as pool:
            old_reader = pool.submit(reader)
            self.assertTrue(reader_started.wait(10))
            with patch.object(publisher, "_retire", side_effect=pause_retire):
                writer = pool.submit(self.publish, plan["write_arguments"])
                try:
                    self.assertTrue(writer_retiring.wait(10))
                    self.error("holds the release lock", plan["write_arguments"])
                    self.assertEqual(digest(self.active.read_bytes()), plan["new_manifest_sha256"])
                finally:
                    writer_resume.set()
                    try:
                        writer.result(timeout=10)
                    finally:
                        reader_resume.set()
            self.assertEqual(old_reader.result(timeout=10), [b"front:v1.0", b"side:v1.0"])

    def test_lock_does_not_block_plan(self):
        fd = os.open(self.release, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        plan = self.publish(self.packet())
        self.error("holds the release lock", plan["write_arguments"])
        self.assertFalse(self.active.exists())

    def test_exact_prior_derivative_path_can_survive_and_incompatible_bytes_conflict(self):
        first_args = self.packet()
        destination = "exports/stable.bin"
        first_args["derived_files"] = [self.derivative(first_args, destination)]
        first_plan = self.publish(first_args)
        first = self.publish(first_plan["write_arguments"])
        original = (self.root / destination).stat()
        args = self.packet("v1.1", first["new_manifest_sha256"])
        new_row = self.derivative(args, destination)
        pin = self.put(new_row["project_path"], b"different")
        self.error("overwrite different active bytes", {
            **args, "derived_files": [{**new_row, "sha256": pin}],
        })
        args["derived_files"] = [self.derivative(args, destination)]
        plan = self.publish(args)
        result = self.publish(plan["write_arguments"])
        self.assertTrue(os.path.samestat((self.root / destination).stat(), original))
        row = result["archive"]["archived_files"][destination]
        self.assertEqual(read_pinned(self.root, row["archived_path"], row["sha256"]), b"package fixture")

    def test_manifest_replace_and_release_fsync_boundaries(self):
        first = self.publish_first()
        plan = self.publish(self.packet("v1.1", first["new_manifest_sha256"]))
        write = plan["write_arguments"]
        original_replace = os.replace

        with patch.object(publisher.os, "replace", side_effect=OSError("before replace")):
            self.error("Retry the exact", write)
        self.assertEqual(digest(self.active.read_bytes()), first["new_manifest_sha256"])
        self.assertTrue((self.release / "front_v.1.0.bin").is_file())

        def replace_then_interrupt(source, target, *, src_dir_fd, dst_dir_fd):
            self.assertEqual(src_dir_fd, dst_dir_fd)
            self.assertEqual(target, "SET_MANIFEST.json")
            original_replace(source, target, src_dir_fd=src_dir_fd, dst_dir_fd=dst_dir_fd)
            raise OSError("after replace, before directory sync")

        with patch.object(publisher.os, "replace", side_effect=replace_then_interrupt):
            self.error("Retry the exact", write)
        self.assertEqual(digest(self.active.read_bytes()), plan["new_manifest_sha256"])
        self.assertTrue((self.release / "front_v.1.0.bin").is_file())
        self.assertEqual(self.publish(write)["state"], "completed")
        self.assertFalse((self.release / "front_v.1.0.bin").exists())

    def test_exclusive_install_rejects_late_identical_file(self):
        plan = self.publish(self.packet())
        install = os.link

        def occupy(source, destination, **kwargs):
            path = self.release / destination
            staged = self.release / source
            path.write_bytes(staged.read_bytes())
            install(source, destination, **kwargs)

        with patch.object(publisher.os, "link", side_effect=occupy):
            self.error("Unpinned collision", plan["write_arguments"])
        self.assertFalse(self.active.exists())
        self.error("Unpinned collision", plan["write_arguments"])
        (self.release / "front_v.1.0.bin").unlink()
        self.assertEqual(self.publish(plan["write_arguments"])["state"], "completed")

    def test_explicit_project_derivative_preserves_sealed_review_packet(self):
        args = self.packet()
        packet = (self.root / args["review_manifest_path"]).parent
        before = {path.relative_to(packet): path.read_bytes()
                  for path in packet.rglob("*") if path.is_file()}
        source = "staging/package.bin"
        row = {
            "project_path": source, "published_path": "exports/package.bin",
            "role": "package", "sha256": self.put(source, b"separately built package"),
        }
        args["derived_files"] = [row]
        plan = self.publish(args)
        self.put(source, b"tampered external package")
        self.error("SHA-256 mismatch", plan["write_arguments"])
        self.put(source, b"separately built package")
        result = self.publish(plan["write_arguments"])
        self.assertEqual(result["derived_files"], [row])
        self.assertEqual(read_pinned(self.root, row["published_path"], row["sha256"]),
                         b"separately built package")
        self.assertEqual(before, {path.relative_to(packet): path.read_bytes()
                                  for path in packet.rglob("*") if path.is_file()})

    def test_derivative_can_export_a_sealed_review_relative_source(self):
        args = self.packet()
        manifest = self.root / args["review_manifest_path"]
        member = json.loads(manifest.read_bytes())["members"][0]
        row = {
            "review_path": member["review_copy_path"], "sha256": member["sha256"],
            "published_path": "exports/review.bin", "role": "review copy export",
        }
        args["derived_files"] = [{**row, "review_path": "added.bin"}]
        (manifest.parent / "added.bin").write_bytes(b"front:v1.0")
        self.error("sealed by the review manifest", args)
        (manifest.parent / "added.bin").unlink()
        args["derived_files"] = [row]
        plan = self.publish(args)
        result = self.publish(plan["write_arguments"])
        self.assertEqual(result["derived_files"], [row])
        self.assertEqual(read_pinned(self.root, row["published_path"], row["sha256"]), b"front:v1.0")
