"""Exercise both exchange adapters over loopback MCP with disposable local data."""

import argparse
import asyncio
from contextlib import asynccontextmanager
import json
from pathlib import Path
from shutil import copytree
import socket
from uuid import NAMESPACE_URL, uuid5

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.server.mcpserver import MCPServer
from PIL import Image
import uvicorn

from exchange_transport import canonical, digest
from integrations.blender_exchange.adapter import Config, register
from server import create_server

PROJECT = "exchange-test"
JOB = "media"
WORKSPACE = "exchange-blender"
IDS = {"project_id": PROJECT, "job_id": JOB}
ANGLES = list(range(0, 360, 45))


def key(name):
    return str(uuid5(NAMESPACE_URL, f"character-mcp-exchange-fixture/{name}"))


def write_json(path, data):
    path.write_text(json.dumps(data, sort_keys=True, indent=2), encoding="utf-8")


@asynccontextmanager
async def endpoint(mcp):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(mcp.streamable_http_app(), log_level="warning"))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    if task.done():
                        await task
                        raise RuntimeError("Disposable MCP server exited during startup.")
                    await asyncio.sleep(0.01)
            yield f"http://127.0.0.1:{port}/mcp"
        finally:
            server.should_exit = True
            await task


@asynccontextmanager
async def client(url):
    async with streamable_http_client(url) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        yield session


class Acceptance:
    def __init__(self, sources, output):
        self.sources = sources.resolve()
        self.output = output.resolve()
        self.calls = []
        self.evidence = {"views": []}

    async def call(self, session, name, args, *, rejected=False):
        result = await session.call_tool(name, args)
        self.calls.append({"name": name, "arguments": args, "is_error": result.is_error})
        if rejected:
            assert result.is_error, (name, args, result)
            return
        assert not result.is_error, (name, args, result)
        if result.structured_content is not None:
            return result.structured_content
        return json.loads(result.content[0].text)

    def plan_fixture(self):
        copied_sources = self.output / "workspace-sources"
        copytree(self.sources, copied_sources)
        self.sources = copied_sources
        native = copied_sources / "native-rgb"
        native.mkdir()
        original = native / "studio.png"
        Image.new("RGB", (1024, 1536), (19, 62, 142)).save(original)
        self.native_pin = digest(original.read_bytes())
        (native / "exchange-source.json").write_bytes(canonical({
            "artifacts": [{
                "name": original.name, "role": "studio", "sha256": self.native_pin,
                "size_bytes": original.stat().st_size, "metadata": {"canvas": {"width": 1024, "height": 1536}},
            }],
            "metadata": {"view_id": "native-rgb", "camera_id": "native", "framing": "test", "view_angle_degrees": 0},
        }))
        for name in ("blender-out", "character-out", "character-job", "character-project", "receipts", "blender-in"):
            (self.output / name).mkdir()
        dirs = {name.replace("-", "_"): str(self.output / name) for name in (
            "blender-out", "character-out", "character-job", "character-project", "receipts", "blender-in"
        )}
        reference = Path(dirs["character_project"]) / "synthetic-approved.png"
        Image.new("RGB", (1024, 1536), (19, 62, 142)).save(reference)
        self.reference_pin = digest(reference.read_bytes())
        write_json(Path(dirs["character_project"]) / "registry.json", [{
            "asset_id": "SYNTHETIC-REFERENCE", "relative_path": reference.name,
            "sha256": self.reference_pin, "approval_status": "APPROVED_REGIONAL_ONLY",
            "approved_scope": "synthetic prop outline only", "approval_evidence": "test fixture",
            "superseded_by": None,
        }])
        binding = self.output / "binding.json"
        write_json(binding, {
            **IDS, "project_root": dirs["character_project"], "candidate_dirs": [], "qc_dirs": [],
            "revision_roots": [], "registry_paths": ["registry.json"],
        })
        policy = self.output / "exchange.json"
        write_json(policy, {
            **IDS, "blender_workspace": WORKSPACE, "blender_outbox": dirs["blender_out"],
            "character_outbox": dirs["character_out"], "receipt_root": dirs["receipts"],
            "approved_assets": {"SYNTHETIC-REFERENCE": "registry.json"},
        })
        blender_policy = self.output / "blender.json"
        write_json(blender_policy, {
            "workspace_id": WORKSPACE, "character_project_id": PROJECT, "character_job_id": JOB,
            "source_build": "fixture-v1", "workspace_exports": str(self.sources),
            "workspace_inbox": dirs["blender_in"], "blender_outbox": dirs["blender_out"],
            "character_outbox": dirs["character_out"], "allow_import": True,
        })
        self.blender_config = Config.load(blender_policy)
        self.character_args = {
            "edit_root": dirs["character_job"], "project_config": binding, "blender_transfer_config": policy,
            "enable_geometry_review": True,
        }

    def blender(self):
        server = MCPServer("Blender Exchange Fixture")
        register(server, self.blender_config)
        return server

    async def export_view(self, blender, name, angle):
        catalog = await self.call(blender, "blender_artifact_exchange", {"action": "inspect_source", "workspace_source_id": name})
        plan_args = {"transfer_id": key(name), "source": "catalog", "workspace_source_id": name, "source_manifest_sha256": catalog["catalog_sha256"]}
        plan = await self.call(blender, "blender_artifact_exchange", {"action": "plan", **plan_args})
        pins = {"transfer_id": plan_args["transfer_id"], "manifest_sha256": plan["manifest_sha256"]}
        commit = await self.call(blender, "blender_artifact_exchange", {
            "action": "commit", **plan_args, "manifest_sha256": pins["manifest_sha256"],
        })
        assert [row["sha256"] for row in commit["manifest"]["artifacts"]] == [
            row["sha256"] for row in plan["manifest"]["artifacts"]
        ]
        assert commit["manifest"]["metadata"]["view_angle_degrees"] == angle
        return pins, commit

    async def run(self):
        self.plan_fixture()
        async with endpoint(self.blender()) as b, endpoint(create_server(**self.character_args)) as c:
            async with client(b) as blender, client(c) as character:
                context = await self.call(character, "get_context", {"detail": "full"})
                assert context["binding"]["project_id"] == PROJECT
                assert "stage_structural_exchange" not in context["tools"]
                assert "stage_transferred_structure" in context["tools"]
                assert "blender_artifact_exchange" in {row.name for row in (await blender.list_tools()).tools}
                listing = await self.call(blender, "blender_artifact_exchange", {"action": "list_sources", "limit": 4})
                assert listing["total"] == 9 and listing["next_offset"] == 4
                native_pins, _ = await self.export_view(blender, "native-rgb", 0)
                native_args = {**IDS, **native_pins}
                native_plan = await self.call(character, "import_blender_transfer", native_args)
                await self.call(character, "import_blender_transfer", {
                    **native_args, "execution": "commit", "expected_plan_sha256": "0" * 64,
                }, rejected=True)
                native = await self.call(character, "import_blender_transfer", {
                    **native_args, "execution": "commit", "expected_plan_sha256": native_plan["plan_sha256"],
                })
                ref = native["artifacts"][0]["ref"]
                header = await self.call(character, "inspect_file", {
                    "root": "job", "path": ref["path"], "expected_sha256": self.native_pin, "preview": False,
                })
                self.evidence["native_rgb"] = {"reference": ref, "readback_sha256": header["sha256"],
                                               "canvas": [1024, 1536]}
                assert header["sha256"] == self.native_pin
                receipts = []
                for angle in ANGLES:
                    source_id = f"view-{angle:03d}"
                    pins, export = await self.export_view(blender, source_id, angle)
                    args = {**IDS, **pins}
                    await self.call(character, "import_blender_transfer", {**args, "job_id": "incorrect"}, rejected=True)
                    import_plan = await self.call(character, "import_blender_transfer", args)
                    receipt = await self.call(character, "import_blender_transfer", {**args, "execution": "commit", "expected_plan_sha256": import_plan["plan_sha256"]})
                    refs = {row["name"]: row["ref"] for row in receipt["artifacts"]}
                    assert len(refs) == len(export["manifest"]["artifacts"])
                    for name, ref in refs.items():
                        assert ref["sha256"] == digest((self.sources / source_id / name).read_bytes())
                    stage = {**args, "structural_manifest": "manifest.json"}
                    preview = await self.call(character, "stage_transferred_structure", stage)
                    staged = await self.call(character, "stage_transferred_structure", {
                        **stage, "operation": "stage", "expected_plan_sha256": preview["plan_sha256"],
                    })
                    assert staged["status"] == "verified"
                    assert staged["members"]["float_depth"]["conditioning_ref"]["sha256"]
                    assert staged["camera"] == json.loads((self.sources / source_id / "manifest.json").read_text())["camera"]
                    if angle == 0:
                        rendered = staged["members"]["beauty"]["source_ref"]
                        mask = staged["members"]["alpha"]["conditioning_ref"]
                        comparison = await self.call(character, "compare_native_views", {"views": [{
                            "label": "staged native comparison", "reference": rendered,
                            "candidate": refs["beauty.png"], "reference_mask": mask, "candidate_mask": mask,
                        }]})
                        self.evidence["staged_comparison"] = {"reference": rendered, "mask": mask,
                                                               "result": comparison}
                    receipts.append((args, receipt, refs))
                    self.evidence["views"].append({"angle": angle, "receipt": receipt["receipt"], "staged": staged["receipt"]})
                group_args = {
                    **IDS, "group_id": key("turnaround"),
                    "expected_views": [f"view-{angle:03d}" for angle in ANGLES],
                    "views": [{
                        "view_id": f"view-{angle:03d}", "transfer_id": args["transfer_id"],
                        "manifest_sha256": args["manifest_sha256"],
                    } for angle, (args, _, _) in zip(ANGLES, receipts, strict=True)],
                }
                await self.call(character, "link_blender_transfers", {
                    **group_args, "views": group_args["views"][:-1],
                }, rejected=True)
                parent = await self.call(character, "link_blender_transfers", group_args)
                assert [v["view_id"] for v in parent["views"]] == group_args["expected_views"]
                assert not parent["partial"]
                self.evidence["group"] = parent["receipt"]
                await self.consume_and_reverse(character, blender, receipts)
        async with endpoint(create_server(**self.character_args)) as c, client(c) as character:
            args, original, _ = receipts[0]
            assert original == await self.call(character, "import_blender_transfer", {**args, "execution": "status"})
        self.evidence["result"] = "passed"
        write_json(self.output / "evidence.json", self.evidence)
        write_json(self.output / "requests.json", self.calls)

    async def consume_and_reverse(self, character, blender, receipts):
        ref = receipts[0][2]["original-render.png"]
        inspected = await self.call(character, "inspect_file", {"root": "job", "path": ref["path"], "expected_sha256": ref["sha256"], "preview": False})
        assert inspected["sha256"] == ref["sha256"]
        views = [
            {"label": f"{angle} deg", "reference": refs["beauty.png"], "candidate": refs["clay.png"]}
            for angle, (_, _, refs) in zip(ANGLES, receipts, strict=True)
        ]
        card = await self.call(character, "build_review_card", {
            "views": views, "presentation": {"layout": "eight_view", "sheet_size": [1024, 1024]},
        })
        self.evidence["card"] = card
        args = {
            **IDS, "transfer_id": key("reverse"), "artifacts": [{
                "name": "reference.png", "role": "reference", "root": "project",
                "path": "synthetic-approved.png", "sha256": self.reference_pin, "asset_id": "SYNTHETIC-REFERENCE",
            }],
        }
        reverse_plan = await self.call(character, "export_character_transfer", args)
        receipt = await self.call(character, "export_character_transfer", {
            **args, "execution": "write", "expected_manifest_sha256": reverse_plan["manifest_sha256"],
        })
        request = {"action": "import", "transfer_id": args["transfer_id"], "manifest_sha256": receipt["manifest_sha256"]}
        result = await self.call(blender, "blender_artifact_exchange", request)
        assert result == await self.call(blender, "blender_artifact_exchange", request)
        artifact = result["manifest"]["artifacts"][0]
        assert artifact["sha256"] == self.reference_pin
        assert artifact["metadata"]["authority"]["row"]["approved_scope"] == "synthetic prop outline only"
        self.evidence["reverse"] = {"reference": result["workspace_refs"][0], "approval": "synthetic prop outline only"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", type=Path)
    parser.add_argument("output", type=Path)
    options = parser.parse_args()
    options.output.mkdir(exist_ok=False)
    asyncio.run(Acceptance(options.sources, options.output).run())
