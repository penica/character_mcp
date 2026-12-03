"""Client-facing schema and compatibility pins for the full disposable binding."""

import asyncio
from importlib.metadata import version
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from jsonschema import Draft202012Validator
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from scripts.p5.schema_baseline import INSPECTION, fixture_url, inventory_metrics


BASELINE_NAMES = {
    "2.3.1.dev20+77001c96": "schema-baseline-sep2640.json",
}
BASELINE = Path(__file__).with_name("fixtures") / BASELINE_NAMES.get(version("mcp"), "schema-baseline.json")


def references(node):
    if isinstance(node, dict):
        if "$ref" in node:
            yield node["$ref"]
        yield from node.get("discriminator", {}).get("mapping", {}).values()
        for value in node.values():
            yield from references(value)
    elif isinstance(node, list):
        for value in node:
            yield from references(value)


class SchemaBaselineTest(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        directory = cls.enterClassContext(TemporaryDirectory())
        cls.url = cls.enterClassContext(fixture_url(Path(directory)))

    async def test_sdk_catalogue_and_geometry(self):
        async with asyncio.timeout(20):
            async with streamable_http_client(self.url) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    await self.check_catalogue(session)
                    await self.check_geometry(session)

    async def check_catalogue(self, session):
        inventory = await session.list_tools()
        self.assertIsNone(inventory.next_cursor)
        actual = inventory_metrics(inventory.tools)
        expected = json.loads(BASELINE.read_text())
        self.assertEqual(len(inventory.tools), len(actual["tools"]), "Duplicate tool name")
        self.assertEqual(set(actual["tools"]), set(expected["tools"]))
        for tool in inventory.tools:
            with self.subTest(tool=tool.name):
                self.assertEqual(actual["tools"][tool.name], expected["tools"][tool.name],
                                 "Review changed schema bytes, hash and annotations before updating the baseline")
                for schema in (tool.input_schema, tool.output_schema):
                    if schema is None:
                        continue
                    Draft202012Validator.check_schema(schema)
                    root = Resource.from_contents(schema, default_specification=DRAFT202012)
                    # Resolve even unused definitions and discriminator mappings.
                    lookup = Registry().resolver_with_root(root)
                    for ref in references(schema):
                        self.assertTrue(ref.startswith("#/"), ref)
                        self.assertIsInstance(lookup.lookup(ref).contents, dict)

        self.assertEqual(actual["schema_bytes"], expected["schema_bytes"])
        self.assertEqual(actual["schema_sha256"], expected["schema_sha256"])
        compact = (await session.call_tool("get_context", {})).structured_content
        full = (await session.call_tool("get_context", {"detail": "full"})).structured_content
        self.assertEqual(compact["detail"], "compact")
        self.assertEqual(set(compact["tools"]), set(actual["tools"]))
        self.assertEqual(full["tool_schema_sha256"], actual["schema_sha256"])
        self.assertEqual(full["guides"], {name: {"call": call} for name, call in full["guide_calls"].items()})
        guide_call = compact["guide_calls"]["publish_approved_set"]
        guide = await session.call_tool(guide_call["name"], guide_call["arguments"])
        self.assertFalse(guide.is_error, guide)
        self.assertEqual(guide.structured_content["status"], "available")

        self.schemas = {tool.name: Draft202012Validator(tool.input_schema) for tool in inventory.tools}
        publication = self.schemas["publish_approved_set"]
        request = {
            "release_root": "example", "release_version": "1.0", "publication_kind": "first",
            "review_manifest_path": "review.json", "review_manifest_sha256": "0" * 64,
        }
        for kind in ("first", "supersession"):
            for mode in ("plan", "write"):
                publication.validate({**request, "publication_kind": kind, "execution": mode})
        for field in request:
            self.assertFalse(publication.is_valid({key: value for key, value in request.items() if key != field}))
        self.assertFalse(publication.is_valid({**request, "execution": "commit"}))
        self.assertFalse(publication.is_valid({**request, "publication_kind": "replace"}))
        for tool in ("publish_approved_set", "govern_project"):
            with self.subTest(tool=tool):
                self.assertEqual(self.schemas[tool].schema["properties"]["execution"]["enum"], ["plan", "write"])

    async def check_geometry(self, session):
        schema = self.schemas["inspect_file"]
        schema.validate(INSPECTION)
        for key, value in (("pixels", [[1, 2, 3]]), ("pixels", [[0.5, 2]]),
                           ("pixels", [[True, 2]]), ("crop", [0, 0, "3", 4]),
                           ("crop", [0, 0, 3]), ("mode", "invalid")):
            with self.subTest(key=key, value=value):
                self.assertFalse(schema.is_valid({**INSPECTION, key: value}))
        result = await session.call_tool("inspect_file", INSPECTION)
        self.assertFalse(result.is_error, result)
        self.assertEqual(result.structured_content["image"]["samples"], [{"x": 1, "y": 2, "value": [255, 0, 0]}])
        self.assertEqual(result.structured_content["preview"]["box"], INSPECTION["crop"])
        blocked = await session.call_tool("inspect_file", {**INSPECTION, "preview": False})
        self.assertTrue(blocked.is_error, blocked)
        self.assertEqual(blocked.structured_content, {
            "code": "invalid_region", "message": "Enable the preview to receive a crop.",
        })

        alignment = {
            "source_path": "source.png", "target_width": 6, "target_height": 6,
            "landmarks": [
                {"source": [0.5, 0], "target": [1.5, 1]},
                {"source": [1.5, 0], "target": [2.5, 1]},
            ],
        }
        self.schemas["align_reference"].validate(alignment)
        result = await session.call_tool("align_reference", alignment)
        self.assertFalse(result.is_error, result)
        self.assertEqual(result.structured_content["transform"], [[1, 0, 1], [0, 1, 1]])
        alignment["landmarks"][0]["source"][0] = "0.5"
        legacy = await session.call_tool("align_reference", alignment)
        self.assertFalse(legacy.is_error, legacy)
        self.assertEqual(result.structured_content["output_sha256"], legacy.structured_content["output_sha256"])
