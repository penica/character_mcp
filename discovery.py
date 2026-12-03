"""Portable context and packaged guides for MCP clients."""

from pathlib import Path
import re
from typing import Annotated, Literal, TypedDict
from urllib.parse import urlsplit

from mcp.types import CallToolResult, TextContent

from project_config import ProjectConfig

CONTRACT_VERSION = "1.0"
DEFAULT_SERVER_VERSION = "unversioned"
GUIDE_DIRECTORY = Path(__file__).resolve().parent / "docs" / "mcp-guides"
Environment = Literal["production", "validation"]
PathBase = Literal["job_root", "project_root"]


class ToolCall(TypedDict):
    name: str
    arguments: dict[str, str]


class Destinations(TypedDict):
    candidate_dirs: tuple[str, ...]
    qc_dirs: tuple[str, ...]
    revision_roots: tuple[str, ...]
    allow_markdown: bool


class ValidationEntry(TypedDict):
    url: str | None
    call: ToolCall | None


class ContextResult(TypedDict):
    server_version: str
    contract_version: str
    environment: Environment
    project_id: str | None
    job_id: str | None
    path_bases: dict[str, PathBase | None]
    authorized_destinations: Destinations | None
    generation_workflows: list[str]
    tools: list[str]
    guide_calls: dict[str, ToolCall]
    validation: ValidationEntry


class GuideResult(TypedDict):
    status: Literal["available", "unavailable"]
    tool_name: str
    markdown: str | None
    message: str | None


def context_call() -> ToolCall:
    return {"name": "get_context", "arguments": {}}


def binding_blocker(message: str) -> dict[str, object]:
    return {"code": "binding_mismatch", "message": message, "next_call": context_call()}


def public_endpoint(url: str | None, option: str) -> str | None:
    if url is None:
        return None
    try:
        parsed = urlsplit(url)
        if (
            parsed.scheme in {"http", "https"} and parsed.hostname
            and parsed.username is None and parsed.password is None
            and "?" not in url and "#" not in url
            and "\\" not in url and not any(char.isspace() or ord(char) < 32 for char in url)
            and parsed.port != 0
        ):
            return url
    except ValueError:
        pass
    raise ValueError(f"{option} must be an HTTP(S) MCP URL without credentials, query, or fragment.")


def register_discovery(
    mcp, *, config: ProjectConfig | None, has_job_root: bool,
    workflows: list[str], server_version: str, environment: Environment,
    validation_url: str | None, lifecycle_project_root: bool,
):
    @mcp.tool()
    async def get_context() -> ContextResult:
        """Discover the active binding, path bases, available tools, guides, and validation entry."""
        tools = sorted(tool.name for tool in await mcp.list_tools())
        guide_names = sorted(set(tools) | {"acceptance"})
        job_base = "job_root" if has_job_root else None
        project_base = "project_root" if config is not None else None
        lifecycle_base = project_base if lifecycle_project_root else job_base
        destinations = None if config is None else {
            "candidate_dirs": config.candidate_dirs,
            "qc_dirs": config.qc_dirs,
            "revision_roots": config.revision_roots,
            "allow_markdown": config.allow_markdown,
        }
        return {
            "server_version": server_version,
            "contract_version": CONTRACT_VERSION,
            "environment": environment,
            "project_id": config.project_id if config else None,
            "job_id": config.job_id if config else None,
            "path_bases": {
                "job_paths": job_base,
                "project_paths": project_base,
                "stage_project_inputs.source": project_base,
                "stage_project_inputs.destination": job_base if config else None,
                "export_job_results.source": job_base if config else None,
                "export_job_results.destination": project_base,
                "review_images": job_base,
                "prepare_candidates": job_base,
                "prepare_candidates.with_project_id": project_base,
                "prepare_approval_set": lifecycle_base,
                "publish_approved_set": lifecycle_base,
            },
            "authorized_destinations": destinations,
            "generation_workflows": workflows,
            "tools": tools,
            "guide_calls": {
                name: {"name": "get_tool_guide", "arguments": {"tool_name": name}}
                for name in guide_names
            },
            "validation": {
                "url": validation_url,
                "call": {"name": "open_validation_run", "arguments": {}} if validation_url else None,
            },
        }

    @mcp.tool()
    def get_tool_guide(tool_name: str) -> Annotated[CallToolResult, GuideResult]:
        """Read packaged Markdown for a tool by exact name, or use acceptance for the end-to-end guide."""
        markdown = None
        if re.fullmatch(r"[a-z][a-z0-9_]{0,63}", tool_name):
            try:
                markdown = (GUIDE_DIRECTORY / f"{tool_name}.md").read_bytes().decode("utf-8")
            except (OSError, UnicodeError):
                pass
        message = None if markdown is not None else "No packaged guide for that name. Get guide calls from get_context."
        return CallToolResult(
            content=[TextContent(type="text", text=markdown if markdown is not None else message)],
            structured_content={
                "status": "available" if markdown is not None else "unavailable",
                "tool_name": tool_name,
                "markdown": markdown,
                "message": message,
            },
        )
