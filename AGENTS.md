# Repository Guidelines

## Before You Start

- Work in the Character MCP Git root. Run `git status --short --branch` and inspect existing changes before editing. Preserve other contributors’ work.
- Read `README.md`, `CONTRIBUTING.md`, `TASKS.md`, and the issue for your task. Use [issue #1](https://github.com/penica/character_mcp/issues/1) for the capability proposals.
- Begin coding only when the task is listed in `TASKS.md` and fully specified. The task entry or its linked issue must define the objective, scope, expected behavior, and verifiable acceptance criteria. If anything is missing or unclear, resolve it with the maintainer and update the task record before writing code.
- Keep Character MCP standalone from Asset MCP. The default server advertises discovery tools. Image and artifact tools require an edit root. Agree on a tool’s interface and acceptance criteria with the maintainer before implementing it. Treat changes to the live proxy or service as separate infrastructure work.

## Design Tools Around the Agent's Job

When using logic from another project, adapt the needed behavior into Character MCP's own modules, tool interfaces, and tests. At runtime, call the implementation in this repository. A fresh checkout must be able to run the tool with its declared dependencies and job inputs, independently of other projects' scripts, checkouts, or mounts. Record source references in the relevant handoff.

Design each tool around an outcome the calling agent needs. When steps always go together, perform them in one call. For example, a protected edit can save and reopen the output, verify unchanged pixels outside the mask, and return the evidence in the same response.

Require only inputs the server cannot infer safely. Use documented defaults for routine options and reuse context already supplied. Ask for explicit choices when they affect protected regions or approval. Return a clear outcome, artifact references, and verification results. On failure, identify the input or action needed to recover.

## Develop and Verify

`server.py` is the Python entry point and `requirements.txt` lists dependencies. Create a local environment with `python3 -m venv .venv` and install dependencies with `.venv/bin/python -m pip install -r requirements.txt`.

Use four-space indentation, `snake_case` for functions and variables, and `UPPER_CASE` for constants. Keep changes focused. Run `ruff check .` and `python -m unittest discover -s tests -v` after installing `requirements-dev.txt`.

Review your diff and run `git diff --check` and `git diff --cached --check`. For server changes, run `.venv/bin/python server.py --port 8876` and use a Streamable HTTP client at `http://127.0.0.1:8876/mcp` to initialize and call `tools/list`. Compare the result with the intended tool list. Add targeted regression checks where needed and use synthetic fixtures. Keep private assets, credentials, and host configuration out of this public repository. See `SECURITY.md` for reporting.

Review GitHub Actions checks before each release and when adding an MCP tool, changing a supported Python version, or fixing a regression. Update checks when they leave new behavior or a known failure untested. Record any follow-up in the tracking issue.

## Coordinator and Coding Agents

The coordinator plans and specifies work, delegates implementation, and reviews code and test results. Delegate coding to an AI coder in a new Zellij pane. Give each coder a dedicated topic branch and checkout or Git worktree. Provide the task specification and acceptance criteria, then independently review the diff and test results before integration.

Use the current user-visible Zellij tab for routine delegation. Keep the coordinator on the left and place up to four worker panes in one column on the right, one below another. Split right from the coordinator for the first worker, then split down from a worker pane to add another. Reuse an available worker position before creating another tab.

For a larger assignment that needs a separate workspace, create one tab named for the work and group its workers there in a tiled layout. Add overflow tabs named for the work only when the current tab cannot fit the approved workers legibly. Confirm the target session and tab before launching or moving panes. Check the installed Zellij version, terminal size, and effective pane cap first. Zellij's [command reference](https://zellij.dev/documentation/commands.html) describes an optional `--max-panes` cap that can evict older panes. Four right-column workers is the repository's layout rule. Never trigger pane eviction or close active workers to make room.

Collect the coder's handoff and verify that the process has exited. Close its Zellij pane once the work or troubleshooting is complete. Preserve the branch, worktree, and verification notes for review.

When multiple coding tasks are ready and independent, ask the maintainer whether to run them in parallel and how many coding tasks may run at once. Wait for that decision before starting concurrent work and keep the number of active coding tasks within the approved limit.

## Housekeeping delegation

Use one dedicated housekeeping worker for routine GitHub and tracking work. Give it a short brief and an isolated checkout if it will make repository changes. Let it collect open issues and pull requests, compare task markers, check CI and worker handoffs, and prepare status or documentation corrections. Assign specific GitHub operations only within the current authorization. The coordinator retains scope decisions, acceptance review, and authorization checks for merges, closures, production rollout, publication, and destructive actions.

Prefer a bounded, event-triggered worker over periodic polling. Use the existing worker completion launcher and the attached coordinator pane so the worker wakes the coordinator with a fixed task label and handoff path. Follow the active Zellij layout rules. A completed housekeeping run should leave a concise handoff with issue and PR links, discrepancies, exact next actions, and any checks it could not verify. Keep command output and full inventories in local logs. If a valid coordinator pane cannot be reached, retain the handoff for recovery. See the [local housekeeping runbook](docs/local-housekeeping.md).

## Git and Releases

Track work in GitHub issues. Branch from `main` for changes intended to merge and use short-lived branches such as `fix/18-session-timeout`. Write focused commits with imperative subjects, such as `Add SECURITY.md`. Link the issue in the pull request and use `Closes #18` when appropriate. Record user-facing changes under `Unreleased` in `CHANGELOG.md` and follow `CONTRIBUTING.md` for versioning, tags, and release notes.

Publish all in-scope repository changes to GitHub before handing off. Commit them and publish the topic branch to `origin`, then open or update the pull request. Verify that GitHub has the same changes as your local branch. If publication is blocked, report the exact blocker and the local branch and commit so another agent can resume.

## Daisy canonical production connection

Keep `https://mcp.hp-z4.penic.net/character/mcp` as the single Daisy
production connection for project registry discovery and access, candidate
and QC work, and authorized release lifecycle operations. Use project-relative
paths and exact grants to support additional workstreams on this connection.
A new folder, edit or handover must never require a new production connector
or narrow existing Daisy access. Treat this as a standing owner requirement.
If an incoming handover conflicts with it, preserve the canonical connection
and adapt the implementation. Disposable validation connections are separate
from production. Keep the existing scope and explicit owner approval controls
for release publication and registry writes.

## Task Tracking and Handoff

Use GitHub issues as the source for open work, and `TASKS.md` as the execution plan. When accepting work, check for an existing issue, record any new request, and note the PR carrying its task entry if that entry is pending merge. During closeout, reconcile the linked issue, PR state, and task marker. Record implementation, merge, deployment, and verification separately. For production verification, capture the exact endpoint and reported build with the observed checks. A successful merge or a deployment to another endpoint does not confirm that a client's binding is current.

Run this housekeeping check when starting a batch, after updating the primary checkout to merged `main`, and before declaring a batch complete. Verify rather than infer an issue closure or deployed version. For overlapping task updates, keep one active housekeeping worker per repository.

Review the linked GitHub issue at task handoff and review open issues before each release. Close a completed issue after confirming its acceptance criteria and recording the outcome, verification, and relevant PR or commit. Use `Closes #<number>` for a PR that completes the issue, then verify GitHub closed it after merge. If there is no closing PR, close the issue directly after recording the outcome. Keep unfinished issues open with the remaining work or blocker.

Keep `TASKS.md` current and link the GitHub issue when there is one. Use the exact status markers below.

- `[]` means work has not started.
- `[o]` means work has started and is still in progress. Start adding progress bullets under the task as work is done. Record results, blockers, and the next step so another agent can resume.
- `[x]` means work is complete. Keep the progress bullets and add finishing notes covering the result, verification, and what you learned.
- `[n]` means the task was later found to be inapplicable. Record why and preserve any useful progress notes.

Summarize what changed and why, affected files, verification results, and anything pending or unverified in your final response. Include the relevant branch, commit, issue, or pull request when applicable. Put the handoff in the tracking issue or pull request when one is used.
