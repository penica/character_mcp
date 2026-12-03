"""Bounded summaries of registered MCP input schemas."""

from typing import Literal

from mcp.types import Tool
from typing_extensions import NotRequired, TypedDict

MAX_ARGUMENTS = 24
MAX_NAME_LENGTH = 64
MAX_DESCRIPTION_LENGTH = 160
MAX_CHOICES = 12
MAX_CHOICE_CHARACTERS = 128
MAX_REFERENCE_DEPTH = 8
SIMPLE_TYPES = frozenset({"string", "integer", "number", "boolean", "null", "array", "object"})
METADATA = {"description", "title", "default", "examples", "deprecated"}
COMBINATORS = {"allOf", "anyOf", "oneOf", "if", "not"}


class ArgumentSummary(TypedDict):
    name: str
    required: bool
    type: str
    nullable: NotRequired[bool]
    schema_choices: NotRequired[list[str]]
    discriminator: NotRequired[str]


class SummaryCall(TypedDict):
    name: Literal["get_tool_guide"]
    arguments: dict[str, str]


class ToolSummary(TypedDict):
    detail: Literal["summary"]
    tool_name: str
    summary: str
    arguments: list[ArgumentSummary]
    arguments_omitted: bool
    guide_call: SummaryCall


def resolve_reference(schema: dict | bool, root: dict) -> dict:
    for _ in range(MAX_REFERENCE_DEPTH):
        if not isinstance(schema, dict):
            break
        if "$ref" not in schema:
            return schema
        ref = schema["$ref"]
        if not isinstance(ref, str) or not ref.startswith("#/") or schema.keys() - {"$ref", *METADATA}:
            break
        target = root
        for token in ref[2:].split("/"):
            if not isinstance(target, dict):
                return {}
            target = target.get(token.replace("~1", "/").replace("~0", "~"))
        if not isinstance(target, dict):
            break
        schema = target
    return {}


def bounded_choices(choices: list) -> bool:
    return (
        0 < len(choices) <= MAX_CHOICES
        and all(isinstance(choice, str) and len(choice) <= MAX_NAME_LENGTH for choice in choices)
        and sum(map(len, choices)) <= MAX_CHOICE_CHARACTERS
    )


def discriminator_choices(shape: dict, root: dict) -> tuple[str, list[str]] | None:
    branches = shape.get("oneOf")
    discriminator = shape.get("discriminator")
    if not isinstance(branches, list) or not isinstance(discriminator, dict):
        return None
    if shape.keys() - {"oneOf", "discriminator", *METADATA}:
        return None
    name = discriminator.get("propertyName")
    if not isinstance(name, str) or not 0 < len(name) <= MAX_NAME_LENGTH or len(branches) > MAX_CHOICES:
        return None

    choices = []
    mapping = discriminator.get("mapping")
    for branch in branches:
        model = resolve_reference(branch, root)
        if model.get("type") != "object" or COMBINATORS.intersection(model) or name not in model.get("required", ()):
            return None
        tag = resolve_reference(model.get("properties", {}).get(name, {}), root)
        if tag.get("type") != "string" or not isinstance(tag.get("const"), str) or COMBINATORS.intersection(tag):
            return None
        choice = tag["const"]
        if mapping is not None and (
            not isinstance(mapping, dict) or "$ref" not in branch or mapping.get(choice) != branch["$ref"]
        ):
            return None
        choices.append(choice)
    if mapping is not None and len(mapping) != len(choices):
        return None
    if bounded_choices(choices) and len(set(choices)) == len(choices):
        return name, sorted(choices)
    return None


def argument_summary(name: str, required: bool, schema: dict, root: dict) -> ArgumentSummary:
    row: ArgumentSummary = {"name": name, "required": required, "type": "see_contract"}
    shape = resolve_reference(schema, root)
    nullable = False
    if isinstance(shape.get("anyOf"), list) and not shape.keys() - {"anyOf", *METADATA}:
        alternatives = shape["anyOf"]
        if len(alternatives) == 2 and alternatives.count({"type": "null"}) == 1:
            non_null = alternatives[1] if alternatives[0] == {"type": "null"} else alternatives[0]
            shape = resolve_reference(non_null, root)
            nullable = True
    if nullable:
        row["nullable"] = True
    kind = shape.get("type")
    if not isinstance(kind, str) or kind not in SIMPLE_TYPES or COMBINATORS.intersection(shape):
        # A tagged union can expose its selector while still deferring its branch contract.
        if tagged := discriminator_choices(shape, root):
            row["discriminator"], row["schema_choices"] = tagged
        return row
    row["type"] = kind
    choices = [shape["const"]] if "const" in shape else shape.get("enum")
    if kind == "string" and isinstance(choices, list) and bounded_choices(choices):
        row["schema_choices"] = choices
    return row


def summarize_tool(tool: Tool) -> ToolSummary:
    root = tool.input_schema
    schema = resolve_reference(root, root)
    required = set(schema.get("required", ()))
    properties = schema.get("properties", {})
    names = sorted((name for name in properties if len(name) <= MAX_NAME_LENGTH),
                   key=lambda name: (name not in required, name))
    arguments = [
        argument_summary(name, name in required, properties[name], root)
        for name in names[:MAX_ARGUMENTS]
    ]
    summary = " ".join((tool.description or "").strip().split("\n\n", 1)[0].split())
    if len(summary) > MAX_DESCRIPTION_LENGTH:
        summary = summary[:MAX_DESCRIPTION_LENGTH - 1].rstrip() + "…"
    return {
        "detail": "summary",
        "tool_name": tool.name,
        "summary": summary,
        "arguments": arguments,
        "arguments_omitted": len(arguments) != len(properties) or not schema or bool(COMBINATORS.intersection(schema)),
        "guide_call": {"name": "get_tool_guide", "arguments": {"tool_name": tool.name}},
    }
