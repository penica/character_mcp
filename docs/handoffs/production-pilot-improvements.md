# Production protected-edit pilot follow-up

[Issue #33](https://github.com/penica/character_mcp/issues/33) tracks the worker's handover from the first Daisy Master Body v1.2 Back 180° trial. The trial completed Qwen generation, alignment, protected apply, export, and independent pixel verification. The worker reported three surviving original hair pixels and a 100-pixel region inside permission that matched the generated background. Incoming donor coverage and off-mask preservation had passed. The owner saw overlays and the donor before apply, with the exact blend available only afterward.

## Evidence and scope

The worker's reported pilot build was `17161a4ed0defb1f3479192539fdd720df7f9c6c`. Compare the current deployed build and advertised schemas before implementing. The QC evidence directory is present in the local Daisy project share. The findings above come from the handover. The Phase 1 coder must independently read the evidence and record any drift before relying on it.

Read the applicable repository and Daisy instructions. Under the Master Body release root, use `QC/Head_Integration_v1.2/Back/Character_MCP_r01/` as the read-only evidence source. Review these worker-supplied names:

- Images: `Back_before.png`, `Back_after.png`, `Back_before_after.png`, `Body_before_after.png`, `Portrait_before_after.png`, `Purple_arc_enlarged.png`, `Qwen_raw.png`, `Aligned_donor.png`, `Permission.png`, `Exclusions.png`, `Opacity.png`, `Donor_feature.png`.
- Traces: `Mask_trace.json`, `Mask_trace_initial.json`, `Donor_trace.json`, `Review_request.json`, `Trial_review.json`, `Diagnostic_regions.json`.
- Verification: `Pixel_verification.json`, `Exclusion_verification.json`, `Export_readback.json`, `Generation_check.json`, `ComfyUI_receipt.json`, `Boundary_samples_and_findings.json`, `Backdrop_original_vs_trial.json`, `Backdrop_donor_vs_trial.json`.

Compare the worker's observations using the archived receipts and saved values. Keep project artwork, prompts, and private receipts outside the public repository. All development and acceptance writes use isolated fixture roots and preserve the existing ComfyUI installation. The next Daisy Back revision is a subsequent owner-directed trial.

## Phase 1 · Inspection and exact preview

1. **P0 · inspect_file. Ready now.** Extract the useful readback logic from `validation_server.py` and preserve `inspect_fixture_file` for current callers. Implement one read-only call on the authenticated project or job binding using the existing path and snapshot helpers. Verify an optional SHA-256 and return file type, byte count, PNG size and mode, alpha and ICC details. Support bounded JSON and Markdown reads, exact native RGB/RGBA or grayscale samples, native half-open crops with origin, full-image preview, nearest-neighbor magnification, and native MCP image blocks. Define content, sample, and decoded-size caps. Report oversize, wrong hash, forbidden path and unavailable binding separately. Acceptance covers project asset, job donor, mask, evidence JSON, active manifest, exact sample, and magnified crop.
2. **P0 · protected_edit exact proposed preview. Ready after the read-only evidence review.** Reuse one compositor for preview and apply. Add the proposed-output, overlay, difference and native review-box options. Return the original, overlay, exact uncommitted composite, comparison and requested detail artifacts within response limits. Bind the input hashes, compositing parameters, decoded-pixel digest and counts to the review. Revalidate under the existing apply contract. Reopen the result and count changed RGB pixels, off-mask changes, exclusion changes, and alpha changes. A changed input or composite requires a fresh review. Preserve existing callers and review semantics.
3. **P1 · Verify numeric schemas and evidence retrieval. Start with Phase 1.** Compare current deployed declarations with numeric values accepted by alignment, mask, preview and inspection calls. Correct only discrepancies reproduced in the supported client, retaining legacy inputs where already supported. Test native image content plus durable artifact paths and hashes. Use a single versioned decoded-pixel digest definition across preview, inspection, review and replay, with mode and dimensions included. Treat file SHA-256 as a separate field.

## Phase 2 · Coverage, donor preparation, and mask refinement

4. **P0 · Bidirectional feature coverage. Start after the exact-preview contract.** Retain incoming coverage. Accept source, donor, and deliberate-preservation masks in native target space. Report counts and half-open bounding boxes for incoming outside effective permission and over exclusions, outgoing outside permission and blocked by exclusions, absent and partial effective replacement, old-only silhouette, and deliberate preservation intersecting the proposed edit. Compute old-only as source minus deliberate preservation and donor. Publish an overlay and legend. Keep geometry, effective blending, and actual pixel changes separately visible. Default to reporting warnings. In strict mode, block apply on explicitly required coverage failures and bind those requirements to the review. A thin source extension missed by a smaller donor is the regression fixture.
5. **P0 · prepare_donor. Start after coverage regions and matte semantics are specified.** Support native RGB and RGBA targets, hand-authored masks and grayscale mattes, and the `preserve_base`, `solid_color`, `reference_plate`, and `explicit_patch` modes. Require explicit designation of external restoration regions for flat-color fill. Report unresolved underlying material when no clean plate or patch supports it. Keep donor alpha and matte application explicit, decontaminate mixed donor-background edges with documented inputs, and keep feathering within allowed areas. Return the aligned donor, effective alpha, restored/preserved/unresolved masks, comparisons, reproducible parameters and pins, and the exact downstream call fields. Verify exact flat background restoration, independent expected partial-alpha blends, protected features, and strict unresolved behavior.
6. **P1 · Mask refinement. Start after the Phase 2 permission and opacity conventions are locked.** Extend `build_edit_mask` with pinned prior definitions, add/subtract and group replacements, bounded morphology, inward feathering, local width overrides, manual opacity coverage, and a revision difference overlay. Specify operation order and enforce exclusions after geometry operations. Retain all earlier definitions. Verify an isolated geometry change and zero feather outside effective permission.

## Phase 3 · Verification and durable evidence

7. **P1 · Advanced review and alpha replay. Start after Phase 2 outputs are stable.** Extend `review_images` with ordered labeled panels, independent crops, side-by-side, grid, native details, overlay, absolute/amplified difference, change, permission/exclusion, alpha and background-deviation views, and selectable native MCP image output. Support named protections, expected dimensions/background/unchanged alpha, exact counts and per-violation boxes. Each artifact carries portable paths, file and applicable pixel digests, dimensions, mode, crop geometry and display scaling. Preserve base/result calls. Add `protected_composite_v1` using the shared compositor, pinned inputs, alpha and blend rules, profile handling, rounding, encoder and implementation version. Report input integrity, decoded equality, encoded equality, protected pixels and alpha independently. Keep the existing RGB recipe.
8. **P1 · Edit records and export bundles. Start after replay and artifact contracts are stable.** Choose a dedicated `record_edit` tool or equivalent integrated record at design review. Capture source and reference authorities, native crop and transforms, exact prompt and settings, executed graph and receipt, donor and mask history, coverage, review evidence and actual owner instruction, applied and independently verified candidate, visual findings and corrections, and export pins. Track drafted through superseded states with separate technical and artistic decisions. Produce JSON and controlled generated Markdown in authorized QC destinations using reviewed plan/write, configurable groups, stable retries, and independent inspect_file readback. Add bundle indexing and bounded multiple images to export; preserve its existing calls and protect unrelated project documents. A fresh coordinator must recover the next action from the record.

## Phase 4 · Discovery, lifecycle and deployed acceptance

9. **P1 · Production discovery. Start after inspection and record capabilities can be advertised truthfully.** Investigate the Asset MCP empty listing and rejected ID inputs without presuming the cause. Prefer an existing index or authorized Asset MCP resolution, with format mapping and a bounded authorized listing fallback where necessary. Expose active manifests, approved members and scopes, candidate batches/views/revisions, QC and job artifacts, and verified hashes. Extend context with actual inspection, review, replay, generation, documentation and record capabilities, binding paths, file types, limits, and job retention or an unavailable reason.
10. **P2 · Approval and publication integration. Start after production path discovery and export readback.** Verify the current job/project separation. Prefer authorized project-relative lifecycle calls on the exact exported bytes. If a staged route is required, specify byte-verified input and publication handoffs. Test a new candidate and carry-forward through review, explicit owner approval, manifest commit, archive readback, retries and recovery with separate disposable roots.
11. **P2 · Complete guides and deployed verification. Update each guide as its implementation lands.** After integration, run the continuous lifecycle via a fresh MCP validation binding. Every affected tool needs public input/output schemas, root bases, ID origins, defaults and limits, exact handoffs, error/retry behavior, image content, approval requirements, and a working example. Coordinate `get_context` and `get_tool_guide` edits with #28 and reuse the canonical workflow. Include a smaller replacement silhouette with contaminated donor background and protected pixels. Keep production art trials separate.

### Phase 4 approval and publication handoff

The live loopback service reported build `db9f24e49bdab389ed5fd51c83629175b1a4bbdc` through read-only MCP initialization. Its project binding has disjoint job and project roots, one configured revision root, and one candidate directory under that release. Both lifecycle tools reported job-relative defaults. The active release manifest declares a derivative outside its release directory. The new project route rejects that layout before writing because supersession would retire a file outside the selected release. Daisy and the live service and configuration were inspected read-only.

The operator enables `allow_project_lifecycle` in the project config and restricts endpoint access to authorized operators. Both lifecycle tools accept the exact bound `project_id` as an optional selector and preserve it in their write arguments. Project review uses the verified export path and byte pin directly. The sealed v1 review manifest records the selector and its selection ID binds it. Lifecycle writes share the export project lock and retain the existing review and release locks. Existing calls keep their endpoint root, including the validation service's project-relative default. The discovery contract remains `1.0`.

| Acceptance | Developer harness | Isolated public MCP tools over TCP | Deployed MCP |
| --- | --- | --- | --- |
| T17 | PASS | PASS. Exact exported copy, native overview, carry-forward, digest-bound owner evidence, active and archived readback. | NOT RUN |
| T18 | PASS | PASS. Stale plan and conflicting destination rejected, project lock contention, interruption after the manifest switch, identical retries after restart. | NOT RUN |
| T20 | PASS | PASS. Job-relative calls and unchanged tool inventory. Compared 2 default and 15 configured schemas against the starting commit. The two optional selectors are the only schema additions. | NOT RUN |

Use the [configured project example](../../skills/character-protected-edit/references/asset-lifecycle.md#review-and-publish-a-configured-project) for the MCP handoffs. To rerun the synthetic acceptance on the standard server with isolated TCP ports, run:

```bash
PYTHONPATH=tests .venv/bin/python -m unittest test_streamable_http.StreamableHTTPTest.test_project_lifecycle_t17_t18_t20 -v
```

The fixture creates separate job and project directories, exports a new candidate, carries forward one active member, and supplies synthetic owner evidence. It checks hashes independently, decodes the MCP review image, and injects a fixture-only I/O failure immediately after the active manifest replacement. The restarted server reconciles the original pinned write and verifies the archived bytes.

## Regression and delivery gates

Start every row at **NOT RUN**. Report separate developer-harness and deployed-MCP verdicts for each using PASS, FAIL, BLOCKED or NOT RUN. An expected blocker observed in a negative test is a pass. Use independent expected pixel values and pins. Simulate interruption, competing writes and environmental faults in the harness.

| Test | Objective result |
| --- | --- |
| T01 | Discover the production-style binding and actual capabilities. |
| T02 | Inspect exact project and job bytes, metadata and previews read-only. |
| T03 | Prove native crop offset, pixel identity, and nearest-neighbor enlargement. |
| T04 | Incoming feature entirely inside permission passes coverage. |
| T05 | Old extension missed by the donor appears in diagnostics and strict mode blocks apply. |
| T06 | Pinned mask revision alters only intended geometry. |
| T07 | Inward feather stays inside permission and out of exclusions. |
| T08 | Exact proposed and saved decoded-pixel digests and counts match; stale review fails. |
| T09 | Smaller donor removes the old silhouette where restoration is required. |
| T10 | Contaminated donor background is suppressed and approved flat color is restored exactly. |
| T11 | Blended partial-alpha fixture matches independent expectations without double feathering. |
| T12 | Zero protected/exclusion changes and preserved base alpha where required. |
| T13 | Alpha replay matches decoded pixels and reports encoding separately. |
| T14 | Three ordered labeled panels show the expected equivalent scale and native details. |
| T15 | Fresh session reopens a record and identifies the next action. |
| T16 | Exported bytes match independent destination readback. |
| T17 | Separate roots support review, owner-authorized publication, and archive readback. |
| T18 | Retries and interruptions preserve verified work and never overwrite conflicting bytes. |
| T19 | Different prop or wardrobe layout works without Daisy-specific geometry or names. |
| T20 | Existing calls and compatible schemas remain usable. |

Hand back the deployed build and contract versions, full inventory, changed files and schemas, tests and verdicts, a fresh fixture entry point, copyable MCP-only calls with exact response fields, rendered review evidence, and compatibility and remaining limitations. The independent coordinator must be able to inspect, prepare, preview, confirm, apply, verify, export, reopen, replay and continue to review through MCP alone.

## Mask refinement handoff

Phase 2 item 6 extends the existing `build_edit_mask` tool. Version 1 evidence remains a valid starting point and the legacy response remains available on existing calls. Version 2 evidence carries the complete resolved recipe and the pinned prior reference for a revision. The source pin must match at each revision. Outputs are full native size on disk. The PNGs are reopened and compared before the job directory becomes visible. The definition and difference overlay can be reopened by path and file SHA-256. The public guide specifies operation order, point and morphology limits, feather rounding, artifact fields, and MCP arguments. [Mask refinement contract and calls](../mcp-guides/build_edit_mask.md#revise-a-pinned-definition)

| Test | Developer harness | Isolated MCP | Deployed MCP | Evidence |
| --- | --- | --- | --- | --- |
| T06 | PASS | PASS | NOT RUN | Pinned version 1 → 2 → 2. First revision adds six pixels and removes six. Read back the original and revised artifacts by hash, verify the difference overlay colors and dimensions, and reject a stale pin without writing a job. A subsequent revision replaces geometry and dilates up to a retained hard exclusion. |
| T07 | PASS | PASS | NOT RUN | Check every native mask and opacity sample, including the exclusion, width override, explicit zero and nonzero opacity marks. Preview and apply white to the black fixture and verify that each saved RGB channel equals the expected single opacity weight. |
| T20 | PASS | PASS | NOT RUN | Existing arguments, whole-valued coordinates, inline permission preview and version 1 definition work. The server advertises the same tool inventory. |

Run the complete isolated fixture from the repository root with the following command. The harness provisions two disposable roots, starts `server.py` on a free loopback port, initializes a fresh Streamable HTTP session, lists tools, and exercises the build, revision, inspection and protected edit calls. For manual replay in a configured job, place a black 10×10 RGB PNG at `source.png` and use the two guide calls. The revision returns an inline native difference image and its durable `difference_path` and `difference_sha256`.

```bash
.venv/bin/python -m unittest discover -s tests -p test_streamable_http.py -k pinned_mask -v
```

The deployed column remains pending for a separate integration run. Coverage diagnostics, donor preparation, and the next artwork trial stay tracked separately under issue #33.
