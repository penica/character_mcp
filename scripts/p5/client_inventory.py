"""Capture client-visible tools and skill inventory for a saved P5 turn."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import threading


def capture(phase, probe, approve_fixture):
    saved = json.loads((phase / "command.json").read_text())
    workspace = saved[saved.index("-C") + 1]
    config_flags = [arg for index, value in enumerate(saved) if value == "-c"
                    for arg in saved[index:index + 2]]
    command = [
        saved[0], "app-server", "--listen", "stdio://", *config_flags,
        "--disable", "apps", "--disable", "plugins", "--enable", "skip_host_skill_discovery",
    ]
    label = "app-server-probe" if probe else "client-inventory"
    if approve_fixture:
        label += "-approved"
        command += ["-c", 'mcp_servers.fixture.default_tools_approval_mode="approve"']
    with (phase / f"{label}.jsonl").open("x") as log, (
        phase / f"{label}.stderr"
    ).open("x") as errors, subprocess.Popen(
        command, cwd=workspace, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=errors, text=True,
    ) as process:
        timer = threading.Timer(90 if probe else 45, process.kill)
        timer.start()

        def request(method, params=None, request_id=None):
            message = {"method": method}
            if params is not None:
                message["params"] = params
            if request_id is not None:
                message["id"] = request_id
            process.stdin.write(json.dumps(message) + "\n")
            process.stdin.flush()
            if request_id is None:
                return
            for line in process.stdout:
                log.write(line)
                log.flush()
                response = json.loads(line)
                if response.get("id") == request_id:
                    if "error" in response:
                        raise RuntimeError(f"{method} failed. See the private inventory log.")
                    return response["result"]
            raise RuntimeError(f"No response to {method}. See the private inventory log.")

        try:
            request("initialize", {"clientInfo": {"name": "character-p5", "version": "1"}}, 1)
            request("initialized")
            request("skills/list", {"cwds": [workspace]}, 2)
            request("mcpServerStatus/list", {"serverName": "fixture", "detail": "toolsAndAuthOnly"}, 3)
            if probe:
                thread = request("thread/start", {
                    "cwd": workspace, "model": saved[saved.index("-m") + 1],
                    "approvalPolicy": "never", "sandbox": "read-only", "ephemeral": True,
                }, 4)["thread"]["id"]
                turn = request("turn/start", {
                    "threadId": thread, "input": [{"type": "text", "text": (phase / "prompt.txt").read_text()}],
                }, 5)["turn"]["id"]
                for line in process.stdout:
                    log.write(line)
                    log.flush()
                    response = json.loads(line)
                    if response.get("method") == "turn/completed" and response["params"]["turn"]["id"] == turn:
                        break
                else:
                    raise RuntimeError("Probe did not complete. See the private log.")
        finally:
            process.terminate()
            process.wait(timeout=5)
            timer.cancel()


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", type=Path, help="Saved P5 turn directory")
    parser.add_argument("--probe", action="store_true", help="Repeat the saved read-only probe as an app-server turn")
    parser.add_argument("--approve-fixture", action="store_true", help="Apply the targeted override to the probe")
    args = parser.parse_args()
    phase = args.phase.resolve(strict=True)
    if args.probe and phase.name != "probe":
        parser.error("--probe requires a saved probe turn")
    if args.approve_fixture and not args.probe:
        parser.error("--approve-fixture requires --probe")
    capture(phase, args.probe, args.approve_fixture)


if __name__ == "__main__":
    main()
