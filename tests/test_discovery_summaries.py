"""Contract coverage for schema-derived discovery."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from jsonschema import Draft202012Validator
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import Tool

from discovery_summaries import MAX_ARGUMENTS, MAX_DESCRIPTION_LENGTH, summarize_tool
from lifecycle_validation_fixture import provision_lifecycle_fixture
from server import create_server


class SummaryProjectionTest(unittest.TestCase):
    def test_local_references_nullable_required_and_complex_unions(self):
        tool = Tool(name="example", input_schema={
            "type": "object",
            "required": ["selector", "nullable", "complex"],
            "properties": {
                "selector": {"$ref": "#/$defs/a~1b~0c"},
                "nullable": {"anyOf": [{"type": "null"}, {"$ref": "#/$defs/pin"}]},
                "complex": {"oneOf": [{"$ref": "#/$defs/pin"}, {"type": "string"}]},
                "missing": {"$ref": "#/$defs/missing"},
                "cycle": {"$ref": "#/$defs/cycle"},
                "remote": {"$ref": "https://example.test/schema"},
            },
            "$defs": {
                "a/b~c": {"type": "string", "const": "plan"},
                "pin": {"type": "object", "required": ["sha256"], "properties": {"sha256": {"type": "string"}}},
                "cycle": {"$ref": "#/$defs/cycle"},
            },
        })
        result = summarize_tool(tool)
        arguments = {item["name"]: item for item in result["arguments"]}
        self.assertEqual(arguments["selector"], {
            "name": "selector", "required": True, "type": "string", "schema_choices": ["plan"],
        })
        self.assertEqual(arguments["nullable"], {
            "name": "nullable", "required": True, "type": "object", "nullable": True,
        })
        for name in ("complex", "missing", "cycle", "remote"):
            self.assertEqual(arguments[name], {
                "name": name, "required": name == "complex", "type": "see_contract",
            })
        self.assertNotIn("sha256", arguments)

    def test_incomplete_tagged_union_defers_to_the_contract(self):
        tool = Tool(name="example", input_schema={
            "properties": {"request": {
                "oneOf": [{"$ref": "#/$defs/Plan"}, {"$ref": "#/$defs/Unknown"}],
                "discriminator": {"propertyName": "mode", "mapping": {
                    "plan": "#/$defs/Plan", "write": "#/$defs/Unknown",
                }},
            }},
            "required": ["request"],
            "$defs": {"Plan": {
                "type": "object", "required": ["mode"],
                "properties": {"mode": {"const": "plan", "type": "string"}},
            }},
        })
        self.assertEqual(summarize_tool(tool)["arguments"], [
            {"name": "request", "required": True, "type": "see_contract"},
        ])

    def test_bounded_output_prioritizes_required_fields(self):
        result = summarize_tool(Tool(
            name="example", description="a" * 10_000,
            input_schema={
                "properties": {
                    **{f"argument_{index:03d}": {"type": "string"} for index in range(100)},
                    "selector": {"type": "string", "enum": ["a" * 64, "b" * 64, "c" * 64]},
                },
                "required": ["selector"],
            },
        ))
        self.assertTrue(result["arguments_omitted"])
        self.assertEqual(len(result["arguments"]), MAX_ARGUMENTS)
        self.assertLessEqual(len(result["summary"]), MAX_DESCRIPTION_LENGTH)
        self.assertEqual(result["arguments"][0], {"name": "selector", "required": True, "type": "string"})


class RegisteredSummaryTest(unittest.IsolatedAsyncioTestCase):
    async def test_comfy_generate_summary_matches_registered_selectors(self):
        with TemporaryDirectory() as directory:
            server = create_server(
                directory, comfy_url="http://127.0.0.1:8188",
                enable_qwen_reference=True, enable_text_to_image=True,
                enable_image_to_image=True, enable_multi_reference_generate=True,
                enable_native_inpaint=True, enable_upscale_detail=True, enable_structure_control=True,
            )
            tool = next(tool for tool in await server.list_tools() if tool.name == "comfy_generate")
            summary = (await server.call_tool("get_context", {
                "detail": "summary", "tool_name": tool.name,
            })).structured_content
            arguments = {item["name"]: item for item in summary["arguments"]}
            self.assertEqual(arguments["workflow_id"]["schema_choices"], [
                "solid_color", "qwen_reference", "text_to_image", "image_to_image",
                "multi_reference_generate", "masked_inpaint", "reference_inpaint",
                "upscale_detail", "structure_control",
            ])
            self.assertEqual(tool.input_schema["properties"]["workflow_id"]["default"], "solid_color")
            for name in ("workflow_id", "action"):
                with self.subTest(argument=name):
                    schema = tool.input_schema["properties"][name]
                    self.assertEqual(arguments[name], {
                        "name": name,
                        "required": name in tool.input_schema["required"],
                        "type": schema["type"],
                        "schema_choices": schema["enum"],
                    })
            self.assertEqual(summary["guide_call"], {
                "name": "get_tool_guide", "arguments": {"tool_name": tool.name},
            })

    async def test_exact_lookup_rejects_unregistered_selectors(self):
        server = create_server()
        for args in (
            {"detail": "summary"},
            {"detail": "summary", "tool_name": "publish_approved_set"},
            {"detail": "summary", "tool_name": "acceptance"},
            {"detail": "full", "tool_name": "get_context"},
            {"tool_name": "get_context"},
        ):
            with self.subTest(args=args), self.assertRaisesRegex(ToolError, "get_context"):
                await server.call_tool("get_context", args)

    async def test_registered_tools_agree_with_summaries_and_guides(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            provision_lifecycle_fixture(root, root, "summary-test")
            server = create_server(root / "job", project_config=root / "project.json", environment="validation")
            tools = {tool.name: tool for tool in await server.list_tools()}
            context_schema = Draft202012Validator(tools["get_context"].output_schema)
            compact = (await server.call_tool("get_context", {})).structured_content
            full = (await server.call_tool("get_context", {"detail": "full"})).structured_content
            for context in (compact, full):
                context_schema.validate(context)
                self.assertNotIn("arguments", context)
                self.assertEqual(set(context["tools"]), tools.keys())

            for name, tool in tools.items():
                with self.subTest(tool=name):
                    summary = (await server.call_tool("get_context", {
                        "detail": "summary", "tool_name": name,
                    })).structured_content
                    context_schema.validate(summary)
                    self.assertEqual(summary["tool_name"], name)
                    self.assertEqual(summary["guide_call"], compact["guide_calls"][name])
                    required = set(tool.input_schema.get("required", ()))
                    properties = tool.input_schema.get("properties", {})
                    self.assertEqual({arg["name"] for arg in summary["arguments"] if arg["required"]}, required)
                    for arg in summary["arguments"]:
                        self.assertIn(arg["name"], properties)
                    call = summary["guide_call"]
                    guide = await server.call_tool(call["name"], call["arguments"])
                    self.assertEqual(guide.structured_content["status"], "available")

            publication = (await server.call_tool("get_context", {
                "detail": "summary", "tool_name": "publish_approved_set",
            })).structured_content
            execution = next(item for item in publication["arguments"] if item["name"] == "execution")
            self.assertEqual(execution["schema_choices"], ["plan", "write"])
            self.assertFalse(execution["required"])
            canvas = (await server.call_tool("get_context", {
                "detail": "summary", "tool_name": "canvas_geometry",
            })).structured_content
            self.assertEqual(canvas["arguments"], [{
                "name": "request", "required": True, "type": "see_contract", "discriminator": "action",
                "schema_choices": ["prepare_outpaint", "upscale", "verify"],
            }])
