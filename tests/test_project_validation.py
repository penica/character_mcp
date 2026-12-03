"""Disposable gate 4 acceptance over the Streamable HTTP MCP transport."""

from io import BytesIO
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zipfile

from PIL import Image

from artifact_io import SnapshotChanged, hash_snapshot
from project_config import load_project_config
from project_validation_checks import FILE_LIMIT
import test_streamable_http as http


class ProjectValidationTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = self.root / "project"
        self.job = self.root / "job"
        self.source = self.root / "source"
        self.transport = self.root / "transport"
        for path in (self.project, self.job, self.source, self.transport):
            path.mkdir()
        self.config_path = self.root / "config.json"
        self.release = "Releases/Body"
        self.archive = f"{self.release}/Approved/v1.0"
        self.active_manifest = f"{self.release}/SET_MANIFEST.json"
        self.archived_manifest = f"{self.archive}/SET_MANIFEST.json"
        self.member = f"{self.release}/front.png"
        self.archived_member = f"{self.archive}/old.png"
        self.strip = "Derivatives/strip.png"
        self.old_strip = "Derivatives/old-strip.png"
        self.archived_strip = f"{self.archive}/_project_relative/{self.old_strip}"
        self.config = {
            "project_id": "sample", "job_id": "verify", "project_root": str(self.project),
            "candidate_dirs": ["Candidates"], "qc_dirs": [], "revision_roots": [self.release, "Releases/Other"],
            "validation": {
                "repository": True, "release_roots": [self.release],
                "source_root": str(self.source), "transport_root": str(self.transport),
                "external_derivatives": {self.release: {self.strip: self.png(self.strip, (1, 2, 3))}},
            },
        }
        active_pin = self.png(self.member, (1, 2, 3))
        prior_pin = self.png(self.archived_member, (3, 2, 1))
        old = self.release_doc("v1.0", "old.png", prior_pin)
        old_strip_pin = self.png(self.archived_strip, (3, 2, 1))
        old["derived_files"] = [{
            "published_path": self.old_strip, "sha256": old_strip_pin, "role": "native_strip",
            "panels": [{"member_id": "front", "box_xyxy": [0, 0, 2, 2]}],
        }]
        prior_manifest_pin = self.put_json(self.archived_manifest, old)
        self.archive_pointer = {
            "release_version": "v1.0", "archive_path": self.archive,
            "archived_manifest_path": self.archived_manifest, "archived_manifest_sha256": prior_manifest_pin,
            "archived_files": {
                f"{self.release}/old.png": {"archived_path": self.archived_member, "sha256": prior_pin},
                self.old_strip: {"archived_path": self.archived_strip, "sha256": old_strip_pin},
            },
        }
        self.put_json(f"{self.archive}/PUBLICATION_ARCHIVE.json", {"plan_sha256": "a" * 64, **self.archive_pointer})
        self.active = self.release_doc("v1.1", "front.png", active_pin)
        self.active.update(supersedes=self.archive_pointer, derived_files=[{
            "published_path": self.strip, "sha256": self.config["validation"]["external_derivatives"][self.release][self.strip],
            "role": "native_strip",
            "panels": [{"member_id": "front", "box_xyxy": [0, 0, 2, 2]}],
        }])
        self.put_json(self.active_manifest, self.active)
        self.put("Unrelated/bad.json", b"{bad JSON")
        self.put("README.md", b"[bad](missing.md)\n")
        # AST parsing must not execute this script.
        self.put("raise_if_run.py", b'raise RuntimeError("must never execute")\n')
        self.put_json("MASTER_ASSET_REGISTRY.json", [{
            "asset_id": "asset", "relative_path": self.member, "sha256": active_pin,
            "file_size_bytes": (self.project / self.member).stat().st_size, "width": 2, "height": 2,
        }])
        self.put_json("99_Reconstruction/Reconstruction_Manifest.json",
                      {"required_documents": ["README.md"], "required_directories": ["Releases"]})
        for kind in ("source", "transport"):
            original = b"original"
            (getattr(self, kind) / "original.bin").write_bytes(original)
            self.put(f"99_Reconstruction/{kind.upper()}_INVENTORY.tsv",
                     f"source_path\tsize\tsha256\noriginal.bin\t8\t{sha256(original).hexdigest()}\n".encode())
        self.refresh_checksums()
        self.config_path.write_text(json.dumps(self.config))

    def put(self, path, data):
        file = self.project / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
        return sha256(data).hexdigest()

    def put_json(self, path, value):
        return self.put(path, json.dumps(value).encode())

    def png(self, path, color):
        file = self.project / path
        file.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (2, 2), color).save(file)
        return sha256(file.read_bytes()).hexdigest()

    def release_doc(self, version, name, pin):
        return {
            "schema_version": 1, "status": "approved_active", "release_root": self.release,
            "release_version": version, "members": [{"member_id": "front", "published_filename": name, "sha256": pin}],
        }

    def refresh_checksums(self):
        rows = []
        for path in sorted(self.project.rglob("*")):
            if path.is_file() and path.name != "SHA256SUMS.txt":
                with path.open("rb") as stream:
                    digest = file_digest(stream, "sha256").hexdigest()
                rows.append(f"{digest}  {path.relative_to(self.project).as_posix()}")
        self.put("SHA256SUMS.txt", ("\n".join(rows) + "\n").encode())

    def session(self):
        harness = http.StreamableHTTPTest()
        return harness.session("--edit-root", str(self.job), "--project-config", str(self.config_path))

    async def call(self, session, mode="release", *, error=False, **options):
        arguments = {
            "project_id": "sample",
            "scope": {"mode": "release", "release_root": self.release} if mode == "release" else {"mode": mode},
            **options,
        }
        result = await session.call_tool("validate_project", arguments)
        self.assertEqual(bool(result.is_error), error, result.content)
        return result.structured_content

    async def test_lifecycle_tools_share_one_disposable_binding(self):
        target = "PROJECT_STATUS.md"
        self.config.update(
            allow_project_lifecycle=True,
            governance={"targets": {"create_markdown": [target]}},
        )
        self.config_path.write_text(json.dumps(self.config))
        expected = http.ROOT_TOOLS | http.BOUND_TOOLS | http.OWNER_TOOLS | {"govern_project", "validate_project"}
        async with self.session() as session:
            listed = (await session.list_tools()).tools
            self.assertCountEqual([tool.name for tool in listed], expected)
            schemas = {tool.name: tool.input_schema for tool in listed}
            self.assertIn("native_overview_member_ids", schemas["prepare_approval_set"]["properties"])
            self.assertIn("ExportedSetProvenance", schemas["record_edit"]["$defs"])

            async def call(name, arguments):
                result = await session.call_tool(name, arguments)
                self.assertFalse(result.is_error, result.content)
                return result.structured_content

            full = await call("get_context", {})
            compact = await call("get_context", {"detail": "compact"})
            self.assertEqual(full["binding"], compact["binding"])
            self.assertCountEqual(full["tools"], expected)
            self.assertCountEqual(compact["enabled_operations"], expected | {
                "prepare_candidates.with_project_id", "prepare_approval_set.with_project_id",
                "publish_approved_set.with_project_id",
            })
            for name in http.OWNER_TOOLS | {"govern_project", "validate_project", "prepare_approval_set", "record_edit"}:
                guide_call = full["guide_calls"][name]
                guide = await call(guide_call["name"], guide_call["arguments"])
                self.assertEqual(guide["status"], "available", name)
            for name in http.OWNER_TOOLS:
                self.assertEqual(full["path_bases"][name], "project_root")
                self.assertEqual(compact["path_bases"][name], "project_root")

            reviews = await call("discover_project_reviews", {
                "project_id": "sample", "release_root": self.release,
                "candidates_path": "Candidates", "release_version": "v1.2",
            })
            self.assertEqual(reviews["reviews"], [])
            plan = await call("govern_project", {
                "project_id": "sample", "job_id": "verify",
                "operation": {"kind": "create_markdown", "target": target, "content": "# Sample release\n"},
            })
            self.assertEqual(plan["status"], "planned", plan)
            self.assertEqual((await self.call(session))["status"], "pass")
            self.assertFalse((self.project / target).exists())

    async def test_release_archive_and_pinned_result(self):
        files_before = {path: sha256(path.read_bytes()).hexdigest() for path in self.project.rglob("*") if path.is_file()}
        async with self.session() as session:
            tools = {item.name: item for item in (await session.list_tools()).tools}
            self.assertIn("validate_project", tools)
            context = await session.call_tool("get_context", {})
            policy = context.structured_content["capabilities"]["validation"]
            self.assertEqual(policy["release_roots"], [self.release])
            self.assertIs(policy["repository"], True)
            self.assertNotIn(str(self.source), json.dumps(policy))
            self.assertEqual(len(tools["validate_project"].input_schema["properties"]["scope"]["oneOf"]), 2)
            guide = await session.call_tool("get_tool_guide", {"tool_name": "validate_project"})
            self.assertFalse(guide.is_error)
            result = await self.call(session)
            self.assertEqual(result["status"], "pass", result)
            self.assertEqual(result["checks"]["release_panels"]["checked"], 2)
            self.assertEqual(result["checks"]["archive_panels"]["checked"], 2)
            self.assertEqual(list(self.job.iterdir()), [])
            result = await self.call(session, persist=True)
            pin = result.pop("evidence")
            readback = await session.call_tool("inspect_file", {
                "root": "job", "path": pin["path"], "expected_sha256": pin["sha256"], "preview": False,
            })
            self.assertFalse(readback.is_error, readback.content)
            self.assertEqual(readback.structured_content["json"], result)
            self.assertEqual(sha256((self.job / pin["path"]).read_bytes()).hexdigest(), pin["sha256"])
            self.assertEqual((await self.call(session, persist=True))["evidence"], pin)
            for path in (self.active_manifest, self.member, self.strip, self.archived_manifest,
                         self.archived_member, self.archived_strip):
                reopened = await session.call_tool("inspect_file", {
                    "root": "project", "path": path, "expected_sha256": files_before[self.project / path], "preview": False,
                })
                self.assertFalse(reopened.is_error, reopened.content)
                self.assertEqual(reopened.structured_content["sha256"], files_before[self.project / path])
            await self.call(session, project_id="other", error=True)
            await self.call(session, scope={"mode": "release", "release_root": "Releases/Other"}, error=True)
            await self.call(session, scope={"mode": "repository", "release_root": self.release}, error=True)
        self.assertEqual({path: sha256(path.read_bytes()).hexdigest()
                          for path in self.project.rglob("*") if path.is_file()}, files_before)

    async def test_corruption_and_escape_are_reported(self):
        async with self.session() as session:
            self.put(self.archived_member, b"broken")
            self.put(self.member, b"broken")
            result = await self.call(session)
            self.assertEqual(result["status"], "fail")
            paths = {row["path"] for row in result["findings"]}
            self.assertTrue({self.member, self.archived_member}.issubset(paths))
            self.assertNotIn("Unrelated/bad.json", paths)
            self.active["supersedes"]["archived_manifest_path"] = "Unrelated/bad.json"
            self.active["derived_files"][0]["published_path"] = "Unrelated/bad.json"
            self.put_json(self.active_manifest, self.active)
            result = await self.call(session)
            self.assertNotIn("Unrelated/bad.json", {row["path"] for row in result["findings"]})
            self.assertTrue({"invalid_archive_pointer", "ungranted_payload"}.issubset(
                {row["code"] for row in result["findings"]}))
            self.put(self.active_manifest, b'{"members":false')
            result = await self.call(session)
            self.assertIn("release_archive", result["unavailable_checks"])

    async def test_pinned_derivative_still_requires_matching_pixels(self):
        wrong = self.png(self.strip, (255, 0, 0))
        self.config["validation"]["external_derivatives"][self.release][self.strip] = wrong
        self.config_path.write_text(json.dumps(self.config))
        self.active["derived_files"][0]["sha256"] = wrong
        self.put_json(self.active_manifest, self.active)
        async with self.session() as session:
            result = await self.call(session)
            self.assertEqual(result["status"], "fail")
            self.assertIn("panel_content_or_geometry_mismatch", {row["code"] for row in result["findings"]})

    async def test_repository_baseline_keeps_unrelated_failures_and_unavailable_checks(self):
        async with self.session() as session:
            before = await self.call(session, "repository", persist=True)
            baseline = before["evidence"]
            self.assertEqual(before["checks"]["source_inventory"]["status"], "pass", before)
            self.assertEqual(before["checks"]["transport_inventory"]["status"], "pass", before)
            self.assertIn("live_dependencies", before["unavailable_checks"])
            self.assertEqual(before["checks"]["python_syntax"]["status"], "pass")
            self.source.rename(self.root / "not-mounted")
            self.put("New/broken.py", b"def invalid(")
            self.refresh_checksums()
            result = await self.call(session, "repository", baseline=baseline)
            self.assertEqual(result["status"], "fail")
            self.assertIn("source_inventory", result["unavailable_checks"])
            states = {row["path"]: row["baseline"] for row in result["findings"]}
            self.assertEqual(states["Unrelated/bad.json"], "known")
            self.assertEqual(states["README.md"], "known")
            self.assertEqual(states["New/broken.py"], "new")
            await self.call(session, baseline=baseline, error=True)
            await self.call(session, "repository", baseline={**baseline, "sha256": "0" * 64}, error=True)

    async def test_release_only_grant_and_missing_optional_roots(self):
        policy = self.config["validation"]
        policy["repository"] = False
        policy.pop("transport_root")
        self.config_path.write_text(json.dumps(self.config))
        async with self.session() as session:
            self.assertEqual((await self.call(session))["status"], "pass")
            await self.call(session, "repository", error=True)
        policy["repository"] = True
        self.config_path.write_text(json.dumps(self.config))
        async with self.session() as session:
            result = await self.call(session, "repository")
            self.assertIn("transport_inventory", result["unavailable_checks"])
            self.assertIn("root_not_configured", {row["code"] for row in result["findings"]})

    async def test_repository_link_roles_and_unavailable_dependencies(self):
        broken = b"[broken](missing%20file.md#section)\n"
        self.put("Unregistered/Archive/note.md", broken)
        self.put("Staging/note.md", broken)
        self.put("Assemblies/note.md", broken)
        self.put("Historical/note.md", broken)
        self.put("Guides/valid link.md", b"")
        self.put("asset-mcp/existing.md", b"")
        (self.project / "asset-mcp/symlink.md").symlink_to(self.project / "asset-mcp/existing.md")
        self.put("Guides/excluded.md", b"[existing](../asset-mcp/existing.md)\n"
                 b"[missing](../asset-mcp/missing.md)\n[symlink](../asset-mcp/symlink.md)\n")
        self.put("Guides/links.md", b"[valid](<valid%20link.md#here>)\n"
                 b"[remote](https://example.com)\n[mail](mailto:a@example.com)\n"
                 b"`[code](missing)`\n```md\n[example](missing)\n```\n")
        registry = json.loads((self.project / "MASTER_ASSET_REGISTRY.json").read_text())
        registry.append({"asset_id": "historical", "relative_path": "Historical/note.md",
                         "sha256": "0" * 64, "file_size_bytes": len(broken), "approval_status": "HISTORICAL"})
        self.put_json("MASTER_ASSET_REGISTRY.json", registry)
        alias = "Releases/Other/alias.md"
        target = "Releases/Other/Approved/v1.0/target.md"
        pin = self.put(alias, broken)
        self.put(target, broken)
        self.put_json("Releases/Other/SET_MANIFEST.json", {
            "approval": {"approval_status": "APPROVED", "scope": ["documentation"]},
            "supersedes": {"archived_files": [
                {"compatibility_copy_path": alias, "archived_path": target, "sha256": pin}
            ]},
        })
        policy = self.config["validation"]
        del policy["source_root"], policy["transport_root"]
        self.config_path.write_text(json.dumps(self.config))
        self.refresh_checksums()
        async with self.session() as session:
            result = await self.call(session, "repository")
            links = {f["path"]: f["severity"] for f in result["findings"] if f["code"] == "broken_local_link"}
            self.assertEqual(links, {"README.md": "error", "Unregistered/Archive/note.md": "error",
                                     "Guides/excluded.md": "error", "Historical/note.md": "warning",
                                     alias: "warning", target: "warning"})
            self.assertEqual([f["detail"] for f in result["findings"]
                              if f["path"] == "Guides/excluded.md" and f["code"] == "broken_local_link"], [2, 3])
            self.assertEqual(set(result["unavailable_checks"]),
                             {"source_inventory", "transport_inventory", "live_dependencies"})
            self.put(target, broken + b"changed")
            self.refresh_checksums()
            result = await self.call(session, "repository")
            self.assertIn("invalid_compatibility_copy", {f["code"] for f in result["findings"]})
            links = {f["path"]: f["severity"] for f in result["findings"] if f["code"] == "broken_local_link"}
            self.assertEqual((links[alias], links[target]), ("error", "error"))

        policy["work_budget"] = {"max_entries": 1}
        self.config_path.write_text(json.dumps(self.config))
        async with self.session() as session:
            result = await self.call(session, "repository")
        self.assertEqual(set(result["unavailable_checks"]),
                         {"source_inventory", "transport_inventory", "live_dependencies", "scan"})

    async def test_release_zip_derivative_uses_bounded_verifier(self):
        archive = BytesIO()
        with zipfile.ZipFile(archive, "w") as stream:
            stream.writestr("payload.txt", "stored payload")
        path = f"{self.release}/package.zip"
        good = archive.getvalue()
        self.active["derived_files"].append({
            "published_path": path, "sha256": self.put(path, good), "role": "package",
        })
        self.put_json(self.active_manifest, self.active)
        async with self.session() as session:
            result = await self.call(session)
            self.assertEqual(result["status"], "pass")
            bad = good.replace(b"stored payload", b"broken payload")
            self.active["derived_files"][-1]["sha256"] = self.put(path, bad)
            self.put_json(self.active_manifest, self.active)
            result = await self.call(session)
            self.assertIn((path, "payload_invalid_or_mismatched"), {
                (finding["path"], finding["code"]) for finding in result["findings"]
            })

    async def test_repository_zip_above_former_encoded_limit(self):
        path = self.project / "large.zip"
        block = bytes(1024 * 1024)
        with zipfile.ZipFile(path, "w") as archive, archive.open("payload", "w") as member:
            for _ in range(64):
                member.write(block)
        size = path.stat().st_size
        self.assertGreater(size, 64 * 1024**2)
        with path.open("rb") as stream:
            digest = file_digest(stream, "sha256").hexdigest()
        self.put_json("MASTER_ASSET_REGISTRY.json", [
            {"asset_id": "large", "relative_path": "large.zip", "sha256": digest, "file_size_bytes": size}
        ])
        self.refresh_checksums()
        async with self.session() as session:
            result = await self.call(session, "repository")
        self.assertEqual(result["checks"]["asset_registry"]["status"], "pass", result)
        self.assertEqual(result["checks"]["checksum_inventory"]["status"], "pass", result)

        self.config["validation"]["work_budget"] = {"max_read_bytes": size * 2}
        self.config_path.write_text(json.dumps(self.config))
        async with self.session() as session:
            result = await self.call(session, "repository")
        self.assertIn("asset_registry", result["unavailable_checks"])
        self.assertIn(("asset_registry", "large.zip", "max_read_bytes"),
                      {(f["check_id"], f["path"], f["detail"]) for f in result["findings"]
                       if f["code"] == "check_budget_exhausted"})

    async def test_repository_zip_crc_and_bounds(self):
        registry = json.loads((self.project / "MASTER_ASSET_REGISTRY.json").read_text())

        def register(name, data):
            pin = self.put(name, data)
            registry.append({"asset_id": name, "relative_path": name, "sha256": pin, "file_size_bytes": len(data)})

        archive = BytesIO()
        with zipfile.ZipFile(archive, "w") as stream:
            stream.writestr("../never-extracted", b"stored payload")
        good = archive.getvalue()
        register("good.zip", good)
        register("bad.zip", good.replace(b"stored payload", b"broken payload"))
        archive = BytesIO()
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as stream:
            stream.writestr("big", b"x" * 8192)
        register("over-expanded.zip", archive.getvalue())
        archive = BytesIO()
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_BZIP2) as stream:
            stream.writestr("unsupported", b"payload")
        register("unsupported.zip", archive.getvalue())
        self.put_json("MASTER_ASSET_REGISTRY.json", registry)
        self.config["validation"]["work_budget"] = {"max_hash_file_bytes": 4096}
        self.config_path.write_text(json.dumps(self.config))
        self.refresh_checksums()
        async with self.session() as session:
            result = await self.call(session, "repository")
        findings = {f["path"]: (f["code"], f["severity"]) for f in result["findings"]
                    if f["check_id"] == "asset_registry"}
        self.assertEqual(findings, {"bad.zip": ("invalid_asset_record_or_payload", "error"),
                                    "over-expanded.zip": ("input_exceeds_limit", "unavailable"),
                                    "unsupported.zip": ("input_exceeds_limit", "unavailable")})
        self.assertFalse((self.root / "never-extracted").exists())

    async def test_streamed_historical_checksum_and_work_budget(self):
        relative = "Historical/large.zip"
        self.put(relative, b"start")
        file = self.project / relative
        with file.open("r+b") as stream:
            stream.seek(FILE_LIMIT)
            stream.write(b"tail")
        with file.open("rb") as stream:
            expected = file_digest(stream, "sha256").hexdigest()
        self.put("Unrelated/bad.json", b"{}")
        self.put("README.md", b"# Valid\n")
        self.refresh_checksums()

        async def scan(**budget):
            self.config["validation"]["work_budget"] = budget
            self.config_path.write_text(json.dumps(self.config))
            async with self.session() as session:
                return await self.call(session, "repository")

        result = await scan()
        self.assertIn(("input_exceeds_limit", relative), {(r["code"], r["path"]) for r in result["findings"]})
        limit = FILE_LIMIT + 4
        result = await scan(max_hash_file_bytes=limit)
        self.assertEqual(result["checks"]["checksum_inventory"]["status"], "pass", result)
        self.assertIn(f"{expected}  {relative}", (self.project / "SHA256SUMS.txt").read_text())

        for budget, exhausted in (
            ({"max_hash_file_bytes": limit, "max_read_bytes": limit - 1}, "max_read_bytes"),
            ({"max_entries": 1}, "max_entries"),
        ):
            result = await scan(**budget)
            self.assertEqual(result["status"], "incomplete", result)
            self.assertIn("scan", result["unavailable_checks"])
            self.assertIn(("scan_budget_exhausted", exhausted), {(r["code"], r["detail"]) for r in result["findings"]})

        with file.open("r+b") as stream:
            stream.seek(-1, os.SEEK_END)
            stream.write(b"!")
        result = await scan(max_hash_file_bytes=limit)
        self.assertIn(("checksum_payload_mismatch", relative), {(r["code"], r["path"]) for r in result["findings"]})

    def test_hash_rejects_changes_during_snapshot(self):
        relative = "sub/payload"
        payload = b"some bytes" * (256 * 1024)
        digest = self.put(relative, payload)
        fd = os.open(self.project, os.O_DIRECTORY)
        self.addCleanup(os.close, fd)
        charged = []
        self.assertEqual(hash_snapshot(fd, relative.split("/"), len(payload), reserve=charged.append),
                         (digest, len(payload), b""))
        self.assertEqual(charged, [len(payload)])

        def append(_size):
            with (self.project / relative).open("ab") as stream:
                stream.write(b"growth")

        with self.assertRaises(SnapshotChanged):
            hash_snapshot(fd, relative.split("/"), len(payload), reserve=append)
        self.put(relative, payload)

        def swap_parent(_size):
            (self.project / "sub").rename(self.project / "old-sub")
            self.put(relative, payload)

        with self.assertRaises(SnapshotChanged):
            hash_snapshot(fd, relative.split("/"), len(payload), reserve=swap_parent)

    async def test_exact_legacy_archive_manifest_grant(self):
        # Daisy Body uses a string pointer and a manifest without schema or member IDs.
        old = self.release_doc("v1.0", "old.png", sha256((self.project / self.archived_member).read_bytes()).hexdigest())
        for key in ("schema_version", "status", "release_root"):
            del old[key]
        old["members"][0].pop("member_id")
        old["members"][0].update(angle_degrees=0, view="Front")
        old["approval"] = {"approval_status": "APPROVED"}
        pin = self.put_json(self.archived_manifest, old)
        self.active["supersedes"] = "v1.0"
        self.put_json(self.active_manifest, self.active)
        async with self.session() as session:
            result = await self.call(session)
            self.assertEqual(result["status"], "incomplete", result)
            self.assertIn("archive_manifest_pin_unavailable", {r["code"] for r in result["findings"]})

        self.config["validation"]["legacy_archive_manifest_pins"] = {self.release: {self.archived_manifest: pin}}
        self.config_path.write_text(json.dumps(self.config))
        async with self.session() as session:
            result = await self.call(session)
            self.assertEqual(result["status"], "pass", result)
            self.assertEqual(result["checks"]["release_archive"]["checked"], 3)
            self.active["supersedes"] = {"release_version": "v1.0", "archived_manifest_sha256": "0" * 64}
            self.put_json(self.active_manifest, self.active)
            result = await self.call(session)
            self.assertIn("archive_manifest_pin_conflict", {r["code"] for r in result["findings"]})
            self.active["supersedes"] = {
                "release_version": "v1.0", "archived_manifest_path": "Unrelated/bad.json",
            }
            self.put_json(self.active_manifest, self.active)
            result = await self.call(session)
            self.assertIn("invalid_archive_pointer", {r["code"] for r in result["findings"]})
            self.active["supersedes"] = "v1.0"
            self.put_json(self.active_manifest, self.active)
            (self.project / self.archived_manifest).rename(self.root / "outside.json")
            (self.project / self.archived_manifest).symlink_to(self.root / "outside.json")
            result = await self.call(session)
            self.assertEqual(result["status"], "fail", result)
            self.assertIn("archived_manifest_invalid", {r["code"] for r in result["findings"]})
            (self.project / self.archived_manifest).unlink()
            wrong_version = self.put_json(self.archived_manifest, {**old, "release_version": "v1.2"})
            result = await self.call(session)
            self.assertIn("archived_manifest_invalid", {r["code"] for r in result["findings"]})

        self.config["validation"]["legacy_archive_manifest_pins"][self.release][self.archived_manifest] = wrong_version
        self.config_path.write_text(json.dumps(self.config))
        async with self.session() as session:
            result = await self.call(session)
            self.assertEqual(result["status"], "fail", result)
            self.assertIn("invalid_archive_pointer", {r["code"] for r in result["findings"]})

    def test_invalid_budget_and_archive_grants(self):
        for options in (
            {"work_budget": {"max_entries": True}},
            {"work_budget": {"max_read_bytes": 64 * 1024**3 + 1}},
            {"legacy_archive_manifest_pins": {"Releases/Other": {self.archived_manifest: "a" * 64}}},
            {"legacy_archive_manifest_pins": {self.release: {self.active_manifest: "a" * 64}}},
            {"legacy_archive_manifest_pins": {self.release: {self.archived_manifest: "A" * 64}}},
        ):
            with self.subTest(options=options):
                self.config_path.write_text(json.dumps({
                    **self.config, "validation": {**self.config["validation"], **options},
                }))
                with self.assertRaises(ValueError):
                    load_project_config(self.config_path, self.job)
