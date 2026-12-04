"""Reproduce the two-profile #129 acceptance using the existing HTTP fixtures."""

import argparse
import asyncio
from contextlib import asynccontextmanager
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import subprocess
from uuid import UUID

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from PIL import Image, ImageDraw, PngImagePlugin

from examples.structural_exchange_fixture import write_fixture
from regional_generation import png_bytes
from test_native_inpaint import finish, save, synthetic_backend
from test_streamable_http import StreamableHTTPTest
from test_z_image_structure import register_synthetic_schemas

REPORT_SHA = "d32a8bd66f41bcfb88b08067c5fc79f6fe00c76f7e26c9d436b2b00b7d9351a0"
SCHEMA_URI = "character://schemas/structural_exchange/v1"
BATCH_KEY = str(UUID("12900000-0000-4000-8000-000000000001"))
SHARED_TOOLS = {"comfy_generate", "generation_batch", "compare_native_views", "build_review_card"}


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def pin(root, path):
    return {"path": path, "sha256": sha256((root / path).read_bytes()).hexdigest()}


def checked_bytes(root, ref):
    raw = (root / ref["path"]).read_bytes()
    assert sha256(raw).hexdigest() == ref["sha256"], ref
    return raw


def exchange_fixture(root):
    ref = write_fixture(root)
    manifest = json.loads(checked_bytes(root, ref))
    manifest["dimensions"] = {"width": 256, "height": 256}
    # Keep the existing asymmetric beauty and relative-depth samples at a
    # native size admissible by the structure-control recipe.
    manifest["members"] = {role: manifest["members"][role] for role in ("beauty", "relative_depth")}
    for role, member in manifest["members"].items():
        path = member["ref"]["path"]
        with Image.open(root / path) as image:
            enlarged = image.resize((256, 256), Image.Resampling.NEAREST)
        info = PngImagePlugin.PngInfo()
        if role == "beauty":
            info.add(b"sRGB", b"\0")
        enlarged.save(root / path, pnginfo=info)
        member["ref"] = pin(root, path)
    write_json(root / ref["path"], manifest)
    return pin(root, ref["path"])


class Acceptance(StreamableHTTPTest):
    def __init__(self, output):
        super().__init__()
        self.output = output
        self.evidence = {"sessions": {}}
        self.calls = []
        self.label = ""

    @asynccontextmanager
    async def connect(self, endpoint, label):
        self.label = label
        async with streamable_http_client(endpoint) as (read, write), ClientSession(read, write) as client:
            info = await client.initialize()
            assert info.server_info.name == "Character MCP"
            context = await self.call(client, "get_context", {})
            tools = sorted(tool.name for tool in (await client.list_tools()).tools)
            resources = sorted(str(resource.uri) for resource in (await client.list_resources()).resources)
            assert tools == sorted(context["tools"])
            assert SHARED_TOOLS <= set(tools)
            self.calls.extend([
                {"session": label, "method": "tools/list", "params": {}},
                {"session": label, "method": "resources/list", "params": {}},
            ])
            self.evidence["sessions"][label] = {
                "protocol": info.protocol_version, "build": context["server_version"],
                "binding": context["binding"], "tools": tools, "resources": resources,
                "generation_workflows": context["generation_workflows"],
                "phase1_guide_calls": {
                    name: call for name, call in context["guide_calls"].items()
                    if name in SHARED_TOOLS | {"stage_structural_exchange", "generation_readiness"}
                },
            }
            yield client, context, resources

    async def call(self, client, name, arguments):
        self.calls.append({
            "session": self.label, "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        })
        result = await client.call_tool(name, arguments)
        assert not result.is_error, (name, result.content)
        return result.structured_content

    async def batch(self, client, action, **options):
        return await self.call(client, "generation_batch", {
            "request": {"batch_key": BATCH_KEY, "action": action, **options},
        })

    async def wait_for(self, condition):
        async with asyncio.timeout(12):
            while not condition():
                await asyncio.sleep(0.05)

    async def readiness(self, readiness, args):
        job = self.output / "bound-job"
        project = self.output / "project"
        job.mkdir()
        project.mkdir()
        config = self.output / "binding.json"
        write_json(config, {
            "project_id": "phase129-fixture", "job_id": "readiness",
            "project_root": str(project), "candidate_dirs": [], "qc_dirs": [], "revision_roots": [],
        })
        source = readiness.read_bytes()
        assert sha256(source).hexdigest() == REPORT_SHA
        (job / "readiness.json").write_bytes(source)
        flags = (*args, "--edit-root", str(job), "--project-config", str(config),
                 "--generation-readiness", "readiness.json", REPORT_SHA)
        async with self.server_url(*flags) as endpoint, self.connect(endpoint, "project-bound") as session:
            client, context, resources = session
            assert "stage_structural_exchange" not in context["tools"] and SCHEMA_URI not in resources
            guide_call = context["guide_calls"]["generation_readiness"]
            guide = await self.call(client, guide_call["name"], guide_call["arguments"])
            markdown = guide["markdown"]
            assert "Production qualification is unassessed" in markdown
            assert "Active backend installation and test state are unknown" in " ".join(markdown.split())
            rows = [line for line in markdown.splitlines() if "| verified |" in line]
            assert len(rows) == 9
            assert "| `structure_control` | yes | yes | verified |" in markdown
            assert "| `text_to_image` | no | yes | verified |" in markdown
            readback = json.loads(markdown.split("MCP call:\n\n", 1)[1])
            reopened = await self.call(client, readback["name"], readback["arguments"])
            assert reopened["sha256"] == REPORT_SHA and reopened["json"] == json.loads(source)
            assert not list(project.iterdir())
            (self.output / "readiness-guide.md").write_text(markdown, encoding="utf-8")
            self.evidence["readiness"] = {
                "guide_status": guide["status"], "report_pin": pin(job, "readiness.json"),
                "historical_build": reopened["json"]["server_version"], "verified_rows": rows,
            }

    async def standalone(self, backend, args):
        job = self.output / "standalone-job"
        job.mkdir()
        manifest = exchange_fixture(job)
        flags = (*args, "--edit-root", str(job), "--enable-structural-exchange")
        async with self.server_url(*flags) as endpoint:
            async with self.connect(endpoint, "standalone-before-restart") as session:
                client, context, resources = session
                assert SCHEMA_URI in resources and "generation_readiness" not in context["guide_calls"]
                schema = await client.read_resource(SCHEMA_URI)
                assert json.loads(schema.contents[0].text)["properties"]["schema_version"]["const"] == 1
                self.calls.append({
                    "session": self.label, "method": "resources/read", "params": {"uri": SCHEMA_URI},
                })
                guide = context["guide_calls"]["stage_structural_exchange"]
                await self.call(client, guide["name"], guide["arguments"])
                validated = await self.call(client, "stage_structural_exchange", {"manifest_ref": manifest})
                assert validated["status"] == "validated" and not (job / "artifact-packets").exists()
                staged = await self.call(client, "stage_structural_exchange", {
                    "manifest_ref": manifest, "operation": "stage",
                    "expected_plan_sha256": validated["plan_sha256"],
                })
                assert staged["status"] == "verified"
                receipt = json.loads(checked_bytes(job, staged["receipt"]))
                assert receipt["plan_sha256"] == validated["plan_sha256"]
                packet = PurePosixPath(staged["packet_path"])
                members = receipt["members"]
                source = members["beauty"]["source"]
                reference = {"path": str(packet / source["path"]), "sha256": source["sha256"]}
                assert checked_bytes(job, reference) == checked_bytes(job, members["beauty"]["input"]["ref"])
                artifact = members["relative_depth"]["conditioning"]["artifact"]
                depth = {**artifact, "path": str(packet / artifact["path"])}
                control_bytes = checked_bytes(job, depth)
                with Image.open(job / depth["path"]) as image:
                    assert image.mode == "L" and image.size == (256, 256)
                    assert [image.getpixel(point) for point in ((0, 0), (255, 0), (0, 255), (255, 255))] == [
                        128, 255, 0, 1,
                    ]
                recipes = [{
                    "workflow_id": "structure_control", "prompt": "Synthetic asymmetric color tiles",
                    "seed": seed, "control": {"kind": "depth", "path": depth["path"], "sha256": depth["sha256"]},
                } for seed in (41, 42, 43)]
                plan = await self.batch(client, "plan", members=recipes)
                assert plan["status"] == "planned" and not backend.prompts
                submitted = await self.batch(client, "submit", plan_sha256=plan["plan_sha256"])
                assert submitted["status"] == "active"
                assert [member["status"] for member in submitted["members"]] == ["submitted", "waiting", "waiting"]

            # From here through the third completion, no MCP session is open.
            with Image.open(job / reference["path"]) as original:
                outputs = []
                for index in range(3):
                    image = original.copy()
                    ImageDraw.Draw(image).rectangle((12 + index * 24, 12, 27 + index * 24, 27), fill="white")
                    outputs.append(png_bytes(image))
            finish(backend, outputs[0])
            await self.wait_for(lambda: len(backend.prompts) == 2)

        second_id = backend.prompts[1]["prompt_id"]
        with_restart = backend.history_reads.count(second_id)
        async with self.server_url(*flags) as endpoint:
            await self.wait_for(lambda: backend.history_reads.count(second_id) > with_restart)
            assert len(backend.prompts) == 2
            finish(backend, outputs[1])
            await self.wait_for(lambda: len(backend.prompts) == 3)
            finish(backend, outputs[2])
            final_key = submitted["members"][2]["attempts"][0]["submission_key"]
            record = job / f"character-mcp-comfy-{final_key}" / "job.json"
            await self.wait_for(lambda: record.exists() and json.loads(record.read_bytes())["status"] == "completed")
            async with self.connect(endpoint, "standalone-after-restart") as session:
                client, _, _ = session
                settled = await self.batch(client, "inspect")
                exported = await self.batch(client, "export")
                assert settled["status"] == exported["status"] == "settled"
                assert json.loads(checked_bytes(job, exported["export_ref"])) == settled["members"]
                assert settled["plan_sha256"] == plan["plan_sha256"]
                checked_bytes(job, settled["state_ref"])
                attempts = [member["attempts"][0] for member in settled["members"]]
                prompt_ids = [item["prompt_id"] for item in attempts]
                assert len(set(prompt_ids)) == 3 and prompt_ids == [item["prompt_id"] for item in backend.prompts]
                assert len(backend.uploads) == 3 and all(upload[2] == control_bytes for upload in backend.uploads)
                views = []
                for index, (member, attempt, fake_output) in enumerate(zip(settled["members"], attempts, outputs)):
                    assert member["status"] == "completed" and len(member["attempts"]) == 1
                    record = json.loads(checked_bytes(job, attempt["record_ref"]))
                    assert any(item["sha256"] == depth["sha256"] for item in record["inputs"])
                    candidate = attempt["outputs"][0]
                    export_folder = PurePosixPath(exported["export_ref"]["path"]).parent
                    for ref in (attempt["record_ref"], candidate):
                        checked_bytes(job, {**ref, "path": str(export_folder / ref["path"])})
                    assert checked_bytes(job, candidate) == fake_output
                    views.append({"label": f"seed-{41 + index}", "reference": reference, "candidate": {
                        key: candidate[key] for key in ("path", "sha256")
                    }})
                # The red tile is the declared foreground in this color fixture.
                def red_tile_mask(ref, name):
                    with Image.open(job / ref["path"]) as image:
                        mask = Image.new("L", image.size)
                        red, green, blue = image.split()
                        mask.putdata([
                            255 if pixel == (200, 30, 20) else 0
                            for pixel in zip(red.tobytes(), green.tobytes(), blue.tobytes(), strict=True)
                        ])
                    return save(job, name, mask)

                reference_mask = red_tile_mask(reference, "reference-mask.png")
                comparison_views = [{
                    **view, "reference_mask": reference_mask,
                    "candidate_mask": red_tile_mask(view["candidate"], f"{view['label']}-mask.png"),
                } for view in views]
                comparison = await self.call(client, "compare_native_views", {
                    "views": comparison_views, "measure_appearance": True, "assume_srgb": True, "overlays": True,
                })
                card = await self.call(client, "build_review_card", {"views": views})
                assert [entry["inputs"]["label"] for entry in comparison["views"]] == [v["label"] for v in views]
                assert [entry["label"] for entry in card["views"]] == [v["label"] for v in views]
                assert all(entry["appearance"]["status"] == "measured" for entry in comparison["views"])
                assert all(entry["silhouette"]["iou"] == 0.984375 for entry in comparison["views"])
                assert all(entry["orientation"]["direct"]["exact_rgba"]["violation_pixels"] == 256 for entry in card["views"])
                for report in (comparison, card):
                    for ref in [report["evidence"], *report["artifacts"].values()]:
                        checked_bytes(job, ref)
                self.evidence["standalone"] = {
                    "exchange": {"manifest": manifest, "validate_status": validated["status"],
                                 "stage_status": staged["status"], "plan_sha256": staged["plan_sha256"],
                                 "receipt": staged["receipt"], "depth": depth, "reference": reference},
                    "batch": {"plan": plan["status"], "submit": submitted["status"], "settled": settled["status"],
                              "plan_sha256": plan["plan_sha256"], "state": settled["state_ref"],
                              "export": exported["export_ref"], "attempts": attempts,
                              "new_submissions_after_restart": 1, "verified_control_uploads": 3},
                    "comparison": {
                        "evidence": comparison["evidence"], "artifacts": comparison["artifacts"],
                        "silhouette_iou": [entry["silhouette"]["iou"] for entry in comparison["views"]],
                    },
                    "card": {
                        "evidence": card["evidence"], "artifacts": card["artifacts"],
                        "direct_changed_pixels": [
                            entry["orientation"]["direct"]["exact_rgba"]["violation_pixels"] for entry in card["views"]
                        ],
                    },
                }

    async def run_acceptance(self, readiness):
        build = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        self.output.mkdir()
        with synthetic_backend() as (backend, binding):
            register_synthetic_schemas(backend)
            backend.history_reads = []
            args = (*binding, "--server-version", build, "--enable-structure-control",
                    "--enable-generation-batches", "--enable-geometry-review")
            try:
                await self.standalone(backend, args)
                requests_before = len(backend.requests)
                await self.readiness(readiness, args)
                assert len(backend.requests) == requests_before
                self.evidence["result"] = "passed"
            finally:
                write_json(self.output / "requests.json", self.calls)
                write_json(self.output / "evidence.json", self.evidence)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("readiness", type=Path)
    parser.add_argument("output", type=Path, help="New directory for requests, evidence and job artifacts")
    args = parser.parse_args()
    asyncio.run(Acceptance(args.output.resolve()).run_acceptance(args.readiness))
