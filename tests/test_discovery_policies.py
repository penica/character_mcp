"""Check the effective public policy and schema fingerprint on disposable bindings."""

from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from mcp.types import Tool

from discovery_policies import describe_policies, tool_schema_sha256
from project_config import load_project_config
from server import create_server


class DiscoveryPoliciesTest(unittest.IsolatedAsyncioTestCase):
    def make_binding(self, **overrides):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        job = root / "operator-job"
        project = root / "operator-project"
        job.mkdir()
        project.mkdir()
        binding = root / "operator-config.json"
        binding.write_text(json.dumps({
            "project_id": "sample", "job_id": "task", "project_root": str(project),
            "candidate_dirs": ["Candidates"], "qc_dirs": ["QC"], "revision_roots": ["Release"],
            **overrides,
        }), encoding="utf-8")
        return job, binding

    async def test_production_style_policy_and_private_mapping(self):
        grant = {"Release": {"Public/overview_v.1.2.png": "f" * 64}}
        job, binding = self.make_binding(
            allow_project_lifecycle=True, publication_version_token="dotted",
            external_release_derivatives=grant,
            assets={"private-asset": {
                "project_path": "private-file.png", "sha256": "a" * 64, "authority": "private-authority",
            }},
            evidence_bundles={"qc_root": "QC/Bundles", "groups": {"review": "Review"}, "generated_markdown": True},
        )
        server = create_server(job, project_config=binding, comfy_url="http://127.0.0.1:10101/private-backend")
        context = (await server.call_tool("get_context", {"detail": "full"})).structured_content
        self.assertEqual(context["policies"], {
            "lifecycle": {
                "default_publication_version_token": "legacy", "allow_project_lifecycle": True,
                "project_publication_version_token": "dotted", "authorized_release_roots": ["Release"],
                "external_release_derivatives": grant, "prepare_candidates_with_project_id": True,
            },
            "export": {
                "allow_markdown": False, "markdown_requires_request_opt_in": False,
                "evidence_bundles_enabled": True, "generated_markdown_enabled": True,
            },
            "asset_mappings_available": True,
            "protected_preview": {"max_response_bytes": 2 * 1024 * 1024, "max_image_blocks": 8},
        })
        self.assertEqual(context["destinations"]["evidence_bundles"]["groups"], {"review": "Review"})
        self.assertEqual(context["path_bases"]["publish_approved_set"], "job_root")
        self.assertEqual(context["path_bases"]["publish_approved_set.with_project_id"], "project_root")
        self.assertEqual(context["workflows"]["qwen_reference"]["limits"], {})
        self.assertIn(".md", context["capabilities"]["export"]["file_types"])
        self.assertEqual(context["capabilities"]["export"]["limits"]["named_previews"], 4)
        self.assertEqual(context["capabilities"]["staging"]["limits"]["inputs"], 128)
        encoded = json.dumps(context)
        for private in (
            "operator-job", "operator-project", "operator-config.json", "private-asset",
            "private-file.png", "a" * 64, "private-authority", "10101", "private-backend",
        ):
            self.assertNotIn(private, encoded)

        disabled = replace(load_project_config(binding, job), allow_project_lifecycle=False)
        lifecycle = describe_policies(context["tools"], disabled)["lifecycle"]
        self.assertFalse(lifecycle["allow_project_lifecycle"])
        self.assertEqual(lifecycle["project_publication_version_token"], "dotted")
        self.assertEqual(lifecycle["external_release_derivatives"], {})

    async def test_validation_defaults_and_schema_fingerprint_follow_registration(self):
        job, binding = self.make_binding(allow_markdown=True, publication_version_token="undotted")
        options = {
            "project_config": binding, "environment": "validation", "lifecycle_project_root": True,
            "comfy_url": "http://127.0.0.1:10102",
        }
        server = create_server(job, **options)
        context = (await server.call_tool("get_context", {"detail": "full"})).structured_content
        lifecycle = context["policies"]["lifecycle"]
        self.assertFalse(lifecycle["allow_project_lifecycle"])
        self.assertEqual(lifecycle["project_publication_version_token"], "undotted")
        self.assertEqual(lifecycle["external_release_derivatives"], {})
        self.assertTrue(lifecycle["prepare_candidates_with_project_id"])
        self.assertEqual(context["path_bases"]["publish_approved_set"], "project_root")
        self.assertEqual(context["policies"]["export"], {
            "allow_markdown": True, "markdown_requires_request_opt_in": True,
            "evidence_bundles_enabled": False, "generated_markdown_enabled": False,
        })
        self.assertFalse(context["policies"]["asset_mappings_available"])
        self.assertEqual((await create_server().call_tool("get_context", {"detail": "full"})).structured_content[
            "policies"
        ]["lifecycle"]["authorized_release_roots"], [])

        tools = await server.list_tools()
        payload = [
            {"name": tool.name, "inputSchema": tool.input_schema, "outputSchema": tool.output_schema}
            for tool in sorted(tools, key=lambda tool: tool.name)
        ]
        expected = sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode())
        self.assertEqual(context["tool_schema_sha256"], expected.hexdigest())
        self.assertEqual(tool_schema_sha256(list(reversed(tools))), expected.hexdigest())

        other_job, other_binding = self.make_binding()
        other = create_server(other_job, project_config=other_binding, comfy_url="http://127.0.0.1:10103")
        other_context = (await other.call_tool("get_context", {"detail": "full"})).structured_content
        self.assertEqual(other_context["tool_schema_sha256"], expected.hexdigest())

        qwen = create_server(job, enable_qwen_reference=True, **options)
        qwen_context = (await qwen.call_tool("get_context", {"detail": "full"})).structured_content
        self.assertEqual(qwen_context["tools"], sorted([*context["tools"], "regional_generation"]))
        self.assertEqual(qwen_context["path_bases"]["regional_generation"], "job_root")
        self.assertNotEqual(qwen_context["tool_schema_sha256"], expected.hexdigest())
        self.assertEqual(qwen_context["workflows"]["qwen_reference"]["limits"]["reference_count"], 2)

    def test_hash_canonicalizes_objects_and_includes_output_schema(self):
        tool = Tool(name="test", input_schema={"type": "object", "properties": {}})
        reordered = Tool(name="test", input_schema={"properties": {}, "type": "object"})
        self.assertEqual(tool_schema_sha256([tool]), tool_schema_sha256([reordered]))
        reordered.output_schema = {"type": "object"}
        self.assertNotEqual(tool_schema_sha256([tool]), tool_schema_sha256([reordered]))
