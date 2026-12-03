# Phase 1 coordinate and evidence audit

This audit covers item 3 of the [pilot follow-up](production-pilot-improvements.md) for [issue #33](https://github.com/penica/character_mcp/issues/33). The pre-fix checkout was `d5a0c9e`. The worker reported deployed build `17161a4ed0defb1f3479192539fdd720df7f9c6c`. The current authenticated deployment build and declarations were unverified in this run.

## Observations over isolated Streamable HTTP

The Python MCP SDK 2.3.0 negotiated protocol `2025-11-25` with the loopback server. Pydantic was 2.14.4 and Pillow was 12.3.0. Codex CLI 0.173.0 app-server `mcpServerStatus/list` returned the same three input schemas as the SDK's `tools/list`, including `prefixItems` and fixed `minItems` and `maxItems`. That establishes the schemas exposed by the Codex client inventory. A separate local Responses request capture contained no `tools` field, so the model-facing schemas were unverified.

| Input | Published item type | Baseline result | Branch result |
| --- | --- | --- | --- |
| Landmark source and target pairs | `number` | Fractional coordinates succeeded. A quoted numeric component failed schema validation and succeeded at runtime. | Both working call forms are preserved. Numeric values remain the documented form. |
| Placement `crop_box`, `source_canvas_size`, `source_content_box` | `integer` | Integer tokens succeeded. Draft 2020-12 accepted `1.0` or `4.0` but the server rejected the relevant coordinate field. | Whole-valued numeric coordinates succeed. Fractional coordinates still fail. |
| Mask polygon and stroke points | `integer` | Integer polygon and stroke geometry succeeded. A whole-valued decimal point passed schema validation and failed at runtime. | Whole-valued numeric coordinates succeed. Fractions, strings and booleans fail. |
| Mask `width_px` and `opacity` | `integer` | Decimal tokens such as `1.0` and `128.0` passed schema validation and failed at runtime. | The schema descriptions specify the strict integer token convention. Existing tests explicitly require the strict width behavior. |
| Review `crop_boxes` | `integer` | An integer crop succeeded. The SDK and Codex app-server `mcpServer/tool/call` both returned `isError: true` for `[[1.0,1,3,3]]`. | Both clients return `isError: false`, text and an `image/png` block for that crop. A quoted crop coordinate still fails. |
| Validation `inspect_fixture_file.pixels` | `integer` | The validation fixture accepted integer, whole-valued decimal and quoted integer samples, and rejected a fractional sample. | Existing coercion is preserved. |

The opt-in ordinary binding listed `get_context`, `get_tool_guide`, `protected_edit`, `align_reference`, `review_images`, `build_edit_mask`, `artifact_source_packet`, `artifact_stage_packet`, `artifact_verify_replay`, `prepare_candidates`, `prepare_approval_set` and `publish_approved_set`. Review's `outputSchema` and structured evidence now include encoded PNG SHA-256 at `artifacts.comparison.sha256` and `artifacts.crops[].sha256`. The saved JSON matches `structuredContent`, and its own file hash is available through fixture inspection. The inline image remains the comparison preview.

## Reproduce review evidence through MCP

Start `validation_server.py --storage-root <empty-isolated-directory> --port 18879` with the repository's virtual environment. Initialize at `http://127.0.0.1:18879/character-validation/mcp`, list tools and call `open_validation_run` with `{}`. Initialize at its returned `endpoint` and call `get_fixture_manifest` with `{}`. Substitute the returned `rgba_base.path` for `<base>` in this `review_images` call.

```json
{"base_path":"<base>","result_path":"<base>","crop_boxes":[[1.0,1,3,3]]}
```

Open a fresh session on the same run endpoint. Call `inspect_fixture_file` with the comparison and crop paths in turn, using their job-relative values.

```json
{"root":"job","path":"<artifacts.crops[0].path>","pixels":[[0,0]]}
```

Compare each inspection's `sha256` to the corresponding returned artifact pin. Retrieve `artifacts.evidence_path` through the same call with `pixels` omitted and compare its `json` with the review response. The fixture returned native PNG image blocks on reopening both sheets. The regression test also checks an independent RGB sample at the top left of each 2 × 2 crop panel to catch origin and edge errors.

## Pilot archive cross-check

Opened the listed QC files read-only. The archived before and after details are 384 × 384 crops, with full-canvas origin `[320,0]` recorded in the review request. Applying that offset to the 1024 × 1536 masks gave 53,395 changed pixels, zero outside permission and zero over exclusions. The 100-pixel backdrop rectangle changed from the original, exactly matched the aligned donor and was wholly permitted. The boundary samples include unchanged evidence at the reported purple arc with zero permission at those sampled pixels. The crop and mask extents matter when reproducing these counts.

## Acceptance and remaining work

The isolated developer harness passed tool inventory, supported numeric geometry, legacy cases, native inline PNG and artifact reopening. Ruff passed. The full suite ran 154 tests with 153 passing and one opt-in Skills SDK test skipped. The existing CI workflow runs Ruff and unittest discovery, so it will pick up the distinct regression test file. These checks cover parts of T01, T02, T03 and T20. Full developer and deployed matrix rows remain NOT RUN. The cross-tool versioned decoded-pixel digest remains open for integration with preview, inspection and replay. Existing inspection's `image.pixel_sha256` hashes raw decoded bytes and does not include mode or dimensions. The two added review hashes pin encoded files. Exact proposed preview and production-bound inspection are separate Phase 1 work.
