# Tasks

Use this file for task status and handoff. Link GitHub issues for detailed discussion and acceptance criteria.

## Status Markers

| Marker | Meaning and notes |
| --- | --- |
| `[]` | Work has not started. |
| `[o]` | Work has started and is still in progress. Add bullets for work done, verification, blockers, and the next step as they become known. |
| `[x]` | Work is complete. Keep progress bullets and append finishing notes with the result, verification, and lessons learned. |
| `[n]` | The task was later found to be inapplicable. Record why and keep any useful progress notes. |

## Task Log

- `[]` Agree on the first Character MCP tool’s interface and acceptance criteria. [Capability proposals](https://github.com/penica/character_mcp/issues/1)
  - Baseline: Streamable HTTP initialization and an empty tool list were verified through the LAN HTTPS endpoint.
- `[x]` Establish repository task tracking.
  - Added the task log and documented status transitions and required notes in `AGENTS.md`.
  - Finishing notes: Verified that both files use the exact same four markers.
  - Lesson learned: Use inline code for custom markers so Markdown displays them literally.
- `[x]` Require GitHub publication at handoff.
  - Added the publication rule to `AGENTS.md` and included both guides in the documentation pull request.
  - Finishing notes: The rule calls for checking that the local branch matches the published branch and reporting any publication blocker.
  - Lesson learned: Publishing a topic branch makes changes available for review while keeping the main-branch review workflow.
- `[o]` Validate pull requests with GitHub Actions. [Issue #3](https://github.com/penica/character_mcp/issues/3)
  - Added Ruff and a Streamable HTTP smoke test to the pull request workflow.
  - Documented when to review CI coverage. Verify the hosted check before requiring it for merges into `main`.
- `[x]` Document GitHub issue review and closeout.
  - Updated `AGENTS.md` and `CONTRIBUTING.md` with handoff and pre-release review instructions.
  - Finishing notes: Verified that both guides tie closure to acceptance criteria and a recorded outcome.
  - Lesson learned: Verify the issue state after merging a PR with a closing keyword.
