# Contributing

Follow the [code of conduct](CODE_OF_CONDUCT.md). Report vulnerabilities through [the security policy](SECURITY.md).

## Track and review changes

1. Open or pick a GitHub issue. Record the desired outcome, acceptance criteria, and any dependencies. Keep design proposals open for review before implementing new MCP tools.
2. Branch from current `main`. Use a short-lived name such as `feat/12-reference-alignment`, `fix/18-session-timeout`, or `docs/release-workflow`.
3. Make focused commits with imperative subjects. Keep credentials, deployment-specific configuration, and private artwork out of commits. Use synthetic fixtures for public reports and tests.
4. Open a pull request against `main`. Link the issue, summarize the behavior change, and list the checks you ran. Use `Closes #12` when the PR fulfills the issue. Keep user-facing changes under `Unreleased` in the changelog.
5. Review the diff, run `git diff --check`, and verify MCP initialization and tool discovery if the server changes. Add targeted checks for new behavior. Merge after applicable checks and review, then remove the topic branch.
6. Confirm the linked issue's acceptance criteria are met and record the outcome and verification in the issue or linked PR. Verify that a closing PR closed the issue after merge. Close completed issues without a closing PR directly. Keep unfinished issues open and record what remains. Review open issues before each release.

## Coordinate Zellij workers

Reuse the current tab for up to four worker panes in the right column. For a larger assignment, share a work-named tab across its workers. Follow the [coordinator instructions](AGENTS.md#coordinator-and-coding-agents) for session targeting, pane capacity, branch isolation, and cleanup.

## Version and release

Use Semantic Versioning, starting with `0.1.0` for the first release. During `0.x`, use patch releases for compatible fixes and minor releases for features or breaking changes. Call out breaking changes and migration steps. Once the API is stable at `1.0.0`, use major releases for breaking changes, minor releases for compatible features, and patch releases for compatible fixes.

For a release, move the relevant `Unreleased` entries to a dated version section through a pull request. Verify the merged revision, create an annotated `vMAJOR.MINOR.PATCH` tag on that commit, and publish GitHub release notes from the corresponding changelog section. Link issues and PRs where useful. Use a new version for follow-up fixes.

## Disposable lifecycle acceptance

The **Disposable Lifecycle Acceptance** workflow runs for pull requests to
`main` when root Python or dependency files, tests and fixtures, skills, MCP
guides, acceptance handoffs, the README, contributing guide, task record, or
the workflow and its entry point change.
It checks out the event SHA, which is the PR test merge commit for a pull request.
The workflow uses a GitHub-hosted runner and a synthetic project in temporary
directories on a loopback Streamable HTTP server. Any approval exercised by the
test is limited to that disposable project.

Once the workflow is on the default branch, open **Actions → Disposable
Lifecycle Acceptance → Run workflow** and select a branch or tag for a manual
dispatch. To repeat the same event SHA, use **Re-run jobs** on the original run.

Open the run's **Summary** for the outcome, event SHA, PR head SHA (if applicable),
and attempt number. Download the `lifecycle-acceptance-<sha>-<attempt>` artifact
from **Artifacts** for `summary.md` and the available `install.log` and
`acceptance.log`. The latter records the actual checkout SHA before the test
starts. Failed tests fail the job and retain their logs. If setup prevents the
test from starting, the summary reports **NOT RUN** and the job log shows the
setup error.

To run the same fixture locally, activate the development environment and run
`bash scripts/run-disposable-lifecycle-acceptance.sh` from the repository root.
Extend that entry point with the fresh-client fixture once it is accepted.

## Character exchange regression

Character's normal CI exercises exchange with synthetic packets and its local
transport. Run the same suite from the Character checkout with no Blender
installation, broker or sibling checkout.

```bash
.venv/bin/python -m pip install -r requirements.txt -r requirements-dev.txt
.venv/bin/ruff check .
.venv/bin/python -m unittest discover -s tests -v
```

For focused checks, run the same unittest command with `-p 'test_blender_transfer.py'`,
`-p 'test_exchange_transport.py'`, or `-p 'test_structural_exchange.py'`.
For peer interoperability, use the [two-endpoint MCP acceptance procedure](docs/handoffs/blender-character-exchange.md#independent-coordinator-procedure).
