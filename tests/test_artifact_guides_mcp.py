"""Run published guide examples through a Streamable HTTP MCP client."""

import json
import re
import unittest
from hashlib import sha256
from pathlib import Path

from mcp.types import ImageContent
from PIL import Image

from server import create_server
from test_project_stage import ProjectSession

GUIDES = Path(__file__).resolve().parents[1] / "docs" / "mcp-guides"


def guide_calls(tool):
    guide = (GUIDES / f"{tool}.md").read_text(encoding="utf-8")
    return [json.loads(block) for block in re.findall(r"^~~~json\n(.*?)\n~~~$", guide, re.M | re.S)]


def resolve(value, names):
    if isinstance(value, str) and value.startswith("$"):
        head, _, key = value[1:].partition("[")
        fields = head.split(".")
        if key:
            fields.append(key.removesuffix("]"))
        result = names
        for field in fields:
            result = result[int(field)] if isinstance(result, list) else result[field]
        return result
    if isinstance(value, list):
        return [resolve(item, names) for item in value]
    if isinstance(value, dict):
        base = resolve(value["$extend"], names) if "$extend" in value else {}
        return {**base, **{key: resolve(item, names) for key, item in value.items() if key != "$extend"}}
    return value


class ArtifactGuidesTest(ProjectSession, unittest.IsolatedAsyncioTestCase):
    def job_ref(self, relative):
        return {"path": relative, "sha256": sha256((self.job / relative).read_bytes()).hexdigest()}

    def fixtures(self):
        project_release = self.project / "Release"
        (project_release / "Candidates").mkdir(parents=True)
        (project_release / "rear_v.1.0.png").write_bytes(self.original)
        (project_release / "SET_MANIFEST.json").write_text(json.dumps({
            "status": "approved_active",
            "release_version": "v1.0",
            "members": [{"published_filename": "rear_v.1.0.png", "sha256": self.pin}],
        }), encoding="utf-8")
        (project_release / "Candidates" / "old.png").write_bytes(self.original)
        (project_release / "Candidates" / "old.png.json").write_text("{}", encoding="utf-8")
        (project_release / "Candidates" / "notes.md").write_text("fixture notes", encoding="utf-8")

        (self.job / "prompt.txt").write_text("Synthetic prompt č\n", encoding="utf-8")
        (self.job / "graph.json").write_text(json.dumps({
            "1": {"class_type": "LoadImage", "inputs": {"image": "replace.png"}},
            "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "replace"}},
        }), encoding="utf-8")
        base = Image.new("RGB", (4, 3), (0, 0, 10))
        patch = Image.new("RGBA", (4, 3), (12, 0, 10, 0))
        permission = Image.new("L", (4, 3))
        permission.putpixel((1, 1), 255)
        expected = base.copy()
        expected.putpixel((1, 1), (12, 0, 10))
        for name, image in (("base", base), ("patch", patch), ("mask", permission), ("expected", expected)):
            image.save(self.job / f"{name}.png")

        job_candidate = self.job / "Release/Candidates/rear-r01.png"
        job_candidate.parent.mkdir(parents=True)
        job_candidate.write_bytes(self.original)
        return {
            "source_sha256": self.pin,
            "review_source_sha256": self.job_ref("Release/Candidates/rear-r01.png")["sha256"],
            **{f"{name}_ref": self.job_ref(f"{name}.png") for name in ("base", "patch", "mask", "expected")},
            "prompt_ref": self.job_ref("prompt.txt"), "workflow_ref": self.job_ref("graph.json"),
        }

    async def execute(self, session, example, names, *, args_name=None):
        args = resolve(example["arguments"], names)
        if args_name:
            names[args_name] = args
        response = await session.call_tool(example["tool"], args)
        self.assertFalse(response.is_error, response)
        self.assertIsNotNone(response.structured_content, response)
        self.assertEqual(json.loads(response.content[0].text), response.structured_content)
        names[example["save"]] = response.structured_content
        return response

    async def test_staging_packets_replay_and_export(self):
        self.assertCountEqual(
            [tool.name for tool in await create_server().list_tools()],
            ["get_context", "get_tool_guide"],
        )
        names = {"fixture": self.fixtures()}
        async with self.session() as session:
            tools = {tool.name: tool for tool in (await session.list_tools()).tools}
            for tool, field in (
                ("artifact_source_packet", "status"), ("artifact_stage_packet", "status"),
                ("artifact_verify_replay", "status"), ("export_job_results", "status"),
            ):
                self.assertIn(field, tools[tool].output_schema["properties"])
            for tool, args_name in (
                ("stage_project_inputs", None),
                ("artifact_source_packet", "source_args"),
                ("artifact_stage_packet", "packet_args"),
                ("artifact_verify_replay", "replay_args"),
                ("export_job_results", None),
            ):
                calls = guide_calls(tool)
                if tool == "artifact_verify_replay":
                    calls = calls[:3]
                for index, call in enumerate(calls):
                    result = await self.execute(session, call, names, args_name=args_name if index == 0 else None)
                    images = [block for block in result.content if isinstance(block, ImageContent)]
                    if call["save"] in {"export_write", "export_retry"}:
                        self.assertEqual([block.mime_type for block in images], ["image/png"])
                    else:
                        self.assertEqual(images, [])
                self.assertEqual(names[calls[-1]["save"]], names[calls[-2]["save"]])

        self.assertEqual(names["stage_write"], names["stage_retry"])
        self.assertEqual(names["source_write"]["artifacts"]["crops"][0]["size"], [3, 2])
        packet = names["packet_write"]
        self.assertEqual(packet["status"], "verified")
        self.assertNotIn("prompt_id", packet)
        for receipt in packet["receipts"]:
            self.assertTrue(receipt["byte_exact"])
            self.assertEqual(self.job_ref(receipt["path"])["sha256"], receipt["sha256"])
        workflow_path = next(row["path"] for row in packet["receipts"] if row["path"].endswith("/workflow.json"))
        graph = json.loads((self.job / workflow_path).read_bytes())
        self.assertEqual(graph["2"]["inputs"]["text"], "Synthetic prompt č\n")
        replay = names["replay_write"]
        self.assertEqual(replay["status"], "written")
        self.assertTrue(replay["metrics"]["file_match"])
        self.assertEqual(replay["metrics"]["changed_bounds"], [1, 1, 2, 2])
        exported = names["export_write"]
        self.assertEqual(exported, names["export_retry"])
        self.assertEqual(exported["status"], "complete")
        for row in exported["outputs"]:
            self.assertEqual(sha256((self.project / row["destination"]).read_bytes()).hexdigest(),
                             row["destination_sha256"])

    async def test_existing_receipt_example_checks_local_files_only(self):
        fixture = self.fixtures()
        # This is a local record-format fixture, with no claimed execution or server history.
        prompt_id = "synthetic-prompt"
        record = {
            "status": "completed", "prompt_id": prompt_id,
            "graph": json.loads((self.job / "graph.json").read_bytes()),
            "inputs": [fixture["base_ref"]], "outputs": [fixture["expected_ref"]],
        }
        (self.job / "test-job-record.json").write_text(json.dumps(record), encoding="utf-8")
        names = {"execution": {"prompt_id": prompt_id, "receipt_ref": self.job_ref("test-job-record.json")}}
        plan, write, retry = guide_calls("artifact_verify_replay")[3:]
        async with self.session() as session:
            await self.execute(session, plan, names, args_name="receipt_args")
            await self.execute(session, write, names)
            await self.execute(session, retry, names)
        self.assertEqual(names["receipt_plan"]["status"], "verified")
        self.assertEqual(names["receipt_write"], names["receipt_retry"])
        result = names["receipt_write"]
        self.assertEqual(result["status"], "written")
        self.assertEqual(result["live_history"], {"status": "unchecked"})
        self.assertEqual(result["metrics"]["local_check"], "verified")
        self.assertEqual(set(result["artifacts"]), {"evidence.json"})
        stored = json.loads((self.job / result["artifacts"]["evidence.json"]).read_bytes())
        self.assertNotIn("live_history", stored)

    async def test_preparation_review_and_publication(self):
        names = {"fixture": self.fixtures(), "owner": {}}
        prepare = guide_calls("prepare_candidates")
        approval = guide_calls("prepare_approval_set")
        publish = guide_calls("publish_approved_set")
        async with self.session() as session:
            tools = {tool.name: tool for tool in (await session.list_tools()).tools}
            for tool in ("prepare_approval_set", "publish_approved_set"):
                self.assertIn("state", tools[tool].output_schema["properties"])
            for call in prepare:
                await self.execute(session, call, names)
            seed = names["prepare_write"]["seeds"][0]
            staged = await session.call_tool("stage_project_inputs", {
                "project_id": "character", "job_id": "test-edit",
                "inputs": [{"role": "seed", "project_path": seed["seed_path"], "expected_sha256": seed["sha256"]}],
            })
            self.assertEqual(staged.structured_content["status"], "planned")
            for review, publication, owner_key in (
                (approval[:3], publish[:4], "first"),
                (approval[3:], publish[4:], "supersession"),
            ):
                for call in review:
                    await self.execute(session, call, names)
                reviewed = names["approval_write" if owner_key == "first" else "carry_write"]
                # Authorization input for a disposable synthetic test only.
                names["owner"][owner_key] = {
                    "mode": "caller_attested", "review_manifest_sha256": reviewed["review_manifest_sha256"],
                    "release_version": reviewed["manifest"]["release_version"], "date": "2026-01-03",
                    "scope": "Synthetic fixture only", "intended_use": "Contract test",
                    "limitations": ["Disposable files"], "evidence_reference": "Synthetic test scenario",
                }
                self.assertEqual(names[review[-1]["save"]], reviewed)
                await self.execute(session, publication[0], names)
                draft = names[publication[0]["save"]]
                self.assertIsNone(draft["write_arguments"])
                names["owner"][owner_key]["publication_review_sha256"] = draft["publication_review_sha256"]
                for call in publication[1:]:
                    await self.execute(session, call, names)
                self.assertEqual(names[publication[-1]["save"]], names[publication[-2]["save"]])

        prepared = names["prepare_write"]
        self.assertEqual(prepared, names["prepare_retry"])
        self.assertEqual(prepared["verification"], "verified")
        self.assertEqual(prepared["archive_count"], 2)
        self.assertTrue((self.project / "Release/Candidates/notes.md").exists())
        self.assertEqual(names["approval_write"], names["approval_retry"])
        first = names["first_write"]
        later = names["supersession_write"]
        self.assertEqual(later["previous_manifest_sha256"], first["new_manifest_sha256"])
        self.assertEqual(self.job_ref(later["manifest_path"])["sha256"], later["new_manifest_sha256"])
        self.assertEqual(self.job_ref(later["archive"]["archived_manifest_path"])["sha256"], first["new_manifest_sha256"])
        self.assertTrue(later["members"][0]["carry_forward"])
