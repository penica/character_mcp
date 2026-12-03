# Back 180° r02 tooling follow-up

[Issue #45](https://github.com/penica/character_mcp/issues/45). Production evidence is read-only. Implementation, fault injection, and write acceptance use disposable fixtures. Production deployment, operator configuration and Daisy artwork require separate authorization.

## Evidence

The worker handover covers build e0a5394cdc6856e6f0bcf45c57465eb2d633c779, contract 1.0, daisy/master-body and 19 tools. The private evidence is in the Master Body release under `QC/Head_Integration_v1.2/Back/Character_MCP_r02/`. Read `Edit_Record_v003.json` and the linked source, preview, donor, trace, replay, and export evidence. The coordinator verified that the record matches pin `1ef925f09a4c640edd6755c354352fb42fd6fde16c3c193932e90b7db68f93bd` and the saved candidate matches pin `68092683d3b219d5c3e237d9bad94cf6cd83e4638cb1c617316ac1574d807b89`. The base and candidate have an sRGB chunk with rendering intent 0. The historical aligned donor has no sRGB chunk. All three lack ICC, gAMA, and cHRM. This explains the donor compatibility rejection. The worker reported 44,496 RGB changes in 53,788 permitted pixels, no off-mask, excluded or alpha changes, 3,176 restored exterior and 687 intentionally partially replaced pixels. Keep production art, working data and private trace copies out of GitHub.

## Implementation and gates

1. **P0 PNG metadata and color reconciliation, ready.** Extract bounded PNG chunk inspection so inspect_file reports IHDR type/bit depth, ICC size and hash, sRGB intent, gAMA/cHRM and alpha representation. Add a read-only compare and explicit job-only normalize operation using pinned bytes. Support verified metadata-only changes for compatible encodings, require explicit interpretation for untagged input, and support real ICC conversion of supported RGB profiles with ImageCms while preserving alpha and dimensions. Reject contradictory or unsupported profiles with reasons. Distinguish relabel and conversion and report independent encoded/pixel pins and change metrics. Verify missing sRGB, gamma, chromaticity and ICC mismatches, unchanged relabel samples, real profile transform, unsupported inputs, and prepare_donor interoperability.
2. **P1 Native region analysis, ready.** Reuse bounded pinned PNG decoding, native coordinates and exact comparison primitives. Add rectangular and optional mask analysis with a second aligned image. Report exact/tolerance counts, channel ranges and means, dominant colors, alpha, mismatch count/maximum/box and bounded representative samples. Optional components and diagnostic PNG use bounded job artifacts for large evidence. Verify against independent RGB/RGBA/grayscale fixtures with a single changed pixel, large flat region, partial alpha and many isolated pixels.
3. **P1 Protected receipts and recovery, ready.** Extend the existing compositor and preview digest with optional pinned review and separate apply receipts, exact normalized inputs and portable evidence pins, warning and coverage records, approval attestation and scope, and deployed build/contract. Add durable apply identity with exclusive reservation, conflict detection, interruption recovery and identical retries without duplicate output. Old calls remain supported and retain their contracts. Reuse shared atomic-write patterns, never infer approval. Test stale pins, wrong key, lost response, concurrent retries and prior calls. Record ingestion joins task 6.
4. **P0 Assisted native feature selection, after region/geometry contract is specified.** Reuse pin/snapshot, mask painting and morphology. Require a separate hand-picked native ROI with hard exclusions. Add exact RGB/RGBA, ranges, color distance, aligned difference, alpha thresholds and seeded components, inversion/composition and manual marks, small-region removal, optional holes, erosion/dilation/inward feather. Persist base selection and ordered refinements. Clamp output to ROI minus exclusions after every expanding operation. Return native binary mask, optional matte, overlay, count, half-open box, pins, and exact prepare_donor/protected_edit handoff. Test independent hair, openings, embroidery, alpha, disjoint components and protected patches.
5. **P0 Independent coverage, after selection fields stabilize.** Extend existing feature coverage and exact proposed composite. Keep inspection region, independently observed outgoing/incoming geometry, final permission, exclusions, preservation, restoration and compositor weight separately pinned. Report verified clipping, unresolved feature, exclusion overlap and background drift, plus explicitly labeled suspected remnants with bounded native crops and boxes. A zero includes the exact geometry and scope. Test missing strands outside permission and heuristic-only warnings.
6. **P1 Evidence collection, after receipt pins stabilize.** Extend record_edit to consume review/apply receipt refs and export_job_results evidence bundles to traverse an allowlisted, bounded, typed provenance graph. A read-only plan pins deterministically grouped sources, masks, donor, preview/apply, verification/replay and versioned records. Reuse immutable index, generated Markdown, authorization, readback and recovery. Reject missing or stale references, cycles and destination conflicts safely. Provide a proposed QC-root grouping config, with no production config writes.
7. **P1 Effective policies, independent once schema fields are agreed.** Extend get_context and existing capabilities. Expose actual filename policy, project lifecycle flags, authorized release roots, exact public derivative grants in authorized scope, evidence bundles, Markdown, mapping availability, workflow and file limits and deterministic inventory/schema fingerprint. Show explicit enablement and restrictions. Exclude credentials/host paths. Test production-style and fixture bindings.
8. **P1 Coordinate interoperability, ready for investigation.** Compare SDK tools/list JSON with Codex client-rendered schemas for all named surfaces. Preserve number tuples with exact integer ranges, half-open boxes and fractional pixel-center landmarks. Accept compatible prior inputs. Where a client misrenders tuples, use a proven compatible declaration or document the client limitation, with actual captures and integer TCP regression.
9. **P2 Diagnostic panels, after region and coverage contracts.** Extend review_images with labeled ordered native crops, adjustable opacity and difference gain, magnification, optional grid/rulers, generated crops from verified defect boxes, bounded configurable sheets and native image return. Reuse existing panels, overlays and exact checks. Verify canvas scale, coordinates and all artifact pins.
10. **P2 Oversized inspection, coordinate with task 1.** Add separate encoded-hash-only and bounded header modes to inspect_file. Separate decoded samples/preview and keep existing defaults. Test a valid oversized PNG with no decoded path, hash mismatch, malformed header, and actionable size notices.
11. **Integrated docs and deployed synthetic acceptance, after tool integration.** Add pinned synthetic head, neck/clothing, incoming and outgoing strands, openings, partially transparent donor, conflicting declaration, flat background, and an independent output oracle. Run all 20 handover steps from a fresh HTTPS MCP validation binding, pause for actual coordinator approval before apply, and include complete plan/write examples and artifact paths/hashes. Verify untouched release and unrelated files. Record separate developer and deployed verdicts plus limits. No production rollout until coordinator accepts; request separate owner authorization for deployment.

Preserve default tool calls, previous receipts and release authority. For each task record tool schemas, root bases, copyable examples, errors, write scope and retries. Run Ruff, both SDK suites and TCP transport checks before integration. Test generation separately from deterministic pixels if used.

The [color and bounded PNG handoff](daisy-back-r02-color.md) records the shared
pin and decoder contracts for gates 1, 2, and 10.
## Gate 2 implementation handoff

The [analysis guide](../mcp-guides/analyze_image_region.md) documents the
job-root contract, example request, native units, limits, and diagnostic
readback. `get_context` advertises availability and limits and
`get_tool_guide` serves the request example. The server exposes the typed input
and output schemas through `tools/list`.

`native_image.py` shares PNG bounds and native modes with file inspection and
opens job PNGs through the existing pinned snapshot reader in `artifact_io.py`.
`analyze_native_region` in `image_region_analysis.py` runs on decoded images and
returns metrics and a crop-sized threshold bitmap independently of MCP or disk
writes. Comparisons use same-mode stored samples, including 16-bit grayscale
and RGB under zero alpha. To reuse it for later selection work, supply the
independently pinned region and masks and use the explicit full-canvas box.
Component truncation only bounds the returned component list. The total
mismatch count, box and diagnostic cover all selected pixels.

Optional mismatch images use the existing sealed packet writer with verification
after publication. The packet identity binds the analysis report and exact PNG
bytes. Both its file and decoded-pixel pins are returned. This gate keeps feature
selection in gate 4 and deployed synthetic HTTPS acceptance in gate 11.

Ruff and both SDK suites passed locally. Each SDK ran 184 tests with one
SDK-specific skip. The fixture tests covered RGB, RGBA and 16-bit grayscale,
flat regions, partial alpha, masked and thresholded differences, isolated
components, invalid inputs and verified diagnostic retries. A raw HTTP
initialize and tools/list check matched the two default and fourteen edit-root
tools. Port 8876 already had a listener, so the TCP checks used disposable
loopback ports. Hosted CI already runs unittest discovery and will pick up the
new TCP tests when the branch is reviewed.

## Gate 3 receipts and gate 6 handoff

The [protected_edit guide](../mcp-guides/protected_edit.md#pinned-review-and-durable-apply) has fixture calls. Receipt documents use canonical UTF-8 JSON with sorted keys, compact separators and no trailing newline. All references use exact, case-sensitive job-root-relative paths and SHA-256 of the encoded file. The result fields `review_receipt` and `apply_receipt` each contain exactly `path` and `sha256`.

- Review receipt kind `protected-edit-review`, version `1`, path base `job_root`. The document lives at `artifact-packets/protected-edit-review/<apply_key>/review.json`. It includes `apply_key`, `review_id`, `review_contract_version`, `pixel_digest_version`, `proposed_pixel_sha256`, `counts`, `coverage` (donor and independent feature reports or null), `warnings` (advisory donor and feature warnings and failed required-clear conditions), `overlay_legends`, and `build` (`server_version` and MCP `contract_version`). `edit_arguments` contains the role-to-path map, normalized color or null, donor blend, threshold and sorted unique required-clear conditions. `presentation` records the effective preview settings. `inputs` and `preview_artifacts` contain the exact external edges defined below.
- Apply receipt kind `protected-edit-apply`, version `1`, path base `job_root`. It lives at `artifact-packets/protected-edit-apply/<identity>/apply.json` beside `result.png`. It contains `apply_key`, `intent_sha256`, exact `review_receipt` and `candidate` pins, `owner_approval`, `build`, and technical `verification` flags plus the tool `result` with counts and decoded-pixel hash. The receipt omits its own pin from `result` to avoid a self-reference. The owner attests to scope `reviewed_protected_edit` and the encoded review receipt SHA-256, with a nonblank evidence string. The build identifier is the same operator-supplied value as `get_context.server_version`, or `unversioned` by default. Review and apply record their builds independently.

Gate 6 should accept explicit receipt refs and verify the apply-to-review join using the exact path and SHA-256 plus matching apply key and review ID. Also check the approved review pin, the proposed/output pixel-digest match and the candidate pin's agreement with the apply result. Use these exact typed evidence roles. Preserve roles separately if two edges point to the same pinned file.

| Evidence role | Exact source | Type |
| --- | --- | --- |
| `review_receipt` | Explicit pin, also required at apply receipt `review_receipt` | v1 review JSON |
| `apply_receipt` | Explicit pin | v1 apply JSON |
| `candidate` | Apply receipt `candidate` | PNG |
| `base`, `mask`, `exclusions`, `donor`, `opacity`, `donor_feature`, `source_feature`, `preserve_feature`, `restoration`, `inspection_roi` | Review receipt `inputs.<role>` | PNG |
| `original`, `proposed`, `comparison`, `overlay`, `difference`, `coverage_overlay` | Review receipt `preview_artifacts.<role>` | PNG |
| `detail-N-original`, `detail-N-proposed`, N in 1–4 | Review receipt `preview_artifacts.<role>` | PNG with half-open native box |
| `coverage-<finding>-mask`, `coverage-<finding>-proposed` | Review receipt `preview_artifacts.<role>`. The finding is one of `incoming_clipping`, `incoming_exclusion_overlap`, `outgoing_exclusion_overlap`, `unresolved_outgoing`, `unchanged_outgoing_samples`, `background_drift`, `color_remnants`. | PNG with half-open native box bounded to 256 pixels per edge |
| `compositor_weight` | Review receipt `preview_artifacts.compositor_weight`, with mode, geometry and pixel pin joined to the preview and coverage report | Full-canvas 16-bit grayscale PNG |

Both `base` and `mask` are required. `original`, `proposed`, and `comparison` are required for v1 review receipts. Other edges exist only when produced or supplied. Each preview edge also carries mode, size and decoded-pixel SHA-256, with scale or box where applicable. Gate 6 traverses these allowlisted fields, verifies encoded SHA-256 from a bounded snapshot at each edge, and treats approval text, paths embedded elsewhere in the documents, internal seals and reservation journals as terminal data. Receipt JSON reads are bounded at 128 KiB and saved preview/candidate pin reads at 40 MiB. Legacy record ingestion remains available for historical callers. Automatic collection sends the inspection ROI and compositor weight to `masks` and the preview crops to `protected`.

The apply identity hashes the canonical JSON object with `kind: "protected-edit-apply"` and `apply_key`. The exclusive durable intent lives under `artifact-packets/protected-edit-intent/<identity>/intent.json` and binds receipt and review ID, normalized edit arguments and exact attestation. The verified and fsynced candidate and apply receipt become visible together at the atomic directory rename. A retry of a pre-commit interruption rebuilds from the same pins and clears abandoned staging for that identity. Once committed, the apply packet is sufficient to replay the original result. Preserve the job root as the authority for transaction state. The implementation uses the repository's `artifact_io.py` packet publisher and shared compositor/readback checks in `protected_edit.py`.

## Integrated regression and coordinate evidence

The first integration passed Ruff and both SDK regression suites. Each suite
ran 191 tests with one SDK-specific skip. This includes loopback Streamable
HTTP and disposable filesystem tests. HTTPS acceptance remains pending.

Codex CLI 0.173.0's app-server discovery returned the same input schemas as
Python SDK `tools/list` for `inspect_file`, `build_edit_mask`,
`protected_edit`, `review_images`, and `align_reference` on a disposable
project-bound connection. The schemas use numeric `prefixItems` for native
tuples. Crop boxes use four integers with exclusive right and bottom edges.
Mask points and inspection samples use two native integer coordinates.
Landmarks use two numbers and permit fractional pixel centers. Codex direct
MCP calls accepted both `[1, 1, 3, 3]` and `[1.0, 1, 3, 3]` for a native review
crop and returned PNG image content in both cases. This verifies app-server
discovery and tool calls. The model request capture below explains the
reported `Array<string>` display and verifies the compatible schema.


### Gate 8 model request capture

A local Responses mock captured Codex CLI 0.173.0's actual outgoing request
before and after the schema change. Both Character MCP and the Responses mock
listened on loopback. The server used a disposable project binding and synthetic
PNGs. Codex used an empty profile, a custom Responses provider pointing at the
mock, a dummy provider key, and the required loopback MCP server. The mock
recorded POST bodies and returned a minimal completed SSE response. The
`gpt-5.4` model selector used Codex's fallback metadata and emitted the
`mcp__coordinate_audit` namespace in `tools`. The `gpt-6.2-sol` selector still
omitted that namespace from the first request with the incremental tool flags
disabled. That selector's model-facing Character MCP schema remains unverified.

The array branch of `inspect_file.crop` in the Responses request changed from

```json
{"type":"array","items":{"type":"string"},"minItems":4}
```

to

```json
{"type":"array","description":"Exactly four native integers [left, top, right, bottom].","items":{"type":"integer"},"minItems":4}
```

The same capture showed integer items for inspection samples, mask polygon and
stroke points (including opacity and feather marks), protected-edit review
boxes, review crops and expected size, and alignment placement geometry. Both
landmark pairs advertised number items. Codex still dropped `maxItems` in the
model request. The declarations describe the exact lengths, and SDK discovery
retains equal `minItems` and `maxItems`. This capture verifies the CLI's request
payload. Hosted model behavior and the UI's literal type label remain unverified.

After the fix, full input schemas for the five tools matched between SDK
`tools/list` and Codex app-server `mcpServerStatus/list`. Loopback SDK and Codex
`mcpServer/tool/call` checks exercised every named tool. Native inputs accepted
integers and whole-valued decimals, rejected fractional coordinates, and
rejected both too-short and too-long arrays. Fractional landmarks still worked.
Runtime tuple validators and half-open box behavior are preserved. No production
endpoint was contacted. Disposable HTTPS acceptance remains part of gate 11.

## Disposable hosting and production rollback boundaries

The existing validation service has its own fixed bootstrap and run routes,
its own persisted run store, and a loopback listener. Preserve all three so
previous review links continue to resolve. Host the new fixture with a separate
loopback instance, store and HTTPS route under the same restricted virtual host.
Configure the bootstrap to return the new run route itself so no client-side
URL rewrite is required. Validate the proxy configuration before reloading,
then reopen an old validation run and the new bootstrap over HTTPS. Record the
prior and staged service commands and the exact route to remove if staging must
be rolled back. Production requests must still resolve to the original build.

A later production rollout needs explicit owner authorization after
independent acceptance. Stage the reviewed commit and dependency set alongside
the active release. Before changing the service pointer, save the current
service override, configuration hash, and exact old release path. Probe the
staged build with production-style synthetic configuration on loopback.
After an authorized switch, verify build, contract, inventory fingerprint,
binding, effective policies, read-only inspections and the ComfyUI integration.
If any mandatory probe fails, restore the saved service pointer and override,
restart the production unit, and verify the prior build, fingerprint and
read-only binding again. Report validation and production results separately.

The r02 validation ingress is staged for `/character-r02-validation/mcp` and
`/character-r02-validation/runs/<48 lowercase hex digits>/mcp`, using a separate
`127.0.0.1:8877` upstream. An isolated nginx syntax test passed for the exact
route and upstream. The active MCP virtual host inherits loopback and private
network allow rules followed by `deny all`. Add the validation location
without local access rules so it inherits that boundary. Keep access logging
disabled for capability URLs and leave both existing MCP route blocks intact.

## Gate 11 operator configuration

The [MCP-only runbook](../mcp-guides/r02_validation.md) covers the sealed
preview, owner decision, and exact continuation. It is also available
through guide discovery on the r02 run endpoint.

For an authorized disposable host, use an unused loopback port and a fresh,
operator-controlled store. The following command illustrates the values.
Substitute the approved public origin, staging storage path and exact build.

```bash
.venv/bin/python validation_server.py \
  --storage-root /path/to/isolated-r02-validation \
  --port 8877 \
  --public-origin https://validation.example.test \
  --route-prefix /character-r02-validation \
  --fixture-mode r02 \
  --server-version <reviewed-build>
```

Record the loopback command and storage path in the operator handoff. On the
restricted virtual host, forward both `/character-r02-validation/mcp` and
`/character-r02-validation/runs/<run_id>/mcp` to that listener, preserving
the request path, host and Streamable HTTP semantics. The bootstrap advertises
the configured HTTPS origin and prefix. Validate the staged proxy configuration
before any reload. Check the original bootstrap and a saved original run,
the new bootstrap and a new r02 run, and the original production build through
read-only MCP discovery. Roll back by withdrawing the two r02 routes and
stopping its listener. Retain the r02 store for review or an authorized retry.

The repository supplies configuration options and a local regression harness.
Installing the HTTPS route and running deployed acceptance are subsequent
operator actions. Use an integrated build that includes gate 9 diagnostic
packets. The runbook gives the exact gate 5 coverage arguments and the gate 9
boundary call. See the [acceptance matrix](daisy-back-r02-acceptance-matrix.md)
for developer results and deployed status.
