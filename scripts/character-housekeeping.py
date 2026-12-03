#!/usr/bin/env python3
"""Queue and run the opt-in Character MCP housekeeping report."""
import argparse
import asyncio
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.request import Request, urlopen

HOME = Path.home()
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config") / "character-mcp/housekeeping.json"
STATE = Path(os.environ.get("XDG_STATE_HOME") or HOME / ".local/state") / "character-mcp"
LAUNCHER = HOME / ".local/bin/codex-worker-with-wakeup"
SCRIPT = Path(__file__).resolve()
GITHUB = "https://api.github.com/repos/penica/character_mcp"
REPORT_TITLE = "# Character MCP housekeeping"
REPORT_END = "<!-- Character MCP housekeeping report complete -->"
PRODUCTION_URL = re.compile(r"https://[a-zA-Z0-9.-]+(?::[0-9]+)?/[a-zA-Z0-9/_-]+")
SHA = re.compile(r"[a-f0-9]{40}")
TASK = re.compile(r"^- `?\[([^\]]*)\]`?\s+(.*)$")
LINK = re.compile(r"github\.com/penica/character_mcp/(issues|pull)/(\d+)(?!\d)")


def run(*command, timeout=3):
    return subprocess.check_output(command, text=True, timeout=timeout, stderr=subprocess.DEVNULL).strip()


def git(repo, *args):
    return run("git", "-C", str(repo), *args)


def load_config():
    try:
        config = json.loads(CONFIG.read_text())
    except FileNotFoundError:
        return None
    if (
        not isinstance(config, dict)
        or any(not isinstance(config.get(key), str) or not config[key].strip()
               for key in ("repo", "session", "tab_name"))
        or not Path(config["repo"]).is_absolute()
        or any(type(config.get(key)) is not int or config[key] < 0 for key in ("pane", "tab_id"))
        or config.get("verified_uncapped") is not True
    ):
        raise ValueError("Invalid housekeeping config or unverified Zellij pane cap")
    url = config.get("production_url")
    if url is not None and (not isinstance(url, str) or not PRODUCTION_URL.fullmatch(url)):
        raise ValueError("Invalid operator-approved production URL")
    return config


def merge_commit(repo, root, squash):
    if squash != "0" or repo.resolve() != root.resolve():
        return None
    if git(repo, "rev-parse", "--show-toplevel") != str(root.resolve()):
        return None
    if git(repo, "rev-parse", "--symbolic-full-name", "HEAD") != "refs/heads/main":
        return None
    head = git(repo, "rev-parse", "HEAD")
    previous = git(repo, "rev-parse", "ORIG_HEAD")
    if (
        not SHA.fullmatch(head)
        or head != git(repo, "rev-parse", "refs/remotes/origin/main")
        or previous == head
        or previous != git(repo, "rev-parse", "HEAD@{1}")
    ):
        return None
    try:
        git(repo, "merge-base", "--is-ancestor", previous, head)
    except subprocess.CalledProcessError:
        return None
    return head


def queue(commit, queue_dir):
    queue_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
    job = queue_dir / commit
    try:
        job.mkdir(mode=0o700)
    except FileExistsError:
        return False
    return True


def schedule(*, after_drain=False):
    # Give Zellij time to remove the close-on-exit worker pane before inspecting the tab.
    delay = ("--on-active=2s",) if after_drain else ()
    run("systemd-run", "--user", "--collect", "--no-block",
        *delay, "--property=RuntimeMaxSec=25s", "--property=TimeoutStopSec=3s",
        f"--setenv=PATH={os.environ['PATH']}",
        f"--setenv=XDG_CONFIG_HOME={CONFIG.parent.parent}",
        f"--setenv=XDG_STATE_HOME={STATE.parent}",
        sys.executable, "-I", str(SCRIPT), "dispatch")


def pending(queue_dir):
    if not queue_dir.exists():
        return []
    return sorted(
        job for job in queue_dir.iterdir()
        if job.is_dir() and SHA.fullmatch(job.name) and not os.path.lexists(job / "reported")
    )


@contextmanager
def lock(path):
    with path.open("a") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True


def safe_target(config, panes, tabs, clients):
    tab_id, pane_id = config["tab_id"], config["pane"]
    tab = next((tab for tab in tabs if tab["tab_id"] == tab_id), {})
    if (
        tab.get("name") != config["tab_name"]
        or tab.get("is_fullscreen_active") is not False
        or tab.get("is_sync_panes_active") is not False
        or tab.get("are_floating_panes_visible") is not False
        or tab.get("panes_to_hide") != 0
    ):
        return False
    tiled = [
        pane for pane in panes if pane["tab_id"] == tab_id
        and not pane["is_floating"]
        and (not pane["is_plugin"] or (pane["is_selectable"] and not pane["is_suppressed"]))
    ]
    if len(tiled) != 1:
        return False
    pane = tiled[0]
    command = pane.get("pane_command") or pane.get("terminal_command") or ""
    argv = command.split(maxsplit=1)
    return (
        pane["id"] == pane_id and not pane["is_plugin"] and not pane["exited"]
        and not pane["is_held"] and not pane["is_suppressed"] and not pane["is_collapsed"]
        and pane["is_selectable"] and pane["pane_x"] == 0
        and pane["pane_columns"] >= 100 and pane["pane_rows"] >= 20
        and bool(argv) and Path(argv[0]).name == "codex"
        and f"terminal_{pane_id}" in clients
    )


def dispatch(config, queue_dir):
    if not pending(queue_dir):
        return
    with lock(queue_dir / "dispatch.lock") as acquired:
        if not acquired or not pending(queue_dir):
            return
        zellij = ("zellij", "--session", config["session"], "action")
        panes = json.loads(run(*zellij, "list-panes", "--all", "--json"))
        tabs = json.loads(run(*zellij, "list-tabs", "--all", "--json"))
        clients = [line.split()[1] for line in run(*zellij, "list-clients").splitlines()[1:] if line.strip()]
        if not safe_target(config, panes, tabs, clients):
            print("Housekeeping pending: configured coordinator tab has no verified safe right split.")
            return
        if not os.access(LAUNCHER, os.X_OK):
            raise ValueError("Housekeeping pending: completion launcher is unavailable")
        run(*zellij, "new-pane", "--direction", "right", "--tab-id", str(config["tab_id"]),
            "--no-focus", "--close-on-exit", "--name", "Character MCP housekeeping",
            "--cwd", config["repo"], "--", "/usr/bin/env",
            f"PATH={os.environ['PATH']}", f"XDG_CONFIG_HOME={CONFIG.parent.parent}",
            f"XDG_STATE_HOME={STATE.parent}", sys.executable, "-I", str(SCRIPT), "worker",
            config["session"], str(config["pane"]), str(config["tab_id"]), config["tab_name"])


def github_items(resource):
    items = []
    for page in range(1, 6):
        request = Request(f"{GITHUB}/{resource}?state=open&per_page=100&page={page}",
                          headers={"Accept": "application/vnd.github+json"})
        with urlopen(request, timeout=3) as response:
            items.extend(json.load(response))
            if 'rel="next"' not in response.headers.get("Link", ""):
                return {item["number"] for item in items if "pull_request" not in item}
    raise ValueError("GitHub pagination limit reached")


def numbers(values):
    return ", ".join(f"#{value}" for value in sorted(values)) or "none"


def reconcile(tasks, open_issues, open_pulls):
    issues, pulls = set(), set()
    findings = []
    marker = None
    for line_number, line in enumerate(tasks.splitlines(), 1):
        links = [(kind, int(number)) for kind, number in LINK.findall(line)]
        issues.update(number for kind, number in links if kind == "issues")
        pulls.update(number for kind, number in links if kind == "pull")
        match = TASK.match(line)
        location = f"TASKS.md:{line_number}"
        if match:
            marker = match[1]
            if marker not in {"", "o", "x", "n"}:
                findings.append(f"{location} uses an invalid status marker.")
        elif line and not line.startswith("  "):
            marker = None
        if match and marker in {"", "o"} and not links:
            findings.append(f"{location} has unfinished work without a same-line issue or PR link.")
        for kind, number in links:
            if match and kind == "issues" and open_issues is not None:
                if marker in {"x", "n"} and number in open_issues:
                    findings.append(f"{location} marks work [{marker}] but issue #{number} is open. Review scope.")
                if marker in {"", "o"} and number not in open_issues:
                    findings.append(f"{location} has unfinished work and issue #{number} is absent from open issues.")
            if kind == "pull" and marker in {"", "o"}:
                status = "open" if number in (open_pulls or set()) else (
                    "absent from open PRs" if open_pulls is not None else "unverified"
                )
                findings.append(f"{location} has pending PR #{number} ({status}).")
        if "tracking pr" in line.lower() and marker in {"", "o"} and not any(
            kind == "pull" for kind, _ in links
        ):
            findings.append(f"{location} refers to pending tracking PR work without a same-line PR link.")
    summary = []
    for label, opened, tracked in (("issues", open_issues, issues), ("PRs", open_pulls, pulls)):
        if opened is None:
            summary.append(f"GitHub open {label}: unverified.")
        else:
            summary.extend([
                f"GitHub open {label} referenced in TASKS.md: {numbers(opened & tracked)}.",
                f"GitHub open {label} without a TASKS.md link: {numbers(opened - tracked)}.",
            ])
    return summary + (findings or ["No task marker or pending tracking PR findings."])


async def probe(url):
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    async with asyncio.timeout(6):
        async with streamable_http_client(url) as streams:
            async with ClientSession(*streams[:2]) as session:
                await session.initialize()
                result = await session.call_tool("get_context", {})
                data = result.structured_content
                if result.is_error or not isinstance(data, dict):
                    raise ValueError("Unavailable context")
                if data.get("binding", {}).get("environment") != "production":
                    raise ValueError("Unexpected environment")
                build = data.get("server_version")
                if not SHA.fullmatch(build or ""):
                    raise ValueError("Unverified build")
                print(build)


def deployment(url):
    if url is not None:
        try:
            build = run(sys.executable, "-I", str(SCRIPT), "probe", url, timeout=8)
            if SHA.fullmatch(build):
                return f"Deployed endpoint {url} reported production build `{build}` via get_context."
        except (OSError, subprocess.SubprocessError):
            pass
    return "Deployed endpoint and build: unverified."


def report(repo, jobs, production_url):
    revision = git(repo, "rev-parse", "refs/remotes/origin/main")
    if not SHA.fullmatch(revision):
        raise ValueError("Invalid upstream revision")
    tasks = git(repo, "show", f"{revision}:TASKS.md")
    inventory = []
    for resource in ("issues", "pulls"):
        try:
            inventory.append(github_items(resource))
        except (OSError, ValueError):
            inventory.append(None)
    lines = [REPORT_TITLE, "", f"TASKS.md reviewed at `{revision}`.", ""]
    lines.extend(f"- {finding}" for finding in reconcile(tasks, *inventory))
    for job in jobs:
        path = STATE / "local-acceptance" / f"{job.name}.status"
        try:
            first = path.read_text().splitlines()[0]
        except (OSError, IndexError, UnicodeError):
            first = ""
        match = re.fullmatch(rf"(PASS|FAIL) {job.name}", first)
        verdict = match[1] if match else "unverified (may still be queued or running)"
        lines.append(f"- Local acceptance for `{job.name}`: {verdict}.")
    lines.append(f"- {deployment(production_url)}")
    lines.extend(["", REPORT_END])
    print("\n".join(lines), flush=True)


def valid_handoff(handoff, jobs):
    try:
        lines = handoff.read_text().splitlines()
    except (OSError, UnicodeError):
        return False
    if len(lines) < 4 or lines[0] != REPORT_TITLE or lines[-1] != REPORT_END:
        return False
    if not re.fullmatch(r"TASKS\.md reviewed at `[a-f0-9]{40}`\.", lines[2]):
        return False
    acceptance = {
        match[1] for line in lines
        if (match := re.fullmatch(
            r"- Local acceptance for `([a-f0-9]{40})`: "
            r"(?:PASS|FAIL|unverified \(may still be queued or running\))\.", line,
        ))
    }
    return acceptance == {job.name for job in jobs}


def worker(config, queue_dir):
    with lock(queue_dir / "worker.lock") as acquired:
        jobs = pending(queue_dir) if acquired else []
        if not jobs:
            return
        local = Path(tempfile.mkdtemp(prefix="character-mcp-housekeeping-", dir="/tmp"))
        handoff = local / "handoff.md"
        with handoff.open("w") as stream:
            result = subprocess.run([
                str(LAUNCHER), "--session", config["session"], "--pane", str(config["pane"]),
                "--task", "character mcp housekeeping", "--issue", "112", "--prompt", "/dev/null",
                "--handoff", str(handoff), "--",
                "timeout", "--kill-after=3s", "45s", sys.executable, "-I", str(SCRIPT), "report",
                *(job.name for job in jobs),
            ], stdout=stream, stderr=subprocess.DEVNULL, check=False)
        complete = result.returncode == 0 and valid_handoff(handoff, jobs)
        if complete:
            for job in jobs:
                (job / "reported").symlink_to(handoff)
        else:
            handoff.write_text("Housekeeping report did not complete. Pending revisions were retained.\n")
        print(f"Housekeeping handoff: {handoff}")
    # Recheck even if the successful snapshot emptied the queue. Enqueue can
    # race with pane teardown and its immediate dispatch can see an occupied tab.
    if complete or set(pending(queue_dir)).difference(jobs):
        schedule(after_drain=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("enqueue", "retry", "dispatch", "worker", "report", "probe"))
    parser.add_argument("args", nargs="*")
    options = parser.parse_args()
    config = load_config()
    if config is None:
        if options.action == "report":
            raise ValueError("Housekeeping config disappeared before reporting")
        return
    repo = Path(config["repo"])
    queue_dir = STATE / "housekeeping"
    if options.action == "probe":
        if options.args != [config.get("production_url")]:
            raise ValueError("Probe URL differs from operator-approved production URL")
        asyncio.run(probe(options.args[0]))
    elif options.action == "enqueue":
        commit = merge_commit(Path(options.args[0]), repo, options.args[1])
        if commit and queue(commit, queue_dir):
            schedule()
    elif options.action == "retry":
        if pending(queue_dir):
            schedule()
    elif options.action == "dispatch":
        dispatch(config, queue_dir)
    elif options.action == "worker":
        if options.args == [config["session"], str(config["pane"]), str(config["tab_id"]), config["tab_name"]]:
            worker(config, queue_dir)
    elif options.action == "report":
        report(repo, [queue_dir / sha for sha in options.args if SHA.fullmatch(sha)], config.get("production_url"))


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError) as error:
        print(f"Character MCP housekeeping failed ({type(error).__name__}).", file=sys.stderr)
        sys.exit(1)
