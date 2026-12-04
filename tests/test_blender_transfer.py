"""Synthetic qualification for the Character side of the Blender exchange."""

from io import BytesIO
import json
from pathlib import Path
from shutil import rmtree
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from mcp.server.mcpserver.exceptions import ToolError
from PIL import Image

from artifact_io import plan_sha256, publish_packet, read_pinned
from blender_transfer import TRANSPORT_SCHEMA_URI
from exchange_transport import canonical, digest, read_packet, seal_packet
from examples.structural_exchange_fixture import write_fixture
from lifecycle_validation_fixture import provision_lifecycle_fixture
from server import create_server
from structural_exchange import SCHEMA_URI, TOOL as STANDALONE


def reference_png(color):
    data = BytesIO()
    Image.new("RGB", (4, 4), color).save(data, format="PNG")
    return data.getvalue()


class CharacterTransferTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name)
        self.project, self.job, self.inbox, self.outbox, self.authority = (
            home / name for name in ("project", "job", "blender-out", "character-out", "receipts")
        )
        for path in (self.project, self.job, self.inbox, self.outbox, self.authority):
            path.mkdir()
        self.ids = {"project_id": "synthetic-project", "job_id": "fixture-job"}
        self.config = home / "project.json"
        self.config.write_text(json.dumps({
            **self.ids, "project_root": str(self.project), "candidate_dirs": [], "qc_dirs": [],
            "revision_roots": [], "registry_paths": ["registry.json"],
        }))
        self.policy = home / "exchange.json"
        self.approved = reference_png((250, 7, 86))
        self.dev = reference_png((15, 49, 200))
        self.policy_fields = {
            **self.ids, "blender_workspace": "fixture-blender", "blender_outbox": str(self.inbox),
            "character_outbox": str(self.outbox), "receipt_root": str(self.authority),
            "approved_assets": {"body-front": "registry.json"},
            "development_job_inputs": {"prototype.png": digest(self.dev)},
        }
        self.write_policy()
        self.server = self.create()
        self.fixture_ref = write_fixture(home)
        self.fixture_root = home

    def write_policy(self):
        self.policy.write_text(json.dumps(self.policy_fields))

    def create(self):
        return create_server(self.job, project_config=self.config, blender_transfer_config=self.policy)

    async def call(self, tool, **args):
        request = self.ids | args
        if tool == "import_blender_transfer" and "execution" not in request:
            planned = (await self.server.call_tool(tool, request)).structured_content
            request |= {"execution": "commit", "expected_plan_sha256": planned["plan_sha256"]}
        if tool == "export_character_transfer" and "execution" not in request:
            planned = (await self.server.call_tool(tool, request)).structured_content
            request |= {"execution": "write", "expected_manifest_sha256": planned["manifest_sha256"]}
        return (await self.server.call_tool(tool, request)).structured_content

    def packet(self, views=1, **overrides):
        manifest = {
            "schema": "mcp-artifact-transfer/v1", "transfer_id": str(uuid4()), "source_service": "blender",
            "source_build": "synthetic", "source_workspace": "fixture-blender",
            "destination": {"service": "character", **self.ids},
            "metadata": {"view_order": [f"view-{n}" for n in range(views)]},
            "artifacts": [],
            **overrides,
        }
        files = {}
        for n in range(views):
            structure = json.loads((self.fixture_root / self.fixture_ref["path"]).read_bytes())
            for role, member in structure["members"].items():
                source = self.fixture_root / member["ref"]["path"]
                name = f"view-{n}-{source.name}"
                files[name] = source.read_bytes()
                member["ref"]["path"] = name
                manifest["artifacts"].append(self.descriptor(name, role, files[name], n))
            name = f"view-{n}-structure.json"
            files[name] = canonical(structure)
            manifest["artifacts"].append(self.descriptor(name, "structural_manifest", files[name], n))
        return manifest, files

    @staticmethod
    def descriptor(name, role, data, view):
        return {"name": name, "role": role, "sha256": digest(data), "size_bytes": len(data),
                "metadata": {"view": f"view-{view}"}}

    async def test_opt_in_and_discovery(self):
        default = create_server(self.job, project_config=self.config)
        names = {tool.name for tool in await default.list_tools()}
        self.assertFalse({"import_blender_transfer", "export_character_transfer", "stage_transferred_structure"} & names)
        with self.assertRaisesRegex(ValueError, "standalone"):
            create_server(self.job, project_config=self.config, enable_structural_exchange=True)
        with self.assertRaisesRegex(ValueError, "requires --project-config"):
            create_server(self.job, blender_transfer_config=self.policy)
        context = (await self.server.call_tool("get_context", {"detail": "full"})).structured_content
        for tool in ("import_blender_transfer", "stage_transferred_structure", "export_character_transfer"):
            self.assertIn(tool, context["tools"])
            guide = await self.server.call_tool("get_tool_guide", {"tool_name": tool})
            self.assertEqual(guide.structured_content["status"], "available")
        self.assertNotIn(STANDALONE, context["tools"])
        self.assertNotIn(str(self.inbox), json.dumps(context))
        schemas = {str(resource.uri) for resource in await self.server.list_resources()}
        self.assertTrue({SCHEMA_URI, TRANSPORT_SCHEMA_URI} <= schemas)
        self.assertIn("blender_transfer", context["capabilities"])

    async def test_full_project_inventory_adds_exactly_four_exchange_tools(self):
        root = self.fixture_root / "full-project"
        root.mkdir()
        provision_lifecycle_fixture(root, root, "exchange")
        binding = root / "project.json"
        project = json.loads(binding.read_text())
        self.policy_fields.update(project_id=project["project_id"], job_id=project["job_id"])
        self.policy_fields.pop("approved_assets")
        self.write_policy()
        options = {
            "project_config": binding,
            "comfy_url": "http://127.0.0.1:8188",
            "enable_qwen_reference": True,
            "enable_text_to_image": True,
            "enable_native_inpaint": True,
            "enable_image_to_image": True,
            "enable_multi_reference_generate": True,
            "enable_upscale_detail": True,
            "enable_structure_control": True,
            "enable_geometry_review": True,
            "enable_generation_batches": True,
        }
        baseline = await create_server(root / "job", **options).list_tools()
        exchange = await create_server(root / "job", blender_transfer_config=self.policy, **options).list_tools()
        self.assertEqual(len(baseline), 35)
        self.assertEqual(len(exchange), 39)
        self.assertEqual({tool.name for tool in exchange}, {tool.name for tool in baseline} | {
            "import_blender_transfer", "stage_transferred_structure",
            "link_blender_transfers", "export_character_transfer",
        })

    async def test_single_and_eight_view_import_to_normal_job_tools(self):
        for views in (1, 8):
            with self.subTest(views=views):
                manifest, files = self.packet(views)
                pins = seal_packet(self.inbox, manifest, files)
                imported = await self.call("import_blender_transfer", **pins)
                self.assertEqual(imported["metadata"], manifest["metadata"])
                self.assertEqual([x["name"] for x in imported["artifacts"]], list(files))
                for item in imported["artifacts"]:
                    self.assertEqual(read_pinned(self.job, **{
                        "path": item["ref"]["path"], "expected_sha256": item["ref"]["sha256"],
                    }), files[item["name"]])
                for n in range(views):
                    args = {**pins, "structural_manifest": f"view-{n}-structure.json"}
                    preview = await self.call("stage_transferred_structure", **args)
                    staged = await self.call("stage_transferred_structure", **args, operation="stage",
                                             expected_plan_sha256=preview["plan_sha256"])
                    self.assertEqual(staged["transfer_receipt"], imported["receipt"])
                    beauty = staged["members"]["beauty"]["source_ref"]
                    inspected = await self.call("inspect_file", root="job", path=beauty["path"],
                                                expected_sha256=beauty["sha256"])
                    self.assertEqual(inspected["sha256"], beauty["sha256"])
                # Retain authority and job storage across restarts and mailbox cleanup.
                rmtree(self.inbox / pins["transfer_id"])
                self.server = self.create()
                self.assertEqual(await self.call("import_blender_transfer", **pins), imported)

    async def test_scope_and_non_receipt_inputs_fail_closed(self):
        for fields in ({"source_workspace": "other"},
                       {"destination": {"service": "character", **self.ids, "job_id": "other"}}):
            manifest, files = self.packet(**fields)
            with self.assertRaisesRegex(ToolError, "configured workspace"):
                await self.call("import_blender_transfer", **seal_packet(self.inbox, manifest, files))
        self.assertEqual(list(self.job.iterdir()), [])
        manifest, files = self.packet()
        pins = seal_packet(self.inbox, manifest, files)
        with self.assertRaisesRegex(ToolError, "exact project_id"):
            await self.call("import_blender_transfer", **pins, job_id="other")
        # A caller-writable job packet alone grants no structural authority.
        key = plan_sha256([self.ids["project_id"], self.ids["job_id"], "fixture-blender", pins["transfer_id"]])
        publish_packet(self.job, "blender_import", key,
                       {"manifest.json": canonical(manifest), **{f"files/{k}": v for k, v in files.items()}})
        args = {**pins, "structural_manifest": "view-0-structure.json"}
        with self.assertRaisesRegex(ToolError, "Import the pinned"):
            await self.call("stage_transferred_structure", **args)
        await self.call("import_blender_transfer", **pins)
        with self.assertRaisesRegex(ToolError, "role structural_manifest"):
            await self.call("stage_transferred_structure", **{**args, "structural_manifest": "view-0-beauty.png"})
        with self.assertRaisesRegex(ToolError, "SHA-256"):
            await self.call("stage_transferred_structure", **{**args, "manifest_sha256": "0" * 64})

    async def test_recovery_between_job_commit_and_authority_commit(self):
        manifest, files = self.packet()
        pins = seal_packet(self.inbox, manifest, files)

        def stop_after_job(*args, **kwargs):
            if stop_after_job.committed:
                raise OSError("synthetic interruption")
            result = publish_packet(*args, **kwargs)
            stop_after_job.committed = True
            return result

        stop_after_job.committed = False
        with patch("blender_transfer.publish_packet", side_effect=stop_after_job):
            with self.assertRaisesRegex(ToolError, "synthetic interruption"):
                await self.call("import_blender_transfer", **pins)
        with self.assertRaisesRegex(ToolError, "Import the pinned"):
            await self.call("stage_transferred_structure", **pins, structural_manifest="view-0-structure.json")
        self.assertEqual((await self.call("import_blender_transfer", **pins))["status"], "verified")

    async def test_structural_members_cannot_escape_the_packet(self):
        manifest, files = self.packet()
        name = "view-0-structure.json"
        structure = json.loads(files[name])
        local = self.job / "elsewhere.png"
        local.write_bytes(files["view-0-beauty.png"])
        structure["members"]["beauty"]["ref"]["path"] = local.name
        files[name] = canonical(structure)
        manifest["artifacts"][-1] = self.descriptor(name, "structural_manifest", files[name], 0)
        pins = seal_packet(self.inbox, manifest, files)
        with self.assertRaisesRegex(ToolError, "same transfer"):
            await self.call("import_blender_transfer", **pins)

    async def test_reverse_preserves_approval_and_requires_project_job_and_source_pins(self):
        row = {
            "asset_id": "body-front", "relative_path": "front.png", "filename": "front.png",
            "sha256": digest(self.approved), "approval_status": "APPROVED_REGIONAL_ONLY",
            "approved_scope": ["front silhouette"], "approved_applications": ["framing reference"],
            "approval_evidence": ["disposable fixture"], "superseded_by": None,
        }
        (self.project / "front.png").write_bytes(self.approved)
        (self.job / "prototype.png").write_bytes(self.dev)
        registry = self.project / "registry.json"
        registry.write_bytes(canonical([row]))
        artifacts = [
            {"root": "project", "path": "front.png", "sha256": digest(self.approved),
             "asset_id": "body-front", "name": "front.png", "role": "reference"},
            {"root": "job", "path": "prototype.png", "sha256": digest(self.dev),
             "name": "prototype.png", "role": "development"},
        ]
        args = {"transfer_id": str(uuid4()), "artifacts": artifacts}
        for field in ("job_id", "project_id"):
            with self.assertRaisesRegex(ToolError, "exact project_id"):
                await self.call("export_character_transfer", **args, **{field: "other"})
        with self.assertRaisesRegex(ToolError, "development source"):
            await self.call("export_character_transfer", **{**args, "artifacts": [
                {**artifacts[1], "sha256": "0" * 64},
            ]})
        (self.job / "prototype.png").write_bytes(b"changed")
        with self.assertRaisesRegex(ToolError, "SHA-256 does not match"):
            await self.call("export_character_transfer", **args)
        self.assertEqual(list(self.outbox.iterdir()), [])
        (self.job / "prototype.png").write_bytes(self.dev)
        receipt = await self.call("export_character_transfer", **args)
        self.assertEqual(await self.call("export_character_transfer", **args), receipt)
        manifest, payloads = read_packet(self.outbox, args["transfer_id"], receipt["manifest_sha256"])
        self.assertEqual(manifest["destination"], {"service": "blender", "workspace_id": "fixture-blender"})
        self.assertEqual(manifest["metadata"], self.ids)
        self.assertEqual(manifest["artifacts"][0]["metadata"]["authority"]["row"], row)
        self.assertEqual(manifest["artifacts"][1]["metadata"]["authority"]["approval_status"], "UNAPPROVED")
        self.assertEqual(payloads, {"front.png": self.approved, "prototype.png": self.dev})
        registry.write_bytes(canonical([{**row, "superseded_by": "successor"}]))
        with self.assertRaisesRegex(ToolError, "active approved"):
            await self.call("export_character_transfer", **args)

    async def test_reverse_accepts_configured_content_id_and_checks_source_identity(self):
        prefix = "DAISY-SHA256-"
        pin = digest(self.approved)
        asset_id = prefix + pin
        wrong_digest_id = prefix + digest(self.dev)
        config = json.loads(self.config.read_text())
        config["publication_asset_id_policy"] = {"scheme": "sha256", "prefix": prefix}
        self.config.write_text(json.dumps(config))

        grants = self.policy_fields["approved_assets"]
        grants["approved/legacy-front.png"] = "registry.json"
        for invalid in ("OTHER-" + pin, prefix + pin.upper(), asset_id + "0"):
            with self.subTest(invalid=invalid):
                grants[invalid] = "registry.json"
                self.write_policy()
                with self.assertRaises(ValueError):
                    self.create()
                del grants[invalid]
        grants.update(dict.fromkeys((asset_id, wrong_digest_id), "registry.json"))
        self.write_policy()
        self.server = self.create()

        row = {
            "asset_id": asset_id, "relative_path": "front.png", "sha256": pin,
            "approval_status": "APPROVED_REGIONAL_ONLY", "approved_scope": ["front silhouette"],
            "approval_evidence": ["disposable fixture"], "superseded_by": None,
        }
        registry = self.project / "registry.json"
        (self.project / "front.png").write_bytes(self.approved)
        artifact = {"root": "project", "path": "front.png", "sha256": pin,
                    "asset_id": asset_id, "name": "front.png", "role": "reference"}
        transfer_id = str(uuid4())
        for denied, error in ((prefix + "0" * 64, "explicitly granted"),
                              (wrong_digest_id, "verified encoded SHA-256")):
            with self.subTest(denied=denied):
                registry.write_bytes(canonical([{**row, "asset_id": denied}]))
                with self.assertRaisesRegex(ToolError, error):
                    await self.call("export_character_transfer", transfer_id=transfer_id,
                                    artifacts=[{**artifact, "asset_id": denied}])
        self.assertEqual(list(self.outbox.iterdir()), [])

        registry.write_bytes(canonical([row]))
        receipt = await self.call("export_character_transfer", transfer_id=transfer_id, artifacts=[artifact])
        manifest, payloads = read_packet(self.outbox, transfer_id, receipt["manifest_sha256"])
        self.assertEqual(payloads, {"front.png": self.approved})
        self.assertEqual(manifest["artifacts"][0]["metadata"]["authority"], {
            "kind": "registry_approval", "project_id": self.ids["project_id"],
            "registry": {"path": "registry.json", "sha256": digest(registry.read_bytes())}, "row": row,
        })

    async def test_replaced_mailbox_and_mismatched_policy_fail_closed(self):
        self.policy_fields["job_id"] = "other"
        self.write_policy()
        with self.assertRaisesRegex(ValueError, "exact bound"):
            self.create()
        self.policy_fields["job_id"] = self.ids["job_id"]
        self.policy_fields["receipt_root"] = str(self.job)
        self.write_policy()
        with self.assertRaisesRegex(ValueError, "outside"):
            self.create()
        manifest, files = self.packet()
        self.inbox.rename(self.inbox.with_name("old-blender-out"))
        self.inbox.mkdir()
        pins = seal_packet(self.inbox, manifest, files)
        with self.assertRaisesRegex(ToolError, "configured directory changed"):
            await self.call("import_blender_transfer", **pins)
