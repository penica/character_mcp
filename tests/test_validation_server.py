"""Verify disposable validation runs through the Streamable HTTP protocol."""

import asyncio
from builtins import ExceptionGroup
from base64 import b64decode
from contextlib import asynccontextmanager, suppress
from functools import partial
from hashlib import sha256
from inspect import signature
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4

import httpx2
from PIL import Image, ImageChops

from approval_set import register_prepare_approval_set
from lifecycle_validation_fixture import ASSET_PREFIX
from project_config import load_project_config
from publish_approved_set import register_publish_approved_set
from server import create_server
from test_native_inpaint import synthetic_backend
import upscale_detail as upscale
from validation_fixture import provision_fixture
from validation_server import BOOTSTRAP_PATH, create_validation_app

ACCEPT = {"Accept": "application/json, text/event-stream"}


def _preintegration_factory(job, *, project_config, server_version, environment, lifecycle_project_root,
                            validation_url, **options):
    """Supply the pending composition hook when testing this worktree independently."""
    assert environment == "validation" and lifecycle_project_root
    binding = load_project_config(project_config, job)
    mcp = create_server(job, project_config=project_config, **options)
    mcp.remove_tool("prepare_approval_set")
    mcp.remove_tool("publish_approved_set")
    register_prepare_approval_set(mcp, binding.project_root.path)
    register_publish_approved_set(mcp, binding.project_root.path)

    @mcp.tool(structured_output=True)
    def get_context() -> dict[str, Any]:
        return {
            "project_id": binding.project_id, "job_id": binding.job_id, "environment": environment,
            "server_version": server_version, "validation_url": validation_url,
        }

    return mcp


class ValidationServiceTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.storage = Path(self.enterContext(TemporaryDirectory()))
        if "lifecycle_project_root" not in signature(create_server).parameters:
            self.enterContext(patch("validation_server.create_server", _preintegration_factory))

    @asynccontextmanager
    async def transport(self, max_runs=2, **options):
        app = create_validation_app(self.storage, max_runs=max_runs, **options)
        async with self.http_client(app) as client:
            yield client

    @asynccontextmanager
    async def http_client(self, app):
        async def pump():
            # In-process HTTP has no socket to wake event loops with restricted thread callbacks.
            while True:
                await asyncio.sleep(0.02)

        async with (
            asyncio.timeout(20), app.router.lifespan_context(app),
            httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://127.0.0.1:8876") as client,
        ):
            callbacks = asyncio.create_task(pump())
            try:
                yield client
            finally:
                callbacks.cancel()
                with suppress(asyncio.CancelledError):
                    await callbacks

    async def rpc(self, client, path, headers, method, params=None):
        response = await client.post(path, headers=headers, json={
            "jsonrpc": "2.0", "id": 1, "method": method, "params": params or {},
        })
        self.assertEqual(response.status_code, 200, response.text)
        if method == "initialize":
            headers["Mcp-Session-Id"] = response.headers["Mcp-Session-Id"]
        return response.json()["result"]

    async def connect(self, client, path):
        headers = ACCEPT.copy()
        result = await self.rpc(client, path, headers, "initialize", {
            "protocolVersion": "2025-11-25", "capabilities": {},
            "clientInfo": {"name": "validation fixture client", "version": "1"},
        })
        headers["MCP-Protocol-Version"] = result["protocolVersion"]
        response = await client.post(path, headers=headers, json={
            "jsonrpc": "2.0", "method": "notifications/initialized",
        })
        self.assertEqual(response.status_code, 202)
        return headers

    async def call(self, client, path, headers, tool, args=None, *, error=False, raw=False):
        result = await self.rpc(client, path, headers, "tools/call", {
            "name": tool, "arguments": args or {},
        })
        self.assertEqual(bool(result.get("isError")), error, result)
        self.assertNotIn(str(self.storage), str(result))
        return result if error or raw else result["structuredContent"]

    async def open_run(self, client):
        bootstrap = await self.connect(client, BOOTSTRAP_PATH)
        run = await self.call(client, BOOTSTRAP_PATH, bootstrap, "open_validation_run")
        path = urlsplit(run["endpoint"]).path
        return run, path, await self.connect(client, path)

    def test_invalid_generation_configuration(self):
        for flag in (
            "enable_qwen_reference", "enable_native_inpaint", "enable_text_to_image", "enable_image_to_image",
            "enable_multi_reference_generate", "enable_upscale_detail", "enable_structure_control",
        ):
            with self.subTest(flag=flag), self.assertRaisesRegex(ValueError, "ComfyUI URL|--comfy-url"):
                create_validation_app(self.storage, **{flag: True})
        with self.assertRaisesRegex(ValueError, "--upscale-model-path requires --enable-upscale-detail"):
            create_validation_app(self.storage, upscale_model_path=self.storage / upscale.MODEL_NAME)
        with self.assertRaisesRegex(ValueError, "on loopback"):
            create_validation_app(self.storage, comfy_url="http://example.invalid", enable_text_to_image=True)
        with self.assertRaisesRegex(ValueError, "Lifecycle fixtures are self-contained"):
            create_validation_app(
                self.storage, comfy_url="http://127.0.0.1:1", enable_text_to_image=True, fixture_mode="lifecycle",
            )
        self.assertEqual(list(self.storage.iterdir()), [])

    async def test_generation_discovery_defaults(self):
        for url, workflows in ((None, []), ("http://127.0.0.1:1", ["solid_color"])):
            with self.subTest(url=url):
                async with self.transport(comfy_url=url) as client:
                    _, path, headers = await self.open_run(client)
                    context = await self.call(client, path, headers, "get_context", {"detail": "full"})
                    self.assertEqual(context["generation_workflows"], workflows)
                    tools = await self.rpc(client, path, headers, "tools/list")
                    names = {tool["name"] for tool in tools["tools"]}
                    self.assertEqual("comfy_generate" in names, url is not None)
                    self.assertTrue(names.isdisjoint({"regional_generation", "generate_variations"}))

    async def test_qualified_generation_discovery_and_model_path(self):
        workflows = {
            "solid_color", "qwen_reference", "masked_inpaint", "reference_inpaint", "text_to_image",
            "image_to_image", "multi_reference_generate", "upscale_detail", "structure_control",
        }
        with TemporaryDirectory() as model_dir, synthetic_backend() as (backend, binding):
            model_path = Path(model_dir) / upscale.MODEL_NAME
            model_bytes = b"synthetic model bytes"
            model_path.write_bytes(model_bytes)
            options = {
                "comfy_url": binding[1], "enable_qwen_reference": True, "enable_native_inpaint": True,
                "enable_text_to_image": True, "enable_image_to_image": True, "enable_multi_reference_generate": True,
                "enable_upscale_detail": True, "upscale_model_path": model_path, "enable_structure_control": True,
            }
            async with self.transport(**options) as client:
                headers = await self.connect(client, BOOTSTRAP_PATH)
                inventory = await self.rpc(client, BOOTSTRAP_PATH, headers, "tools/list")
                self.assertEqual({tool["name"] for tool in inventory["tools"]}, {"get_context", "open_validation_run"})
                run, path, headers = await self.open_run(client)
                context = await self.call(client, path, headers, "get_context", {"detail": "full"})
                self.assertEqual(context["binding"]["environment"], "validation")
                self.assertEqual(set(context["generation_workflows"]), workflows)
                tools = {tool["name"]: tool for tool in (await self.rpc(client, path, headers, "tools/list"))["tools"]}
                self.assertTrue({"regional_generation", "generate_variations", "canvas_geometry"} <= tools.keys())
                schema = tools["comfy_generate"]["inputSchema"]
                self.assertEqual(set(schema["properties"]["workflow_id"]["enum"]), workflows)
                self.assertEqual(backend.requests, [])
                manifest = await self.call(client, path, headers, "get_fixture_manifest")
                self.assertEqual(manifest["run_id"], run["run_id"])
                self.assertEqual(set(manifest["structure_control"]), {"contour", "pose", "depth"})
                for kind, pair in manifest["structure_control"].items():
                    self.assertEqual(set(pair), {"a", "b"})
                    for member in pair.values():
                        ref = member["ref"]
                        reopened = await self.call(client, path, headers, "inspect_fixture_file", {
                            "root": ref["root"], "path": ref["path"],
                        })
                        self.assertEqual(reopened["sha256"], ref["sha256"])
                        args = member["comfy_generate_arguments"]
                        self.assertEqual(args["control"]["kind"], kind)
                        self.assertEqual(args["control"]["sha256"], ref["sha256"])
                with patch.multiple(upscale, MODEL_BYTES=len(model_bytes), MODEL_SHA256=sha256(model_bytes).hexdigest()):
                    submit = {
                        "action": "submit", "submission_key": str(uuid4()), "workflow_id": "upscale_detail",
                        "source": manifest["offline_replay"]["base_ref"],
                    }
                    # The exact model file passes the existing verifier, then the stub lacks upscale nodes.
                    result = await self.call(client, path, headers, "comfy_generate", submit)
                    self.assertEqual((result["status"], result["code"]), ("dependency_error", "node_missing"))
                self.assertEqual(backend.uploads, [])
                self.assertEqual(backend.prompts, [])
                self.assertEqual((await client.post("/mcp", headers=headers)).status_code, 404)
                for extra, status in (({"Host": "invalid.example"}, 421), ({"Origin": "https://invalid.example"}, 403)):
                    rejected = await client.post(path, headers={**headers, **extra}, json={
                        "jsonrpc": "2.0", "id": 1, "method": "tools/list",
                    })
                    self.assertEqual(rejected.status_code, status)

            async with self.transport(**options) as client:
                headers = await self.connect(client, path)
                self.assertEqual(await self.call(client, path, headers, "get_fixture_manifest"), manifest)
                context = await self.call(client, path, headers, "get_context", {"detail": "full"})
                self.assertEqual(set(context["generation_workflows"]), workflows)

            with TemporaryDirectory() as production_dir:
                root = Path(production_dir)
                provision_fixture(root, root, "production-test")
                config = root / "project.json"
                pins = config.read_bytes()
                production = create_server(root / "job", project_config=config, comfy_url=binding[1])
                app = production.streamable_http_app(json_response=True)
                async with self.http_client(app) as client:
                    headers = await self.connect(client, "/mcp")
                    context = await self.call(client, "/mcp", headers, "get_context", {"detail": "full"})
                    self.assertEqual(context["binding"]["environment"], "production")
                    self.assertEqual(context["generation_workflows"], ["solid_color"])
                    tools = await self.rpc(client, "/mcp", headers, "tools/list")
                    self.assertTrue({tool["name"] for tool in tools["tools"]}.isdisjoint({
                        "open_validation_run", "get_fixture_manifest", "regional_generation", "generate_variations",
                    }))
                self.assertEqual(config.read_bytes(), pins)

    async def test_publication_identity_blocks_stale_intent_and_registry_conflicts(self):
        async with self.transport(fixture_mode="lifecycle") as client:
            run, path, headers = await self.open_run(client)
            call = partial(self.call, client, path, headers)
            kit = (await call("get_fixture_manifest"))["sets"]["kit"]
            selector = {key: kit["review"][key] for key in ("project_id", "release_root")}
            selection = await call("prepare_approval_set", kit["review"])
            sealed = await call("prepare_approval_set", selection["write_arguments"])
            publication = {
                "review_manifest_path": sealed["review_manifest_path"],
                "review_manifest_sha256": sealed["review_manifest_sha256"],
                "release_version": kit["review"]["release_version"],
                "publication_kind": "first",
            }
            request = {**selector, "publication": publication}
            intent = await call("plan_publication_intent", request)
            decision = await call("record_project_owner_decision", {
                **request, "publication_intent_sha256": intent["publication_intent_sha256"],
                "request_id": "identity", "attestation": {
                    "mode": "caller_attested", "decision": "approve", "scope": "release",
                    "owner": "Fixture owner", "date": "2026-01-03", "instruction": "Approve the exact fixture plan.",
                },
            })
            args = {**selector, **publication, "decision_ref": decision["decision_ref"]}
            plan = await call("publish_approved_set", args)
            run_dir = self.storage / run["run_id"]
            registry_path = run_dir / "project" / kit["registry"]["path"]
            original_rows = registry_path.read_bytes()
            rows = json.loads(original_rows)
            rows[0]["asset_id"] = "conflicting-id"
            registry_path.write_text(json.dumps(rows))
            conflict = await call("plan_publication_intent", request, error=True)
            self.assertIn("conflicting ID, SHA-256 or path", str(conflict))
            registry_path.write_text(json.dumps(rows[1:]))
            missing = await call("plan_publication_intent", request, error=True)
            self.assertIn("grant a new row", str(missing))
            registry_path.write_bytes(original_rows)

        config_path = run_dir / "project.json"
        original_config = config_path.read_bytes()
        config = json.loads(original_config)
        config["publication_asset_id_policy"]["prefix"] = "different-"
        config["governance"] = None
        bad_grant = json.loads(original_config)
        registry_grant = bad_grant["governance"]["release_registries"][kit["registry"]["path"]]["rows"]
        some_id = kit["registry_transitions"][-1]["member"]["asset_id"]
        registry_grant["wrong-asset"] = registry_grant.pop(some_id)
        config_path.write_text(json.dumps(bad_grant))
        async with self.transport(fixture_mode="lifecycle") as client:
            call = partial(self.call, client, path, await self.connect(client, path))
            conflict = await call("plan_publication_intent", request, error=True)
            self.assertIn("conflicting registry grants", str(conflict))
        no_policy = json.loads(original_config)
        del no_policy["publication_asset_id_policy"]
        config_path.write_text(json.dumps(no_policy))
        async with self.transport(fixture_mode="lifecycle") as client:
            call = partial(self.call, client, path, await self.connect(client, path))
            missing_policy = await call("plan_publication_intent", request, error=True)
            self.assertIn("Configure publication_asset_id_policy", str(missing_policy))
        config_path.write_text(json.dumps(config))
        async with self.transport(fixture_mode="lifecycle") as client:
            call = partial(self.call, client, path, await self.connect(client, path))
            changed = await call("plan_publication_intent", request)
            self.assertNotEqual(changed["publication_intent_sha256"], intent["publication_intent_sha256"])
            stale = await call("publish_approved_set", args, error=True)
            self.assertIn("different publication intent", str(stale))
        config_path.write_bytes(original_config)
        async with self.transport(fixture_mode="lifecycle") as client:
            call = partial(self.call, client, path, await self.connect(client, path))
            with patch("publish_approved_set._complete", side_effect=ValueError("Fixture interruption")):
                await call("publish_approved_set", plan["write_arguments"], error=True)
        config_path.write_text(json.dumps(config))
        async with self.transport(fixture_mode="lifecycle") as client:
            call = partial(self.call, client, path, await self.connect(client, path))
            await call("plan_publication_intent", request, error=True)
            rejected = await call("publish_approved_set", plan["write_arguments"], error=True)
            self.assertIn("asset ID policy changed", str(rejected))
            self.assertFalse((run_dir / "project" / plan["manifest_path"]).exists())
        config_path.write_bytes(original_config)
        async with self.transport(fixture_mode="lifecycle") as client:
            call = partial(self.call, client, path, await self.connect(client, path))
            completed = await call("publish_approved_set", plan["write_arguments"])
            self.assertEqual(completed["new_manifest_sha256"], plan["new_manifest_sha256"])
            registry_path.write_text(json.dumps(rows))
            report = await call("validate_project", {**kit["validation"], "persist": False})
            self.assertEqual(report["status"], "fail")
            self.assertIn("registry_identity_conflict", {finding["code"] for finding in report["findings"]})
            registry_path.write_bytes(original_rows)
            manifest_path = run_dir / "project" / completed["manifest_path"]
            original_manifest = manifest_path.read_bytes()
            corrupt = json.loads(original_manifest)
            corrupt["members"][0]["asset_id"] = "stale-manifest-id"
            encoded = json.dumps(corrupt).encode()
            manifest_path.write_bytes(encoded)
            report = await call("validate_project", {**kit["validation"], "persist": False})
            self.assertIn("invalid_asset_identity", {finding["code"] for finding in report["findings"]})
            blocked = await call("govern_project", {
                **{key: kit["stage"][key] for key in ("project_id", "job_id")},
                "expected_before_sha256": kit["registry"]["sha256"],
                "operation": {"kind": "record_release_transition", "target": kit["registry"]["path"],
                              "manifest": {"path": completed["manifest_path"], "sha256": sha256(encoded).hexdigest()},
                              **kit["registry_transitions"][0]},
            })
            self.assertEqual(blocked["status"], "blocked")
            self.assertIn("must use asset ID", blocked["message"])
            manifest_path.write_bytes(original_manifest)
        config_path.write_text(json.dumps(config))
        async with self.transport(fixture_mode="lifecycle") as client:
            call = partial(self.call, client, path, await self.connect(client, path))
            self.assertEqual(await call("publish_approved_set", plan["write_arguments"]), completed)
            report = await call("validate_project", {**kit["validation"], "persist": False})
            self.assertIn("asset_id_policy_mismatch", {finding["code"] for finding in report["findings"]})
        self.assertEqual(sha256((run_dir / "project" / sealed["review_manifest_path"]).read_bytes()).hexdigest(),
                         sealed["review_manifest_sha256"])

    async def test_lifecycle_fresh_client_stops_and_resumes_with_fixture_consent(self):
        prepared = {}
        sheets = {}
        async with self.transport(fixture_mode="lifecycle") as client:
            run, path, headers = await self.open_run(client)
            call = partial(self.call, client, path, headers)
            first = run["first_call"]
            compact = await call(first["name"], first["arguments"])
            full = await call("get_context", {"detail": "full"})
            self.assertEqual(full["binding"], compact["binding"])
            self.assertEqual(full["binding"]["environment"], "validation")
            self.assertEqual(compact["path_bases"]["prepare_approval_set"], "job_root")
            self.assertEqual(compact["path_bases"]["prepare_approval_set.with_project_id"], "project_root")
            self.assertEqual(compact["generation_workflows"], {})
            self.assertIn("lifecycle_validation", compact["guide_calls"])
            self.assertEqual(compact["guide_calls"], full["guide_calls"])
            for selector, guide in compact["guide_calls"].items():
                result = await call(guide["name"], guide["arguments"])
                self.assertEqual(result["status"], "available", selector)
            self.assertEqual(compact["first_call"], full["guide_calls"]["lifecycle_validation"])
            fixture = await call("get_fixture_manifest")
            self.assertEqual(fixture["fixture_mode"], "lifecycle")
            self.assertEqual(fixture["run_id"], run["run_id"])

            for key, count, panels in (("turnaround", 8, 7), ("kit", 3, 2)):
                dataset = fixture["sets"][key]
                review = dataset["review"]
                selector = {field: review[field] for field in ("project_id", "release_root")}
                grants = full["policies"]["lifecycle"]["external_release_derivatives"][review["release_root"]]
                self.assertEqual(grants[dataset["expected_native_overview"]["path"]],
                                 dataset["expected_native_overview"]["sha256"])
                staged = await call("stage_project_inputs", dataset["stage"])
                staged = await call("stage_project_inputs", staged["write_arguments"])
                self.assertTrue(staged["byte_exact"])
                paths = {item["role"]: item["job_path"] for item in staged["inputs"]}
                sheets[key] = []
                for group in dataset["review_sheet_groups"]:
                    result = await call("review_images", {
                        "base_path": paths[group[0]], "result_path": paths[group[-1]], "layout": "grid",
                        "panels": [{"label": member, "path": paths[member]} for member in group],
                        "image_output": "panels",
                    }, raw=True)
                    self.assertTrue(any(block["type"] == "image" for block in result["content"]))
                    sheet = result["structuredContent"]["artifacts"]["panels"]
                    self.assertEqual([panel["label"] for panel in sheet["panels"]], group)
                    sheets[key].append(sheet)
                sheet_pins = {sheet["sha256"] for sheet in sheets[key]}
                self.assertEqual(len(sheet_pins), len(dataset["review_sheet_groups"]))

                await call("prepare_approval_set", {**review, "release_version": "v2"}, error=True)
                for selection in (review["selection"][:-1], [*review["selection"], review["selection"][0]]):
                    await call("prepare_approval_set", {**review, "selection": selection}, error=True)
                plan = await call("prepare_approval_set", review)
                sealed = await call("prepare_approval_set", plan["write_arguments"])
                self.assertEqual(sealed["state"], "completed")
                native = sealed["manifest"]["native_overview"]
                self.assertEqual(len(native["panels"]), panels)
                self.assertEqual(len(sealed["manifest"]["members"]), count)
                self.assertEqual(native["sha256"], dataset["expected_native_overview"]["sha256"])
                self.assertNotIn(native["sha256"], sheet_pins)
                self.assertNotEqual(sealed["manifest"]["overview"]["sha256"], native["sha256"])
                if key == "turnaround":
                    self.assertEqual({row["source_revision"] for row in review["selection"]}, {"r01", "r02", "r03"})
                    self.assertEqual(sum(row["carry_forward"] for row in review["selection"]), 2)
                discovery = {field: review[field] for field in (*selector, "candidates_path", "release_version")}
                listed = await call("discover_project_reviews", discovery)
                self.assertEqual([entry["selection_id"] for entry in listed["reviews"]], [sealed["selection_id"]])
                exact = await call("discover_project_reviews", {
                    **discovery, "selection_id": sealed["selection_id"],
                    "expected_review_manifest_sha256": sealed["review_manifest_sha256"],
                })
                self.assertEqual(exact["reviews"][0]["manifest"], sealed["manifest"])
                publication = {
                    "review_manifest_path": sealed["review_manifest_path"],
                    "review_manifest_sha256": sealed["review_manifest_sha256"],
                    "release_version": review["release_version"], "publication_kind": dataset["publication_kind"],
                    "expected_current_manifest_sha256": exact["active_manifest_sha256"],
                    "derived_files": [{"review_path": native["path"], "sha256": native["sha256"],
                                       "published_path": dataset["expected_native_overview"]["path"],
                                       "role": "native overview"}],
                }
                request = {**selector, "publication": publication}
                intent = await call("plan_publication_intent", request)
                members = intent["publication_intent"]["members"]
                self.assertEqual([row["asset_id"] for row in members],
                                 [ASSET_PREFIX + row["sha256"] for row in review["selection"]])
                self.assertTrue(all("unknown_prior_evidence" not in row for row in members))
                if key == "turnaround":
                    self.assertTrue(members[2]["carry_forward"])
                    self.assertIn("carry_forward_proof", members[2])
                    self.assertNotIn("source_candidate_path", members[2])
                    self.assertFalse(members[1]["carry_forward"])
                    self.assertEqual(members[1]["sha256"], members[1]["prior_member"]["sha256"])
                    self.assertIn("source_candidate_path", members[1])
                await call("publish_approved_set", {**selector, **publication, "execution": "write"}, error=True)
                self.assertEqual((await call("get_project_owner_decision", {
                    **selector, "request_id": "gate6-test",
                }))["state"], "not_found")
                self.assertEqual(exact["active_manifest_sha256"], review["expected_current_manifest_sha256"])
                prepared[key] = (request, intent)

            other, other_path, other_headers = await self.open_run(client)
            self.assertNotEqual(other["run_id"], run["run_id"])
            await self.call(client, other_path, other_headers, "plan_publication_intent",
                            prepared["turnaround"][0], error=True)

        completed = {}
        # Restart the bootstrap and initialize a new MCP session for the same run.
        async with self.transport(fixture_mode="lifecycle") as client:
            call = partial(self.call, client, path, await self.connect(client, path))
            ids = {field: full["binding"][field] for field in ("project_id", "job_id")}
            for key, (request, intent) in prepared.items():
                dataset = fixture["sets"][key]
                selector = {field: request[field] for field in ("project_id", "release_root")}
                self.assertEqual(await call("plan_publication_intent", request), intent)
                decision_args = {
                    **request, "publication_intent_sha256": intent["publication_intent_sha256"],
                    "request_id": "gate6-test", "attestation": {
                        "mode": "caller_attested", "decision": "approve", "scope": "release_and_derivatives",
                        "owner": "Synthetic developer fixture", "date": "2026-01-03",
                        "instruction": "Synthetic consent for this disposable developer test and its exact intent.",
                    },
                }
                decision = await call("record_project_owner_decision", decision_args)
                self.assertEqual(await call("record_project_owner_decision", decision_args), decision)
                self.assertEqual((await call("get_project_owner_decision", {
                    **selector, "request_id": decision_args["request_id"],
                }))["decision_ref"], decision["decision_ref"])
                publication = {**selector, **request["publication"], "decision_ref": decision["decision_ref"]}
                await call("publish_approved_set", {**publication, "derived_files": []}, error=True)
                plan = await call("publish_approved_set", publication)
                self.assertEqual(plan["publication_review"], intent["publication_intent"])
                result = await call("publish_approved_set", plan["write_arguments"])
                self.assertEqual(await call("publish_approved_set", plan["write_arguments"]), result)
                manifest = {"path": result["manifest_path"], "sha256": result["new_manifest_sha256"]}

                async def govern(pin, **fields):
                    plan = await call("govern_project", {
                        **ids, "expected_before_sha256": pin["sha256"],
                        "operation": {"target": pin["path"], **fields},
                    })
                    self.assertEqual(plan["status"], "planned")
                    result = await call("govern_project", plan["write_arguments"])
                    self.assertEqual(result["status"], "verified")
                    self.assertEqual(await call("govern_project", plan["write_arguments"]), result)
                    return result["readback"]

                denied = await call("govern_project", {
                    **ids, "expected_before_sha256": dataset["status"]["sha256"],
                    "operation": {"target": dataset["status"]["path"], "kind": "update_markdown_section",
                                  "heading": "Independent validation", "body": "Unauthorized section."},
                })
                self.assertEqual(denied["status"], "blocked")
                status = await govern(dataset["status"], kind="update_markdown_section", heading="Publication",
                                      body=f"Fixture published {publication['release_version']}.")
                pending = await call("validate_project", {**dataset["validation"], "persist": False})
                self.assertEqual(pending["status"], "pass_with_warnings")
                self.assertEqual(sum(f["code"] == "registry_registration_pending" for f in pending["findings"]),
                                 len(dataset["registry_transitions"]))
                registry = dataset["registry"]
                for transition in dataset["registry_transitions"]:
                    registry = await govern(registry, kind="record_release_transition", manifest=manifest, **transition)
                validation = await call("validate_project", dataset["validation"])
                self.assertEqual(validation["status"], "pass")
                self.assertEqual(validation["checks"]["release_panels"]["checked"],
                                 1 + len(dataset["expected_native_overview"]["panels"]))
                completed[key] = (manifest, status, registry, validation["evidence"], decision["decision_ref"])

            # Independent readback gets a new MCP session and reads actual bytes.
            read = partial(self.call, client, path, await self.connect(client, path))
            for key, (manifest, status, registry, report, decision_ref) in completed.items():
                dataset = fixture["sets"][key]

                async def inspect(pin, root="project", **options):
                    result = await read("inspect_file", {"root": root, "path": pin["path"],
                                                         "expected_sha256": pin["sha256"], "preview": bool(options), **options})
                    self.assertEqual(result["sha256"], pin["sha256"])
                    return result

                for sheet in sheets[key]:
                    await inspect(sheet, "job")
                active = (await inspect(manifest))["json"]
                decision = await read("get_project_owner_decision", {
                    "project_id": ids["project_id"], "release_root": active["release_root"],
                    "request_id": decision_ref["request_id"],
                })
                self.assertEqual(decision["decision_ref"], decision_ref)
                self.assertEqual(active["decision_ref"], decision_ref)
                self.assertEqual(active["release_version"], dataset["review"]["release_version"])
                self.assertEqual(len(active["members"]), len(dataset["registry_transitions"]))
                rows = (await inspect(registry))["json"]
                self.assertIn({"unrelated": "preserve"}, rows)
                by_id = {row["asset_id"]: row for row in rows if "asset_id" in row}
                for transition in dataset["registry_transitions"]:
                    member = transition["member"]
                    await inspect(member["artifact"])
                    self.assertEqual(by_id[member["asset_id"]]["relative_path"], member["artifact"]["path"])
                    if previous := transition.get("previous"):
                        self.assertEqual(by_id[previous["asset_id"]]["superseded_by"], member["asset_id"])
                markdown = (await inspect(status))["markdown"]
                self.assertIn("Fixture published", markdown)
                self.assertIn("## Independent validation\n\nPending.", markdown)

                async def compare_panels(strip, member_pins, panels):
                    for panel in panels:
                        crop = await inspect(strip, crop=panel["box_xyxy"])
                        member = await inspect(member_pins[panel["member_id"]])
                        self.assertEqual(crop["preview"]["pixel_sha256"], member["image"]["pixel_sha256"])

                member_pins = {member["member_id"]: transition["member"]["artifact"]
                               for member, transition in zip(active["members"], dataset["registry_transitions"],
                                                             strict=True)}
                strip = dataset["expected_native_overview"]
                await compare_panels(strip, member_pins, strip["panels"])
                self.assertEqual((await inspect(report, "job"))["json"]["status"], "pass")
                self.assertEqual((await read("validate_project", {**dataset["validation"],
                                                                 "persist": False}))["status"], "pass")
                if archive := active["supersedes"]:
                    self.assertEqual(key, "turnaround")
                    self.assertEqual(len(archive["archived_files"]), 9)
                    self.assertEqual(archive["archived_manifest_sha256"], dataset["prior_manifest"]["sha256"])
                    old = (await inspect({"path": archive["archived_manifest_path"],
                                          "sha256": archive["archived_manifest_sha256"]}))["json"]
                    for old_path, archived in archive["archived_files"].items():
                        await inspect({"path": archived["archived_path"], "sha256": archived["sha256"]})
                        await read("inspect_fixture_file", {"root": "project", "path": old_path}, error=True)

                    def archived_pin(path):
                        entry = archive["archived_files"][path]
                        return {"path": entry["archived_path"], "sha256": entry["sha256"]}

                    old_members = {row["member_id"]: archived_pin(f"{active['release_root']}/{row['published_filename']}")
                                   for row in old["members"]}
                    old_strip = dataset["prior_overview"]
                    await compare_panels(archived_pin(old_strip["path"]), old_members, old_strip["panels"])
                else:
                    self.assertIsNone(dataset["prior_manifest"])

    async def test_compact_discovery_routes_a_fresh_client(self):
        async with self.transport(comfy_url="http://127.0.0.1:1") as client:
            run, path, headers = await self.open_run(client)
            legacy = await self.call(client, path, headers, "get_context", {"detail": "full"})
            compact = await self.call(client, path, headers, "get_context")
            self.assertEqual(await self.call(client, path, headers, "get_context", {"detail": "compact"}), compact)
            self.assertEqual(compact["binding"], legacy["binding"])
            inventory = await self.rpc(client, path, headers, "tools/list")
            names = {tool["name"] for tool in inventory["tools"]}
            self.assertEqual(set(legacy["tools"]), names)
            operations = set(compact["enabled_operations"])
            self.assertEqual(operations - names, {
                "prepare_candidates.with_project_id", "prepare_approval_set.with_project_id",
                "publish_approved_set.with_project_id",
            })
            self.assertTrue(names <= operations)
            self.assertEqual(compact["path_bases"]["stage_project_inputs.source"], "project_root")
            self.assertEqual(compact["path_bases"]["stage_project_inputs.destination"], "job_root")
            self.assertEqual(compact["path_bases"]["publish_approved_set"], "project_root")
            self.assertEqual(compact["generation_workflows"], {"solid_color": "connectivity_probe"})
            for field in ("guides", "capabilities", "authorized_destinations", "policies"):
                self.assertNotIn(field, compact)
                self.assertIn(field, legacy)

            self.assertEqual(compact["guide_calls"], legacy["guide_calls"])
            self.assertEqual(set(compact["tools"]), names)
            guide_call = compact["first_call"]
            self.assertEqual(guide_call, legacy["guide_calls"]["character-protected-edit"])
            guide = await self.call(client, path, headers, guide_call["name"], guide_call["arguments"])
            self.assertEqual(guide["status"], "available")

            route = compact["validation"]
            self.assertTrue(route["available"])
            self.assertEqual(route["connection_scope"], "separate")
            self.assertEqual(route["connection"]["transport"], "streamable-http")
            bootstrap_path = urlsplit(route["connection"]["url"]).path
            self.assertNotIn(route["call"]["name"], names)
            bootstrap_headers = await self.connect(client, bootstrap_path)
            boot = await self.call(client, bootstrap_path, bootstrap_headers, "get_context")
            self.assertEqual(boot["first_call"], route["call"])
            opened = await self.call(client, bootstrap_path, bootstrap_headers,
                                     route["call"]["name"], route["call"]["arguments"])
            self.assertNotEqual(opened["endpoint"], run["endpoint"])
            next_path = urlsplit(opened["endpoint"]).path
            next_headers = await self.connect(client, next_path)
            first = opened["first_call"]
            context = await self.call(client, next_path, next_headers, first["name"], first["arguments"])
            self.assertNotEqual(context["binding"], compact["binding"])

    async def test_r02_prefixed_fixture_through_sealed_preview(self):
        prefix = "/validation/character-r02"
        origin = "https://validation.example.test"
        bootstrap_path = prefix + "/mcp"
        async with self.transport(route_prefix=prefix, fixture_mode="r02", public_origin=origin) as client:
            response = await client.post(BOOTSTRAP_PATH, headers=ACCEPT)
            self.assertEqual(response.status_code, 404)
            bootstrap = await self.connect(client, bootstrap_path)
            boot_context = await self.call(client, bootstrap_path, bootstrap, "get_context")
            self.assertEqual(boot_context["bootstrap_endpoint"], origin + bootstrap_path)
            run = await self.call(client, bootstrap_path, bootstrap, "open_validation_run")
            path = f"{prefix}/runs/{run['run_id']}/mcp"
            self.assertEqual(run["endpoint"], origin + path)
            headers = await self.connect(client, path)

            async def call(name, arguments=None, **options):
                return await self.call(client, path, headers, name, arguments, **options)

            context = await call("get_context")
            self.assertEqual(context["validation"]["connection"]["url"], origin + bootstrap_path)
            guide_call = context["guide_calls"]["r02_validation"]
            guide = await call(guide_call["name"], guide_call["arguments"])
            self.assertEqual(guide["status"], "available")
            self.assertIn("Continue after authorization", guide["markdown"])
            fixture = await call("get_fixture_manifest")
            self.assertEqual(fixture["fixture_mode"], "r02")
            inputs, calls, oracle = (fixture[key] for key in ("inputs", "calls", "oracle"))

            release_args = {"scope": "release", "path": fixture["release_root"]}
            starting_release = await call("discover_artifacts", release_args)
            self.assertEqual(starting_release["manifest"]["authority"]["status"], "approved_active")
            self.assertEqual(starting_release["total"], 2)

            async def inspect_pin(pin, *, preview=False):
                return await call("inspect_file", {
                    "root": "job", "path": pin["path"], "expected_sha256": pin["sha256"], "preview": preview,
                })

            for role, expected in {"base": (0, None), "donor": (None, None), "conflicting": (0, 1.0)}.items():
                image = (await inspect_pin(inputs[role]))["image"]
                header = image["png_header"]
                self.assertEqual((header["srgb_intent"], header["gamma"]), expected)
                self.assertIsNone(header["chromaticity"])
                self.assertIsNone(image["icc_profile"])
                self.assertEqual([image["width"], image["height"]], oracle["box"][2:])
            normalize = calls["normalize"]
            await call("normalize_image_color", {k: v for k, v in normalize.items() if k != "source_assumption"},
                       error=True)
            await call("normalize_image_color", {**normalize, "source": inputs["conflicting"]}, error=True)
            normalized_plan = await call("normalize_image_color", normalize)
            normalized = await call("normalize_image_color", normalized_plan["write_arguments"])
            self.assertEqual(normalized["method"], "relabel")
            self.assertEqual(normalized["changed_rgb_pixels"], 0)
            self.assertEqual(normalized["changed_alpha_pixels"], 0)
            self.assertEqual((await inspect_pin(normalized["artifact"]))["image"]["png_header"]["srgb_intent"], 0)

            initial = await call("build_edit_mask", calls["initial_mask"])
            outgoing = await call("select_native_feature", calls["outgoing_selection"])
            incoming = await call("select_native_feature", {
                **calls["incoming_selection"], "source": normalized["artifact"],
            })
            self.assertEqual(outgoing["count"], oracle["source_feature_pixels"])
            self.assertEqual(incoming["count"], oracle["donor_feature_pixels"])

            async def prepare(built):
                return await call("prepare_donor", {
                    **calls["prepare"], "donor": normalized["artifact"],
                    "permission": {"path": built["mask_path"], "sha256": built["mask_sha256"]},
                    "exclusions": {"path": built["exclusions_path"], "sha256": built["exclusions_sha256"]},
                    **outgoing["handoff"]["source_feature"]["prepare_donor"],
                    **incoming["handoff"]["donor_feature"]["prepare_donor"],
                })

            outgoing_pin = outgoing["artifacts"]["mask"]
            incoming_pin = incoming["artifacts"]["mask"]
            coverage_args = {
                "source_feature_path": outgoing_pin["path"],
                "donor_feature_path": incoming_pin["path"],
                "coverage_inspection": {
                    **calls["coverage_inspection"],
                    "outgoing_sha256": outgoing_pin["sha256"],
                    "incoming_sha256": incoming_pin["sha256"],
                },
            }
            for pin in (inputs["inspection_roi"], outgoing_pin, incoming_pin):
                self.assertEqual((await inspect_pin(pin))["sha256"], pin["sha256"])

            initial_prepare = await prepare(initial)
            initial_preview = await call("protected_edit", {
                **initial_prepare["next_call"]["arguments"], **coverage_args,
            })
            region = initial_preview["feature_coverage"]["regions"]["incoming_outside_effective_permission"]
            self.assertEqual(region["pixels"], oracle["initial_clipped_pixels"])
            initial_report = initial_preview["feature_coverage"]["independent"]
            clipping = initial_report["verified"]["incoming_clipping"]
            self.assertEqual(clipping["scope"]["pixels"], oracle["donor_feature_pixels"])
            self.assertEqual(clipping["finding"]["pixels"], oracle["initial_clipped_pixels"])
            self.assertEqual(clipping["finding"]["bbox"], oracle["initial_clipped_box"])
            initial_artifacts = {item["role"]: item for item in initial_preview["artifacts"]}
            for role in ("mask", "proposed"):
                crop = initial_artifacts[f"coverage-incoming_clipping-{role}"]
                self.assertEqual(crop["box"], oracle["initial_clipped_box"])
                reopened = await inspect_pin(crop, preview=True)
                self.assertEqual(reopened["sha256"], crop["sha256"])
                self.assertEqual(reopened["preview"]["pixel_sha256"], crop["pixel_sha256"])
            clipped_mask = initial_artifacts["coverage-incoming_clipping-mask"]
            mask_readback = await call("inspect_file", {
                "root": "job", "path": clipped_mask["path"], "expected_sha256": clipped_mask["sha256"],
                "pixels": [[0, 0], [1, 0], [0, 1], [1, 1]],
            })
            self.assertEqual(mask_readback["preview"]["pixel_sha256"], clipped_mask["pixel_sha256"])
            self.assertEqual([sample["value"] for sample in mask_readback["image"]["samples"]],
                             oracle["initial_clipped_mask"])

            refined = await call("build_edit_mask", {
                **calls["refine_mask"], "prior_definition": {
                    "path": initial["evidence_path"], "sha256": initial["evidence_sha256"],
                },
            })
            prepared = await prepare(refined)
            self.assertEqual(prepared["regions"]["restored"]["pixels"], oracle["restored_pixels"])
            preview_result = await call("protected_edit", {
                **prepared["next_call"]["arguments"], **coverage_args, "save_review_receipt": True,
                "include_difference": True, "review_boxes": calls["review_boxes"],
                "required_clear": calls["required_clear"],
            }, raw=True)
            preview = preview_result["structuredContent"]
            self.assertTrue(any(block["type"] == "image" for block in preview_result["content"]))
            self.assertEqual(preview["proposed_pixel_sha256"], oracle["pixel_sha256"])
            self.assertEqual(preview["feature_coverage"]["failures"], [])
            self.assertEqual(preview["counts"], {
                "changed_rgb_pixels": oracle["changed_rgb_pixels"], "changed_alpha_pixels": 0,
                "changed_exclusion_pixels": 0, "changed_pixels_outside": 0,
            })
            receipt = preview["review_receipt"]
            review = await call("inspect_file", {
                "root": "job", "path": receipt["path"], "expected_sha256": receipt["sha256"],
            })
            report = preview["feature_coverage"]["independent"]
            self.assertEqual(report["proposed_pixel_sha256"], oracle["pixel_sha256"])
            self.assertEqual(report["inputs"]["inspection_roi"], inputs["inspection_roi"])
            for role, pin in (("source_feature", outgoing_pin), ("donor_feature", incoming_pin)):
                self.assertEqual(report["inputs"][role], {key: pin[key] for key in ("path", "sha256")})
            self.assertEqual(report["geometry"]["restoration"]["pixels"], oracle["restored_pixels"])
            self.assertEqual(report["geometry"]["nonzero_weight"]["pixels"], oracle["changed_rgb_pixels"])
            self.assertEqual(report["geometry"]["full_weight"]["pixels"], oracle["changed_rgb_pixels"] - 1)
            self.assertEqual(report["compositor_weight"]["denominator"], 65025)
            self.assertEqual(report["compositor_weight"]["mode"], "I;16")
            for finding in report["verified"].values():
                self.assertEqual(finding["finding"]["pixels"], 0)
                self.assertIsNone(finding["finding"]["bbox"])
            self.assertEqual(report["suspected"]["color_remnants"]["finding"]["pixels"], 0)
            self.assertEqual(review["json"]["coverage"]["features"]["independent"], report)
            self.assertEqual(review["json"]["inputs"]["inspection_roi"], inputs["inspection_roi"])
            proposed = review["json"]["preview_artifacts"]["proposed"]
            samples = list(oracle["samples"].values())
            inspected = await call("inspect_fixture_file", {
                "root": "job", "path": proposed["path"], "pixels": [sample["xy"] for sample in samples],
            })
            self.assertEqual(inspected["sha256"], proposed["sha256"])
            self.assertEqual(inspected["image"]["samples"], [
                {"x": sample["xy"][0], "y": sample["xy"][1], "value": sample["rgba"]}
                for sample in samples
            ])
            analysis = await call("analyze_image_region", {
                "source": {"path": proposed["path"], "sha256": proposed["sha256"]},
                "comparison": oracle["ref"], "box": oracle["box"], "tolerance": 0,
            })
            self.assertEqual(analysis["difference"]["exact_mismatch_count"], 0)
            diagnostics = await call("review_images", {
                "base_path": inputs["base"]["path"], "result_path": proposed["path"],
                "mask_path": refined["mask_path"], "exclusions_path": refined["exclusions_path"],
                "protected_masks": {role: inputs[role]["path"] for role in ("neck", "clothing")},
                "require_unchanged_alpha": True,
            })
            self.assertTrue(diagnostics["checks"]["passed"])
            self.assertEqual(await call("discover_artifacts", release_args), starting_release)
            for ref in fixture["untouched"]:
                readback = await call("inspect_fixture_file", {"root": ref["root"], "path": ref["path"]})
                self.assertEqual(readback["sha256"], ref["sha256"])

    async def test_r03_pinned_oracle_staging_and_native_geometry(self):
        prefix = "/validation/character-r03"
        async with self.transport(route_prefix=prefix, fixture_mode="r03") as client:
            bootstrap = await self.connect(client, prefix + "/mcp")
            inventory = await self.rpc(client, prefix + "/mcp", bootstrap, "tools/list")
            self.assertEqual({row["name"] for row in inventory["tools"]}, {"get_context", "open_validation_run"})
            run = await self.call(client, prefix + "/mcp", bootstrap, "open_validation_run")
            path = urlsplit(run["endpoint"]).path
            self.assertEqual(path, f"{prefix}/runs/{run['run_id']}/mcp")
            headers = await self.connect(client, path)

            async def call(name, arguments=None, **options):
                return await self.call(client, path, headers, name, arguments, **options)

            manifest = await call("get_fixture_manifest")
            self.assertEqual(manifest["fixture_mode"], "r03")
            self.assertEqual(manifest["run_id"], run["run_id"])
            context = await call("get_context")
            self.assertNotIn("r02_validation", context["guide_calls"])
            guide = context["guide_calls"]["r03_validation"]
            self.assertEqual((await call(guide["name"], guide["arguments"]))["status"], "available")
            self.assertNotIn("publish_approved_set.with_project_id", context["path_bases"])
            oracle, inputs, calls = (manifest[key] for key in ("oracle", "inputs", "calls"))
            pin = calls["inspect_oracle"]
            readback = await call("inspect_file", pin)
            image = readback["image"]
            self.assertEqual(readback["sha256"], oracle["ref"]["sha256"])
            self.assertEqual(image["pixel_sha256"], oracle["pixel_sha256"])
            self.assertEqual(oracle["pixel_sha256"],
                             "e9e4d4362e59750380e55fcfd2b2b8a1a142857e897ea26f12dd312cbd51c0a8")
            self.assertEqual((image["mode"], image["width"], image["height"]), ("RGBA", 1024, 1536))
            self.assertEqual(image["width"] * image["height"], oracle["covered_pixels"])
            self.assertEqual(
                {(sample["x"], sample["y"]): sample["value"] for sample in image["samples"]},
                {tuple(sample["xy"]): sample["rgba"] for sample in oracle["samples"].values()},
            )
            self.assertEqual(oracle["samples"]["partial_alpha"]["rgba"], [100, 120, 130, 203])
            self.assertEqual(oracle["samples"]["neck_half"]["rgba"], [160, 130, 80, 193])

            cropped = await call("inspect_file", {
                **pin, "preview": True, "pixels": [[1023, 1535]], "crop": [1022, 1534, 1024, 1536],
            }, raw=True)
            self.assertEqual(cropped["structuredContent"]["preview"]["box"], [1022, 1534, 1024, 1536])
            image_block = next(block for block in cropped["content"] if block["type"] == "image")
            with Image.open(BytesIO(b64decode(image_block["data"]))) as decoded:
                self.assertEqual(decoded.size, (2, 2))
                self.assertEqual(decoded.getpixel((1, 1)), (20, 40, 60, 255))
            for invalid in (
                {"pixels": [[1024, 1535]]}, {"pixels": [[0, -1]]}, {"pixels": [[0, 0]] * 65},
                {"preview": True, "crop": [1023, 1535, 1025, 1536]},
                {"preview": True, "crop": [1023, 1535, 1023, 1536]},
                {"expected_sha256": "0" * 64},
            ):
                await call("inspect_file", {**pin, **invalid}, error=True)

            plan = await call("stage_project_inputs", calls["stage"])
            staged = await call("stage_project_inputs", plan["write_arguments"])
            self.assertEqual(await call("stage_project_inputs", plan["write_arguments"]), staged)
            staged_refs = {row["role"]: {key: row["ref"][key] for key in ("path", "sha256")}
                           for row in staged["inputs"]}
            self.assertEqual(list(staged_refs), ["base", "primary", "secondary"])
            for role, staged_ref in staged_refs.items():
                self.assertEqual(staged_ref["sha256"], manifest["project_refs"][role]["sha256"])
            aligned = await call("align_reference", {
                **calls["alignment_geometry"], "source_path": staged_refs["primary"]["path"],
            })
            normalized_plan = await call("normalize_image_color", {
                "source": {"path": aligned["output_path"], "sha256": aligned["output_sha256"]},
                "target": staged_refs["base"], "source_assumption": "srgb",
            })
            normalized = await call("normalize_image_color", normalized_plan["write_arguments"])
            aligned_image = (await call("inspect_file", {
                "root": "job", "path": normalized["artifact"]["path"],
                "expected_sha256": normalized["artifact"]["sha256"], "preview": False,
            }))["image"]
            control_image = (await call("inspect_file", {
                "root": "job", "path": inputs["aligned_donor_control"]["path"],
                "expected_sha256": inputs["aligned_donor_control"]["sha256"], "preview": False,
            }))["image"]
            self.assertEqual(aligned_image["pixel_sha256"], control_image["pixel_sha256"])
            self.assertEqual(aligned_image["png_header"]["srgb_intent"], 0)

            folder = self.storage / run["run_id"]
            job = folder / "job"
            with (
                Image.open(job / oracle["ref"]["path"]) as expected,
                Image.open(job / staged_refs["base"]["path"]) as base,
            ):
                changed = ImageChops.difference(expected.convert("RGB"), base.convert("RGB"))
                self.assertEqual(changed.getbbox(), tuple(oracle["changed_box"]))
                self.assertEqual(max(high for _, high in changed.getextrema()), oracle["max_channel_difference"])
                self.assertEqual(sum(pixel != (0, 0, 0) for pixel in changed.getdata()), oracle["changed_rgb_pixels"])
                self.assertEqual(expected.getchannel("A").tobytes(), base.getchannel("A").tobytes())
                for role, invert in (("exclusions", False), ("final_permission", True)):
                    with Image.open(job / inputs[role]["path"]) as mask:
                        checked = ImageChops.invert(mask) if invert else mask
                        self.assertIsNone(ImageChops.multiply(changed, checked.convert("RGB")).getbbox())
                with Image.open(job / inputs["comparison_probe"]["path"]) as probe:
                    delta = ImageChops.difference(expected.getchannel("R"), probe.getchannel("R"))
                    metrics = oracle["tolerance_probe"]
                    histogram = delta.histogram()
                    self.assertEqual(sum(histogram[1:]), metrics["exact"])
                    self.assertEqual(sum(histogram[2:]), metrics["over_tolerance_one"])
                    self.assertEqual(delta.getextrema()[1], metrics["max_channel_difference"])
                    self.assertEqual(list(delta.getbbox()), metrics["bbox"])
                    with Image.open(job / inputs["masked_roi"]["path"]) as mask:
                        masked = ImageChops.multiply(delta, mask)
                        self.assertEqual(mask.histogram()[255], metrics["masked_covered"])
                        self.assertEqual(masked.histogram()[1], metrics["masked_exact"])
                        self.assertEqual(masked.getextrema()[1], metrics["masked_max_channel_difference"])
                        self.assertEqual(list(masked.getbbox()), metrics["masked_bbox"])
                rebuilt = Image.new("RGBA", expected.size)
                members = manifest["bundle"]["members"]
                self.assertEqual(len({member["destination"] for member in members}), 64)
                for member in members:
                    data = (job / member["ref"]["path"]).read_bytes()
                    self.assertEqual(sha256(data).hexdigest(), member["ref"]["sha256"])
                    with Image.open(BytesIO(data)) as tile:
                        self.assertEqual(tile.size, (128, 192))
                        rebuilt.paste(tile, member["box"][:2])
                self.assertEqual(rebuilt.tobytes(), expected.tobytes())

            for role, initial, final in (
                ("incoming", "initial_permission", "final_permission"),
                ("outgoing", "initial_restoration", "restoration"),
            ):
                with (
                    Image.open(job / inputs[initial]["path"]) as before,
                    Image.open(job / inputs[final]["path"]) as after,
                ):
                    delta = ImageChops.difference(before, after)
                    self.assertEqual(list(delta.getbbox()), oracle["initial_omissions"][role]["box"])
                    self.assertEqual(delta.histogram()[255], oracle["initial_omissions"][role]["pixels"])

        async with self.transport(route_prefix=prefix, fixture_mode="r03") as client:
            fresh = await self.connect(client, path)
            self.assertEqual(await self.call(client, path, fresh, "get_fixture_manifest"), manifest)
        with self.assertRaises(ExceptionGroup) as mismatch:
            async with self.transport():
                self.fail("Default mode accepted r03 storage")
        error = mismatch.exception
        while isinstance(error, ExceptionGroup):
            self.assertEqual(len(error.exceptions), 1)
            error = error.exceptions[0]
        self.assertIsInstance(error, ValueError)
        self.assertIn("storage dedicated to the configured fixture mode", str(error))

    def test_validation_route_options(self):
        for prefix in ("", "/", "relative", "/has//gaps", "/../path", "/{run_id}", "/escape%2fother"):
            with self.subTest(prefix=prefix), self.assertRaises(ValueError):
                create_validation_app(self.storage, route_prefix=prefix)
        with self.assertRaises(ValueError):
            create_validation_app(self.storage, fixture_mode="unknown")

    async def test_sessions_capacity_persistence_and_independent_readback(self):
        async with self.transport() as client:
            bootstrap = await self.connect(client, BOOTSTRAP_PATH)
            inventory = await self.rpc(client, BOOTSTRAP_PATH, bootstrap, "tools/list")
            self.assertEqual({tool["name"] for tool in inventory["tools"]}, {"get_context", "open_validation_run"})
            context = await self.call(client, BOOTSTRAP_PATH, bootstrap, "get_context")
            self.assertEqual(context["first_call"]["name"], "open_validation_run")
            first, second = await asyncio.gather(self.open_run(client), self.open_run(client))
            run, path, headers = first
            other, other_path, _ = second
            self.assertRegex(run["run_id"], r"^[0-9a-f]{48}$")
            self.assertNotEqual(run["run_id"], other["run_id"])
            self.assertEqual(run["first_call"]["name"], "get_context")
            context = await self.call(client, path, headers, "get_context")
            self.assertEqual(context["binding"]["environment"], "validation")
            manifest = await self.call(client, path, headers, "get_fixture_manifest")
            self.assertEqual(manifest["run_id"], run["run_id"])
            tools = await self.rpc(client, path, headers, "tools/list")
            self.assertTrue({"get_fixture_manifest", "inspect_file", "inspect_fixture_file", "publish_approved_set"} <= {
                tool["name"] for tool in tools["tools"]
            })
            self.assertNotIn("open_validation_run", {tool["name"] for tool in tools["tools"]})
            rejected = await client.post(other_path, headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
            self.assertEqual(rejected.status_code, 404)
            unknown = path.replace(run["run_id"], "f" * 48)
            self.assertEqual((await client.post(unknown, headers=headers)).status_code, 404)
            await self.call(client, BOOTSTRAP_PATH, bootstrap, "open_validation_run", error=True)

            replay = manifest["offline_replay"]
            base = await self.call(client, path, headers, "inspect_fixture_file", {
                "root": "job", "path": replay["base_ref"]["path"], "pixels": [[0, 0]],
            }, raw=True)
            image = base["structuredContent"]["image"]
            self.assertEqual((image["mode"], image["width"], image["height"]), ("RGB", 11, 9))
            self.assertEqual(image["samples"][0]["value"], [24, 48, 72])
            native = next(block for block in base["content"] if block["type"] == "image")
            self.assertEqual(native["mimeType"], "image/png")
            self.assertEqual(sha256(b64decode(native["data"])).hexdigest(), replay["base_ref"]["sha256"])

            job = self.storage / run["run_id"] / "job"
            outside = self.storage / other["run_id"] / "job" / replay["base_ref"]["path"]
            (job / "escape.png").symlink_to(outside)
            (job / "escape-dir").symlink_to(outside.parent, target_is_directory=True)
            Image.new("RGB", (4097, 1024)).save(job / "large.png")
            Image.new("RGB", (600, 300)).save(job / "preview.png")
            preview = await self.call(client, path, headers, "inspect_fixture_file", {
                "root": "job", "path": "preview.png",
            }, raw=True)
            block = next(block for block in preview["content"] if block["type"] == "image")
            with Image.open(BytesIO(b64decode(block["data"]))) as decoded:
                self.assertEqual(decoded.size, (512, 256))
            for bad_path in ("escape.png", "escape-dir/base.png", "../project", "/etc/passwd", "large.png"):
                await self.call(client, path, headers, "inspect_fixture_file", {
                    "root": "job", "path": bad_path,
                }, error=True)
            await self.call(client, path, headers, "inspect_fixture_file", {
                "root": "job", "path": replay["base_ref"]["path"], "pixels": [[0, 0]] * 65,
            }, error=True)

        async with self.transport() as client:
            fresh = await self.connect(client, path)
            self.assertNotEqual(headers["Mcp-Session-Id"], fresh["Mcp-Session-Id"])
            self.assertEqual(await self.call(client, path, fresh, "get_fixture_manifest"), manifest)
            bootstrap = await self.connect(client, BOOTSTRAP_PATH)
            await self.call(client, BOOTSTRAP_PATH, bootstrap, "open_validation_run", error=True)

    async def test_prepare_stage_replay_export_and_exact_review(self):
        async with self.transport() as client:
            run, path, headers = await self.open_run(client)

            async def call(name, args=None, **options):
                return await self.call(client, path, headers, name, args, **options)

            manifest = await call("get_fixture_manifest")
            ids = {"project_id": f"validation-{run['run_id']}", "job_id": f"job-{run['run_id']}"}
            lifecycle = manifest["lifecycle"]
            release = lifecycle["release"]
            read = await call("inspect_fixture_file", {"root": "project", "path": release["active_manifest"]["path"]})
            self.assertEqual(read["sha256"], release["active_manifest"]["sha256"])
            self.assertEqual(len(read["json"]["members"]), 2)
            prepared = await call("prepare_candidates", {
                "project_id": ids["project_id"], "release_root": release["release_root"],
            })
            seeded = await call("prepare_candidates", prepared["write_arguments"])
            self.assertEqual((seeded["verified_archive_count"], seeded["verified_seed_count"]), (3, 2))
            self.assertEqual(await call("prepare_candidates", prepared["write_arguments"]), seeded)
            archive = {row["source_path"]: row for row in seeded["files"]}
            for original in [release["old_candidate"], *release["sidecars"]]:
                result = await call("inspect_fixture_file", {
                    "root": "project", "path": archive[original["path"]]["archived_path"],
                })
                self.assertEqual(result["sha256"], original["sha256"])
            for pin in release["untouched"]:
                result = await call("inspect_fixture_file", {"root": "project", "path": pin["path"]})
                self.assertEqual(result["sha256"], pin["sha256"])

            prop = lifecycle["prop_release"]
            prop_plan = await call("prepare_candidates", {
                "project_id": ids["project_id"], "release_root": prop["release_root"],
                "candidates_root": prop["candidates_root"],
            })
            self.assertEqual(prop_plan["seed_count"], 3)
            chosen = seeded["seeds"][0]
            refs = [{"path": chosen["seed_path"], "sha256": chosen["sha256"]}, *manifest["references"]]
            packet = manifest["packet"]
            stage = await call("stage_project_inputs", {**ids, "inputs": [
                {"role": role, "project_path": pin["path"], "expected_sha256": pin["sha256"]}
                for role, pin in zip(packet["expected_roles"], refs, strict=True)
            ]})
            staged = await call("stage_project_inputs", stage["write_arguments"])
            self.assertEqual(await call("stage_project_inputs", stage["write_arguments"]), staged)
            packet_args = {
                "task_id": "validation-stage", "expected_roles": packet["expected_roles"],
                "prompt_ref": packet["prompt_ref"], "workflow_ref": packet["workflow_ref"],
                "prompt_binding": packet["prompt_binding"],
                "slots": [
                    {"slot": index, "role": role, "ref": row["ref"], "expected_format": "PNG", **binding}
                    for index, (role, row, binding) in enumerate(
                        zip(packet["expected_roles"], staged["inputs"], packet["image_bindings"], strict=True), 1
                    )
                ],
            }
            packet_plan = await call("artifact_stage_packet", packet_args)
            self.assertEqual(packet_plan["status"], "planned", packet_plan)
            written = await call("artifact_stage_packet", {
                **packet_args, "execution": "write", "expected_plan_sha256": packet_plan["plan_sha256"],
            })
            self.assertEqual(written["status"], "verified", written)
            replay = manifest["offline_replay"]
            expected = manifest["expected_pixels"]
            for source, placement, samples in (
                (staged["inputs"][1]["job_path"], {"crop_box": expected["placement_box"]}, {
                    f"{x},{y}": pixel
                    for y, row in enumerate(expected["placement_rgba_rows"], 3)
                    for x, pixel in enumerate(row, 4)
                }),
                (manifest["padded_reference"]["path"], {
                    key: value for key, value in expected["padded_placement"].items() if key != "samples"
                }, expected["padded_placement"]["samples"]),
            ):
                aligned = await call("align_reference", {
                    "source_path": source, "target_width": 11, "target_height": 9, "placement": placement,
                })
                readback = await call("inspect_fixture_file", {
                    "root": "job", "path": aligned["output_path"],
                    "pixels": [[int(axis) for axis in point.split(",")] for point in samples],
                })
                self.assertEqual(readback["sha256"], aligned["output_sha256"])
                self.assertEqual({
                    f'{sample["x"]},{sample["y"]}': sample["value"] for sample in readback["image"]["samples"]
                }, samples)
            verified = await call("artifact_verify_replay", replay)
            self.assertEqual(verified["metrics"]["pixel_sha256"], manifest["expected_pixels"]["replay_pixel_sha256"])
            self.assertTrue(verified["metrics"]["file_match"])
            mixed = lifecycle["mixed_review"]
            destination = mixed["selection"][0]["source_path"]
            export = await call("export_job_results", {**ids, "preview_role": "candidate", "outputs": [{
                "role": "candidate", "job_path": replay["expected_ref"]["path"], "destination": destination,
            }]})
            exported = await call("export_job_results", export["write_arguments"])
            self.assertEqual(exported["status"], "complete")
            mixed["selection"][0]["sha256"] = exported["outputs"][0]["destination_sha256"]
            for args in (mixed, lifecycle["first_review"]):
                plan = await call("prepare_approval_set", args)
                ready = await call("prepare_approval_set", plan["write_arguments"])
                review = await call("inspect_fixture_file", {"root": "project", "path": ready["review_manifest_path"]})
                self.assertEqual(review["sha256"], ready["review_manifest_sha256"])
                overview = review["json"].get("overview")
                if overview:
                    preview = await call("inspect_fixture_file", {
                        "root": "project", "path": f'{ready["packet_path"]}/{overview["path"]}',
                    }, raw=True)
                    self.assertEqual(preview["structuredContent"]["sha256"], overview["sha256"])
                    self.assertIn("image", {block["type"] for block in preview["content"]})
                publish = {
                    "release_root": args["release_root"], "release_version": args["release_version"],
                    "review_manifest_path": ready["review_manifest_path"],
                    "publication_kind": "supersession" if overview else "first",
                    "review_manifest_sha256": ready["review_manifest_sha256"],
                    "expected_current_manifest_sha256": args.get("expected_current_manifest_sha256"),
                }
                draft = await call("publish_approved_set", publish)
                self.assertEqual(draft["state"], "planned")
                self.assertIsNone(draft["write_arguments"])
                await call("publish_approved_set", {
                    **publish, "execution": "write", "expected_plan_sha256": "0" * 64,
                }, error=True)
