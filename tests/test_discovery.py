"""Verify context and packaged guides without production inputs."""

import asyncio
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.server.mcpserver.exceptions import ToolError

from server import create_server
from skill_catalog import MAX_FILE_BYTES, SKILL_NAME


class DiscoveryTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        async def poll_thread_callbacks():
            # In-process MCP calls have no network traffic to wake the event loop
            # on runners with restricted cross-thread wakeups.
            while True:
                await asyncio.sleep(0.02)

        poll = asyncio.create_task(poll_thread_callbacks())
        self.addCleanup(poll.cancel)

    async def test_streamable_http_initialization_and_discovery(self):
        endpoint = "https://validation.example/character-validation/mcp"
        server = create_server(server_version="fixture-build", validation_url=endpoint)
        app = server.streamable_http_app(json_response=True)
        async with (
            asyncio.timeout(5),
            app.router.lifespan_context(app),
            httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app)) as client,
            streamable_http_client("http://127.0.0.1:8876/mcp", http_client=client) as (read, write),
            ClientSession(read, write) as session,
        ):
            info = await session.initialize()
            self.assertEqual(info.server_info.version, "fixture-build")
            listed = (await session.list_tools()).tools
            self.assertEqual({tool.name for tool in listed}, {"get_context", "get_tool_guide"})
            context = (await session.call_tool("get_context", {"detail": "full"})).structured_content
            self.assertIn("Call first", next(tool.description for tool in listed if tool.name == "get_context"))
            self.assertEqual(context["validation"], {
                "available": True,
                "reason": None,
                "connection": {"transport": "streamable-http", "url": endpoint},
                "url": endpoint,
                "call": {"name": "open_validation_run", "arguments": {}},
            })
            call = context["guide_calls"]["acceptance"]
            with TemporaryDirectory() as directory:
                guides = Path(directory)
                markdown = "# Validation"
                (guides / "acceptance.md").write_text(markdown, encoding="utf-8")
                with patch("discovery.GUIDE_DIRECTORY", guides):
                    guide = await session.call_tool(call["name"], call["arguments"])
            self.assertEqual(guide.structured_content["markdown"], markdown)
            self.assertEqual(guide.content[0].text, markdown)

    async def test_compact_unbound_and_invalid_detail(self):
        server = create_server()
        compact = (await server.call_tool("get_context", {})).structured_content
        self.assertEqual(compact, (await server.call_tool("get_context", {"detail": "compact"})).structured_content)
        self.assertEqual(compact["enabled_operations"], ["get_context", "get_tool_guide"])
        self.assertEqual(compact["path_bases"], {})
        full = (await server.call_tool("get_context", {"detail": "full"})).structured_content
        self.assertNotIn("guides", compact)
        self.assertEqual(compact["guide_calls"], full["guide_calls"])
        self.assertEqual({name: row["call"] for name, row in full["guides"].items()}, compact["guide_calls"])
        for call in compact["guide_calls"].values():
            guide = await server.call_tool(call["name"], call["arguments"])
            self.assertEqual(guide.structured_content["status"], "available", call)
        self.assertEqual(compact["generation_workflows"], {})
        route = compact["validation"]
        self.assertFalse(route["available"])
        for field in ("connection_scope", "connection", "call"):
            self.assertIsNone(route[field])
        self.assertIn("Ask the operator", route["reason"])
        with self.assertRaisesRegex(ToolError, "compact"):
            await server.call_tool("get_context", {"detail": "unknown"})

    async def test_unbound_context_and_packaged_markdown(self):
        server = create_server()
        result = await server.call_tool("get_context", {"detail": "full"})
        context = result.structured_content
        self.assertEqual(context["tools"], ["get_context", "get_tool_guide"])
        self.assertEqual(context["environment"], "production")
        self.assertIsNone(context["project_id"])
        self.assertIsNone(context["job_id"])
        self.assertIsNone(context["authorized_destinations"])
        self.assertEqual(context["generation_workflows"], [])
        self.assertEqual(context["binding"], {"project_id": None, "job_id": None, "environment": "production"})
        self.assertEqual(context["validation"], {
            "available": False,
            "reason": "No validation bootstrap endpoint is configured.",
            "connection": None,
            "url": None,
            "call": None,
        })
        self.assertEqual(context["destinations"]["candidate_dirs"], [])
        self.assertEqual(context["destinations"]["qc_dirs"], [])
        self.assertIsNone(context["destinations"]["export_scope"])
        self.assertIsNone(context["destinations"]["review"]["scope"])
        for base in context["path_bases"].values():
            self.assertIsNone(base["base"] if isinstance(base, dict) else base)
        self.assertEqual(set(context["workflows"]), {"solid_color", "qwen_reference"})
        for workflow in context["workflows"].values():
            self.assertFalse(workflow["enabled"])
            self.assertEqual(workflow["runtime_state"], "not_applicable")

        for name in ("get_context", "get_tool_guide"):
            call = context["guide_calls"][name]
            guide = await server.call_tool(call["name"], call["arguments"])
            self.assertEqual(guide.structured_content["status"], "available")
            self.assertTrue(guide.structured_content["markdown"].startswith(f"# {name}"))

        call = context["guide_calls"]["acceptance"]
        self.assertEqual(call, {"name": "get_tool_guide", "arguments": {"tool_name": "acceptance"}})
        markdown = "# Acceptance\r\n\r\nÉchantillon\r\n"
        with TemporaryDirectory() as directory:
            guides = Path(directory) / "mcp-guides"
            guides.mkdir()
            (guides / "acceptance.md").write_bytes(markdown.encode("utf-8"))
            (guides.parent / "private.md").write_text("private", encoding="utf-8")
            (guides / "invalid.md").write_bytes(b"\xff")
            with patch("discovery.GUIDE_DIRECTORY", guides):
                guide = await server.call_tool(call["name"], call["arguments"])
                self.assertEqual(guide.structured_content["status"], "available")
                self.assertEqual(guide.structured_content["markdown"], markdown)
                self.assertEqual(guide.content[0].text, markdown)
                for name in ("../private", "/private", "invalid", "unknown"):
                    missing = await server.call_tool("get_tool_guide", {"tool_name": name})
                    self.assertEqual(missing.structured_content["status"], "unavailable")
                    self.assertIsNone(missing.structured_content["markdown"])

        for tool in await server.list_tools():
            self.assertIsNotNone(tool.output_schema)

    async def test_workflow_guide_rejects_unsafe_packaged_files(self):
        server = create_server()
        selector = f"{SKILL_NAME}/references/protected-edit.md"
        with TemporaryDirectory() as directory:
            root = Path(directory)
            references = root / "skills" / SKILL_NAME / "references"
            references.mkdir(parents=True)
            private = root / "private.md"
            private.write_text("synthetic private data")
            guide = references / "protected-edit.md"
            with patch("discovery.REPO_ROOT", root):
                for invalid_content in (None, b"x" * (MAX_FILE_BYTES + 1), b"\xff"):
                    if invalid_content is None:
                        guide.symlink_to(private)
                    else:
                        guide.write_bytes(invalid_content)
                    result = await server.call_tool("get_tool_guide", {"tool_name": selector})
                    self.assertEqual(result.structured_content["status"], "unavailable")
                    self.assertIsNone(result.structured_content["markdown"])
                    guide.unlink()

    async def test_opt_in_generation_readiness(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            job = root / "job"
            job.mkdir()
            project = root / "project"
            project.mkdir()
            binding = root / "binding.json"
            binding.write_text(json.dumps({
                "project_id": "project", "job_id": "job", "project_root": str(project),
                "candidate_dirs": [], "qc_dirs": [], "revision_roots": [],
            }), encoding="utf-8")
            report = job / "readiness.json"
            receipt = "c" * 64
            report.write_text(json.dumps({
                "scope": "disposable_synthetic_only",
                "server_version": "a" * 40,
                "workflows": {
                    "solid_color": {
                        "configured": True, "test_state": "verified", "production_qualified": True,
                        "evidence": {
                            "mcp_status": "completed", "receipt_sha256": receipt,
                            "backend": {"graph_matches": True, "backend_state": "success", "path": str(root)},
                        },
                    },
                    "qwen_reference": {"configured": True, "test_state": "verified"},
                },
            }), encoding="utf-8")
            pin = (report.name, sha256(report.read_bytes()).hexdigest())
            options = {"project_config": binding, "comfy_url": "http://127.0.0.1:10101"}
            default = create_server(job, **options)
            opted_in = create_server(job, generation_readiness=pin, **options)
            self.assertEqual(await default.list_tools(), await opted_in.list_tools())

            selector = "generation_readiness"
            disabled = await default.call_tool("get_tool_guide", {"tool_name": selector})
            self.assertEqual(disabled.structured_content["status"], "unavailable")
            for detail in ("compact", "full"):
                before = (await default.call_tool("get_context", {"detail": detail})).structured_content
                after = (await opted_in.call_tool("get_context", {"detail": detail})).structured_content
                call = after["guide_calls"].pop(selector)
                if detail == "full":
                    self.assertEqual(after["guides"].pop(selector)["call"], call)
                self.assertEqual(before, after)
            guide = await opted_in.call_tool(call["name"], call["arguments"])
            markdown = guide.structured_content["markdown"]
            self.assertIn(f"| `solid_color` | yes | yes | verified | `{receipt}` |", markdown)
            self.assertIn("| `qwen_reference` | no | yes | unknown |", markdown)
            self.assertIn("different build", markdown)
            self.assertIn("Production qualification is unassessed", markdown)
            self.assertNotIn(str(root), markdown)
            readback = json.loads(markdown.split("MCP call:\n\n", 1)[1])
            inspected = await opted_in.call_tool(readback["name"], readback["arguments"])
            self.assertEqual(inspected.structured_content["sha256"], pin[1])

            for bad_pin in ((str(report), pin[1]), ("../readiness.json", pin[1]), (report.name, "bad")):
                with self.subTest(bad_pin=bad_pin), self.assertRaisesRegex(ValueError, "safe job-relative"):
                    create_server(job, generation_readiness=bad_pin, **options)

            report.write_text("{}", encoding="utf-8")
            changed = await opted_in.call_tool(call["name"], call["arguments"])
            self.assertIn("hash_mismatch", changed.structured_content["markdown"])
            self.assertNotIn(receipt, changed.structured_content["markdown"])
            report.unlink()
            outside = root / "outside.json"
            outside.write_text("{}", encoding="utf-8")
            report.symlink_to(outside)
            linked = await opted_in.call_tool(call["name"], call["arguments"])
            self.assertIn("Pinned evidence unavailable", linked.structured_content["markdown"])
            self.assertNotIn(str(root), linked.structured_content["markdown"])

    async def test_bound_context_and_mismatch_recovery(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            job = root / "host-job"
            project = root / "host-project"
            job.mkdir()
            for name in ("Candidates", "QC", "Release"):
                (project / name).mkdir(parents=True)
            binding = root / "binding.json"
            binding.write_text(json.dumps({
                "project_id": "ExactProject", "job_id": "ExactJob", "project_root": str(project),
                "candidate_dirs": ["Candidates"], "qc_dirs": ["QC"], "revision_roots": ["Release"],
                "allow_markdown": True,
            }), encoding="utf-8")
            server = create_server(
                job, project_config=binding, comfy_url="http://127.0.0.1:10101",
                enable_qwen_reference=True, server_version="fixture-build",
                environment="validation", bootstrap_url="https://validation.example/mcp",
            )

            @server.tool()
            def fixture_manifest() -> str:
                """Expose a disposable fixture."""
                return "fixture"

            context = (await server.call_tool("get_context", {"detail": "full"})).structured_content
            self.assertEqual(server.version, "fixture-build")
            self.assertEqual(context["server_version"], server.version)
            self.assertEqual(context["contract_version"], "1.0")
            self.assertEqual(context["environment"], "validation")
            self.assertEqual((context["project_id"], context["job_id"]), ("ExactProject", "ExactJob"))
            self.assertEqual(context["authorized_destinations"], {
                "candidate_dirs": ["Candidates"], "qc_dirs": ["QC"], "revision_roots": ["Release"],
                "allow_markdown": True,
            })
            self.assertEqual(context["generation_workflows"], ["solid_color", "qwen_reference"])
            self.assertEqual(context["path_bases"]["prepare_approval_set"], "job_root")
            self.assertEqual(context["path_bases"]["publish_approved_set"], "job_root")
            self.assertEqual(context["path_bases"]["prepare_candidates.with_project_id"], "project_root")
            self.assertIn("fixture_manifest", context["tools"])
            self.assertEqual(context["binding"], {
                "project_id": "ExactProject", "job_id": "ExactJob", "environment": "validation",
            })
            review_path = "<candidates_path>/_For_Approval/<release_version>/<selection_id>"
            self.assertEqual(context["destinations"], {
                **context["authorized_destinations"],
                "export_scope": "project_root",
                "review": {
                    "scope": "job_root",
                    "packet_path": review_path,
                    "manifest_path": f"{review_path}/REVIEW_MANIFEST.json",
                },
            })
            for convention, base, consumer in (
                ("job_relative", "job_root", "comfy_generate"),
                ("project_relative", "project_root", "stage_project_inputs"),
                ("release_relative", "release_root", "prepare_approval_set"),
                ("review_packet_relative", "review_packet", "publish_approved_set"),
            ):
                path = context["path_bases"][convention]
                self.assertEqual(path["base"], base)
                self.assertTrue(path["description"])
                self.assertIn(consumer, path["consumers"])
            self.assertEqual(context["workflows"], {
                "solid_color": {
                    "enabled": True,
                    "runtime_state": "unchecked",
                    "required_inputs": ["action", "submission_key"],
                    "optional_inputs": ["workflow_id", "width", "height", "color"],
                    "defaults": {"workflow_id": "solid_color", "width": 64, "height": 64, "color": "#000000"},
                    "limits": {"min_edge": 1, "max_edge": 512, "output_bytes": 2 * 1024**2},
                },
                "qwen_reference": {
                    "enabled": True,
                    "runtime_state": "unchecked",
                    "required_inputs": [
                        "action", "submission_key", "workflow_id", "target_path", "reference_paths", "prompt",
                    ],
                    "optional_inputs": ["seed", "steps"],
                    "defaults": {"seed": 0, "steps": 25},
                    "limits": {
                        "reference_count": 2, "min_steps": 1, "max_steps": 50, "seed_bits": 64,
                        "input_file_bytes": 32 * 1024**2, "input_decoded_pixels": 8_000_000,
                        "output_bytes": 32 * 1024**2,
                    },
                },
            })
            self.assertEqual(context["validation"]["connection"]["url"], "https://validation.example/mcp")
            self.assertNotIn(str(root), json.dumps(context))
            self.assertNotIn("10101", json.dumps(context))

            cases = (
                ("stage_project_inputs", {"project_id": "exactproject", "job_id": "ExactJob", "inputs": []},
                 False, "Supply the project_id and job_id assigned to this server."),
                ("prepare_candidates", {"project_id": "exactproject", "release_root": "../escape"},
                 True, "Supply the project_id assigned to this server."),
            )
            for name, arguments, is_error, message in cases:
                response = await server.call_tool(name, arguments)
                self.assertEqual(response.is_error, is_error)
                self.assertEqual(response.structured_content, {
                    "status": "blocked",
                    "blockers": [{
                        "code": "binding_mismatch", "message": message,
                        "next_call": {"name": "get_context", "arguments": {}},
                    }],
                })
            self.assertEqual(list(job.iterdir()), [])

            production = create_server(job, project_config=binding)
            context = (await production.call_tool("get_context", {"detail": "full"})).structured_content
            self.assertEqual(context["path_bases"]["prepare_approval_set"], "job_root")
            self.assertEqual(context["path_bases"]["publish_approved_set"], "job_root")
            compact = (await production.call_tool("get_context", {"detail": "compact"})).structured_content
            self.assertIn("prepare_candidates.with_project_id", compact["enabled_operations"])
            for tool in ("prepare_approval_set", "publish_approved_set"):
                self.assertIn(tool, compact["enabled_operations"])
                self.assertNotIn(f"{tool}.with_project_id", compact["enabled_operations"])
                self.assertNotIn(f"{tool}.with_project_id", compact["path_bases"])
            with self.assertRaisesRegex(ValueError, "requires validation"):
                create_server(job, project_config=binding, lifecycle_project_root=True)

            validation = create_server(
                job, project_config=binding, environment="validation", lifecycle_project_root=True,
            )
            context = (await validation.call_tool("get_context", {"detail": "full"})).structured_content
            self.assertEqual(context["path_bases"]["prepare_approval_set"], "project_root")
            self.assertEqual(context["path_bases"]["publish_approved_set"], "project_root")
            self.assertEqual(context["path_bases"]["prepare_candidates"], "job_root")
            self.assertEqual(context["destinations"]["review"]["scope"], "project_root")

            solid = create_server(job, comfy_url="http://127.0.0.1:10101")
            context = (await solid.call_tool("get_context", {"detail": "full"})).structured_content
            self.assertEqual(context["generation_workflows"], ["solid_color"])
            self.assertTrue(context["workflows"]["solid_color"]["enabled"])
            self.assertFalse(context["workflows"]["qwen_reference"]["enabled"])
            self.assertIsNone(context["path_bases"]["project_paths"])

    def test_rejects_nonpublic_endpoint_values(self):
        for url in (
            "file:///private", "https://user:secret@example.com/mcp",
            "https://example.com/mcp?token=secret", "https://example.com/mcp#secret",
        ):
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, "--validation-url"):
                create_server(validation_url=url)
