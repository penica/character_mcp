"""Public policy projection and fingerprint for the live MCP tool inventory."""

from mcp.types import Tool
from typing_extensions import NotRequired, TypedDict

from artifact_io import plan_sha256
from project_config import ProjectConfig


class LifecyclePolicy(TypedDict):
    default_publication_version_token: str | None
    allow_project_lifecycle: bool
    project_publication_version_token: str | None
    project_publication_asset_id_policy: NotRequired[dict[str, str]]
    authorized_release_roots: tuple[str, ...]
    external_release_derivatives: dict[str, dict[str, str]]
    prepare_candidates_with_project_id: bool


class ExportPolicy(TypedDict):
    allow_markdown: bool
    markdown_requires_request_opt_in: bool
    evidence_bundles_enabled: bool
    generated_markdown_enabled: bool


class PublicPolicies(TypedDict):
    lifecycle: LifecyclePolicy
    export: ExportPolicy
    asset_mappings_available: bool
    protected_preview: NotRequired[dict[str, int]]


def describe_policies(tools: list[str], config: ProjectConfig | None) -> PublicPolicies:
    lifecycle_available = "prepare_approval_set" in tools and "publish_approved_set" in tools
    candidate_config = config if "prepare_candidates" in tools else None
    export_config = config if "export_job_results" in tools else None
    lifecycle_config = config if lifecycle_available and config and config.allow_project_lifecycle else None
    bundles = export_config.evidence_bundles if export_config else None
    return {
        "lifecycle": {
            "default_publication_version_token": "legacy" if lifecycle_available else None,
            "allow_project_lifecycle": lifecycle_config is not None,
            "project_publication_version_token": config.publication_version_token if config else None,
            **({"project_publication_asset_id_policy": config.publication_asset_id_policy.model_dump()}
               if config and config.publication_asset_id_policy else {}),
            "authorized_release_roots": candidate_config.revision_roots if candidate_config else (),
            "external_release_derivatives": {
                root: dict(lifecycle_config.external_release_derivatives[root])
                for root in lifecycle_config.revision_roots
                if root in lifecycle_config.external_release_derivatives
            } if lifecycle_config else {},
            "prepare_candidates_with_project_id": bool(candidate_config and candidate_config.revision_roots),
        },
        "export": {
            "allow_markdown": bool(export_config and export_config.allow_markdown),
            "markdown_requires_request_opt_in": bool(export_config and export_config.allow_markdown),
            "evidence_bundles_enabled": bundles is not None,
            "generated_markdown_enabled": bool(bundles and bundles.generated_markdown),
        },
        **({"protected_preview": config.protected_preview.model_dump()}
           if config and "protected_edit" in tools else {}),
        "asset_mappings_available": bool(config and config.assets and "discover_artifacts" in tools),
    }


def tool_schema_sha256(tools: list[Tool]) -> str:
    inventory = [
        {"name": tool.name, "inputSchema": tool.input_schema, "outputSchema": tool.output_schema}
        for tool in sorted(tools, key=lambda tool: tool.name)
    ]
    return plan_sha256(inventory)
