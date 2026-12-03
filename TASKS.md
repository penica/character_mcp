# Tasks

Use this file for task status and handoff. Link GitHub issues for detailed discussion and acceptance criteria.

## Status Markers

| Marker | Meaning and notes |
| --- | --- |
| `[]` | Work has not started. |
| `[o]` | Work has started and is still in progress. Add bullets for work done, verification, blockers, and the next step as they become known. |
| `[x]` | Work is complete. Keep progress bullets and append finishing notes with the result, verification, and lessons learned. |
| `[n]` | The task was later found to be inapplicable. Record why and keep any useful progress notes. |

## Planned Codex integration

- `[x]` P1: Serve canonical workflow guidance through Character MCP. [Issue #28](https://github.com/penica/character_mcp/issues/28)
  - Ready to code first. Add concise MCP initialization instructions to direct relevant requests to get_context. Return a callable workflow entry from context and extend get_tool_guide to serve the canonical character-protected-edit SKILL.md and its named references on demand. Preserve existing guide selectors and tool contracts, enforce a fixed catalog, and expose no host paths. Verify over Streamable HTTP that instructions arrive, the returned call works, canonical content matches, and unknown references are rejected.
  - Implemented initialize instructions and exact calls under `guides` and `guide_calls`. Use `character-protected-edit` for the canonical workflow and `character-protected-edit/references/<name>.md` for its allowlisted references. The existing guide tool serves one bounded packaged file per call.
  - Verified real Streamable HTTP on released MCP SDK 2.3.0 and upstream pin `77001c96f9507be0f4d009b83210a384a5e08bda`. Both runs passed 151 tests with one SDK-specific skip, including exact canonical Markdown and rejection of unknown and traversal selectors. A separate TCP comparison against `d5a0c9e` matched all input and output schemas for the two default and 15 fully configured tools on both SDKs. The pin also preserved those 15 schemas with `--serve-skills`. Ruff and Git whitespace checks passed.
  - Finishing notes: The coordinator verified MCP-only guide discovery on public HTTPS validation build `a5faabc` with a fresh authenticated Codex CLI 0.173.0 session. With user configuration ignored, only the validation endpoint configured, and no per-tool approval overrides, Codex called `get_context` and fetched the canonical workflow with `get_tool_guide`. GitHub issue #28 is closed as completed. Broader preview and owner-approval acceptance remains tracked in issue #29.
- `[x]` P1: Verify fresh Codex discovery with only the MCP connection. [Issue #29](https://github.com/penica/character_mcp/issues/29)
  - Start after the guidance change is available on an isolated validation endpoint. With a fresh authenticated Codex session, no Character MCP plugin or installed skill, and a plain-language protected edit request, verify context discovery, guide loading, fixture tool handoffs, rendered preview, and pause for explicit owner approval. Record client version and observed call sequence. Add a repeatable harness or runbook where useful; write harness code only for gaps in existing tests.
  - Observed that the default noninteractive client called context and guide tools but rejected the fixture manifest request. Retested with a tool approval override scoped to the disposable server and disabled project instructions after detecting inherited repository guidance in a preliminary run.
  - Finishing notes: Fresh authenticated Codex CLI 0.173.0 discovered the guides and resolved fixture inputs over synthetic HTTPS. The native PNGs matched their pins, the proposal matched the fixture oracle, and the turn ended at the exact review ID awaiting explicit owner approval. Ruff and the 209-test suite passed with one skip. [Runbook and redacted evidence](docs/mcp-guides/codex-discovery-validation.md#observed-acceptance-for-issue-29)
  - Lesson learned: Verify the native image blocks and the final approval pause separately from Codex's tool permission settings.
- `[x]` P2: Package the production Codex plugin for Git-backed distribution. [Issue #30](https://github.com/penica/character_mcp/issues/30)
  - Start after the MCP-only acceptance test passes. Publish a Git-backed marketplace entry for the existing plugin and package the canonical skill with the authenticated production HTTPS connection. Preserve local development support, keep credentials outside the package, and document install, upgrade, and invocation. Verify clean installation, authentication, get_context, skill invocation, and update in a fresh Codex profile.
  - Finishing notes: Verified clean install, upgrade, namespaced skill invocation, native production context over the authorized network, and loopback mode on Codex CLI 0.173.0. The coordinator also installed from GitHub in a fresh profile and verified the marketplace update command. [Setup and acceptance evidence](docs/mcp-guides/codex-git-marketplace.md)
  - Lesson learned: Verify marketplace fetching and MCP discovery separately so a successful Git installation cannot mask a connection problem.
- `[x]` P3: Evaluate an interactive Character MCP owner-review app. [Issue #31](https://github.com/penica/character_mcp/issues/31)
  - Begin discovery after the plugin works for intended reviewers. Confirm MCP App UI support on the target client and a concrete gap with chat-based review. Code a prototype only after both checks pass. Use synthetic data to validate a native-scale before/after slider, mask toggle, and approval tied to the exact reviewed digest using existing authorization. Keep the existing image response usable for clients without the UI.
  - Evaluated the #29 and #30 client evidence, OpenAI and MCP Apps documentation, and public Desktop render reports. Codex Desktop and ChatGPT can render widgets. The intended Character MCP review host has yet to be verified. Codex CLI 0.173.0 carried the native PNG fallback and paused for explicit approval.
  - Finishing notes: Deferred the prototype. Boundary inspection required a separate pinned crop and local viewer in the CLI acceptance, but no owner review established that this materially hindered a decision. Reopen the prototype decision after an intended reviewer host renders a disposable example and an owner identifies the review decision the UI would improve. [Verdict, limits, and verification](docs/handoffs/owner-review-app-evaluation.md)

## Production protected-edit pilot follow-up

[Issue #33](https://github.com/penica/character_mcp/issues/33) · [Plan and T01–T20 acceptance matrix](docs/handoffs/production-pilot-improvements.md).

- `[x]` P0 · Add production-style read-only inspection.
  - Scope and acceptance: [Phase 1 inspection](docs/handoffs/production-pilot-improvements.md#phase-1--inspection-and-exact-preview), T02, T03 and applicable T20.
  - Reviewed the private pilot archive read-only. Native crop comparisons agree with the archived changed-RGB, permission and exclusion counts. Three reported unchanged boundary samples had zero permission and opacity. All 100 pixels in the recorded backdrop box were permitted, differed from the original, and equaled the aligned donor. The raw PNG matched both generation records and the full candidate matched the archived export pin.
  - Live read-only MCP initialization and listing reported build `db9f24e49bdab389ed5fd51c83629175b1a4bbdc`, newer than the pilot's `17161a4ed0defb1f3479192539fdd720df7f9c6c`, with no inspection tool. Alignment declared integer target width and typed placement/landmark models. Existing numeric schemas were preserved.
  - Added `inspect_file` to configured project/job endpoints and reused the snapshot and image helpers while preserving legacy validation inputs, raw-pixel digest and PNG delivery. The inspection contract is `1.0`. The [tool guide](docs/mcp-guides/inspect_file.md) includes the response fields, limits, and MCP-only calls for a fresh synthetic validation run.
  - T02 developer PASS, local MCP TCP PASS, deployed MCP NOT RUN. The fixtures checked pinned project and job bytes, alpha and ICC metadata, PNG, JSON, Markdown, active manifest readback, failure codes, and unchanged fixture contents.
  - T03 developer PASS, local MCP TCP PASS, deployed MCP NOT RUN. The fixtures checked offset, half-open bounds, exact channel samples, and every pixel in the enlarged image block.
  - T20 developer PASS, local MCP TCP PASS, deployed MCP NOT RUN. The fixtures checked bound and default inventories, discovery of the new guide, numeric sample validation, and legacy validation schema, native PNG bytes, and decoded-pixel pins.
  - Finishing notes: Ruff passed, and the full suite reported 154 passes and one skip for the unavailable optional Skills SDK. The focused TCP tests also passed with the guide discovery assertion. Reviewed the GitHub Actions workflow, which runs the same test discovery command, and found no pull-request run for the starting commit. Used isolated TCP ports because the existing services occupy the standard ports. No production deployment or GitHub publication was part of this handoff.
  - Integrated with #28 discovery. A configured binding advertises `inspect_file`, the two selectable path bases, and the packaged guide through the existing catalog. The guide and shared acceptance runbook document limits and exact readback calls.
- `[x]` P0 · Preview the exact protected composite.
  - Reviewed the immutable pilot PNGs and receipts. Independently counted 53,395 RGB changes in the archived before/after crop, zero off-mask and exclusion changes, and 100 backdrop pixels matching the aligned donor. Four sampled boundary positions were unchanged with zero permission and opacity. The samples alone do not classify all four as hair.
  - The active loopback service uses the archived pilot release, with `protected_edit.py` byte-identical to the reported build. Compared source declarations. The network-facing schema and deployed acceptance remain unverified.
  - Contract: retain overlay-only preview by default. Opt into durable original, overlay, proposed composite and comparison artifacts with `include_proposed`. Request a difference or native crop pairs separately. Bind decoded pixels and counts in the review ID and verify saved pixels before publication. Exercise T08, T12 and T20 through synthetic MCP calls.
  - Finishing notes: Shared preview/apply compositing, added the reusable `character-mcp-pixels-v1` digest, and documented the opt-in arguments and evidence in the [MCP guide](docs/mcp-guides/protected_edit.md). Existing calls retain overlay-only preview and caller-attested apply. Contract 2 review IDs need fresh confirmation under contract 3.
  - Verification: T08, T12 and T20 PASS over local Streamable HTTP. Deployed MCP for those rows is NOT RUN. The suite ran 152 tests with one Skills SDK skip. Ruff and both diff checks passed. Port 8876 was occupied by the existing release, so the new checkout was exercised through fresh loopback ports. CI already runs this suite.
  - Lesson learned: Compare the reopened pixel digest even when change counts match. A fault fixture with the same counts and different replacement pixels was rejected before the result became visible.
- `[x]` P1 · Verify numeric schemas and preview retrieval.
  - Finishing notes: Deployed HTTPS accepted whole-valued coordinates, rejected fractional coordinates for native pixel samples, and reopened the native and enlarged crops at their original offsets. Lesson learned: compare displayed magnification against the native source block by block.
  - Reproduced whole-valued coordinate rejection through SDK and Codex on isolated TCP, corrected coordinate validation, and pinned saved review PNGs. See the [audit and MCP readback](docs/handoffs/pilot-coordinate-audit.md).
  - Integrated Phase 1 on top of `76d7b18` in source order `f64af31`, `36e317e`, `ab49685`. Retained #28 workflow discovery and the independent pilot changes in the changelog, tests, and task notes.
  - Inspection, exact previews, and saved review PNGs use the same `character-mcp-pixels-v1` implementation. The preview format defines the version; standalone inspection pins from its pre-integration draft must be regenerated. Legacy fixture inspection and RGB replay still use their original raw-pixel pins.
  - Integrated T01, T02, T03, T08, T12 and T20 developer and local MCP checks cover bound discovery, valid schemas, read-only inspection, native crop pixels, stale confirmation, exact apply, and review readback. Deployed MCP remains NOT RUN. The loopback check used disposable ports because 8876 was occupied. GitHub Actions already runs the full suite.
  - Full suite on released MCP SDK 2.3.0 and upstream pin `77001c96f9507be0f4d009b83210a384a5e08bda` ran 163 tests each with 162 passing and one SDK-specific skip on each. The pin exercised SEP-2640 with the expanded bound inventory. Ruff and both Git whitespace checks passed.
  - Next, compare deployed declarations and run the applicable acceptance rows on an isolated deployed binding.
- `[x]` P0 · Measure incoming and outgoing feature coverage.
  - Started from exact-preview commit `36e317e`. Read issue #33 and scoped implementation to Phase 2 item 4.
  - Added version 1 feature regions, strict conditions bound to reviewed inputs, and a native diagnostic overlay. Preserved the legacy incoming report and exact-preview composition.
  - Finishing notes: T04, T05, applicable T12 and T20 passed over actual local Streamable HTTP. Ruff and the full suite passed with 153 tests run and one Skills SDK skip. Deployed MCP remains NOT RUN. See the [fixture, MCP calls, and region handoff](docs/handoffs/bidirectional-feature-coverage.md).
  - Lesson learned: A pixel on an old-only silhouette can receive full blend weight and change to donor background. Keep restoration geometry separate from blend and readback evidence.
  - Integrated source commit `9ba3117` onto Phase 1 `a27011e`. Preserved coordinate and shared pixel-evidence checks and verified both discovery annotations through TCP MCP. Released SDK 2.3.0 and upstream pin `77001c96f9507be0f4d009b83210a384a5e08bda` each ran 164 tests with one SDK-specific skip. The final focused coverage regression passed on both SDKs.
  - Downstream branches should use the combined integration base and the [donor and downstream handoff](docs/handoffs/bidirectional-feature-coverage.md#donor-preparation-and-downstream-integration). Prepared donor inputs and deployed acceptance remain open.
- `[x]` P0 · Prepare donors and restore older silhouettes. [Issue #33](https://github.com/penica/character_mcp/issues/33)
  - Implement [Phase 2 donor preparation](docs/handoffs/production-pilot-improvements.md#phase-2--coverage-donor-preparation-and-mask-refinement) in a separate module with target-native S, D and K. Old-only is (S minus K) minus D.
  - Accept explicit external authorization for solid restoration and explicit support for aligned plates and patches. Retain unresolved old-only pixels and gate the next call in strict mode. Bake matte and inward feather into donor alpha and hand off to protected alpha blending. Accept against T09–T12 through synthetic MCP fixtures.
  - Finishing notes: Added the four restoration modes, pinned native artifacts, actionable validation and a protected preview handoff. T09–T12 passed the developer harness and local Streamable HTTP. Deployed MCP remains NOT RUN. The handoff records registration, discovery and shared compositor merge points.
  - Integrated source `6ed12ad` onto `f675cb3`. Coverage binds the explicit restored mask and distinguishes full-weight restoration from unresolved old-only pixels while retaining the original geometry. Bound discovery serves the guide. The shared protected apply and replay encoder retains the base color declarations.
  - Verified T09–T12 and applicable T13, T14 and T20 over isolated Streamable HTTP. The prepared call led to exact coverage preview, fixture apply, pinned inspection, byte- and pixel-matched replay, and diagnostic review. The fixture independently checked every stored RGBA sample, including preserved and excluded pixels. Port 8876 was occupied and the fixture used disposable loopback ports. CI already runs this test module.
  - Handback is local under issue #33. Deployed acceptance and the owner artwork trial remain open. See the [integration notes and fixture command](docs/handoffs/production-pilot-improvements.md#phase-2-donor-preparation-handoff).
  - Lesson learned: A mixing matte can be needed to recover RGB even when its weight is already present in donor alpha. Use the unmix-only mode for that case.
- `[x]` P1 · Refine existing edit masks and add inward feathering.
  - Implemented Phase 2 item 6 only. Preserved binary permission and clipped independently applied opacity to effective permission. Kept legacy builds and added pinned version 2 definitions and verified native difference overlays for revisions.
  - T06, T07 and applicable T20 passed in the developer harness and through isolated Streamable HTTP. Deployed MCP remains NOT RUN. The fixture started a fresh loopback server because port 8876 was occupied. CI already discovers the new regression checks.
  - Finishing notes: Documented the operation order, output pins and test entry point in the [mask refinement handoff](docs/handoffs/production-pilot-improvements.md#mask-refinement-handoff). Passing the separate opacity to protected edit once produced the expected RGB on every pixel. Issue #33 remains open for its other phases.
- `[x]` P1 · Extend diagnostic review and replay protected alpha composites.
  - The review half uses existing job-relative image and mask artifacts. Preserve base/result calls and add ordered displays, native crops, exact result checks and pinned artifacts. Verify T12, T14 and applicable T20 through disposable public MCP fixtures. The alpha replay half follows once its inputs stabilize.
  - Review implementation and call examples are in the [MCP guide](docs/mcp-guides/review_images.md). The existing registration serves the expanded schema. The diagnostic fixture exercises success and violations in exact checks, three-panel order and scale, independent native crop pixels, all view styles, and legacy call shapes over Streamable HTTP.
  - T12, T14 and applicable T20 passed in the developer harness and disposable loopback MCP. Deployed MCP is NOT RUN. Port 8876 was occupied, so the public fixture launched on an isolated loopback port and checked the tool inventory.
  - For #28 and the pilot closeout, link the diagnostic options from shared context and acceptance materials. The review accepts existing job paths and masks without a Phase 2 producer change.
  - Replay scope: add the offline `protected_composite_v1` recipe for pinned protected edit inputs and an applied RGB/RGBA result. Reuse exact-preview mechanics and distinguish pin integrity, decoded equality, encoding, protection, alpha and ICC. Verify T13/T20 using actual synthetic protected edits over isolated MCP. Diagnostic review is tracked separately for integration.
  - Replay half complete. Schema 1.0 adds the protected recipe and four optional fields on the existing tool. The [replay guide](docs/mcp-guides/artifact_verify_replay.md#protected-composite-replay) records argument mapping, encoder behavior and response evidence. Protected replay treats an encoding-only difference as a warning and seals its own replay bytes when the reviewed plan passes.
  - Shared-code integration handoff: the exact-preview implementation is already present here at `91565cd` (upstream preview `36e317e`). This branch extracts only input loading/validation and the applied PNG save call from `protected_edit.py`, retaining the existing `load_mask` entry point for review. The compositor, change counters, pixel digest and review contract remain shared. Carry these extractions forward with Phase 2 input changes and extend the recipe contract explicitly if new inputs change the pixels.
  - T13 and applicable T20 developer PASS and isolated Streamable HTTP PASS. The synthetic fixture in `tests/test_streamable_http.py` calls protected preview/apply before replay, checks independent stored samples and digests, and exercises ICC, alpha, exclusions, re-encoding, changed pins, replay retries and bounds. Legacy masked RGB and saved receipt calls passed locally, with configured history tested against stubs. The CLI test uses ephemeral loopback ports because 8876 is occupied. GitHub Actions already exercises test discovery. Ruff and both diff checks passed. The full suite ran 164 tests with one optional Skills SDK skip. Deployed MCP NOT RUN for both rows. Diagnostic review and combined Phase 3 acceptance are still open.
  - Local integration for issue #33 combined `1aaf341`, `897bea7`, and `75d61fe` on Phase 1 baseline `a27011e`. Retained guide templates, Phase 1 inspection readback tests, and versioned decoded-pixel metadata for review inputs and saved PNGs. The combined TCP fixture builds a refined mask, applies its separate opacity once, and verifies that replay matches the applied file bytes and decoded pixels.
  - Integrated verification on MCP SDK 2.3.0 ran 168 tests with 167 passes and one optional Skills SDK skip. Six focused tests passed on disposable Streamable HTTP servers, including discovery, diagnostic review, exact preview and readback, both offline replay recipes, and refined opacity. Ruff and Git whitespace checks passed. Deployed acceptance remains pending.
  - Before the unified integration, coverage was pending. A dry-run cherry-pick merge of `9ba3117` found overlaps in `protected_edit.py`, `tests/test_streamable_http.py`, `CHANGELOG.md` and this task log. Preserve the input loader and compositor shared by preview, apply and replay, and the PNG encoder shared by apply and replay. A direct branch merge also raises older conflicts in `pixel_digest.py` and the protected-edit guide. Keep the Phase 1 indexed-PNG digest support and retain both sets of guide examples and tests.
- `[x]` P1 · Persist edit records and export organized evidence. [Issue #33](https://github.com/penica/character_mcp/issues/33)
  - Add a bound `record_edit` plan/write tool for immutable, numbered job records, with a pinned predecessor, typed provenance and independently tracked decisions. Use existing replay and artifact outputs as pinned evidence.
  - Extend `export_job_results` with operator-configured bundle groups, an immutable index, optional generated QC Markdown, and ordered named PNG previews. Preserve the legacy export contract.
  - Acceptance: T15, T16 and T18 over disposable public MCP, plus compatibility checks. Reopen exact JSON, Markdown and image pins through `inspect_file`.
  - Finishing notes: Added the [record contract](docs/mcp-guides/record_edit.md) and [bundle handoff](docs/mcp-guides/export_job_results.md#indexed-evidence-bundles). T15, T16 and T18 passed in the developer harness and over disposable local TCP MCP. Deployed MCP is NOT RUN. The CI workflow already runs the fixture suite through test discovery.
  - Lesson learned: Reserve the bundle ID with its pinned index before installing any member. A fresh client can recover the intended members after interruption and independently verify each exact file.
- `[x]` P1 · Discover authoritative production assets and report capabilities. [Issue #33](https://github.com/penica/character_mcp/issues/33)
  - Add a bound read-only `discover_artifacts` call for configured release manifests and member scopes, candidate and QC directories, job artifacts, and exact operator asset mappings. Use bounded directory pages and verified snapshot hashes. Require exact configured roots or descendants as appropriate. Return missing or stale authority evidence explicitly.
  - Added registration-driven context metadata and documented explicit exact-ID resolution. The authorized Asset MCP probe returned an empty approved category and a populated candidate category. Exact metadata lookup verified one candidate pin. The worker's original binding and rejected inputs remain unverified.
  - Finishing notes: T01, T19 and T20 PASS in the developer harness and over local public MCP. Deployed MCP NOT RUN. See the [discovery handoff](docs/handoffs/pilot-production-discovery.md) for fresh fixture calls, test limits, and Phase 1 integration.
  - Lesson learned: Distinguish category inventory from exact-ID resolution, and verify a local mapping against its byte pin before handing it to staging.
- `[x]` P1 · Reopen candidate archive sidecars for T19. [Issue #33](https://github.com/penica/character_mcp/issues/33)
  - Reproduced on the deployed Travel Kit workflow: preparation completes with three archived entries, but the returned AppleDouble path fails inspection.
  - Scope and acceptance: metadata and independent SHA-256 readback for exact, indexed AppleDouble and XMP paths in configured project candidate archives. Exercise prepare → reopen for every archived item over local public MCP. Cover rejected paths and preview requests and retain T20 compatibility.
  - Local Streamable HTTP reopened all three entries in both the original JSON fixture and the XMP variant. Negative requests covered preview, pixels, crop, hidden and unindexed paths, traversal, job-root selection, symlinks, changed bytes, and completion-marker mismatch. T20 passed with the existing tool inventory and legacy inspection behavior.
  - The completion marker provides the archive index pin. Inspection checks that pin and the exact row before reading the sidecar independently. See the [tool guide](docs/mcp-guides/inspect_file.md#candidate-archive-sidecars) and [acceptance runbook](docs/mcp-guides/acceptance.md#2-prepare-stage-and-seal-artifact-packets). Deployed verification remains pending.
  - Before integration, the SDK 2.3.0 suite ran 180 tests with one pinned Skills SDK skip. Ruff, both Git whitespace checks and standalone loopback tool discovery passed.
  - Finishing notes: Integrated `9fa829e` onto `f5d5d73`, retaining both TCP regressions and changelog entries. The focused T19 check passed on released SDK 2.3.0 and upstream pin `77001c96`. CI already runs full test discovery.

- `[x]` P2 · Connect exported project candidates to approval and publication.
  - Scope: Phase 4 item 10, T17, T18 and T20. Inspect the live binding read-only and use separate disposable roots for all writes.
  - Add an opt-in operator setting and exact project ID selector to both lifecycle calls. Reuse authorized release and candidate directories, project locking, and existing lifecycle engines. Preserve omitted-selector defaults and validate export readback, carry-forward, owner evidence, manifest commit, archive and retries through TCP MCP.
  - Implemented the opt-in route and documented the [contract, fixture, and verdicts](docs/handoffs/production-pilot-improvements.md#phase-4-approval-and-publication-handoff). T17, T18 and T20 passed over local Streamable HTTP. Deployed write acceptance was not run.
  - The live manifest's external derivative falls outside the project's authorized release directory. The fixture reproduced that path pattern and verified rejection before publication. The live binding and Daisy were read-only throughout.
  - Finishing notes: Reviewed CI test discovery and added the project TCP regression to the existing suite. Compared baseline and current tool schemas over TCP. Preserve the exact publication write arguments across a restart, including the original prior manifest pin and project selector.
- `[x]` Integrate review, mask refinement, replay, discovery, and lifecycle on bidirectional coverage.
  - Applied the review/mask/replay series through `66f9c25`, discovery `74aa9e4`, and lifecycle `bf2f247` onto `d5c26d1`. Kept the shared edit loader, compositor, and encoder. Coverage receives the original permission mask and the mask after exclusions. Production discovery retains its explicit configured-path allowlist.
  - Finishing notes: Python 3.14.4 with MCP SDK 2.3.0 ran 171 tests with 170 passing and one pinned Skills SDK skip. Ruff and Git whitespace checks passed. CI already runs full test discovery. Standalone Streamable HTTP initialization and tools/list confirmed the two default discovery tools on port 18876 because 8876 was occupied.
  - Seven separate local Streamable HTTP checks passed. They exercised bidirectional coverage and strict conditions, exact preview and readback, mask refinement with opacity applied once and replayed byte-for-byte, multi-image diagnostics, RGB/RGBA composite replay, authorized discovery through staging and inspection, and project export through owner-gated publication, archive, and restart recovery.
  - Lesson learned: Keep original and effective permissions in the shared loader result so coverage can report exclusions accurately while replay uses the same pixels as apply.
- `[x]` P2 · Integrate externally stored release derivatives.
  - Scope: T17 and T18 for a legacy `derived_overview` outside its release directory. Authorize exact project-relative paths and SHA-256 pins per release in operator configuration. Verify archive-before-switch, retirement and retry, and reject cross-release access, stale pins, symlinks, and collisions on disposable MCP fixtures.
  - Added the [operator binding and exact MCP calls](docs/mcp-guides/publish_approved_set.md#external-overview-on-a-configured-project). Keep both the prior and replacement grants, the sealed packet, and the original write arguments through recovery. The manifest is the commit point and archived bytes are verified before retiring the old derivative.
  - Integrated source commit `cef9cc4` onto `4e17cdd`. Retained shared context and guide discovery, the legacy lifecycle path base, and the unified TCP tests. The external fixture uses disjoint job and project roots with operator configuration outside both, and checks restart recovery with unchanged and changed grants. Deployed acceptance remains pending under the broader issue.
  - Finishing notes: T17, T18 and T20 passed locally over Streamable HTTP. The full suite ran 171 tests with 170 passing and one pinned Skills SDK skip. The extended external lifecycle test also passed separately with the restart grant regression. Ruff and both Git whitespace checks passed. Standalone initialization and tool listing confirmed the two default discovery tools on isolated port 35625 because 8876 was occupied. Existing CI already runs this suite.
  - See the [records and donor integration notes](docs/handoffs/production-pilot-improvements.md#records-and-donor-integration-notes) for the combined fixture and retained contracts.
- `[x]` P2 · Deliver public guides and full deployed fixture acceptance.
  - Finishing notes: Verified all five owner-approved disposable actions on HTTPS build `d4e37e712079a9da50f6cc5536ccc52f128aac59`, including exact edit and replay, indexed export and records, three publications, archives, retirement, and fresh-session retries. The [final matrix](docs/handoffs/pilot-deployed-acceptance.md) records T01–T20. Lesson learned: retain the exact approved pins and original write arguments through validation upgrades and reconnects.
  - Integrated the independent synthetic Travel Kit fixture and [Phase 4 runbook](docs/mcp-guides/pilot-phase-4-acceptance.md) from `8f20b74` on top of the unified pilot and records. The inspector and compositor share the versioned decoded-pixel oracle. Legacy fixture inspection retains raw sample SHA-256.
  - Compared `55c2a4d` with `8f20b74`. The fallback only changed historical verification notes and added an unused test variable, so the integration uses `8f20b74` alone.
  - The combined Travel Kit TCP probe matched both pixel oracles, rejected stale confirmation, and carried the restored candidate into two immutable records and an indexed bundle. It verified named previews, JSON and Markdown readback, retries, and the original active manifest pin. The separate record/bundle TCP suite verified fresh-session recovery, owner attestation, stale evidence, and interrupted exports.
  - Verification on MCP SDK 2.3.0 ran 177 tests with 176 passes and one pinned Skills SDK skip. Ruff and Git whitespace checks passed. Standalone TCP initialization and tool listing used a disposable port because 8876 was occupied and confirmed the two default discovery tools. CI already runs full test discovery.
  - Integrated donor `63f9b99` onto external overview `49a0ad7` and merged the final clean records handoff `d5c7fed`, which includes `1515490`. The [Travel Kit fixture](docs/mcp-guides/travel-kit-release-candidate.md) now carries one restored PNG pin through generated donor, exact preview and apply, replay, immutable records, indexed export, and synthetic lifecycle.
  - Full local suites on released MCP SDK 2.3.0 and upstream pin `77001c96f9507be0f4d009b83210a384a5e08bda` each ran 179 tests with 178 passes and one SDK-specific skip. Ruff and both Git whitespace checks passed. Standalone TCP on port 58521 confirmed the two default discovery tools because 8876 was occupied.
  - Merged the clean runbook handoff `5bc3f08`. It documents exact T01–T20 calls, independent pin and pixel oracles, and approval, rejection and retry gates. Retained labeled runbook examples in the combined TCP test and added the runbook's pinned Asset manifest reference to the existing fixture mapping.
  - Repeated both full SDK suites on the merged runbook and fixture. Each ran 179 tests with 178 passes and one SDK-specific skip. Ruff, both Git whitespace checks, relative guide links and all 23 JSON/JSONL blocks passed. Standalone TCP discovery was also verified on both SDKs at free loopback ports.
  - Production approval gates use separate unapproved fixtures. Deployed MCP acceptance and the owner artwork trial remain open under issue #33.
- `[x]` Close the independent T17 external-overview runbook gap. [Issue #33](https://github.com/penica/character_mcp/issues/33)
  - Add a dedicated release to fresh disposable validation runs with exact release-scoped grants for a prior external PNG and one vacant replacement path. Keep existing fixtures and lifecycle calls compatible.
  - Verify bootstrap, sealed review, exact-path and digest authorization, synthetic test-only publication, and archive readback over public MCP calls on loopback TCP. Document the independent run with an actual owner approval gate.
  - Finishing notes: The [public T17 example](docs/mcp-guides/pilot-phase-4-acceptance.md#external-overview-variant) uses the project-ID route and reads all starting pins from the fixture manifest. Bootstrap reuses the review renderer to compute the replacement grant before sealing. A persisted legacy run resumed over TCP with its original config and First Set review route.
  - Ruff, Git whitespace checks and standalone loopback tool discovery passed. On MCP SDK 2.3.0 the full suite ran 180 tests with 179 passing and one pinned Skills SDK skip. The existing CI discovery includes the new TCP regression. Deployed acceptance and the owner artwork trial remain open under issue #33.
  - Integrated T17 TCP verification passed on both SDKs. The synthetic review stayed pending until the approval gate, unauthorized replacement path and digest were rejected with starting pins preserved, and supersession verified archived pins, retirement of the prior files, and identical retry receipts. Deployed T17 and T19 checks remain pending.
  - On each SDK, the integrated full suite ran 181 tests with 180 passing and one SDK-specific skip. Two runs provisioned by `b6baec1` reopened over TCP on each SDK with byte-identical fixture manifests and project configs. Standalone initialization and tool listing confirmed the two default discovery tools on both SDKs using free loopback ports because 8876 was occupied. Ruff and both Git whitespace checks passed.

## Daisy r02 tooling follow-up

[Issue #45](https://github.com/penica/character_mcp/issues/45) · [Scope, dependencies, and acceptance](docs/handoffs/daisy-back-r02-tooling.md).

The gate 1, 6, and 7 review corrections passed Ruff, both Git whitespace checks,
and 205 tests with one SDK-specific skip on each MCP SDK. Disposable CLI
Streamable HTTP initialization and tool listings matched the default and
project-bound inventories on free loopback ports. Parent review and deployed
synthetic HTTPS acceptance remain pending.

- `[x]` P0 PNG metadata and color reconciliation. See implementation gate 1 in the linked plan.
  - Review correction adds source and target values for every differing PNG header field. Differing standalone gAMA/cHRM and valid cICP return actionable read-only evidence. Malformed declarations, contradictions, unsafe transforms and unsupported writes still fail. Supported plans retain their original digest.
  - Added IHDR, ICC, sRGB, gAMA, cHRM and alpha representation to decoded inspection. Added job-only normalization with a read-only comparison and a digest-bound verified write. Untagged inputs require an explicit sRGB interpretation. Supported RGB ICC conversions use Little CMS and preserve source alpha and dimensions.
  - Finishing notes: Disposable TCP fixtures verified relabel and real ICC conversion, independent file and pixel pins, unsupported and contradictory declarations, stale plans, identical retries, and `prepare_donor` acceptance. Ruff and both SDK suites passed (182 passes and one skip each). The CI workflow already runs the regression suite. Deployed validation remains in gate 11.
  - Lesson learned: Keep the assumed interpretation, actual PNG declaration, and verified sample changes in separate fields. See the [color and analysis handoff](docs/handoffs/daisy-back-r02-color.md).
- `[x]` P1 Native region analysis. See implementation gate 2 in the linked plan.
  - Added job-root pinned PNG analysis with native half-open bounds, optional binary mask and same-mode aligned comparison, channel statistics, exact and thresholded differences, bounded components, and an optional sealed mismatch PNG. [Tool contract](docs/mcp-guides/analyze_image_region.md)
  - Finishing notes: Ruff passed. The released SDK and pinned Skills SDK each passed 183 tests with one SDK-specific skip. TCP checks verified independently calculated native statistics, component truncation, invalid inputs, diagnostic bytes and pins, and the default and edit-root tool lists.
  - Lesson learned: Apply component limits to evidence reporting while preserving global mismatch metrics. Keep native stored samples, including hidden RGB and 16-bit grayscale, through comparison.
  - Assisted selection stays in gate 4 and deployed synthetic HTTPS acceptance stays in gate 11.
- `[x]` P1 Protected receipts and recovery. See implementation gate 3 in the linked plan.
  - Added opt-in pinned review receipts, exact owner attestation and a durable single-key apply reservation. The verified candidate and its apply receipt commit together. Historical preview IDs, response shape and fresh-output retries remain supported.
  - Disposable ext4 fixtures verified pre- and post-rename process exits, lost-response recovery, identical concurrent retries, conflicts, stale review/input/candidate pins, strict donor coverage, legacy calls, and independent candidate pixels.
  - Defined the exact pin roles and join checks in the [gate 6 handoff](docs/handoffs/daisy-back-r02-tooling.md#gate-3-receipts-and-gate-6-handoff). Gate 6 ingestion and integrated deployed acceptance remain tracked separately.
  - Finishing notes: Ruff and both Git whitespace checks passed. Both MCP SDK suites ran 188 tests with 187 passes and one SDK-specific skip each (released 2.3.0 and Skills pin `77001c96f9507be0f4d009b83210a384a5e08bda`). Loopback Streamable HTTP verified schemas and reconnect replay on disposable roots. The nominal port 8876 was occupied, so local checks used free ports. The directory rename is the apply commit point; completed replay verifies the sealed candidate and receipt independently of source and preview availability.
- `[x]` P0 Assisted native feature selection. See implementation gate 4 in the linked plan.
  - Added `select_native_feature` as a job-root registration module with pinned native RGB/RGBA inputs, hand-picked ROI and hard exclusions, a base predicate, ordered refinements, immutable evidence, and separate downstream feature, permission, and matte arguments. [Tool contract](docs/mcp-guides/select_native_feature.md)
  - Finishing notes: Ruff passed. Each SDK ran 190 tests with one SDK-specific skip. The disposable loopback MCP probe verified discovery, native selection and identical retry. Focused fixtures also verified downstream prepare and preview arguments, immutable packet conflict detection, and source integrity.
  - Lesson learned: Clamp each dilation pass to the allowed region so a multi-pixel dilation cannot jump a hard exclusion. Register the module and its guide in the integrated server before gate 11 deployed acceptance.
- `[x]` P0 Independent coverage. See implementation gate 5 in the linked plan.
  - Added opt-in pinned inspection to `protected_edit`. The report retains separate native geometry and weight pins, verifies clipping, exclusion overlap, unresolved outgoing geometry, unchanged outgoing samples and background drift, and reports color-based suspects separately. Nonempty findings produce bounded native crop pairs. [Tool contract](docs/mcp-guides/protected_edit.md#independent-coverage)
  - Finishing notes: Synthetic selection-to-preview fixtures verified missed strands outside permission, full-weight restoration, unrelated background drift, heuristic-only matches, empty ROI, crop and weight pins, and durable apply replay. The full suite ran 201 tests with one expected SDK-specific skip. Ruff, Git whitespace checks, and disposable Streamable HTTP discovery and preview passed. Port 8876 was occupied and the probe used free loopback ports.
  - The v1 receipt records the ROI and crop roles alongside the established pins. Receipt-backed previews also save the full-canvas compositor weight as a 16-bit PNG. Automatic collection is tracked in gate 6 and deployed synthetic HTTPS acceptance in gate 11.
- `[x]` P1 Evidence collection. See implementation gate 6 in the linked plan.
  - Review correction verifies and collects the independent ROI, requested detail crops, bounded finding crop pairs, and full-canvas compositor weight. Disposable public MCP tests cover stale and missing pins, forged crop bounds and weight metadata, and exact exported bytes. Existing receipts without the optional weight PNG still work.
  - Implemented v1 protected receipt ingestion, preserving canonical bytes for legacy records and independent approval. Automatic bundles expand bounded, typed provenance to configured QC groups and use the existing read-only plan, write preflight and indexed recovery.
  - Documented the proposed Daisy grouping and the copyable calls in the [export guide](docs/mcp-guides/export_job_results.md#collect-a-bundle-from-a-pinned-record). Disposable loopback MCP verified real receipt joins, stale evidence, preflight conflicts and interrupted export recovery.
  - Finishing notes: Ruff and both Git whitespace checks passed. Each MCP SDK suite ran 191 tests with 190 passes and one SDK-specific skip. CLI discovery matched the base tool inventory on free loopback ports because 8876 was occupied. The changed schemas are `record_edit` and `export_job_results`. Integrated deployed acceptance remains tracked under gate 11.
  - Lesson learned: Verify the exact review and apply join while keeping independent verification and artistic decisions in their own evidence fields.
- `[x]` P1 Effective policies. See implementation gate 7 in the linked plan.
  - Review correction reports the configured project filename token even when project publication is disabled. Fixture discovery verifies the independent authorization flag and redaction of inactive external derivative grants.
  - Extend `get_context` with allowlisted public policies, effective capability limits and a SHA-256 of the live tool names and schemas. Verify with disposable production-style and validation bindings.
  - Verified exact public derivative grants and redaction of host roots, backend endpoints and private mappings. The fingerprint changes with an advertised schema change and stays stable across private settings. See the [context guide](docs/mcp-guides/get_context.md#effective-policies-and-schema-fingerprint).
  - Ruff and both SDK suites passed (184 passed and one expected skip each). Disposable loopback MCP verified the default 2-tool and bound 19-tool inventories against the public fingerprint. Deployed acceptance remains with gate 11. GitHub HTTPS credentials were unavailable for branch publication.
- `[x]` P1 Coordinate interoperability. See implementation gate 8 in the linked plan.
  - Reproduced the model-facing string-array conversion on Codex CLI 0.173.0 using a local Responses mock and a synthetic binding. SDK and app-server discovery retained numeric tuple schemas.
  - Finishing notes: Published homogeneous numeric array schemas while keeping the original tuple validators. SDK and Codex app-server discovery matched for all five tools. Both clients exercised valid coordinates and exact-length rejections on loopback. The [before-and-after capture](docs/handoffs/daisy-back-r02-tooling.md#gate-8-model-request-capture) confirms numeric items and documents Codex's omitted upper bounds in the model request. Deployed validation remains in gate 11.
  - Lesson learned: Compare the model request separately from the MCP inventory. Codex can rewrite a schema between discovery and the request sent to its provider.
- `[x]` P2 Diagnostic panels. See implementation gate 9 in the linked plan.
  - Extended `review_images` with opt-in native-scale sheets, bounded dimensions, overlay opacity and difference gain, labeled defect crops, and nearest-neighbor boundary detail with optional grid and rulers. The [tool guide](docs/mcp-guides/review_images.md#bounded-boundary-review-and-export) includes review and export calls.
  - Finishing notes: Disposable loopback MCP verified gate 8 integer-array schemas, ordered panel placement, exact native metrics, rendered sample values, image blocks, deterministic packet replay, and byte-exact PNG and report export. Integrated HTTPS acceptance stays in gate 11.
  - Lesson learned: Keep presentation sampling separate from native verification. Seal the report and PNGs together and return the report's encoded pin in the response.
- `[x]` P2 Oversized inspection. See implementation gate 10 in the linked plan.
  - Added encoded header and hash modes with a 128 MiB streaming byte budget, independent of the existing 16 MiB and 4,194,304-pixel decoded limits. Header scans stop at the first IDAT and use a separate metadata budget.
  - Finishing notes: Disposable TCP fixtures verified a PNG beyond the decoded byte and pixel limits, hash mismatch, malformed header, size notices and unchanged default preview behavior. Local initialization and tool listings matched the default, job and bound inventories. Port 8876 was occupied, so TCP checks used ephemeral loopback ports.
  - Lesson learned: An encoded pin can remain usable when the PNG exceeds decoded limits. Pixel evidence must come from the loaded image of the same pinned snapshot.
- `[x]` Integrated docs and deployed synthetic acceptance. See implementation gate 11 in the linked plan.
  - Added an opt-in r02 synthetic job/project with a hand-authored RGBA oracle, untagged and conflicting color inputs, clipped and restored native strands, an opening, partial alpha, protected neck/clothing, and pinned active release and unrelated files. The existing validation mode and route remain the defaults.
  - Added configurable bootstrap and run path prefixes for separate loopback/HTTPS hosting and a dedicated run store. The [MCP-only runbook](docs/mcp-guides/r02_validation.md) captures the actual owner gate and exact continuation through retry, replay, record, QC export, fresh-client and untouched-file readback.
  - Developer verification passed through sealed preview, including guide discovery, three clipped incoming samples, three restored exterior samples, 66 changed RGB samples, zero full-canvas oracle mismatches, unchanged alpha/protected pixels and release and unrelated pin readback. Released and pinned Skills SDK suites each ran 205 tests with 204 passes and one skip. Ruff, both Git whitespace checks and the prefixed CLI loopback MCP probe passed. See the [acceptance matrix](docs/handoffs/daisy-back-r02-acceptance-matrix.md).
  - The runbook now sends the exact gate 5 coverage inputs and reopens the clipping crops and refined receipt under their pins. Verified its gate 9 boundary example using `ed4ee02` in a disposable combined-build harness. The runbook documents the request-dependent output selector. Codex model-facing selector rendering remains unverified.
  - Finishing notes: Deployed build `3a6a2ed` passed the 20-step HTTPS matrix. The owner approved the pinned disposable preview after independent inspection. Exact apply retry, alpha replay, 29 exported file pins and linked version-2 edit record passed. All nine starting file hashes and the active release remained unchanged. The validation run remains available.
  - Production rollout: After separate owner authorization, deployed build `3a6a2ed` to `daisy / master-body`. HTTPS confirmed 22 tools, guide discovery, all eight active members and eight seeds, the Back r02 candidate and record, and successful plan-only staging. The ComfyUI queue API responded. Verified the proxy and binding configuration hashes, dotted filenames, disabled project lifecycle writes and disabled automatic QC bundles. Rollback uses the previous service override and release.
  - Lesson learned: Preserve the original review and authorization across retries, and reopen the project exports and recovery record in a fresh session before accepting the result.

- `[x]` Restore Python 3.11 discovery schema compatibility before consolidation. [Issue #45](https://github.com/penica/character_mcp/issues/45)
  - [Hosted CI](https://github.com/penica/character_mcp/actions/runs/47134038045) reports that Pydantic cannot build the discovery output schema from standard-library TypedDict on Python 3.11.
  - Use the repository’s compatible TypedDict imports in the discovery type graph. Preserve the advertised tool interface and require the complete Python 3.11 hosted suite to pass before merging.
  - Reproduced the Pydantic error on Python 3.11.18 and switched discovery and its nested policy types to `typing_extensions`. Ruff, eight focused tests, and CLI Streamable HTTP discovery passed locally. The coordinator will publish the integration and verify the hosted Python 3.11 suite.
  - The full local Python 3.11.18 suite passed with 208 tests successful and the pinned Skills SDK test skipped.
  - Finishing notes: [Hosted Python 3.11 CI](https://github.com/penica/character_mcp/actions/runs/47135262937) passed. [PR #47](https://github.com/penica/character_mcp/pull/47) merged at `729c13b`, and GitHub closed issue #45.
  - Lesson learned: Verify the minimum supported Python version in CI when adding schema types.

## Remaining work and integration order

Start the two r03 P0 items, fresh Codex discovery, and ICC fallback diagnostics on separate branches. Integrate the r03 mask contract before strand diagnostics. Develop evidence recovery and scoped governance against disposable project roots. Wire workflow resumption after these steps return stable receipts, then run the full real-size acceptance workflow. The Git-backed plugin follows the fresh Codex acceptance. Evaluate the owner-review app after the plugin works for reviewers.

- `[x]` P1: Report read-only PNG color diagnostics for ICC fallback declarations. [Issue #52](https://github.com/penica/character_mcp/issues/52)
  - Reuse the structured color comparison response for a valid RGB ICC profile with gAMA or cHRM fallback metadata. Keep writes blocked for this unsupported combination. Preserve errors for malformed profiles and conflicting ICC+sRGB declarations. Verify mismatch fields, absence of write arguments, invalid declarations and existing conversion behavior. The prior prototype and regression case are pinned in issue #52.
  - Adapted the color-only changes from [closed PR #51](https://github.com/penica/character_mcp/pull/51/commits/6ac4e3759fd722dba1d77a74d5b3be8c69c6aa43) and checked fallback handling against the [PNG specification](https://www.w3.org/TR/png-3/#11iCCP).
  - Disposable Streamable HTTP fixtures cover gamma and chromaticity differences in either input position, identical fallback declarations, blocked writes, malformed and non-RGB profiles, invalid fallback values, conflicting declarations, and supported ICC conversion and retry.
  - Finishing notes: Ruff and both Git whitespace checks passed. Python 3.11 and 3.14 each passed 208 tests with one SDK-specific skip, including CLI tool discovery and disposable PNG writes for supported conversions. The existing CI command discovers the regression case.
  - Lesson learned: PNG permits fallback declarations that approximate the embedded profile. Validate their structure and expose their values while keeping normalization blocked. Local branch is ready for integration review.

## Daisy Back r03 follow-up

[Issue #53](https://github.com/penica/character_mcp/issues/53) · [Evidence and implementation gates](docs/handoffs/daisy-back-r03-tooling.md).

- `[x]` P0 Recoverable previews. See gate 1 in the linked plan.
  - Extended `protected_edit` and `protected_receipts` with a job-scoped request reservation, per-request lock, and atomic review and PNG seal. Recovery reopens the existing receipt and exposes exact `inspect_file` calls.
  - Finishing notes: Disposable fixture checks covered TCP disconnect after seal, fresh-session recovery, interruption before seal, concurrent requests, changed inputs, metadata and selected delivery, compact fallback, base64 budgeting, legacy receipts, and explicit approval. The existing CI discovery command includes the new regression suite.
  - Lesson learned: Persist the review and its artifact pins before building the MCP response so a client can recover the same review through a fresh session. Integrated real-size HTTPS acceptance stays in gate 8.
- `[x]` P0 Full-image tiled analysis. See gate 2 in the linked plan.
  - Extend the existing MCP call with an optional full-image default, bounded tiles, complete coverage evidence, and optional sealed JSON. Preserve native statistics and row-major findings across tile edges.
  - The independent 1024 × 1536 loopback fixture checks the 1,572,864-pixel partition, masked selections, global metrics, cross-seam components and read-back pins. The existing suite also checks a clipped, offset box above the former region limit.
  - Finishing notes: Ruff, Git whitespace checks and loopback tool discovery passed. Python 3.11 and 3.14 each ran 210 tests with one optional Skills SDK skip. A separate comparison against the previous analyzer matched the metrics and bitmap in all six native modes. The shared mismatch bitmap preserves four-way connectivity and row-major component order across tiles. Integrated HTTPS acceptance remains under gate 8.
- `[x]` P1 Compact editable masks. See gate 3 in the linked plan.
  - Add an opt-in definition format with directional opacity, curved tapered strokes, feature feathering, pinned imports and stable component revisions. Verify exact synthetic neck and taper output, measure recipe reduction, and preserve legacy rendering and hard exclusions.
  - The 16×14 fixture oracles matched every pixel. The neck used two compact features for 95 legacy marks including the hard exclusion, and the taper used one compact feature for 12 legacy strokes. See the [compact mask contract and recipes](docs/mcp-guides/build_edit_mask.md#compact-editable-masks).
  - Finishing notes: Python 3.11 ran 215 tests with one SDK-specific skip. Ruff and both Git whitespace checks passed. Local Streamable HTTP verified tool discovery, the guide recipe and a named taper revision with zero opacity outside permission. Apply hard exclusions before feature feathering so the cut boundary participates in the distance calculation.
- `[x]` P1 Strand and opacity diagnostics. See gate 4 in the linked plan.
  - Extend independent coverage with verified native masks and crops, heuristic strand tips and gaps, selector-based contamination warnings, and bounded review-only permission suggestions that respect exclusions, preservation and declared breaks.
  - Add incoming opacity to donor preparation while keeping authorized exterior restoration exact. Record selected-pixel factors and weights. Report repeated attenuation when separate applied stages share an identical decoded fractional factor map.
  - Finishing notes: Python 3.11 ran 217 tests with one SDK-specific skip. Ruff and both Git whitespace checks passed. Synthetic oracles covered missed outgoing and clipped incoming pixels, intentional disconnection and blending, background drift, receipt-bound approval, and zero incoming opacity with full-weight restoration. Local Streamable HTTP verified two default discovery tools and 16 tools with an edit root, including the exact selected-pixel weight in a preview. The [protected edit guide](docs/mcp-guides/protected_edit.md#strand-and-opacity-diagnostics) and [donor preparation guide](docs/mcp-guides/prepare_donor.md#incoming-opacity-and-selected-pixel-evidence) document the contract. Real-size HTTPS acceptance stays in gate 8.
  - Integration verification: A TCP disconnect immediately after sealing a strand preview recovered the same review and diagnostic pins in a fresh session. Selected delivery returned the exact permission-suggestion crop, and the recovered report preserved the fractional and clipped weights. Apply succeeded with approval for the recovered receipt. Changing a pinned blend mask produced a request conflict while the sealed review remained retrievable.
- `[x]` P1 Portable evidence recovery. See gate 5 in the linked plan.
  - Extended records with compact pinned bundle references and exported exact project-relative dependency mappings in portable v2 indexes. Historical v1 indexes retain member verification.
  - Finishing notes: Verified 64 synthetic outputs, receipt and predecessor mapping, project-only readback in a fresh MCP session, immutable record versions, changed and absent files, identical retries, and Markdown opt-in. Loopback discovery confirmed the existing tool inventory and the additive schemas. Keep the plan's index pin for recovery after an interrupted export.
  - The [proposed Daisy configuration](docs/handoffs/daisy-back-r03-portable-evidence.md) awaits operator review. Integrated HTTPS acceptance is tracked in gate 8.
- `[x]` P1 Scoped governance. See gate 6 in the linked plan.
  - Scope: exact per-operation project grants for candidate and QC registration, development status, decision entries, and known-limitations updates to explicitly granted non-approved registry rows.
  - Acceptance: read-only plans pin existing targets and evidence. Writes verify the reviewed bytes under the project lock and recover through durable receipts. Disposable tests cover stale pins, duplicates, interruption, path escapes, and preservation of approval, historical and unrelated files.
  - Added `govern_project`, exact operator grants in the bound configuration, and a [disposable fixture and guide](docs/mcp-guides/govern_project.md). Working status and technical QC carry no approval authority.
  - Finishing notes: Nine governance tests passed on Python 3.11. Loopback MCP verified default and opt-in tool lists, all five operations, and receipt readback after restart. Fault injection verified recovery before installation, after installation, and after receipt creation. Keep one writable binding per target and keep its job journal available for retry. The integrated HTTPS run remains gate 8.
- `[x]` P1 Workflow resumption. See gate 7 in the linked plan.
  - Added read-only resume status for a bound job or portable bundle. The response verifies record and receipt pins, separates owner decisions from apply attestation, and returns exact continuation calls.
  - Fresh-client fixtures cover pending and rejected review, apply interruption and lost response, stale pins, and project-only bundle recovery. Request-ID lookup follows the gate 1 public contract. Governance retains its own reviewed write and retry contract. See the [tool guide](docs/mcp-guides/resume_protected_workflow.md).
  - Finishing notes: Ruff and Git whitespace checks passed. The full suite ran 214 tests with one skip, including CLI tool discovery over Streamable HTTP. A disposable integration with gate 1 commit `8d5e470` verified request-ID readback and apply of the recovered review with a separate owner attestation.
  - Integrated loopback CLI verification covered request-ID recovery and reviewed apply after restart, pending and rejected decisions, and project-only bundle recovery with stale-member detection.
  - Gate 7 follow-up: Resume keeps pinned ROI and strand intent masks inside coverage inspection. A fresh-session fixture reproduced the two unsupported path arguments before the fix and verifies the exact advertised apply keys, unchanged execution, and applied receipt readback after the fix.
  - The fixture's top-level apply keys also matched the live r02 `protected_edit` schema. The deployed schema predates the strand payload, which was exercised on the local Streamable HTTP server.
  - Follow-up verification: Ruff and both Git whitespace checks passed. The full suite ran 238 tests with one optional Skills SDK skip. The owner-rejection fixture still blocked apply after an earlier attestation.
  - Keep the current record and review pins, the original owner attestation until apply is reserved, and the portable index pin for project-only recovery. Real-size HTTPS acceptance stays in gate 8.
- `[o]` P1 Real-size HTTPS acceptance. See gate 8 in the linked plan.
  - Added an opt-in disposable r03 fixture with native oracle, controlled omissions, and pinned staging and evidence inputs.
  - The [r03 runbook](docs/mcp-guides/r03_validation.md) and `r03_rehearsal.py` run the integrated contracts from gates 1–7. The coordinator and developer runs each started a fresh local CPU ComfyUI instance and executed a deterministic RGBA graph over MCP, with a staged donor control available when ComfyUI is absent.
  - Coordinator build `400c733` stopped at the exact recovered review seal. Developer build `51e7c37` exercised a rejected test record, interrupted apply with explicitly synthetic test consent, exact replay, readback of 99 indexed members (64 fixture tiles) with the job offline, and all five scoped governance operations. Both used contract 1.0 and zero manual geometry, path or hash copies.
  - Coordinator metrics: 79 MCP call attempts (10 negative or diagnostic probes), 6 initializations and 6 inventories, 2 of 2 injected losses recovered, and 39 per-item verification calls. Developer metrics: 156 attempts (24 probes), 12 initializations and 12 inventories, 3 of 3 losses recovered, 6 export calls, 76 per-item verification calls and 2 bulk verification calls. Each report retains per-phase measurements, argument and evidence pins, tool schemas and guide replies.
  - At 1024 × 1536 the proposal matches the independent RGBA oracle. It changes 66,261 RGB pixels with zero changed alpha, hard-exclusion or outside-permission pixels. The compact recipe uses 8 features and 20 geometry points in 1,516 bytes. The exact expanded neck-row representation uses 16 features and 50 points in 2,990 bytes. Preview responses measured 8,052 bytes for metadata, 21,325 bytes for one selected image (13,228 base64 bytes), and 1,951 bytes for the corrected compact fallback.
  - The private HTTPS candidate at `d96da8e` stopped at the exact owner review after 75 calls (8 probes), 37 verification calls and zero manual coordinate, path or hash copies. A separate fresh session reopened all five pinned images. No fault injection was used on that HTTPS run. The concurrent preview probe drains both requests before polling a pending response with a bounded delay, and checks all three identity pins. Owner-approved apply and downstream checks remain open under #53.
  - The [r03 runbook and measurement matrix](docs/mcp-guides/r03_validation.md) cover the sealed review stop and exact HTTPS continuation of an existing run. The coordinator owns real authorization and apply. HTTPS reports explicitly track the developer-only fault and offline checks. Actual owner-authorized HTTPS acceptance remains open.

## Project lifecycle and documentation

[Issue #72](https://github.com/penica/character_mcp/issues/72) · [Capability assessment, implementation gates and fixture acceptance](docs/handoffs/project-lifecycle-and-documentation.md).

- `[o]` P0 Immutable project review and owner decision. See gate 1.
  - Read-only production discovery confirmed project lifecycle, external derivatives and Markdown restrictions. The existing approval packet and publication transaction are the starting point. Implement and verify the persistent owner decision in a disposable project.
- `[]` P0 Publication, supersession and native external derivatives. See gate 2.
- `[]` P0 Controlled Markdown and release registry updates. See gate 3.
- `[]` P0 Repository and release validation through MCP. See gate 4.
- `[]` P1 Deterministic visual review and multi-member export provenance. See gate 5.
- `[]` P1 Fresh-client discovery, lifecycle acceptance and implementation report. See gate 6.
  - Independent fresh-client findings add compact context, exact continuation calls and clearer validation routing to this gate. Preserve the existing default discovery response.
- `[]` P2 Measure compact geometry schema delivery in the target client. See the independent findings in the linked handover. Record raw and rendered size, round-trip numeric geometry, and compatibility before wider changes.

## Task Log

- `[x]` Define Zellij pane and tab placement for coding workers. [Issue #74](https://github.com/penica/character_mcp/issues/74)
  - Finishing notes: Updated coordinator and contributor guidance for right-column panes, shared work tabs and overflow. Verified the `new-pane` directions and optional `--max-panes` eviction behavior against Zellij 0.46.1 help and upstream documentation. Keep the layout limit separate from approved coder concurrency.


- `[x]` Bind publication approval to exact destinations and support project filename policy. [Issue #43](https://github.com/penica/character_mcp/issues/43)
  - Coordinator verification: the pinned Skills SDK suite reported 181 passes and one complementary skip. A disposable copy of both completed releases returned identical historical publication receipts. The corrected server started with the existing production binding and a temporary dotted-policy config, with project lifecycle disabled. Only read-only calls were made against the Daisy binding.
  - Scope: publication plans and receipts. Bind approval to the exact release root/version, selected hashes and names, derived hashes and destinations, prior archive and external retirement. A changed publication destination or any approved parameter requires a new owner-reviewed plan digest. Preserve historical completed receipts and files.
  - Add operator-configurable version-token rules including Daisy lowercase v.X.Y for new member and derived destinations. Preserve existing legacy names by configuration and never normalize an approved destination. Verify stale and repinned decisions over disposable Streamable HTTP and document the contract.
  - Started from the saved caller destinations `overview_v1.2.png` and `overview_v1.0.png`. Publication used those exact paths.
  - Added read-only publication review and required its exact digest in each new write's owner attestation. Kept historical receipt retries and added explicit recovery approval for unfinished legacy journals. Documented the API, migration and `publication_version_token` settings in the [publication guide](docs/mcp-guides/publish_approved_set.md).
  - Finishing notes: Ruff and Git whitespace checks passed. The full suite ran 182 tests with one optional Skills SDK skip. Loopback Streamable HTTP verified exact tool discovery, changed and reapproved derivative destinations, changed policy, external archive and retirement, and retry after restart. Legacy fixtures exercised recovery before and after the manifest switch and original receipt readback after supersession. The CI workflow already runs those tests. Work stayed on the local topic branch.
  - Lesson learned: Show the exact destination and retirement plan before approval, and preserve both the owner-reviewed digest and transaction arguments across reconnects.


- `[x]` Verify the opt-in SEP-2640 Skills over MCP prototype. [Issue #16](https://github.com/penica/character_mcp/issues/16) · [Prototype plan](docs/skills-over-mcp.md)
  - Reviewed the published plan and local prototype. The pinned compatible SDK install did not complete in the coder sandbox, and the isolated Claude Code profile had no authenticated session.
  - Ported the prototype from `feat/16-skills-coder` onto the discoverability baseline. The catalog includes the project job and asset lifecycle references. The protocol regression checks exact bytes and pins and compares all 15 fully configured tool schemas.
  - Verified on SDK 2.3.0 with Ruff, Git whitespace checks, the catalog tests, and flag-off ASGI Streamable HTTP discovery with two default and 15 fully configured tools. The full suite recorded nine socket permission errors across eight tests and skipped the pinned-SDK protocol test.
  - Finishing notes: Ran the full TCP suite on SDK 2.3.0 and in an isolated environment pinned to upstream commit `77001c96f9507be0f4d009b83210a384a5e08bda`. Each suite reported 148 passes and one dependency-specific skip. Authenticated Claude Code 2.1.335 listed `character-protected-edit` as an MCP skill on the current integration.
  - Lesson learned: Verify runtime discovery in an interactive Claude Code session. SDK 2.3.0 supports the default server path, while this prototype depends on the isolated upstream revision.

Fresh-client acceptance tracking: [Issue #25](https://github.com/penica/character_mcp/issues/25) · [PR #26](https://github.com/penica/character_mcp/pull/26).

- `[x]` Implement client context discovery, guide transport and binding mismatch contract. [Plan](docs/handoffs/fresh-client-acceptance.md#contracts-and-discovery)
  - Discovery transport and compatible binding errors integrated. Review must add the exact nested binding, destination, workflow and guide fields required by the handover, preserving the initial field aliases for runner compatibility.
  - Finishing notes: Published typed context, exact recovery calls and local guides. Discovery keys distinguish binding, restrictions and configured workflow capability. Lesson learned: send the server-assigned IDs and next call with a binding error.
- `[x]` Publish client contracts and executable examples for staging, packets, replay, export and lifecycle tools. [Plan](docs/handoffs/fresh-client-acceptance.md#contracts-and-discovery)
  - Verify typed output schemas for stage_project_inputs and prepare_candidates at the integration boundary. Add MCP-readable bootstrap, fixture and readback guides and release note.
  - Finishing notes: Added mode guides and typed public response envelopes with native export image content. Verified the guide cases through MCP fixtures. Lesson learned: independently pin artifact stage evidence and actual generation receipts.
- `[x]` Publish typed image/generation tool contracts, mode examples and tested field handoffs. [Plan](docs/handoffs/fresh-client-acceptance.md#contracts-and-discovery)
  - Finishing notes: Added numeric geometry and typed output descriptions and verified image content, direct/padded placement, RGB replay and stubbed receipt fixtures. Lesson learned: use native image content alongside structured paths.
- `[x]` Build isolated per-run validation service, fixture and independent readback. [Plan](docs/handoffs/fresh-client-acceptance.md#validation-service)
  - Finishing notes: Verified independent run roots, persistent restart recovery, native image readback, lifecycle handoffs and missing owner approval rejection through Streamable HTTP fixtures. Lesson learned: bind lifecycle review to the same synthetic project file exported by the run.
- `[x]` Integrate public MCP runbook, deploy reviewed revision and verify ordered acceptance. [Plan](docs/handoffs/fresh-client-acceptance.md#ordered-acceptance)
  - Produce the MCP-readable ordered runbook using the public fixture manifest, exact response references, independent pixel checks, negative expectations, two generation exercises, and owner-gated publication. Coordinator verifies the live route and writes only to the validation binding.
  - Correct conflicting unbound-inventory assertions in the new guide tests. The unbound server exposes only discovery tools. Keep existing server behavior and verify the combined suite.
  - Deployed the GitHub-pinned build and verified 142 tests, discovery, isolation, revision/staging, packets, replay and both actual generation workflows. Completed both exact owner-approved edits and both synthetic publications. Independently verified active members, archived manifest and members, derived overviews, retries, and the final read-only Daisy staging plan.
  - Lesson learned: Save the exact approval and resume arguments across pauses, then verify every artifact through pinned readback. [Deployed verification](docs/handoffs/fresh-client-deployed-verification.md)


Project-file workflow tracking: [Issue #24](https://github.com/penica/character_mcp/issues/24).
- `[x]` Implement project configuration and `stage_project_inputs`. [Contract](docs/handoffs/project-job-files.md#stage-project-inputs)
  - Inspected deployed discovery and verified all three Daisy back-trial input pins read-only. Add isolated fixture staging and prove source-packet interoperation before export.
  - Native HTTP staging of copies of the three exact Daisy inputs produced three native crops and a contact sheet. The integrated review verified completed retries after originals moved and supported path-shaped Asset MCP IDs in the operator map.
  - Finishing notes: Native HTTP returned three native crops and a contact sheet from exact staged paths. All 113 stage milestone tests passed on the host.
  - Lesson learned: A sealed retry should verify the persisted packet and source provenance independently of mutable project inputs.
- `[x]` Implement `export_job_results` and chat preview. [Contract](docs/handoffs/project-job-files.md#export-job-results)
  - The base stage tool passed focused public MCP tests and real HTTP fixture interoperation. Implement export on this integrated base and address the two recorded stage review fixes.
  - Final review requires role-scoped destinations, server-configured Markdown enablement, explicit verified destination hashes in receipts, and actual chat thumbnail geometry alongside the full-resolution project path.
  - Finishing notes: Verified four exported artifacts, native preview geometry, full-resolution paths and byte read-back in a configured synthetic prop project. Late conflict, interrupted batch, competing writes and role-specific destinations passed.
  - Lesson learned: Plan identity excludes destination occupancy so identical partial writes converge without overwriting conflicting bytes.
- `[x]` Add exact crop placement and public workflow regression. [Contract](docs/handoffs/project-job-files.md#exact-crop-placement)
  - The baseline TCP fixture reproduced RGB rounding at partial alpha under exact landmark translation.
  - Build on integrated staging and export. Verify the three-file stage fixture and a protected edit round trip on the prop layout. Close the brief export review requirements before exercising that round trip.
  - Finishing notes: Exact six-pixel RGBA placement, edge, opacity, padding and invalid geometry passed. The native HTTP round trip changed four intended RGB pixels, zero outside permission or inside exclusions, and preserved base alpha, seed, approved file and active manifest.
  - Lesson learned: At native scale, copy RGBA pixels directly. Reserve premultiplied filtering for actual resizing.
- `[x]` Adapt the existing revision preparation tool and verify the full workflow. [Contract](docs/handoffs/project-job-files.md#revision-and-integration)
  - Implements the operator-bound adapter and exact 12:59 to 13:00 fixture in a dedicated branch. Candidate preparation shares export’s project lock and retains its own candidate lock. Integration follows the protected-edit round trip.
  - Finishing notes: Passed all 129 tests and Ruff. Native HTTP seeded one non-image member, archived the prior file and its sidecar, and returned the same completion receipt on retry. Project adapter tests covered 12:59 to 13:00, authorization, conflicts and recovery.
  - Lesson learned: Keep export and project revision writes under the same advisory project lock. Preserve the reusable preparation engine and candidate-folder locking.
- `[x]` Implement manifest-backed `prepare_candidates` for MCP and CLI. [Issue #18](https://github.com/penica/character_mcp/issues/18) · [Implementation plan](docs/handoffs/prepare-candidates.md)
  - Reuse the Daisy core in a standalone module. Preserve archived and approved data, bind apply and resume to the reviewed timestamp and digest, verify disposable fixtures, and document the workflow.
  - Milestone 1 adopts the common plan/write interface while retaining a distinct resume action. All four source CLI fixtures passed. Read-only previews of private copies of Body, Face, and Wardrobe produced batches of eight, eight, and five members.
  - Finishing notes: Verified four CLI and five MCP tests. The fixture archived three files and verified both next-minor seeds.
  - Lesson learned: Bind the reviewed archive minute and normalized arguments into the shared plan digest so recovery identifies one batch.
- `[x]` Implement immutable `prepare_approval_set` packets. [Issue #20](https://github.com/penica/character_mcp/issues/20) · [Contract](docs/handoffs/asset-lifecycle.md#approval-packet)
  - Seven focused tests passed. Review found that the same basename must be accepted in the separate review-copy and publication directories. Keep collision checks within each destination namespace and add a same-basename fixture. Verify completed retry against the sealed packet and reviewed digest even after working files or the prior active manifest have moved. Tampered copies and mismatched plans must still fail.
  - Finishing notes: Verified mixed revisions, carry-forwards, subset overviews, basename namespaces, and sealed retries after source changes.
  - Lesson learned: A completed retry should verify the sealed packet independently of the mutable inputs used to create it.
- `[x]` Integrate and verify both asset lifecycle milestone 1 tools. [Acceptance](docs/handoffs/asset-lifecycle.md#milestone-1-acceptance)
  - Register both tools for configured edit roots, preserve the default empty inventory and existing tools, and add Streamable HTTP fixture checks for plan, write and retries. Document exact plan and write arguments, recovery and review packet identity.
  - Real loopback MCP discovery and plan/write/retry passed for both tools in a disposable fixture server. The review manifest v1 was verified byte-for-byte, including ordered selection and carry-forward.
  - Finishing notes: Verified the integrated server, reconnect recovery and version 1 review bytes.
  - Lesson learned: Freeze the review format through a real MCP client before assigning the publication consumer.
- `[x]` Implement `publish_approved_set` after milestone 1 packet format is stable. [Issue #21](https://github.com/penica/character_mcp/issues/21) · [Contract](docs/handoffs/asset-lifecycle.md#milestone-2)
  - Implement the documented publication contract against the verified review manifest v1. Use pinned owner evidence, a durable transaction and retryable archive/stage/commit/retire sequence, with the manifest as the commit point. Cover first release, supersession, explicit external derived paths/metadata, concurrent writes and failure boundaries on disposable HP ext4 fixtures.
  - Reserve publication control and temporary path components so no user-declared source or destination can collide with durable transaction state. Cover reservation with a disposable fixture.
  - Validate publication inputs with the immutable v1 review packet intact. Explicitly pinned package or other derivative inputs outside that packet require a declared role and pin. Preserve member identity metadata such as view, angle, and asset ID when selected bytes change, while replacing old revision-specific evidence.
  - Read-only inspection verified the historical Face script digest. Disposable ext4 preflight verified lock, exclusive creation, durable file and directory writes, and same-directory atomic replacement. Read-only checks verified 21 members and three declared derivatives across Body, Face, and Wardrobe.
  - Finishing notes: Verified first publication, supersession, injected interruptions, competing writes, paused old readers, external derivatives, and reserved transaction paths on disposable ext4 roots.
  - Lesson learned: Use the active manifest as the commit point and retain a pinned archive mapping so a paused reader can finish a coherent old snapshot.
- `[x]` Integrate and document approved set publication. [Issue #21](https://github.com/penica/character_mcp/issues/21)
  - Register publication under the configured edit root, preserve default and existing discovery, and run a real HTTP fixture covering plan/write/retry and active manifest pins. Include plan, write and recovery examples, approval attestation and old reader consistency in the canonical skill reference and README. Update the changelog and tool inventory.
  - Finishing notes: Verified 11 tools over loopback HTTP with the edit root and ComfyUI options configured, and no tools with default settings. The live HP Z4 service reported its existing eight tools.
  - Lesson learned: Run socket acceptance outside the coding-pane sandbox and test durable writes on the destination filesystem.
- `[x]` Implement source packet and common artifact I/O. [Issue #13](https://github.com/penica/character_mcp/issues/13) · [Approved contract](docs/handoffs/daisy-artifact-packets.md#source-inventory-native-crops-and-observations)
  - Finishing notes: Verified ten focused tests, including exact decoded crops and sealed packet publication.
  - Lesson learned: Record encoded and decoded identity separately for indexed sources.
- `[x]` Implement byte-exact ordered packet staging. [Approved contract](docs/handoffs/daisy-artifact-packets.md#byte-exact-staging)
  - Finishing notes: Verified eight focused tests, including byte-exact prompt/image read-back and rejection of reversed roles.
  - Lesson learned: A staged graph is inert and can be verified without a ComfyUI submission.
- `[x]` Implement deterministic replay and existing receipt verification. [Approved contract](docs/handoffs/daisy-artifact-packets.md#offline-replay-and-receipt-reconciliation)
  - Finishing notes: Verified six focused tests and archived Elegant r03 plan and write over Streamable HTTP. PNG SHA-256 matched exactly with 1,043 changed inside permission and no protected or frozen-row changes.
  - Lesson learned: Treat deterministic commit replay and GET-only job reconciliation as separate checks.
- `[x]` Integrate the P0 artifact tools and verify the pinned rear fixture through MCP.
  - Register all three tools only under --edit-root and give receipt verification the optional --comfy-url. Preserve empty default discovery and the prior five tools. Add a synthetic Streamable HTTP smoke test and document plan/write calls. Coordinator verifies the archived rear fixture and live deployment.
  - Finishing notes: All 67 tests and Ruff passed, including HTTP discovery, three synthetic packet plans, write, and the independent pinned fixture probe.
  - Lesson learned: Preserve an isolated fixture job root for private historical inputs.
- `[x]` Deploy the verified P0 artifact tools to the LAN endpoint.
  - Use the reviewed published release and dedicated job root. Verify all eight tools over HTTPS and exercise synthetic plan/write for the three new tools. Restore the verified five-tool release if the check fails.
  - Finishing notes: Deployed revision `8e24d00` after GitHub CI passed. The LAN HTTPS client discovered all eight tools and successfully ran source, staging, and replay plan/write with synthetic inputs.
  - Lesson learned: Keep historical fixture inputs in a private scratch root and use disposable fixtures for live deployment checks.
- `[x]` Specify construction, material, turnaround and skill follow-ups. [Handoff](docs/handoffs/daisy-artifact-packets.md)
  - Produce a source-grounded design covering layer construction, protected material patches, turnaround routing and skill requirements. Reuse shared artifact I/O, align, mask, protected edit and review contracts. Record schemas, write boundaries, ordering and fixture acceptance in the handoff index. This entry ends at a reviewed design.
  - Finishing notes: Reviewed the typed designs, synthetic gates, Daisy source map and four progressive skill routes. [Design](docs/handoffs/image-workflow-followups.md#construction)
  - Lesson learned: Verify source attribution and permission before committing any constructed or material donor. Require per-view authority and exact panel read-back for turnaround assembly.
- `[x]` Build native hand-picked edit masks. [Issue #12](https://github.com/penica/character_mcp/issues/12) · [Contract](docs/handoffs/protected-image-workflow.md#mask-builder)
  - Finishing notes: Verified all five focused tests and HTTP interoperability with the aligned donor flow.
  - Lesson learned: Permission and opacity are separate artifacts.
- `[x]` Blend transparent protected donors and preview clipped coverage. [Contract](docs/handoffs/protected-image-workflow.md#protected-editing)
  - Finishing notes: Verified three clipped donor pixels, one over an exclusion, zero saved changes outside permission and unchanged RGBA base alpha.
  - Lesson learned: Coverage must be measured before clipping; successful saved containment can hide lost donor detail.
- `[x]` Add the named local reference-guided Qwen workflow. [Contract](docs/handoffs/protected-image-workflow.md#reference-guided-generation)
  - Finishing notes: Ran a disposable 256×256 reference job through native HTTP on HP Z4. The retained PNG SHA-256 matched the job record and repeated status/submit returned the original prompt ID.
  - Lesson learned: Persist prompt intent before submission and keep raw output separate from the candidate.
- `[x]` Integrate and verify the protected image workflow. [Acceptance](docs/handoffs/protected-image-workflow.md#integration-and-handback)
  - Independently reviewed mask building and transparent donor changes. Five focused tests passed for each module.
  - Wire the mask tool and opt-in Qwen flag, verify synthetic RGB and RGBA workflows through native HTTP, and publish copy-paste examples using actual fields.
  - Finishing notes: Ruff and all 42 tests passed in the integrated snapshot, including the native HTTP RGB and RGBA workflow. README, skill and changelog contain real tool examples.
  - Lesson learned: Use the returned root-relative mask, opacity, alignment and evidence paths directly.
- `[x]` Deploy the verified milestone to the existing LAN service.
  - Finishing notes: Deployed GitHub-verified revision d809f1e and exercised all five tools over the LAN HTTPS endpoint, including RGB and RGBA preservation.
  - Lesson learned: A pinned release directory and separate systemd drop-in preserve the original service unit for rollback.
  - After acceptance and GitHub verification, use a dedicated release checkout and a dedicated job root containing only operator-staged inputs. Keep the existing hostname, loopback listener, LAN proxy rules and journal logging. Verify the advertised tools and synthetic workflow over HTTPS, and retain a rollback to the current unit.
- `[x]` Design multi-image review extensions. [Follow-up context](docs/handoffs/protected-image-workflow.md#integration-and-handback)
  - Design additive approved-reference and named-candidate comparison, same-scale panels, native crops, reference overlay and original-based pixel metrics. Define backward compatibility, bounded payloads and synthetic fixture gates. This entry ends at a reviewed design.
  - Finishing notes: Reviewed the additive request, bounded artifacts and synthetic exact-pixel checks. [Design](docs/handoffs/image-workflow-followups.md#multi-image-review)
  - Lesson learned: Measure pixel preservation against the original. Keep each approved-reference comparison descriptive and independent.
- `[x]` Expand the canonical Character MCP skill to all four tools. [Issue #10](https://github.com/penica/character_mcp/issues/10) · [Reviewed plan](docs/handoffs/four-tool-skill.md)
  - Reviewed the supplied handoff against the implementation. Preserve the existing invocation, add a routing table and per-tool references, and verify contracts, links, and skill discovery.
  - Delegated on `docs/10-four-tool-skill-coder` and independently reviewed the tool routes, status handling, and owner-approval guidance.
  - Finishing notes: Ruff and all 25 tests passed. Codex and Pi discovered the same skill name, and Claude passed standalone skill validation and connected through its plugin.
  - Lesson learned: Keep workflow selection in the entry point and coordinate, retry, and artifact details in the relevant tool reference.
- `[x]` Package cross-agent skills and Streamable HTTP MCP. [Issue #8](https://github.com/penica/character_mcp/issues/8) · [Implementation contract](docs/cross-agent-bundle.md)
  - Delegated on `feat/8-bundle-coder` and reviewed the canonical skill, plugin and Pi manifests, and setup.
  - Finishing notes: Independently validated JSON and YAML, passed all 25 tests, and verified native HTTP with Claude Code, Codex, and Pi in isolated profiles. The bundle is ready for PR review.
  - Lesson learned: Claude Code needs a typed HTTP declaration. Keep that declaration in its manifest and preserve the URL-only config for Codex.

- `[x]` Plan the first four tools. [Issue #1](https://github.com/penica/character_mcp/issues/1)
  - Added an indexed Daisy handoff and a [draft plan](docs/first-four-tools.md) with scope, call behavior, acceptance checks, and open decisions.
  - Reviewed all four proposals and resolved the first tool’s preview confirmation, file scope, and acceptance criteria. Specified the review, alignment, and ComfyUI contracts and acceptance criteria. Maintainer authorized up to three parallel coding tasks.
  - Finishing notes: Recorded an implementation contract and synthetic acceptance checks for each tool before dispatch.
  - Lesson learned: Settling the shared job-root and output contract let the coders work independently.
- `[x]` Implement protected editing and verification. [Approved implementation contract](docs/first-four-tools.md#1-protected-editing-and-verification)
  - Objective: complete a protected edit and pixel check in one application call after owner review of the preview.
  - Scope: opt-in, root-relative PNG editing with an exact-input review ID, binary masks and exclusions, solid color or aligned donor, and verified output in a fresh job directory.
  - Acceptance: exercise both edit modes, exclusions and alpha, stale review and invalid paths, source immutability, and failure without published output. Verify the MCP entry point.
  - Implemented the opt-in tool and ran Ruff plus three passing local tests, including the two-stage Streamable HTTP call and the protected-alpha publication gate. Finishing notes: Independently revalidated discovery, preview, stale-review recovery, and application through Streamable HTTP.
  - Lesson learned: Exact-input review IDs and a fresh output directory keep confirmation tied to its source bytes.
- `[x]` Implement reference alignment and resizing. [Implementation contract](docs/first-four-tools.md#2-reference-alignment-and-resizing)
  - Implement the repository-owned tool module and synthetic acceptance tests on a dedicated branch and worktree. Coordinator will verify MCP integration.
  - Delegated on `feat/1-reference-alignment`. Reviewed the implementation and independently verified all five focused tests.
  - Finishing notes: Verified structured transform and PNG provenance over Streamable HTTP.
  - Lesson learned: Pixel-center transforms need an explicit conversion to Pillow’s corner-coordinate sampling.
- `[x]` Implement local ComfyUI generation. [Implementation contract](docs/first-four-tools.md#3-local-comfyui-generation)
  - Implement the repository-owned tool module and synthetic acceptance tests on a dedicated branch and worktree. Coordinator will verify MCP integration.
  - Delegated on `feat/1-comfy-generation`. Reviewed the implementation and independently verified nine focused tests plus a real 8×6 ComfyUI PNG, exact color, output hash, and retry behavior.
  - Finishing notes: Verified opt-in registration and status over Streamable HTTP.
  - Lesson learned: Persist the submission record before the POST so an ambiguous response cannot trigger a duplicate job.
- `[x]` Implement review images and evidence. [Implementation contract](docs/first-four-tools.md#4-review-images-and-evidence)
  - Implement the repository-owned tool module and synthetic acceptance tests on a dedicated branch and worktree. Coordinator will verify MCP integration.
  - Delegated on `feat/1-review-images`. Reviewed the implementation and independently verified all five focused tests.
  - Finishing notes: Verified inline preview, evidence, and artifact paths through Streamable HTTP.
  - Lesson learned: Small inline previews spare the caller a file fetch while retaining full-size evidence on disk.
- `[x]` Return actionable errors from the first tools.
  - Reviewed the dedicated coder's changes and independently verified stale review, invalid landmarks, malformed UUID, and redaction of unexpected details.
  - Finishing notes: The combined suite passed 25 tests and Ruff.
  - Lesson learned: The MCP SDK masks ordinary exceptions. Expose only authored recovery messages at the tool boundary.
- `[x]` Review and integrate the four-tool release branch. [Issue #1](https://github.com/penica/character_mcp/issues/1)
  - Reviewed and integrated coding-agent changes. Local Ruff, 25 tests, and synthetic live ComfyUI acceptance passed.
  - Finishing notes: Independently checked the exact branch head and the successful [hosted lint and smoke tests](https://github.com/penica/character_mcp/actions/runs/46916131112). [PR #7](https://github.com/penica/character_mcp/pull/7) merged into main at `e333106` and GitHub closed issue #1.
  - Lesson learned: Merging the integrated release also included the earlier CI branch and closed its separate PR.
- `[x]` Establish repository task tracking.
  - Added the task log and documented status transitions and required notes in `AGENTS.md`.
  - Finishing notes: Verified that both files use the exact same four markers.
  - Lesson learned: Use inline code for custom markers so Markdown displays them literally.
- `[x]` Require GitHub publication at handoff.
  - Added the publication rule to `AGENTS.md` and included both guides in the documentation pull request.
  - Finishing notes: The rule calls for checking that the local branch matches the published branch and reporting any publication blocker.
  - Lesson learned: Publishing a topic branch makes changes available for review while keeping the main-branch review workflow.
- `[x]` Validate pull requests with GitHub Actions. [Issue #3](https://github.com/penica/character_mcp/issues/3)
  - Added Ruff and a Streamable HTTP smoke test to the pull request workflow.
  - Documented when to review CI coverage. Verify the hosted check before requiring it for merges into `main`.
  - [Hosted CI](https://github.com/penica/character_mcp/actions/runs/46908645956) passed lint and the smoke suite. PR #7 landed the workflow on main and included PR #4. The [post-merge run on main](https://github.com/penica/character_mcp/actions/runs/46995939251) also passed.
  - Finishing notes: Verified that [ruleset 28615328](https://github.com/penica/character_mcp/rules/28615328) is active on `main` and requires the `Validate Character MCP` check from GitHub Actions.
  - Lesson learned: Verify the rules applied to the branch separately from the workflow run result.
- `[x]` Document GitHub issue review and closeout.
  - Updated `AGENTS.md` and `CONTRIBUTING.md` with handoff and pre-release review instructions.
  - Finishing notes: Verified that both guides tie closure to acceptance criteria and a recorded outcome.
  - Lesson learned: Verify the issue state after merging a PR with a closing keyword.

Deployed pilot evidence and approval outcomes are recorded in the [T01–T20 acceptance audit](docs/handoffs/pilot-deployed-acceptance.md).
