"""First regional publication on a separate job binding over Streamable HTTP."""

from base64 import b64decode
from html import unescape
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from PIL import Image, ImageChops

from lifecycle_validation_fixture import ASSET_PREFIX, TURNAROUND, _row
from regional_generation import png_bytes
from test_native_inpaint import finish, synthetic_backend
import test_streamable_http as transport
from validation_fixture import _json, _png, _write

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
        with TemporaryDirectory() as directory, synthetic_backend() as (backend, binding):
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
            work_doc = _write(fixture["project"], f"{REGION}/DEVELOPMENT_PLAN.md",
                              b"# Development\r\n\r\nState: waiting for first publication.\r\n")
            config["governance"]["markdown_workstreams"] = [{"roots": [REGION], "basenames": ["DEVELOPMENT_PLAN.md"]}]
            config_file = _json(root, "regional.json", config)
            runner = transport.StreamableHTTPTest()
            async with runner.server_url("--edit-root", str(fixture["job"]),
                                         "--project-config", str(root / config_file["path"]),
                                         *binding, "--enable-native-inpaint", "--enable-qwen-reference") as url:
                async with streamable_http_client(url) as (read, write), ClientSession(read, write) as session:
                    await session.initialize()
                    manifest, applied, governance, retry, record = await self.exercise(session, fixture, backend)
                async with streamable_http_client(url) as (read, write), ClientSession(read, write) as session:
                    await session.initialize()
                    operation = {"kind": "replace_markdown_text", "target": work_doc["path"],
                                 "anchor": "waiting for first publication", "replacement": "first publication verified"}
                    doc_plan = await self.call(session, "govern_project", {
                        **fixture["selector"], "operation": operation, "expected_before_sha256": work_doc["sha256"],
                    })
                    self.assertEqual(doc_plan["status"], "planned", doc_plan)
                    write_doc = {**doc_plan["write_arguments"], "operation": operation}
                    doc_result = await self.call(session, "govern_project", write_doc)
                    self.assertEqual(doc_result["status"], "verified", doc_result)
                    readback = await self.call(session, "inspect_file", {
                        "root": "project", "path": work_doc["path"],
                        "expected_sha256": doc_result["readback"]["sha256"],
                    })
                    self.assertEqual(readback["markdown"], "# Development\r\n\r\nState: first publication verified.\r\n")
                    await self.verify(session, fixture, manifest, applied, governance, record)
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

    async def test_shared_registry_for_two_release_roots(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = provision(root)
            config = fixture["config"]
            config["revision_roots"].append(BODY)
            config["candidate_dirs"].append(f"{BODY}/Candidates")
            config["validation"]["release_roots"].append(BODY)
            registry = fixture["registry"]["path"]
            config["registry_paths"] = [registry, fixture["status"]["path"]]
            body = fixture["body"]
            config["governance"]["targets"]["record_release_transition"] = [registry]
            config["governance"]["release_registries"] = {registry: [
                {"release_root": BODY, "rows": {ASSET_PREFIX + body["sha256"]: [body["path"]]}},
                {"release_root": REGION, "manifest_release_version": "v1.2", "manifest_new_rows": {
                    f"{REGION}/front_v.1.2.png": {
                        "category": "fixture",
                        "companion_documentation": [fixture["status"]["path"]],
                    },
                }},
            ]}
            config_file = _json(root, "shared.json", config)
            runner = transport.StreamableHTTPTest()
            async with runner.server_url("--edit-root", str(fixture["job"]),
                                         "--project-config", str(root / config_file["path"])) as url:
                async with streamable_http_client(url) as (read, write), ClientSession(read, write) as session:
                    await session.initialize()
                    ctx = await self.call(session, "get_context", {"detail": "full"})
                    self.assertEqual(ctx["policies"]["lifecycle"]["authorized_release_roots"], [REGION, BODY])
                    self.assertTrue(ctx["capabilities"]["discovery"]["scopes"]["registry"]["available"])
                    page = await self.call(session, "discover_artifacts", {"scope": "registry", "limit": 1})
                    self.assertEqual(page["entries"][0]["sha256"], fixture["registry"]["sha256"])
                    document = await self.call(session, "inspect_file", {
                        "root": "project", "path": registry, "expected_sha256": fixture["registry"]["sha256"],
                        "json_offset": 0, "json_limit": 1,
                    })
                    self.assertEqual(document["json"][0]["asset_id"], fixture["authority"]["asset_id"])
                    self.assertEqual(document["json_page"]["next_offset"], 1)
                    next_page = await self.call(session, "discover_artifacts", {
                        "scope": "registry", "offset": page["next_offset"],
                    })
                    self.assertEqual(next_page["entries"][0]["path"], fixture["status"]["path"])
                    self.assertIsNone(next_page["next_offset"])
                    await self.validate(session, BODY)
                    blocked = await self.call(session, "govern_project", {
                        **fixture["selector"], "expected_before_sha256": fixture["registry"]["sha256"],
                        "operation": {"kind": "record_release_transition", "target": registry,
                                      "manifest": fixture["body_manifest"],
                                      "member": {"asset_id": ASSET_PREFIX + fixture["legacy"]["sha256"],
                                                 "artifact": fixture["legacy"]}},
                    })
                    self.assertEqual(blocked["status"], "blocked")
                    self.assertIn("exact allowlisted registry asset ID and destination path", blocked["message"])

    async def call(self, session, name, args, *, error=None, raw=False):
        result = await session.call_tool(name, args)
        if error is not None:
            self.assertTrue(result.is_error, result)
            self.assertIn(error, result.content[0].text)
            return
        self.assertFalse(result.is_error, result)
        return result if raw else result.structured_content

    async def exercise(self, session, fixture, backend):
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
        await call("discover_artifacts", {"scope": "release"}, error="path_unavailable")
        await call("discover_artifacts", {"scope": "release", "path": BODY}, error="authorized directory")
        await call("discover_artifacts", {"scope": "qc", "path": f"{FACE}/QC"}, error="authorized directory")
        await call("prepare_candidates", {**selector, "candidates_path": CANDIDATES}, error="SET_MANIFEST.json")
        self.assertEqual((await call("discover_artifacts", {"scope": "candidate"}))["total"], 0)
        inputs = []
        for name, key in (("regional-authority", "legacy"), ("body-reference", "body"), ("face-reference", "face")):
            discovered = await call("discover_artifacts", {"scope": "asset", "asset_id": name})
            row, = discovered["entries"]
            self.assertEqual(row["verification"], "verified")
            self.assertEqual((row["path"], row["sha256"]), (fixture[key]["path"], fixture[key]["sha256"]))
            if key == "legacy":
                self.assertEqual(row["authority"]["authority"]["registry_asset_id"], fixture["authority"]["asset_id"])
                self.assertEqual(row["authority"]["authority_status"], "APPROVED_REGIONAL_ONLY")
                self.assertEqual(row["authority"]["authority_scope"], fixture["authority"]["approved_scope"][0])
            else:
                self.assertEqual(row["authority"], {})
            inputs.append({"role": name, "asset_id": name, "expected_sha256": row["sha256"]})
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

        base = refs["body-reference"]["ref"]
        mask_response = await call("build_edit_mask", {
            "source_path": base["path"],
            "editable": [{"polygon": [[30, 40], [50, 40], [50, 59], [30, 59]]}],
            "exclusions": [{"stroke": [[50, 40], [50, 59]], "width_px": 1}],
        }, raw=True)
        self.assertTrue(any(block.type == "image" for block in mask_response.content))
        mask = mask_response.structured_content
        self.assertEqual(mask["overlay_legend"], {"editable": "cyan", "exclusions": "magenta"})
        self.assertEqual(mask["source_sha256"], base["sha256"])
        overlay = await call("inspect_file", {
            "root": "job", "path": mask["overlay_path"], "expected_sha256": mask["overlay_sha256"],
            "crop": [28, 38, 52, 62], "pixels": [[29, 40], [30, 40], [50, 40]],
        })
        pixels = [sample["value"][:3] for sample in overlay["image"]["samples"]]
        self.assertEqual(pixels, [[15, 25, 35], [8, 140, 145], [135, 13, 145]])
        permission = {"path": mask["mask_path"], "sha256": mask["mask_sha256"]}
        exclusions = {"path": mask["exclusions_path"], "sha256": mask["exclusions_sha256"]}
        generation_mask = await call("build_edit_mask", {
            "source_path": base["path"],
            "editable": [{"polygon": [[30, 40], [50, 40], [50, 59], [30, 59]]}],
        })
        await self.exercise_generation(call, backend, base, permission, exclusions, {
            "path": generation_mask["mask_path"], "sha256": generation_mask["mask_sha256"],
        }, refs["regional-authority"]["ref"])

        outputs, edits = [], []
        for index, filename in enumerate(fixture["filenames"]):
            args = {"base_path": refs["body-reference"]["job_path"], "mask_path": permission["path"], "exclusions_path": exclusions["path"],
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
        box = [28, 38, 52, 62]
        comparison = await call("review_images", {
            "base_path": base["path"], "result_path": edits[0]["path"], "mask_path": permission["path"],
            "exclusions_path": exclusions["path"], "expected_size": list(SIZE), "require_unchanged_alpha": True,
            "crop_boxes": [box], "native_crops": [{"path": edits[0]["path"], "box": box, "label": "Candidate"}],
            "views": ["overlay", "difference"], "image_output": "native-1",
        }, raw=True)
        qc = comparison.structured_content
        self.assertTrue(qc["checks"]["passed"], qc)
        self.assertEqual(qc["verification"]["changed_pixels_inside"], 400)
        self.assertEqual(qc["verification"]["changed_pixels_outside"], 0)
        self.assertEqual(set(qc["artifacts"]["views"]), {"overlay", "difference"})
        image = next(block for block in comparison.content if block.type == "image")
        with Image.open(BytesIO(b64decode(image.data))) as crop:
            self.assertEqual(crop.size, (24, 24))
            self.assertEqual(crop.getpixel((1, 2))[:3], (15, 25, 35))
            self.assertEqual(crop.getpixel((2, 2))[:3], (120, 34, 56))
            self.assertEqual(crop.getpixel((22, 2))[:3], (15, 25, 35))
        crop, = qc["artifacts"]["native_crops"]
        report = await call("inspect_file", {"root": "job", "path": qc["artifacts"]["evidence_path"]})
        evidence = {"job_path": crop["path"], "expected_sha256": crop["sha256"],
                    "destination": f"{QC}/Native_Crop.png", "role": "protected-crop"}
        qc_outputs = [evidence]
        for label, artifact in (("Comparison.png", qc["artifacts"]["comparison"]),
                                ("Difference.png", qc["artifacts"]["views"]["difference"]), ("Review.json", report)):
            qc_outputs.append({"job_path": artifact["path"], "expected_sha256": artifact["sha256"],
                               "destination": f"{QC}/{label}", "role": Path(label).stem.lower()})
        for output, destination in ((outputs[0], f"{BODY}/Candidates/cross.png"),
                                    (evidence, f"{FACE}/QC/cross.png"),
                                    (outputs[0], f"{REGION}/cross.png")):
            denied = await call("export_job_results", {**ids, "outputs": [{**output, "destination": destination}]})
            self.assertEqual(denied["status"], "blocked")
        for output in [*outputs, *qc_outputs]:
            plan = await call("export_job_results", {**ids, "outputs": [output]})
            self.assertIn("write_arguments", plan, plan)
            exported = await call("export_job_results", plan["write_arguments"])
            self.assertEqual(exported["status"], "complete", exported)
            self.assertEqual(exported, await call("export_job_results", plan["write_arguments"]))

        record = await self.record_candidate(call, ids, refs["regional-authority"], edits[0], outputs[0], report)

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
        return manifest, edits, (registry, sums, status, decisions, progress), (plan["write_arguments"], written), record

    async def record_candidate(self, call, ids, source, edit, output, report):
        export = {"root": "project", "path": output["destination"], "sha256": edit["sha256"]}
        readback = await call("inspect_file", {
            "root": export["root"], "path": export["path"], "expected_sha256": export["sha256"], "preview": False,
        })
        self.assertEqual((readback["image"]["width"], readback["image"]["height"]), SIZE)
        candidate = {"root": "job", **edit}
        args = {**ids, "record_id": "regional-front", "version": 1}
        provenance = {
            "phase": "verified", "candidate": candidate,
            "sources": [{"role": "regional-authority", "ref": {"root": "job", "path": source["job_path"], "sha256": source["sha256"]},
                         "authority": source["authority"]["registry_asset_id"], "scope": source["authority_scope"],
                         "status": source["authority_status"]}],
            "technical": {"state": "passed", "candidate": candidate,
                          "independent_verification": {"root": "job", "path": report["path"], "sha256": report["sha256"]}},
            "next_action": {"action": "verify-export", "instruction": "Reopen the exported front candidate by exact pin."},
        }
        for phase in ("verified", "exported"):
            plan = await call("record_edit", {**args, "provenance": provenance})
            self.assertEqual(plan["status"], "planned", plan)
            saved = await call("record_edit", plan["write_arguments"])
            self.assertEqual(saved["status"], "written", saved)
            ref = saved["record_ref"]
            self.assertEqual(ref, plan["record_ref"])
            self.assertEqual(ref, (await call("record_edit", plan["write_arguments"]))["record_ref"])
            if phase == "verified":
                args.update(version=2, previous_sha256=ref["sha256"])
                provenance.update(phase="exported", export_pins=[export], next_action={
                    "action": "review-selection", "instruction": "Review the eight exact candidate pins for v1.2.",
                })
        return ref

    async def exercise_generation(self, call, backend, base, permission, exclusions, generation_mask, reference):
        context = await call("get_context", {"detail": "full"})
        self.assertIn("reference_inpaint", context["generation_workflows"])
        self.assertIn("qwen_reference", context["generation_workflows"])
        prepared = await call("regional_generation", {"request": {
            "action": "prepare", "workflow_id": "reference_inpaint", "base": base,
            "permission": permission, "exclusions": exclusions, "references": [reference],
            "generation_mask": generation_mask,
        }})
        self.assertEqual(prepared["transform"]["native_crop"], [14, 24, 67, 76])
        submission = {**prepared["generation"], "action": "submit", "submission_key": str(uuid4()),
                      "prompt": "Make the synthetic patch green."}
        submitted = await call("comfy_generate", submission)
        self.assertEqual(submitted["status"], "submitted", submitted)
        self.assertEqual([row["role"] for row in submitted["inputs"]],
                         ["target_canvas", "generation_mask", "visual_reference"])
        finish(backend, png_bytes(Image.new("RGB", (512, 512), "lime")))
        completed = await call("comfy_generate", {"action": "status", "submission_key": submission["submission_key"]})
        self.assertEqual(completed["status"], "completed", completed)
        restored = await call("regional_generation", {"request": {
            "action": "restore", "plan_pin": prepared["plan"], "job_pin": completed["record_ref"],
        }})
        preview = await call("protected_edit", {**restored["preview"], "include_difference": True})
        self.assertEqual(preview["input_sha256"], {
            "base": base["sha256"], "mask": permission["sha256"], "exclusions": exclusions["sha256"],
            "donor": restored["donor"]["sha256"],
        })
        apply = {key: value for key, value in restored["preview"].items() if key != "save_review_receipt"}
        apply.update(stage="apply", confirmed=True, review_id=preview["review_id"],
                     review_receipt=preview["review_receipt"], apply_key=preview["apply_key"])
        await call("protected_edit", apply, error="explicit owner approval")
        apply["owner_approval"] = {"scope": "reviewed_protected_edit", "review_sha256": preview["review_receipt"]["sha256"],
                                   "evidence": "Disposable synthetic fixture only."}
        candidate = await call("protected_edit", apply)
        self.assertEqual(candidate["changed_pixels_outside"], 0)
        replay = await call("artifact_verify_replay", {
            "task_id": "regional-bound-reference", "check_kind": "offline_fixture",
            "recipe_id": "protected_composite_v1", "base_ref": base, "mask_ref": permission,
            "exclusions_ref": exclusions, "patch_ref": restored["donor"], "donor_blend": "alpha",
            "expected_ref": {"path": candidate["output_path"], "sha256": candidate["output_sha256"]},
        })
        self.assertEqual(replay["status"], "verified", replay)
        self.assertTrue(replay["metrics"]["file_match"])
        self.assertTrue(replay["metrics"]["pixel_match"])

    async def verify(self, session, fixture, manifest, edits, governance, record):
        async def inspect(pin, root="project", **options):
            data = await self.call(session, "inspect_file", {
                "root": root, "path": pin["path"], "expected_sha256": pin["sha256"], "preview": bool(options), **options,
            })
            self.assertEqual(data["sha256"], pin["sha256"])
            return data

        records = await self.call(session, "discover_artifacts", {
            "scope": "job", "path": str(Path(record["path"]).parent),
        })
        self.assertEqual(len(records["entries"]), 2)
        latest = records["entries"][-1]
        self.assertEqual(latest["verification"], "verified")
        self.assertEqual((latest["path"], latest["sha256"]), (record["path"], record["sha256"]))
        saved = (await inspect(record, root="job"))["json"]["provenance"]
        self.assertEqual(saved["phase"], "exported")
        self.assertEqual(saved["next_action"]["action"], "review-selection")
        self.assertEqual(saved["artistic"]["state"], "pending")
        await inspect(saved["export_pins"][0])
        release = await self.call(session, "discover_artifacts", {"scope": "release", "limit": 4})
        self.assertEqual(release["manifest"]["sha256"], manifest["sha256"])
        entries = release["entries"]
        release = await self.call(session, "discover_artifacts", {"scope": "release", "offset": release["next_offset"]})
        self.assertIsNone(release["next_offset"])
        entries += release["entries"]
        self.assertEqual([entry["authority"]["member_id"] for entry in entries], list(TURNAROUND))
        self.assertTrue(all(entry["verification"] == "verified" for entry in entries))
        candidate_pins = {}
        offset = 0
        while offset is not None:
            candidates = await self.call(session, "discover_artifacts", {"scope": "candidate", "offset": offset})
            for row in candidates["entries"]:
                if row["kind"] == "file":
                    self.assertEqual(row["verification"], "verified")
                    candidate_pins[row["path"]] = row["sha256"]
            offset = candidates["next_offset"]
        self.assertEqual(candidate_pins, {
            f"{CANDIDATES}/{name}": edit["sha256"]
            for name, edit in zip(fixture["filenames"], edits, strict=True)
        })
        qc = await self.call(session, "discover_artifacts", {"scope": "qc"})
        self.assertEqual({Path(row["path"]).name for row in qc["entries"]},
                         {"Comparison.png", "Difference.png", "Native_Crop.png", "Review.json"})
        for row in qc["entries"]:
            self.assertEqual(row["verification"], "verified")
            await inspect(row)
        active = (await inspect(manifest))["json"]
        self.assertEqual(active["release_version"], "v1.2")
        self.assertEqual([row["member_id"] for row in active["members"]], list(TURNAROUND))
        self.assertEqual(len({row["sha256"] for row in active["members"]}), 8)
        derivative, = active["derived_files"]
        overview = {"path": derivative["published_path"], "sha256": derivative["sha256"]}
        await inspect(overview, mode="hash")
        for index, (row, edit) in enumerate(zip(active["members"], edits, strict=True)):
            member = {"path": f"{REGION}/{row['published_filename']}", "sha256": row["sha256"]}
            reopened = await inspect(member, crop=[28, 38, 52, 62], pixels=[[29, 40], [30, 40], [50, 40]])
            native = await inspect(edit, root="job", crop=[28, 38, 52, 62])
            self.assertEqual((reopened["image"]["width"], reopened["image"]["height"]), SIZE)
            self.assertEqual(reopened["preview"]["box"], [28, 38, 52, 62])
            self.assertFalse(reopened["preview"]["reduced"])
            self.assertEqual(reopened["preview"]["pixel_sha256"], native["preview"]["pixel_sha256"])
            samples = [sample["value"] for sample in reopened["image"]["samples"]]
            self.assertEqual(samples, [[15, 25, 35], [120 + index, 34, 56], [15, 25, 35]])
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
