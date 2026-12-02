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

- `[o]` Plan the first four tools. [Issue #1](https://github.com/penica/character_mcp/issues/1)
  - Added an indexed Daisy handoff and a [draft plan](docs/first-four-tools.md) with scope, call behavior, acceptance checks, and open decisions.
  - Reviewed all four proposals and resolved the first tool’s preview confirmation, file scope, and acceptance criteria. Specified the review, alignment, and ComfyUI contracts and acceptance criteria. Maintainer authorized up to three parallel coding tasks.
- `[o]` Implement protected editing and verification. [Approved implementation contract](docs/first-four-tools.md#1-protected-editing-and-verification)
  - Objective: complete a protected edit and pixel check in one application call after owner review of the preview.
  - Scope: opt-in, root-relative PNG editing with an exact-input review ID, binary masks and exclusions, solid color or aligned donor, and verified output in a fresh job directory.
  - Acceptance: exercise both edit modes, exclusions and alpha, stale review and invalid paths, source immutability, and failure without published output. Verify the MCP entry point.
  - Implemented the opt-in tool and ran Ruff plus three passing local tests, including the two-stage Streamable HTTP call and the protected-alpha publication gate. Next step is GitHub validation and review.
- `[o]` Implement reference alignment and resizing. [Implementation contract](docs/first-four-tools.md#2-reference-alignment-and-resizing)
  - Implement the repository-owned tool module and synthetic acceptance tests on a dedicated branch and worktree. Coordinator will verify MCP integration.
- `[o]` Implement local ComfyUI generation. [Implementation contract](docs/first-four-tools.md#3-local-comfyui-generation)
  - Implement the repository-owned tool module and synthetic acceptance tests on a dedicated branch and worktree. Coordinator will verify MCP integration.
- `[o]` Implement review images and evidence. [Implementation contract](docs/first-four-tools.md#4-review-images-and-evidence)
  - Implement the repository-owned tool module and synthetic acceptance tests on a dedicated branch and worktree. Coordinator will verify MCP integration.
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
