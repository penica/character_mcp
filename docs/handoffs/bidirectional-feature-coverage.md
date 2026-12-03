# Bidirectional feature coverage handoff

Coverage originated in `9ba3117` on exact-preview commit `36e317e` and is integrated on top of Phase 1 commit `a27011e` on `feat/33-pilot-integration`. Coverage uses a version 1 report inside that review contract. Existing requests keep the original review identity and incoming summary. This completes local implementation and verification for Phase 2 item 4 of [issue #33](https://github.com/penica/character_mcp/issues/33).

## Reproduce the synthetic run

From the repository root, run:

```sh
.venv/bin/python -m unittest discover -s tests -p test_streamable_http.py -k bidirectional -v
```

The test builds a disposable 10×3 job and starts the CLI server on a fresh loopback port. It initializes a Streamable HTTP client, checks `tools/list`, and calls the real `protected_edit` tool. All masks are L PNGs. The old feature occupies columns 1–8 on row 1 and the donor feature occupies columns 1–3. The known partial blend at column 2 is RGBA `[110,120,130,77]`. At column 3 the positive product of the two weights rounds to the original RGBA sample. At column 4 an old-only pixel changes to the donor background. The overlay marks that pixel pink and exposes the outgoing exclusion and permission gaps at columns 5 and 6.

After loading the fixture files named in the test into an isolated job root, use this `protected_edit` preview call:

```json
{
  "stage": "preview",
  "base_path": "base.png",
  "mask_path": "permission.png",
  "exclusions_path": "excluded.png",
  "donor_path": "donor.png",
  "donor_blend": "alpha",
  "opacity_path": "opacity.png",
  "donor_feature_path": "feature.png",
  "source_feature_path": "source.png",
  "preserve_feature_path": "preserve.png",
  "required_clear": ["old_only"],
  "include_proposed": true
}
```

Read `structuredContent.feature_coverage.regions.old_only` as `{"pixels":4,"bbox":[4,1,8,2]}` and `feature_coverage.failures` as `["old_only"]`. In `artifacts` find the rows with roles `coverage_overlay` and `proposed`. Display each PNG from its `content_index` and display `coverage_overlay_legend` alongside them. The full-resolution files have job-relative `path`, file `sha256`, and `pixel_sha256`.

Repeating the request with `stage: "apply"`, `review_id` set to the preview's exact value, and `confirmed: true` exercises the expected strict error on this fixture. For the passing fixture path, preview with `required_clear: ["incoming_outside_effective_permission","incoming_over_exclusions"]`. After reviewing that preview, repeat those arguments with `stage: "apply"`, its new `review_id`, and `confirmed: true`. The output has `counts.changed_rgb_pixels: 3`, zero protected, exclusion and alpha changes, and matching `output_pixel_sha256` and `proposed_pixel_sha256`. Read back `output_path` and compare the file hash with `output_sha256`.

## Verification

| Gate | Developer harness and local TCP MCP | Deployed MCP |
| --- | --- | --- |
| T04 | PASS. Both incoming violation regions are empty with the explicit smaller donor mask, and the incoming-only strict apply succeeds. | NOT RUN |
| T05 | PASS. The old-only extension has the expected count and box. Strict apply returns the named failure without saving a candidate. Changing requirements or either review mask invalidates confirmation. | NOT RUN |
| T12 | PASS. Independent RGBA readback matches the entire expected canvas, including base alpha and every excluded and off-mask pixel. | NOT RUN |
| T20 | PASS. Legacy preview and apply, default threshold, incoming fields, inline overlay, and exact compositing are exercised over the same MCP session. | NOT RUN |

The original coverage branch ran 153 tests with one Skills SDK skip. The integrated suite also exercises Phase 1 numeric coordinate validation, bound inspection, shared preview/apply and saved review PNG digests, and canonical guide discovery. CI already runs this module. Port 8876 was occupied, so the standalone CLI smoke check used 18876 and the suite used disposable loopback ports. Deployed MCP acceptance remains NOT RUN.

## Donor preparation and downstream integration

Use the committed `feat/33-pilot-integration` coverage change as the integration base. If a branch already contains `9ba3117` or is based on the earlier coordinate work, bring its branch-specific changes onto the combined base and resolve overlaps against this contract. The original source commit is recorded for provenance and its patch is already incorporated here.

- Donor preparation can reuse `feature_coverage.measure_coverage` and its native binary region masks. Use `old_only` as diagnostic geometry for restoration review. Restoration material, grayscale matte semantics, and preparation artifacts are owned by the donor preparation task. Preserve job-relative paths and the separate geometry, permission, opacity and blend inputs.
- Mask refinement should preserve the distinction between binary permission and grayscale opacity, including effective permission after exclusions. Diagnostic review, alpha replay, and evidence consumers should use `character-mcp-pixels-v1` for newly saved preview, coverage overlay, composite and review PNGs. Legacy fixture inspection and RGB replay retain their existing raw-pixel checks.
- Downstream MCP acceptance should exercise the coverage helper through `protected_edit`, including a valid reviewed strict call that fails before writing a candidate, and verify that the legacy incoming report and default threshold of 16 still work. Keep client approval observations distinct from server results.

The [tool guide](../mcp-guides/protected_edit.md#bidirectional-feature-coverage) defines the stable region names, weights, strict inputs and response fields. The repository-owned `feature_coverage.measure_coverage` returns the report and native binary masks keyed by those same names for later use. The tool exposes summaries and the overlay over MCP. The subsequent preparation task still owns restoration material, matte processing, and preparation artifacts.

## Codex workflow discovery

`get_context` reads the configured binding and tool inventory. `get_tool_guide` reads bounded packaged Markdown. Both advertise `readOnlyHint: true` through MCP, and the guide selector and protected-edit confirmation checks still apply.

A fresh authenticated Codex CLI session followed the server-hosted workflow
through a native PNG preview and paused for explicit owner approval.
The default noninteractive policy accepted the discovery calls and rejected
the fixture manifest call. The disposable acceptance run allowed the fixture
calls through a server-specific client setting. See the
[MCP-only Codex acceptance runbook](../mcp-guides/codex-discovery-validation.md)
for the isolated configuration and observed evidence.
