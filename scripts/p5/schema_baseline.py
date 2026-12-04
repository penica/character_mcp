"""Measure the disposable Character MCP catalogue and optionally capture Codex rendering."""

import argparse
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import socket
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import time

from jsonschema import Draft202012Validator
from mcp.types import Tool
from PIL import Image
import uvicorn

from artifact_io import canonical_json, plan_sha256
from discovery_policies import tool_schema_sha256
from lifecycle_validation_fixture import provision_lifecycle_fixture
from scripts.p5.trace import mcp
from server import create_server


INSPECTION = {
    "root": "job", "path": "source.png", "pixels": [[1, 2]], "crop": [0, 0, 3, 4],
}


@contextmanager
def fixture_url(root, version="schema-baseline"):
    provision_lifecycle_fixture(root, root, "schema")
    job = root / "job"
    Image.new("RGB", (4, 4), "red").save(job / "source.png")
    model = root / "synthetic.safetensors"
    model.write_bytes(b"synthetic model pin")
    with socket.socket() as listener, socket.socket() as unused_backend:
        listener.bind(("127.0.0.1", 0))
        unused_backend.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = create_server(
            job, project_config=root / "project.json", environment="validation",
            lifecycle_project_root=True, server_version=version,
            comfy_url=f"http://127.0.0.1:{unused_backend.getsockname()[1]}",
            enable_qwen_reference=True, enable_text_to_image=True, enable_native_inpaint=True,
            enable_structure_control=True, enable_image_to_image=True,
            enable_multi_reference_generate=True, enable_upscale_detail=True, upscale_model_path=model,
        )
        runner = uvicorn.Server(uvicorn.Config(server.streamable_http_app(), log_level="error"))
        thread = Thread(target=runner.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            for _ in range(500):
                if runner.started:
                    break
                if not thread.is_alive():
                    raise RuntimeError("Disposable MCP server exited during startup")
                time.sleep(0.01)
            else:
                raise TimeoutError("Disposable MCP server did not start")
            yield f"http://127.0.0.1:{port}/mcp"
        finally:
            runner.should_exit = True
            thread.join(timeout=10)
            if thread.is_alive():
                raise RuntimeError("Disposable MCP server did not stop")


def call(name, arguments):
    return "tools/call", {"name": name, "arguments": arguments}


def inventory_metrics(tools):
    rows = {}
    for tool in sorted(tools, key=lambda tool: tool.name):
        row = rows[tool.name] = {}
        for label, schema in (("input", tool.input_schema), ("output", tool.output_schema)):
            if schema is not None:
                row[label] = {"bytes": len(canonical_json(schema)), "sha256": plan_sha256(schema)}
        row["annotations"] = tool.annotations.model_dump(by_alias=True, exclude_none=True) if tool.annotations else {}
    return {
        "schema_sha256": tool_schema_sha256(tools),
        "schema_bytes": sum(row[key]["bytes"] for row in rows.values() for key in ("input", "output") if key in row),
        "tools": rows,
    }


def codex_declarations(url, work, probes):
    """Capture declarations and inject read-only calls without model inference."""
    captured = []

    class Provider(BaseHTTPRequestHandler):
        def do_POST(self):
            if self.path == "/v1/responses":
                captured.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            if len(captured) != 1:
                self.send_error(400, "Local declaration capture complete")
                return

            items = [
                {
                    "type": "function_call", "id": f"fc_{name}", "call_id": name,
                    "namespace": "mcp__fixture", "name": name, "arguments": json.dumps(arguments),
                    "status": "completed",
                }
                for name, arguments in probes.items()
            ]
            events = [
                {"type": f"response.output_item.{stage}", "output_index": index, "item": item}
                for index, item in enumerate(items) for stage in ("added", "done")
            ]
            events.append({"type": "response.completed", "response": {"id": "resp_fixture", "output": items}})
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for event in events:
                self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Provider) as provider:
        thread = Thread(target=provider.serve_forever, daemon=True)
        thread.start()
        try:
            executable = shutil.which("codex")
            if executable is None:
                raise RuntimeError("codex executable is unavailable")
            result = subprocess.run([
                executable, "exec", "-C", str(work), "--skip-git-repo-check",
                "--ignore-user-config", "--ignore-rules", "--disable", "apps", "--disable", "plugins",
                "--enable", "skip_host_skill_discovery", "--ephemeral", "-s", "read-only", "-m", "gpt-5.4",
                "-c", 'approval_policy="never"', "-c", 'web_search="disabled"',
                "-c", 'model_provider="capture"', "-c", 'model_providers.capture.name="capture"',
                "-c", 'model_providers.capture.wire_api="responses"',
                "-c", 'model_providers.capture.requires_openai_auth=false',
                "-c", f'model_providers.capture.base_url="http://127.0.0.1:{provider.server_port}/v1"',
                "-c", f"mcp_servers.fixture.url={json.dumps(url)}",
                "Call the fixture get_context tool.",
            ], capture_output=True, text=True, timeout=60, check=False)
        finally:
            provider.shutdown()
            thread.join()

    if not captured:
        raise RuntimeError(f"No Responses request reached the local provider (Codex exit {result.returncode})")
    for item in captured[0]["tools"]:
        if item.get("type") == "namespace" and item["name"] == "mcp__fixture":
            outputs = {
                entry["call_id"]: entry["output"]
                for request in captured[1:] for entry in request.get("input", [])
                if entry.get("type") == "function_call_output"
            }
            structured = {}
            for name in probes:
                output = outputs.get(name)
                if not isinstance(output, str) or "\nOutput:\n" not in output:
                    raise RuntimeError(f"Codex did not return the {name} result to the local provider")
                structured[name], _ = json.JSONDecoder().raw_decode(output.split("\nOutput:\n", 1)[1])
            return item["tools"], structured
    raise RuntimeError("Codex did not render the fixture namespace")


def check_guide_ack(schemas):
    """Check that the refreshed declaration accepts the token without requiring it."""
    for name in ("publish_approved_set", "govern_project", "get_tool_guide"):
        field = "acknowledgment_challenge" if name == "get_tool_guide" else "guide_ack"
        schema = schemas[name]
        if field in schema.get("required", []):
            raise ValueError(f"{name}.{field} must remain optional")
        if field not in schema["properties"]:
            raise ValueError(f"{name}.{field} is absent from the refreshed declaration")
        parameter = Draft202012Validator(schema["properties"][field])
        parameter.validate("synthetic-token")
        if parameter.is_valid(7):
            raise ValueError(f"{name}.{field} accepts a numeric token")


def check_stale_publication(previous, rendered):
    """Simulate a caller that rejects keys absent from its cached declaration."""
    before = next(item["parameters"] for item in previous["codex_functions"]
                  if item["name"] == "publish_approved_set")
    after = rendered["publish_approved_set"]
    reviewed = {
        "release_root": "example", "release_version": "v1.0", "publication_kind": "first",
        "review_manifest_path": "review.json", "review_manifest_sha256": "0" * 64, "execution": "write",
    }
    retry = {**reviewed, "guide_ack": "synthetic-token"}
    stale = Draft202012Validator({**before, "additionalProperties": False})
    fresh = Draft202012Validator({**after, "additionalProperties": False})
    stale.validate(reviewed)
    fresh.validate(reviewed)
    if stale.is_valid(retry):
        raise ValueError("The previous publication declaration already accepts the acknowledgment")
    fresh.validate(retry)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", default="schema-baseline", help="Server build label to report")
    parser.add_argument("--codex", action="store_true", help="Capture locally rendered Codex function declarations")
    parser.add_argument("--expect-guide-ack", action="store_true", help="Require the additive #107 fields")
    parser.add_argument("--summary-arguments", type=json.loads, metavar="JSON",
                        help="Measure the candidate's opt-in get_context summary request")
    parser.add_argument("--previous-codex-report", type=Path,
                        help="Check strict cached-schema rejection and refreshed acceptance against this report")
    args = parser.parse_args()
    if args.previous_codex_report and not (args.codex and args.expect_guide_ack):
        parser.error("--previous-codex-report requires --codex and --expect-guide-ack")
    if args.summary_arguments is not None and not isinstance(args.summary_arguments, dict):
        parser.error("--summary-arguments must decode to an object")
    with TemporaryDirectory() as directory:
        root = Path(directory)
        with fixture_url(root, args.version) as url:
            trace = mcp(url, [("tools/list", {}), call("get_context", {}), call("get_context", {"detail": "full"})])
            raw, compact, full = trace["results"]
            if raw.get("nextCursor"):
                raise RuntimeError("Catalogue is paginated. Update the baseline harness to read all pages.")
            tools = [Tool.model_validate(tool) for tool in raw["tools"]]
            if args.expect_guide_ack:
                check_guide_ack({tool.name: tool.input_schema for tool in tools})
            context_results = {"compact": compact, "full": full}
            if args.summary_arguments is not None:
                summary = mcp(url, [call("get_context", args.summary_arguments)])["results"][0]
                if summary.get("isError") or "structuredContent" not in summary:
                    raise RuntimeError(f"Summary request rejected: {summary['content']}")
                if summary["structuredContent"] in (compact["structuredContent"], full["structuredContent"]):
                    raise RuntimeError("The summary request returned ordinary context")
                context_results["summary"] = summary
            report = {
                "baseline": inventory_metrics(tools),
                "initialize": trace["initialize"],
                "tools_list_bytes": len(canonical_json(raw)),
                "context_bytes": {
                    label: {"structured": len(canonical_json(result["structuredContent"])),
                            "result": len(canonical_json(result))}
                    for label, result in context_results.items()
                },
            }
            if "summary" in context_results:
                report["summary"] = context_results["summary"]["structuredContent"]
            if args.codex:
                workspace = root / "client"
                workspace.mkdir()
                probes = {"inspect_file": INSPECTION}
                if args.summary_arguments is not None:
                    probes["get_context"] = args.summary_arguments
                functions, outputs = codex_declarations(url, workspace, probes)
                rendered = {item["name"]: item["parameters"] for item in functions}
                if len(rendered) != len(functions) or set(rendered) != {tool.name for tool in tools}:
                    raise RuntimeError("Rendered Codex inventory differs from tools/list")
                for name, arguments in probes.items():
                    Draft202012Validator(rendered[name]).validate(arguments)
                for name in ("publish_approved_set", "govern_project"):
                    if rendered[name]["properties"]["execution"]["enum"] != ["plan", "write"]:
                        raise RuntimeError(f"Codex changed the {name} execution modes")
                if args.expect_guide_ack:
                    check_guide_ack(rendered)
                if args.previous_codex_report:
                    check_stale_publication(json.loads(args.previous_codex_report.read_text()), rendered)
                    report["stale_publication_declaration"] = "cached rejected token, refreshed accepted exact retry"
                sdk_result = mcp(url, [call("inspect_file", INSPECTION)])["results"][0]["structuredContent"]
                expected = {"inspect_file": sdk_result}
                if "summary" in report:
                    expected["get_context"] = report["summary"]
                if outputs != expected:
                    raise RuntimeError("Codex probe results differ from the direct MCP results")
                report["codex_functions"] = functions
                report["codex_function_bytes"] = {item["name"]: len(canonical_json(item)) for item in functions}
                report["codex_functions_bytes"] = len(canonical_json(functions))
                report["codex_probe_outputs"] = outputs
            print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
