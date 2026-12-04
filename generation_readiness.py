"""Read-only guide for an operator-pinned disposable generation report."""

import json
from pathlib import PurePosixPath

from approval_set import _path_parts
from artifact_io import _validate_sha256
from file_inspection import InspectionError, inspect_bound_file

GUIDE_NAME = "generation_readiness"
RECIPES = (
    "solid_color", "upscale_detail", "text_to_image", "image_to_image",
    "multi_reference_generate", "qwen_reference", "masked_inpaint",
    "reference_inpaint", "structure_control",
)


def validate_readiness_pin(path, digest):
    try:
        if len(path.encode("utf-8")) > 4096 or len(_path_parts(path)) > 64:
            raise ValueError
        if PurePosixPath(path).suffix.lower() != ".json":
            raise ValueError
        _validate_sha256(digest)
    except (ValueError, UnicodeError) as exc:
        raise ValueError("--generation-readiness requires a safe job-relative JSON path and lower-case SHA-256.") from exc


def _object(value):
    return value if isinstance(value, dict) else {}


def _digest(value):
    try:
        _validate_sha256(value)
    except ValueError:
        return None
    return value


def readiness_guide(job_root, pin, enabled_workflows, server_version):
    path, digest = pin
    args = {"root": "job", "path": path, "expected_sha256": digest, "preview": False}
    report = {}
    try:
        result, _ = inspect_bound_file(job_root, path, expected_sha256=digest, preview=False)
        report = _object(result.get("json"))
        if report.get("scope") != "disposable_synthetic_only":
            report = {}
        # The distributed report records the full Git SHA of the disposable build.
        build = report.get("server_version")
        if not isinstance(build, str) or len(build) != 40 or any(char not in "0123456789abcdef" for char in build):
            report = {}
        source = "Unrecognized readiness report."
        if report:
            source = f"Recorded Character MCP build: `{build}`."
            if build != server_version:
                source += " The current endpoint reports a different build."
    except InspectionError as exc:
        source = f"Pinned evidence unavailable (`{exc.code}`). Ask the operator to restore the intended report."

    lines = [
        "# Generation readiness",
        "",
        source,
        "",
        "Enabled reflects this endpoint's configured recipes. Verified means the pinned disposable report "
        "records a completed execution and matching backend graph. Active backend installation and test state "
        "are unknown. Production qualification is unassessed. These limits apply even when build IDs match.",
        "",
        "| Recipe | Enabled here | Configured in report | Disposable test | Recorded receipt SHA-256 |",
        "| --- | --- | --- | --- | --- |",
    ]
    workflows = _object(report.get("workflows"))
    for recipe in RECIPES:
        observation = _object(workflows.get(recipe))
        configuration = observation.get("configured")
        configured = "unknown"
        if isinstance(configuration, bool):
            configured = "yes" if configuration else "no"
        evidence = _object(observation.get("evidence"))
        backend = _object(evidence.get("backend"))
        receipt = _digest(evidence.get("receipt_sha256"))
        verified = (
            observation.get("test_state") == "verified" and evidence.get("mcp_status") == "completed"
            and backend.get("graph_matches") is True and backend.get("backend_state") == "success"
            and receipt is not None
        )
        lines.append(
            f"| `{recipe}` | {'yes' if recipe in enabled_workflows else 'no'} | {configured} | "
            f"{'verified' if verified else 'unknown'} | {f'`{receipt}`' if verified else '—'} |"
        )

    lines.extend(["", "Open the full pinned job report with this MCP call:", ""])
    lines.extend("    " + line for line in json.dumps({"name": "inspect_file", "arguments": args}, indent=2).splitlines())
    return "\n".join(lines) + "\n"
