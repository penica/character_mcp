"""First regional publication on a separate job binding over Streamable HTTP."""

from html import unescape
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from PIL import Image, ImageChops, ImageDraw

from lifecycle_validation_fixture import ASSET_PREFIX, TURNAROUND, _row
from validation_fixture import _json, _png, _write
import test_streamable_http as transport

REGION = "Masters/Hips_Pelvis_and_Glutes"
BODY = "Masters/Master Body"
FACE = "Masters/Face"
CANDIDATES = f"{REGION}/Candidates"
QC = f"{REGION}/QC"
LEGACY_NAME = "Master_Hips_Pelvis_Glutes_v1.1"
SIZE = (1536, 1536)


def provision(root):
    project, job = root / "project", root / "regional-job"
    job.mkdir()
    for path in (CANDIDATES, QC, f"{BODY}/Candidates", f"{FACE}/QC"):
        (project / path).mkdir(parents=True)
    legacy = _png(project, f"{REGION}/{LEGACY_NAME}.png", Image.new("RGB", (1536, 1024), (50, 80, 105)))
    companion = _write(project, f"{REGION}/{LEGACY_NAME}.md", b"# Approved external regional geometry only\n")
    duplicate = _png(project, f"Unclassified/{LEGACY_NAME}.png", Image.new("RGB", (1536, 1024), (1, 2, 3)))
    body = _png(project, f"{BODY}/front_v.3.4.png", Image.new("RGB", SIZE, (15, 25, 35)))
    face = _png(project, f"{FACE}/front_v.2.1.png", Image.new("RGB", (48, 48), (71, 77, 89)))
    body_manifest = _json(project, f"{BODY}/SET_MANIFEST.json", {
        "schema_version": 1, "status": "approved_active", "release_root": BODY, "release_version": "v3.4",
        "members": [{"member_id": "front", "published_filename": "front_v.3.4.png",
                     "asset_id": ASSET_PREFIX + body["sha256"], "sha256": body["sha256"]}],
    })
    authority_id = ASSET_PREFIX + legacy["sha256"]
    authority = {**_row(authority_id, legacy, "v1.1"), "approval_status": "APPROVED_REGIONAL_ONLY",
                 "approved_scope": ["external hip, pelvis and gluteal geometry"],
                 "companion_documentation": [companion["path"]]}
    unknown = {**_row(ASSET_PREFIX + duplicate["sha256"], duplicate), "approval_status": "UNKNOWN"}
    registry = _json(project, "MASTER_ASSET_REGISTRY.json", [authority, unknown, _row(
        ASSET_PREFIX + body["sha256"], body, "v3.4"), _row(ASSET_PREFIX + face["sha256"], face, "v2.1")])
    status = _write(project, "Docs/Regional.md", b"# Regional\n\n## Publication\n\nPending.\n")
    decisions = _write(project, "Docs/Decisions.md", b"# Regional decisions\n")
    progress = _write(project, "Docs/Progress.md", b"# Regional progress\n")
    checksums = _write(project, "SHA256SUMS.txt", f"{legacy['sha256']}  {legacy['path']}\n".encode())
    mask = Image.new("L", SIZE)
    ImageDraw.Draw(mask).rectangle((30, 40, 49, 59), fill=255)
    _png(job, "mask.png", mask)
    selector = {"project_id": "fixture", "job_id": "regional"}
    filenames = [f"{member}_v.1.2.png" for member in TURNAROUND]
    overview = f"{REGION}/Regional_Reference_v.1.2.png"
    config = {
        **selector, "project_root": str(project), "revision_roots": [REGION],
        "candidate_dirs": [CANDIDATES], "qc_dirs": [QC], "allow_project_lifecycle": True,
        "publication_version_token": "dotted",
        "publication_asset_id_policy": {"scheme": "sha256", "prefix": ASSET_PREFIX},
        "assets": {
            name: {"project_path": pin["path"], "sha256": pin["sha256"]}
            for name, pin in (("regional-authority", legacy), ("body-reference", body), ("face-reference", face))
        },
        "validation": {"release_roots": [REGION]},
        "governance": {
            "targets": {"update_markdown_section": [status["path"]], "decision": [decisions["path"]],
                        "development_status": [progress["path"]], "update_checksum": [checksums["path"]]},
            "markdown_sections": {status["path"]: ["Publication"]},
            "checksum_entries": {checksums["path"]: [f"{REGION}/{name}" for name in filenames] + [overview]},
        },
    }
    config["assets"]["regional-authority"].update(
        authority={"registry_asset_id": authority_id}, authority_status=authority["approval_status"],
        authority_scope=authority["approved_scope"][0],
    )
    return {
        "project": project, "job": job, "config": config, "selector": selector,
        "filenames": filenames, "overview": overview, "legacy": legacy, "companion": companion,
        "duplicate": duplicate, "authority": authority, "unknown": unknown, "body": body, "face": face,
        "body_manifest": body_manifest, "registry": registry, "status": status, "decisions": decisions,
        "progress": progress, "checksums": checksums,
    }


class RegionalLifecycleTest(unittest.IsolatedAsyncioTestCase):
    async def test_first_regional_release(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = provision(root)
            config = fixture["config"]
            registry_path = fixture["registry"]["path"]
            config["governance"]["targets"]["record_release_transition"] = [registry_path]
            config["governance"]["release_registries"] = {registry_path: {
                "release_root": REGION,
                "manifest_release_version": "v1.2",
                "manifest_new_rows": {
                    f"{REGION}/{filename}": {
                        "category": "fixture",
                        "companion_documentation": [fixture["status"]["path"]],
                    }
                    for filename in fixture["filenames"]
                },
            }}
            config_file = _json(root, "regional.json", config)
            runner = transport.StreamableHTTPTest()
            async with runner.server_url("--edit-root", str(fixture["job"]),
                                         "--project-config", str(root / config_file["path"])) as url:
                async with streamable_http_client(url) as (read, write), ClientSession(read, write) as session:
                    await session.initialize()
                    manifest, applied, governance, retry = await self.exercise(session, fixture)
                async with streamable_http_client(url) as (read, write), ClientSession(read, write) as session:
                    await session.initialize()
                    await self.verify(session, fixture, manifest, applied, governance)
                    self.assertEqual(await self.call(session, "publish_approved_set", retry[0]), retry[1])
            body_job = root / "body-job"
            body_job.mkdir()
            _json(root, "body.json", {
                "project_id": "fixture", "job_id": "body-validator", "project_root": config["project_root"],
                "revision_roots": [BODY], "candidate_dirs": [], "qc_dirs": [],
                "validation": {"release_roots": [BODY]},
            })
            async with runner.server_url("--edit-root", str(body_job),
                                         "--project-config", str(root / "body.json")) as url:
                async with streamable_http_client(url) as (read, write), ClientSession(read, write) as session:
                    await session.initialize()
                    await self.validate(session, BODY)

    async def call(self, session, name, args, *, error=None, raw=False):
        result = await session.call_tool(name, args)
        if error is not None:
            self.assertTrue(result.is_error, result)
            self.assertIn(error, result.content[0].text)
            return
        self.assertFalse(result.is_error, result)
        return result if raw else result.structured_content

    async def exercise(self, session, fixture):
        async def call(name, args, **kwargs):
            return await self.call(session, name, args, **kwargs)

        ids = fixture["selector"]
        selector = {"project_id": ids["project_id"], "release_root": REGION}
        context = await call("get_context", {"detail": "full"})
        self.assertEqual(context["binding"]["job_id"], "regional")
        self.assertEqual(context["policies"]["lifecycle"]["authorized_release_roots"], [REGION])
        inventory = {tool.name for tool in (await session.list_tools()).tools}
        self.assertTrue({"stage_project_inputs", "protected_edit", "export_job_results", "prepare_approval_set",
                         "record_project_owner_decision", "publish_approved_set", "validate_project"} <= inventory)
        self.assertFalse((fixture["project"] / REGION / "SET_MANIFEST.json").exists())
        await call("validate_project", {
            "project_id": ids["project_id"], "scope": {"mode": "release", "release_root": BODY}, "persist": False,
        }, error="authorized validation release_root")
        inputs = [
            {"role": name, "asset_id": name, "expected_sha256": fixture[key]["sha256"]}
            for name, key in (("regional-authority", "legacy"), ("body-reference", "body"), ("face-reference", "face"))
        ]
        for digest in (fixture["duplicate"]["sha256"], "0" * 64):
            blocked = await call("stage_project_inputs", {
                **ids, "inputs": [{**inputs[0], "expected_sha256": digest}],
            })
            self.assertEqual(blocked["blockers"][0]["code"], "asset_pin_mismatch")
        generic = await call("stage_project_inputs", {
            **ids, "inputs": [{"role": "regional-authority", "project_path": fixture["duplicate"]["path"],
                               "expected_sha256": fixture["duplicate"]["sha256"]}],
        })
        self.assertNotIn("authority_status", generic["inputs"][0])
        staged = await call("stage_project_inputs", {**ids, "inputs": inputs})
        staged = await call("stage_project_inputs", staged["write_arguments"])
        self.assertTrue(staged["byte_exact"])
        refs = {row["role"]: row for row in staged["inputs"]}
        self.assertEqual(refs["regional-authority"]["authority"]["registry_asset_id"],
                         fixture["authority"]["asset_id"])
        self.assertEqual(refs["regional-authority"]["authority_status"], "APPROVED_REGIONAL_ONLY")

        outputs, edits = [], []
        for index, filename in enumerate(fixture["filenames"]):
            args = {"base_path": refs["body-reference"]["job_path"], "mask_path": "mask.png",
                    "color": f"#{120 + index:02x}2238"}
            preview = await call("protected_edit", {
                **args, "stage": "preview", "review_boxes": [[28, 38, 52, 62]], "include_overlay": False,
            }, raw=True)
            self.assertTrue(any(block.type == "image" for block in preview.content))
            reviewed = preview.structured_content
            self.assertEqual(reviewed["counts"]["changed_pixels_outside"], 0)
            self.assertEqual(reviewed["counts"]["changed_rgb_pixels"], 400)
            if index == 0:
                await call("protected_edit", {**args, "stage": "apply", "review_id": reviewed["review_id"]},
                           error="confirm")
            applied = await call("protected_edit", {
                **args, "stage": "apply", "review_id": reviewed["review_id"], "confirmed": True,
            })
            self.assertEqual(applied["changed_pixels_outside"], 0)
            self.assertEqual(applied["output_pixel_sha256"], reviewed["proposed_pixel_sha256"])
            artifact = {"path": applied["output_path"], "sha256": applied["output_sha256"]}
            outputs.append({"job_path": artifact["path"], "expected_sha256": artifact["sha256"],
                            "destination": f"{CANDIDATES}/{filename}", "role": "candidate"})
            edits.append(artifact)
        crop = next(row for row in reviewed["artifacts"] if row.get("box") == [28, 38, 52, 62])
        evidence = {"job_path": crop["path"], "expected_sha256": crop["sha256"],
                    "destination": f"{QC}/Native_Crop.png", "role": "protected-crop"}
        for output, destination in ((outputs[0], f"{BODY}/Candidates/cross.png"),
                                    (evidence, f"{FACE}/QC/cross.png"),
                                    (outputs[0], f"{REGION}/cross.png")):
            denied = await call("export_job_results", {**ids, "outputs": [{**output, "destination": destination}]})
            self.assertEqual(denied["status"], "blocked")
        for output in [*outputs, evidence]:
            plan = await call("export_job_results", {**ids, "outputs": [output]})
            self.assertIn("write_arguments", plan, plan)
            exported = await call("export_job_results", plan["write_arguments"])
            self.assertEqual(exported["status"], "complete", exported)
            self.assertEqual(exported, await call("export_job_results", plan["write_arguments"]))

        review = {
            **selector, "release_version": "v1.2", "candidates_path": CANDIDATES,
            "expected_member_ids": list(TURNAROUND),
            "selection": [
                {"member_id": member, "source_path": output["destination"],
                 "sha256": output["expected_sha256"], "published_filename": filename, "source_revision": "r01"}
                for member, output, filename in zip(TURNAROUND, outputs, fixture["filenames"], strict=True)
            ],
            "overview": [{"member_id": member, "label": member} for member in TURNAROUND],
            "native_overview_member_ids": list(TURNAROUND[:7]),
        }
        await call("prepare_approval_set", {**review, "selection": review["selection"][:-1]}, error="exactly")
        plan = await call("prepare_approval_set", review)
        sealed = await call("prepare_approval_set", plan["write_arguments"])
        native = sealed["manifest"]["native_overview"]
        self.assertEqual((native["width"], native["height"]), (1536 * 7, 1536))
        self.assertEqual([panel["changed_pixels"] for panel in native["panels"]], [0] * 7)
        publication = {
            "review_manifest_path": sealed["review_manifest_path"], "review_manifest_sha256": sealed["review_manifest_sha256"],
            "release_version": "v1.2", "publication_kind": "first",
            "derived_files": [{"review_path": native["path"], "sha256": native["sha256"],
                               "published_path": fixture["overview"], "role": "native_overview"}],
        }
        await call("plan_publication_intent", {
            **selector, "release_root": BODY, "publication": publication,
        }, error="authorized revision_roots")
        await call("publish_approved_set", {**selector, **publication, "execution": "write", "expected_plan_sha256": "0" * 64}, error="Owner approval")
        request = {**selector, "publication": publication}
        intent = await call("plan_publication_intent", request)
        decision = await call("record_project_owner_decision", {
            **request, "publication_intent_sha256": intent["publication_intent_sha256"],
            "request_id": "regional-fixture", "attestation": {
                "mode": "caller_attested", "decision": "approve", "scope": "release_and_derivatives",
                "owner": "Synthetic fixture", "date": "2026-01-03", "instruction": "Synthetic fixture consent only.",
            },
        })
        commit = {**selector, **publication, "decision_ref": decision["decision_ref"]}
        await call("publish_approved_set", {**commit, "derived_files": []}, error="intent")
        plan = await call("publish_approved_set", commit)
        source = fixture["project"] / outputs[0]["destination"]
        before = source.read_bytes()
        source.write_bytes(before + b"changed")
        try:
            await call("publish_approved_set", plan["write_arguments"], error="SHA-256")
            self.assertFalse((fixture["project"] / REGION / "SET_MANIFEST.json").exists())
        finally:
            source.write_bytes(before)
        written = await call("publish_approved_set", plan["write_arguments"])
        self.assertEqual(written, await call("publish_approved_set", plan["write_arguments"]))
        manifest = {"path": written["manifest_path"], "sha256": written["new_manifest_sha256"]}
        self.assertIsNone(written["previous_manifest_sha256"])
        self.assertIsNone(written["archive"])
        self.assertTrue(written["verification"]["active_files"])

        async def govern(pin, kind, **operation):
            args = {**ids, "expected_before_sha256": pin["sha256"],
                    "operation": {"target": pin["path"], "kind": kind, **operation}}
            plan = await call("govern_project", args)
            self.assertEqual(plan["status"], "planned", plan)
            result = await call("govern_project", plan["write_arguments"])
            self.assertEqual(result["status"], "verified", result)
            self.assertEqual(result, await call("govern_project", plan["write_arguments"]))
            return {"path": pin["path"], "sha256": result["after_sha256"]}

        registry, sums = fixture["registry"], fixture["checksums"]
        for output, filename in zip(outputs, fixture["filenames"], strict=True):
            pin = {"path": f"{REGION}/{filename}", "sha256": output["expected_sha256"]}
            registry = await govern(registry, "record_release_transition", manifest=manifest,
                                    publication_plan_sha256=written["plan_sha256"],
                                    member={"asset_id": ASSET_PREFIX + pin["sha256"], "artifact": pin})
            sums = await govern(sums, "update_checksum", artifact=pin, previous_sha256=None)
        sums = await govern(sums, "update_checksum", artifact={"path": fixture["overview"], "sha256": native["sha256"]},
                            previous_sha256=None)
        status = await govern(fixture["status"], "update_markdown_section", heading="Publication",
                              body="Fixture published v1.2.")
        decisions = await govern(fixture["decisions"], "decision", entry_id="regional-source",
                                 disposition="recorded", subject="Regional fixture source authority",
                                 rationale=f"Pinned legacy authority {fixture['authority']['asset_id']}; supporting references only.")
        progress = await govern(fixture["progress"], "development_status", entry_id="regional-v12",
                                workstream="regional", state="ready_for_review", summary="Synthetic technical verification.")
        return manifest, edits, (registry, sums, status, decisions, progress), (plan["write_arguments"], written)

    async def verify(self, session, fixture, manifest, edits, governance):
        async def inspect(pin, root="project", **options):
            data = await self.call(session, "inspect_file", {
                "root": root, "path": pin["path"], "expected_sha256": pin["sha256"], "preview": bool(options), **options,
            })
            self.assertEqual(data["sha256"], pin["sha256"])
            return data

        active = (await inspect(manifest))["json"]
        self.assertEqual(active["release_version"], "v1.2")
        self.assertEqual([row["member_id"] for row in active["members"]], list(TURNAROUND))
        self.assertEqual(len({row["sha256"] for row in active["members"]}), 8)
        derivative, = active["derived_files"]
        overview = {"path": derivative["published_path"], "sha256": derivative["sha256"]}
        await inspect(overview, mode="hash")
        for row, edit in zip(active["members"], edits, strict=True):
            member = {"path": f"{REGION}/{row['published_filename']}", "sha256": row["sha256"]}
            await inspect(member)
            await inspect(edit, root="job", crop=[28, 38, 52, 62])
            with Image.open(fixture["project"] / fixture["body"]["path"]) as base, Image.open(
                fixture["project"] / member["path"]
            ) as candidate:
                delta = ImageChops.difference(base, candidate)
                self.assertEqual(delta.getbbox(), (30, 40, 50, 60))
                self.assertEqual(sum(sum(band[1:]) for band in (
                    delta.getchannel(channel).histogram() for channel in "RGB")), 1200)
        for name in ("legacy", "companion", "duplicate", "body", "body_manifest", "face"):
            await inspect(fixture[name])
        for doc in governance:
            await inspect(doc)
        checksums = (await inspect(governance[1]))["text"]
        self.assertIn(f"{fixture['legacy']['sha256']}  {fixture['legacy']['path']}", checksums)
        self.assertIn(f"{overview['sha256']}  {overview['path']}", checksums)
        rows = (await inspect(governance[0]))["json"]
        by_id = {row["asset_id"]: row for row in rows}
        for member in active["members"]:
            row = by_id[member["asset_id"]]
            self.assertEqual(row["sha256"], member["sha256"])
            self.assertEqual(row["relative_path"], f"{REGION}/{member['published_filename']}")
            self.assertIn(f"{row['sha256']}  {row['relative_path']}", checksums)
        self.assertIn("Fixture published v1.2.", unescape((await inspect(governance[2]))["markdown"]))
        self.assertIn(fixture["authority"]["asset_id"], unescape((await inspect(governance[3]))["markdown"]))
        self.assertIn("ready_for_review", unescape((await inspect(governance[4]))["markdown"]))
        self.assertIn(fixture["authority"], rows)
        self.assertIn(fixture["unknown"], rows)
        self.assertTrue(all(not row.get("carry_forward") for row in active["members"]))
        self.assertEqual(list((fixture["project"] / BODY / "Candidates").iterdir()), [])
        self.assertEqual(list((fixture["project"] / FACE / "QC").iterdir()), [])
        report = await self.validate(session, REGION)
        self.assertEqual(report["checks"]["release_panels"]["checked"], 8)

    async def validate(self, session, release):
        report = await self.call(session, "validate_project", {
            "project_id": "fixture", "scope": {"mode": "release", "release_root": release}, "persist": False,
        })
        self.assertEqual(report["status"], "pass", report)
        return report
