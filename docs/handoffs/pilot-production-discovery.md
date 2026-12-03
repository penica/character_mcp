# Production discovery handoff

This implements item 9 of the [production pilot plan](production-pilot-improvements.md) for [issue #33](https://github.com/penica/character_mcp/issues/33). The topic branch starts at `cb1625f`. The context contract stays at `1.0` with additive `capabilities` and `job_retention` fields. The bound server registers one new tool, `discover_artifacts`. The default server still exposes `get_context` and `get_tool_guide`. See the [tool guide](../mcp-guides/discover_artifacts.md) for the public inputs, outputs, limits and fixture calls.

## Read-only Asset MCP evidence

The connected Asset MCP returned zero rows and no continuation for both the default category and explicit `approved_master`, with `limit: 1` and `offset: 0`. The same bounded request for `candidate` returned one row, a reported total of 211 and a continuation offset of 1. Calling `get_image_metadata` with the exact path-shaped ID from that page succeeded and returned the same source SHA-256. No image bytes were requested. The worker's original endpoint, authentication scope, category and rejected IDs were unavailable for comparison. The observations establish category-specific behavior on this connection, leaving the cause of the worker's empty listing and ID errors unverified.

Character MCP uses the existing operator-owned mapping for each exact Asset ID and verifies the mapped bytes on the bound project root. With an unmapped ID, obtain either a mapping or an explicit authorized project-relative path and independent pin. The fallback inventory reads one authorized directory at a time under a configured root. Candidate batch, view and revision names remain as stored. Release manifests and mappings carry declared authority, while listing rows and file hashes report presence and byte integrity.

## Phase 1 integration

Compared `feat/33-phase1-integration` at `a27011e`. Keep its `path_bases["inspect_file.job"]` and `path_bases["inspect_file.project"]` entries alongside this branch's new capability metadata. The capability descriptions live in `discovery_capabilities.py`. Preserve the Phase 1 schema, numeric-coordinate, native preview and pixel-digest assertions. Use `ROOT_TOOLS | BOUND_TOOLS` for bound TCP inventory assertions, including the Phase 1 exact-preview fixture, and add `comfy_generate` when configured. Retain the additions from both branches in the changelog and task log. Future edit-record integration should update the registration-based record description when its contract lands.

## Acceptance

| Test | Developer harness and local public MCP | Deployed MCP |
| --- | --- | --- |
| T01 | PASS. Bound and unbound inventories, configuration-driven capabilities, unavailable reasons, scopes, limits and retention. | NOT RUN |
| T19 | PASS. Separate prop release and candidate roots, nested batch and view, release/member authority, QC and job artifacts, and matching verified hashes. | NOT RUN |
| T20 | PASS. Existing staging and inspection calls consume discovered pins. Legacy inventory and schemas exercised in the full suite. | NOT RUN |

The public TCP test is `test_t01_t19_t20_production_discovery` in `tests/test_streamable_http.py`. It also exercises stale pins, an inactive release, unauthorized and unsafe selectors, aliases, a symlink, an oversized file, and fixture immutability. A second check opened a fresh run through a disposable `validation_server.py` bootstrap, listed 18 tools, and matched the release, Asset mapping and inspection hashes using public MCP calls only.

Port 8876 was occupied and its `/mcp` route returned Not Found to read-only initialization. The prior authenticated build observation remains in `TASKS.md`. These checks used isolated loopback ports. The repository CI workflow already runs Ruff and full unittest discovery, including the new TCP test.
