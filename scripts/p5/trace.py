"""Provision and run isolated Codex turns for issue #85."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
from urllib.parse import urlsplit

import httpx2

HERE = Path(__file__).resolve().parent


def loopback(url):
    parsed = urlsplit(url)
    if (parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or not parsed.port
            or parsed.username or parsed.password or parsed.query or parsed.fragment):
        raise ValueError("Use an explicit loopback validation URL.")
    return url


def save(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n")


def mcp(url, requests):
    with httpx2.Client(trust_env=False, timeout=30) as client:
        headers = {"Accept": "application/json, text/event-stream"}

        def send(method, params=None, *, notification=False):
            body = {"jsonrpc": "2.0", "method": method}
            if not notification:
                body.update(id=1, params=params or {})
            response = client.post(loopback(url), headers=headers, json=body)
            response.raise_for_status()
            if notification:
                return None
            if session := response.headers.get("mcp-session-id"):
                headers["Mcp-Session-Id"] = session
            if response.headers["content-type"].startswith("text/event-stream"):
                payload = next(json.loads(line[6:]) for line in response.text.splitlines()
                               if line.startswith("data: ") and json.loads(line[6:]).get("id") == 1)
            else:
                payload = response.json()
            return payload["result"]

        init = send("initialize", {
            "protocolVersion": "2025-11-25", "capabilities": {},
            "clientInfo": {"name": "character-p5-operator", "version": "1"},
        })
        headers["MCP-Protocol-Version"] = init["protocolVersion"]
        send("notifications/initialized", notification=True)
        return {"initialize": init, "results": [send(*request) for request in requests]}


def provision(args):
    control = mcp(args.bootstrap, [("tools/list", {})])
    if {tool["name"] for tool in control["results"][0]["tools"]} != {"get_context", "open_validation_run"}:
        raise ValueError("Expected the disposable validation bootstrap.")
    seen = set()
    for arm in ("loaded", "less"):
        arm_dir = args.directory / arm
        arm_dir.mkdir()
        run = mcp(args.bootstrap, [("tools/call", {
            "name": "open_validation_run", "arguments": {},
        })])["results"][0]["structuredContent"]
        endpoint = loopback(run["endpoint"])
        if urlsplit(endpoint).netloc != urlsplit(args.bootstrap).netloc:
            raise ValueError("Run must remain on its bootstrap host and port.")
        if endpoint in seen or endpoint == args.bootstrap:
            raise ValueError("Each arm requires its own bound run URL.")
        seen.add(endpoint)
        capture = mcp(endpoint, [
            ("tools/list", {}),
            ("tools/call", {"name": "get_context", "arguments": {}}),
            ("tools/call", {"name": "get_fixture_manifest", "arguments": {}}),
            ("tools/call", {"name": "get_context", "arguments": {"detail": "full"}}),
        ])
        context, fixture = [item["structuredContent"] for item in capture["results"][1:3]]
        mode = "default" if args.workflow == "protected" else "lifecycle"
        if context["binding"]["environment"] != "validation" or fixture.get("fixture_mode", "default") != mode:
            raise ValueError("Wrong validation binding or workflow fixture.")
        save(arm_dir / "binding.json", {"workflow": args.workflow, "run": run})
        save(arm_dir / "operator-mcp.json", capture)


def turn(args):
    binding = json.loads((args.directory / "binding.json").read_text())
    loaded = args.directory.name == "loaded"
    if not loaded and args.directory.name != "less":
        raise ValueError("Select a provisioned loaded or less directory.")
    if bool(args.handoff) != (args.phase in {"continue", "reopen"}):
        raise ValueError("Only continue and reopen require an explicit operator handoff.")
    phase = args.directory / args.phase
    phase.mkdir()
    workspace = phase / "workspace"
    workspace.mkdir()
    endpoint = loopback(binding["run"]["endpoint"])
    if args.phase == "probe":
        prompt = (HERE / "probe.txt").read_text()
    else:
        prompt = (HERE / f"{binding['workflow']}-{args.phase}.txt").read_text()
    if args.handoff:
        prompt += "\nOperator handoff for this run\n\n" + args.handoff.read_text()
    if loaded:
        skill = workspace / ".agents/skills/character-protected-edit"
        shutil.copytree(args.skill, skill)
        prompt = "$character-protected-edit\n\n" + prompt
    (phase / "prompt.txt").write_text(prompt)
    codex = [
        "codex", "exec", "-C", str(workspace), "--skip-git-repo-check",
        "--ignore-user-config", "--ignore-rules", "--disable", "apps", "--disable", "plugins",
        "--enable", "skip_host_skill_discovery", "-s", "read-only", "--ephemeral", "--json",
        "-m", args.model, "-c", "project_doc_max_bytes=0", "-c", 'web_search="disabled"',
        "-c", 'approval_policy="never"', "-c", f"mcp_servers.fixture.url={json.dumps(endpoint)}",
        "-c", f'model_reasoning_effort="{args.effort}"',
    ]
    if not args.default_approval:
        codex += ["-c", 'mcp_servers.fixture.default_tools_approval_mode="approve"']
    codex += ["-o", str(phase / "final.txt"), "-"]
    save(phase / "command.json", codex)
    with (phase / "events.jsonl").open("w") as events, (phase / "stderr.log").open("w") as errors:
        result = subprocess.run(codex, input=prompt, text=True, stdout=events, stderr=errors, check=False)
    (phase / "exit-code").write_text(f"{result.returncode}\n")
    return result.returncode


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    setup = commands.add_parser("provision")
    setup.add_argument("directory", type=Path, help="Existing private directory outside the checkout")
    setup.add_argument("workflow", choices=("protected", "lifecycle"))
    setup.add_argument("bootstrap")
    run = commands.add_parser("turn")
    run.add_argument("directory", type=Path, help="Provisioned loaded or less directory")
    run.add_argument("phase", choices=("probe", "plan", "continue", "reopen"))
    run.add_argument("--model", default="gpt-6.2-sol")
    run.add_argument("--effort", choices=("low", "medium", "high"), default="medium")
    run.add_argument("--skill", type=Path, default=HERE.parent.parent / "skills/character-protected-edit")
    run.add_argument("--handoff", type=Path)
    run.add_argument("--default-approval", action="store_true", help="Approval control for the probe only")
    args = parser.parse_args()
    args.directory = args.directory.resolve(strict=True)
    if not args.directory.is_dir() or args.directory.stat().st_mode & 0o077:
        parser.error("Use a private directory with mode 0700.")
    if args.command == "provision":
        provision(args)
        return 0
    if args.default_approval and args.phase != "probe":
        parser.error("--default-approval is only for the probe")
    return turn(args)


if __name__ == "__main__":
    raise SystemExit(main())
