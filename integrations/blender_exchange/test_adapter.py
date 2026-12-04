import base64
import copy
from dataclasses import replace
import json
from pathlib import Path
from struct import pack
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from exchange_transport import digest, read_packet, seal_packet

from .adapter import Config, Exchange, register
from .workspace_export import generate


class BlenderExchangeTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.job = str(uuid4())
        self.scene_pin = digest(b"synthetic scene")
        self.transfer = str(uuid4())
        self.config = Config(
            "workspace", "project", "job", "synthetic-build",
            self.root / "exports", self.root / "import", self.root / "blender-out",
            self.root / "character-out", None, {self.job: self.scene_pin}, True,
        )
        self.outputs = self.root / "outputs"
        for root in (self.config.workspace_exports, self.config.workspace_inbox,
                     self.config.blender_outbox, self.config.character_outbox, self.outputs):
            root.mkdir()
        self.data = b"\x89PNG\r\n\x1a\n" + pack(">I4sII", 13, b"IHDR", 384, 256) + bytes(135000)
        self.names = [f"frame-{number:04}.png" for number in range(1, 9)]
        self.status = {
            "job_id": self.job, "state": "succeeded", "evidence": {"fixture": True},
            "plan": {"input_sha256": self.scene_pin, "width": 384, "height": 256},
            "artifacts": [
                {"name": name, "sha256": digest(self.data + name.encode()), "bytes": len(self.data) + len(name)}
                for name in self.names
            ],
        }
        self.calls = []
        self.exchange = Exchange(self.config, self.broker)

    def broker(self, _path, request):
        self.calls.append(request["action"])
        if request["action"] == "status":
            return copy.deepcopy(self.status)
        name = request["artifact"]
        raw = self.data + name.encode()
        offset = request["offset"]
        chunk = raw[offset:offset + 128 * 1024]
        end = offset + len(chunk)
        return {"artifact": name, "sha256": digest(raw), "offset": offset, "total_bytes": len(raw),
                "next_offset": end if end < len(raw) else None, "base64": base64.b64encode(chunk).decode()}

    def export(self, action, pin=None, **options):
        inputs = dict(source="broker", broker_job_id=self.job, frames=None, metadata=None, source_pin=None)
        inputs.update(options)
        return self.exchange.export(action, self.transfer, pin, **inputs)

    async def test_registration_is_opt_in(self):
        try:
            from mcp.server.mcpserver import MCPServer
        except ModuleNotFoundError:
            from mcp.server.fastmcp import FastMCP as MCPServer
        server = MCPServer("test-exchange")
        register(server, None)
        self.assertEqual(await server.list_tools(), [])
        register(server, self.config)
        tools = await server.list_tools()
        self.assertEqual([tool.name for tool in tools], ["blender_artifact_exchange"])
        self.assertIn("manifest_sha256", tools[0].model_dump(by_alias=True)["inputSchema"]["properties"])

    def test_completed_broker_exports_ordered_frames_and_replays_without_broker(self):
        frames = self.names[::-1]
        plan = self.export("plan", frames=frames)
        self.assertEqual(self.calls, ["status"])
        self.assertEqual(list(self.config.blender_outbox.iterdir()), [])
        self.assertEqual(plan["manifest"]["metadata"]["view_order"], frames)
        pin = plan["manifest_sha256"]
        self.assertEqual(self.export("status", pin)["state"], "not_committed")
        self.assertEqual(self.export("commit", pin, frames=frames)["state"], "committed")
        _, files = read_packet(self.config.blender_outbox, self.transfer, pin)
        self.assertEqual(files, {name: self.data + name.encode() for name in frames})
        self.assertEqual(self.calls.count("result"), 16)
        self.exchange = Exchange(self.config, None)
        self.assertEqual(self.export("commit", pin, frames=frames), self.export("status", pin))

    def test_stale_plan_and_broker_chunk_failure_leave_no_commit(self):
        plan = self.export("plan", frames=self.names[:1])
        with self.assertRaisesRegex(ValueError, "no longer matches"):
            self.export("commit", plan["manifest_sha256"], frames=self.names[1:2])
        broker = self.exchange.broker

        def corrupt(path, request):
            result = broker(path, request)
            if request["action"] == "result":
                result["next_offset"] = 1
            return result

        self.exchange.broker = corrupt
        with self.assertRaisesRegex(ValueError, "continuation"):
            self.export("commit", plan["manifest_sha256"], frames=self.names[:1])
        self.assertEqual(list(self.config.blender_outbox.iterdir()), [])
        self.exchange.broker = broker
        self.assertEqual(self.export("commit", plan["manifest_sha256"], frames=self.names[:1])["state"], "committed")

    def test_broker_grant_requires_succeeded_job_and_exact_input(self):
        with self.assertRaisesRegex(ValueError, "outside"):
            self.export("plan", broker_job_id=str(uuid4()))
        self.assertEqual(self.calls, [])
        self.status["state"] = "rendered"
        with self.assertRaisesRegex(ValueError, "successful"):
            self.export("plan")
        self.status["state"] = "succeeded"
        self.status["plan"]["input_sha256"] = digest(b"another scene")
        with self.assertRaisesRegex(ValueError, "configured grant"):
            self.export("plan")

    def test_workspace_packet_preserves_blender_outputs_and_structural_sidecar(self):
        (self.outputs / "beauty.png").write_bytes(self.data)
        (self.outputs / "structural.json").write_text(json.dumps({"synthetic": True}))
        members = [{"name": "beauty.png", "role": "beauty"},
                   {"name": "structural.json", "role": "structural_manifest"}]
        with patch.dict(sys.modules, {"bpy": SimpleNamespace(app=SimpleNamespace(version_string="fixture"))}):
            sealed = generate(self.config, self.outputs, self.transfer, members, {"view_order": ["front"]})
        args = dict(source="workspace", broker_job_id=None, source_pin=sealed["manifest_sha256"])
        plan = self.export("plan", **args)
        self.assertEqual(plan["manifest_sha256"], sealed["manifest_sha256"])
        result = self.export("commit", plan["manifest_sha256"], **args)
        self.assertEqual(result["manifest"]["metadata"]["blender_version"], "fixture")
        self.assertEqual([item["name"] for item in result["manifest"]["artifacts"]],
                         ["beauty.png", "structural.json"])
        self.assertEqual(self.calls, [])

    def test_workspace_export_rejects_symlink(self):
        (self.outputs / "real.png").write_bytes(self.data)
        (self.outputs / "linked.png").symlink_to("real.png")
        with patch.dict(sys.modules, {"bpy": SimpleNamespace(app=SimpleNamespace(version_string="fixture"))}):
            with self.assertRaises(OSError):
                generate(self.config, self.outputs, self.transfer, [{"name": "linked.png", "role": "beauty"}], {})

    def reverse_packet(self, **overrides):
        manifest = {
            "schema": "mcp-artifact-transfer/v1", "transfer_id": str(uuid4()),
            "source_service": "character", "source_build": "fixture",
            "source_workspace": "project/job", "destination": {"service": "blender", "workspace_id": "workspace"},
            "metadata": {"project_id": "project", "job_id": "job"}, "artifacts": [{
                "name": "review.png", "size_bytes": len(self.data), "sha256": digest(self.data),
                "role": "review", "metadata": {"authority": {"fixture": "approved"}},
            }],
        }
        manifest.update(overrides)
        return seal_packet(self.config.character_outbox, manifest, {"review.png": self.data})

    def test_reverse_preserves_authority_and_recovers_after_peer_removal(self):
        receipt = self.reverse_packet()
        imported = self.exchange.import_packet(receipt["transfer_id"], receipt["manifest_sha256"])
        self.assertEqual(imported["manifest"]["artifacts"][0]["metadata"]["authority"], {"fixture": "approved"})
        relative = imported["workspace_refs"][0]["path"]
        self.assertEqual((self.config.workspace_inbox / relative).read_bytes(), self.data)
        (self.config.character_outbox / receipt["transfer_id"]).rename(self.root / "removed")
        self.assertEqual(imported, self.exchange.import_packet(receipt["transfer_id"], receipt["manifest_sha256"]))

    def test_reverse_is_disabled_without_operator_opt_in(self):
        receipt = self.reverse_packet()
        exchange = Exchange(replace(self.config, allow_import=False))
        with self.assertRaisesRegex(ValueError, "disabled"):
            exchange.import_packet(receipt["transfer_id"], receipt["manifest_sha256"])
        self.assertEqual(list(self.config.workspace_inbox.iterdir()), [])

    def test_configuration_rejects_overlapping_or_symlink_roots(self):
        path = self.root / "config.json"
        keys = (
            "workspace_id", "character_project_id", "character_job_id", "source_build",
            "workspace_exports", "workspace_inbox", "blender_outbox", "character_outbox",
        )
        data = {key: str(getattr(self.config, key)) for key in keys}
        path.write_text(json.dumps(data))
        self.assertFalse(Config.load(path).allow_import)
        link = self.root / "link"
        link.symlink_to(self.config.workspace_exports, target_is_directory=True)
        for directory in (link, self.config.character_outbox):
            path.write_text(json.dumps({**data, "workspace_exports": str(directory)}))
            with self.assertRaises(ValueError):
                Config.load(path)

    def test_reverse_denies_wrong_source_destination_and_stale_pin(self):
        for overrides in ({"source_workspace": "other"},
                          {"metadata": {"project_id": "another", "job_id": "job"}},
                          {"destination": {"service": "blender", "workspace_id": "other"}}):
            receipt = self.reverse_packet(**overrides)
            with self.assertRaisesRegex(ValueError, "scope"):
                self.exchange.import_packet(receipt["transfer_id"], receipt["manifest_sha256"])
        receipt = self.reverse_packet()
        with self.assertRaises(ValueError):
            self.exchange.import_packet(receipt["transfer_id"], "f" * 64)
        self.assertEqual(list(self.config.workspace_inbox.iterdir()), [])
