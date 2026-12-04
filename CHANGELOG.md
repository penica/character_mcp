# Changelog

User-facing changes are recorded here. Versioning and release steps are described in [CONTRIBUTING.md](CONTRIBUTING.md).

## Unreleased

### Fixed

- Accept configured content-addressed asset IDs in Blender transfer grants and verify them against the exported source hash. [Issue #135](https://github.com/penica/character_mcp/issues/135)

### Changed

- Install the Blender exchange peer from the independent Blender MCP repository. Character retains its exchange tools and v1 packet protocol. [Migration and acceptance](docs/handoffs/blender-character-exchange.md)

### Added

- Support zero-strength maps and input-free same-model baselines in Z-Image Turbo structure control, including durable batches. [Issue #142](https://github.com/penica/character_mcp/issues/142)

- Add opt-in Blender exchange for a bound Character project job, including receipt-authorized structural staging and pinned reverse exports that preserve registry approval scope. [Issue #135](https://github.com/penica/character_mcp/issues/135)

- Add a standard-library mailbox transport for pinned, bounded artifact packets with atomic publication and verified retries. [Issue #135](https://github.com/penica/character_mcp/issues/135)

- Add opt-in pinned native image comparisons and deterministic regional and eight-view review cards with mirror and duplicate evidence. [Issue #129 E/F](https://github.com/penica/character_mcp/issues/129)

- Add opt-in validation and sealed staging for renderer-neutral structural exchanges, with byte-exact sources and explicit conditioning PNG recipes. [Issue #129](https://github.com/penica/character_mcp/issues/129)

- Add opt-in durable generation batches with pinned plans, server-side scheduling across disconnects and restarts, single-job recovery, selective retries, and sealed evidence export. [Issue #129](https://github.com/penica/character_mcp/issues/129)

- Offer an opt-in generation readiness guide backed by an operator-pinned disposable job report. [Issue #129](https://github.com/penica/character_mcp/issues/129)

- Support reviewed, byte-local Markdown maintenance with workstream classes, exact template grants, digest-pinned instruction changes, and exact checksum verification. [Issue #121](https://github.com/penica/character_mcp/issues/121)

- Discover and read project registries through the existing Character MCP connection. Large JSON registries support hash-pinned paging, and one shared registry can hold distinct grants for several release roots. [PR #119](https://github.com/penica/character_mcp/pull/119)

- Allow exact manifest-backed registry destinations for the first regional v1.2 release. Publication binds the computed IDs and configured row metadata to the pinned owner decision. [Issue #115](https://github.com/penica/character_mcp/issues/115)
- Add an opt-in, schema-derived summary for one registered tool through `get_context`. [Issue #110](https://github.com/penica/character_mcp/issues/110)

- Add an optional local post-merge housekeeping report for primary-main fast-forwards. [Issue #112](https://github.com/penica/character_mcp/issues/112) · [Host installation](docs/local-housekeeping.md)
- Let operators opt into all qualified generation workflows on disposable validation runs, including an exact Real-ESRGAN model path. [Issue #87](https://github.com/penica/character_mcp/issues/87)
- Bundle the portable Z-Image Turbo Union API template and the experimental FLUX.2 comparison graph with validation replay instructions. [Issue #87](https://github.com/penica/character_mcp/issues/87)
- Add opt-in Real-ESRGAN 4× detail enlargement with a pinned RGB source, model verification, bounded output geometry and recoverable generation receipts. [Issue #87](https://github.com/penica/character_mcp/issues/87)
- Add opt-in Z-Image Turbo Union generation from one pinned pose, depth or contour map, with model and node preflight and recoverable output receipts. [Issue #87](https://github.com/penica/character_mcp/issues/87)
- Add an offline FLUX.2 reference graph helper and document local pose, depth and contour readiness. [Issue #87](https://github.com/penica/character_mcp/issues/87)
- Add bounded `generate_variations` on FLUX-enabled job endpoints, with serial ComfyUI admission, stable child UUIDs and seeds, and restart recovery. [Issue #87](https://github.com/penica/character_mcp/issues/87)
- Configure publication member IDs as a project prefix plus verified encoded SHA-256. Publication, governance, and release validation agree on exact registry mappings and report pending registration separately from identity conflicts. [Issue #89](https://github.com/penica/character_mcp/issues/89)
- Stage and restore native crops through the Qwen-enabled `regional_generation` MCP tool. Restore verifies the server's completed generation receipt and returns pinned donor and protected-edit preview arguments.
- Add opt-in FLUX.2 Klein image-to-image and two-reference generation with exact PNG pins and recoverable raw output receipts.
- Add opt-in FLUX.2 Klein text-to-image with exact graph pins, local dependency checks, and UUID-based recovery.
- Add opt-in Qwen masked and reference inpainting with pinned generation masks, recoverable raw PNG receipts, and protected regional restore.
- Prepare and verify protected native outpaint through `canvas_geometry`, with separately pinned generation and border permission masks. The tool also exposes bounded deterministic Lanczos enlargement.

- Append verified release status to the two protected Daisy documents through exact target and release grants. Completed publication results include the receipt SHA-256.

- Record verified owner decisions from completed active publications in explicitly granted approval registries, and remove exact retired checksum entries with archived proof.

- Add an isolated lifecycle validation mode with a fresh-client MCP runbook, exact release and documentation grants, and independent archive and native panel readback.

- Report disposable project lifecycle acceptance and commit-pinned logs in a separate GitHub Actions workflow.
- Publish and supersede project releases using an exact pinned owner decision. Recover the same publication after an interrupted write or lost response.
- Seal optional native overview strips with ordered panel evidence and publish the exact verified bytes to configured release or external destinations.

- Add project-scoped sealed review discovery, read-only publication intent plans, and durable caller-attested owner decisions with explicit approval scopes.
- Extend project governance with exact grants for Markdown sections, published registry transitions, historical path mappings, and targeted checksum updates. Controlled writes return document and receipt pins.
- Add opt-in repository and release validation with scoped archive and derivative checks, pinned baseline comparison, and optional job reports.
- Configure bounded validation work for large pinned files and grant exact manifest pins for linked legacy archives.
- Default `get_context` to compact binding, tool and path discovery with `guide_calls` and disposable validation routing. Request `get_context({"detail":"full"})` for public policies, diagnostic limits and the legacy `guides` alias.
- Seal an optional native PNG strip in approval packets with an ordered member subset and exact per-panel pixel verification.
- Record immutable exported sets with exact member pins, image verification verdicts, owner scope, outstanding actions and portable evidence recovery.

- Add an owner-attested continuation for existing disposable r03 HTTPS runs, with an exact coordinator apply handoff and a separate committed-apply evidence pass.

- Add a Git-backed Codex marketplace for the canonical Character MCP skill and the existing production HTTPS connection. Document isolated installation, upgrades, and loopback development.
- Add opt-in strand diagnostics, guarded mask-repair suggestions and exact pixel weight evidence for protected edits. Donor preparation supports incoming opacity independent of exterior restoration.

- Add opt-in compact edit masks with directional opacity gradients, curved variable-width strokes, per-feature feathering, pinned mask imports, and revisions by component ID.
- Add opt-in `govern_project` for pinned candidate and QC registration, development status, development decisions, and narrowly authorized registry updates. Writes return durable readback receipts.

### Deployment

- Rolled out the accepted r02 build `3a6a2ededa6a016dca1d6c4ea57705f6c7694639` to Daisy production. HTTPS checks verified 22 tools, the existing binding, published Master Body members, working seeds, and plan-only Back staging. The previous build is available for rollback. The GitHub changes are tracked in [PR #47](https://github.com/penica/character_mcp/pull/47).

### Changed

- Clarify 15 MCP tool descriptions and the protected-edit workflow guide so callers can identify prerequisites, pass verified artifacts to the next tool, and stop at the required approval points. [Issue #122](https://github.com/penica/character_mcp/issues/122)

- Share local schema definitions for repeated mask and feature selection inputs, and advertise edit-record placement crops as fixed-length integer arrays. Runtime validation continues to enforce each tool's existing geometry rules.

- Native image analysis supports full pinned PNGs with exact tiled coverage, global components across tile edges, and optional pinned JSON reports.
- Add a disposable 1024 × 1536 r03 coordinator rehearsal with an exact owner review stop and a separate post-apply developer mode using synthetic test consent.
- Recover sealed protected previews by job-bound request ID after a reconnect, with bounded inline delivery and pinned inspection calls.
- Add read-only protected workflow resumption from bound records, sealed receipts, and portable project evidence.

- Publication writes require a caller-attested owner decision for the exact `publication_review_sha256` returned by a read-only plan. The digest binds destinations, sealed bytes, prior archive and retirement, and applicable policy. Completed legacy receipts remain replayable, and unfinished legacy journals support explicit owner-reviewed recovery.
- Operator project configuration can require lowercase dotted `v.X.Y` or undotted `vX.Y` filename tokens for selected members and new derivatives. The legacy defaults and historical filenames are preserved.

- Document MCP-only Codex discovery, native preview verification, and the owner-approval pause on a disposable validation run.
- Document the r02 independent coverage checks, bounded diagnostic review, and migration paths for existing protected-edit clients.

- Add opt-in portable evidence indexes, compact edit-record bundle references, and bulk project-only reconciliation through `export_job_results`.

### Fixed

- Include all registered `comfy_generate` workflow IDs in the compact tool summary.
- Resume sealed strand previews with apply arguments that match the advertised protected edit schema.
- Report read-only color diagnostics for PNGs with a valid RGB ICC profile and gAMA or cHRM fallback. Comparisons include the differing declarations and omit write arguments.
- Restore discovery tool schema generation on Python 3.11.
- Report structured PNG header mismatches during color comparison and return read-only evidence for valid declarations that cannot be normalized.
- Show the configured project publication filename token independently of lifecycle authorization.
- Collect pinned inspection ROIs, native review crops, and exact 16-bit compositor-weight PNGs in authorized automatic evidence bundles.

- Publish image coordinate inputs as fixed-length numeric arrays so Codex can render numeric elements.

- Verify exact archived AppleDouble and XMP sidecars through project `inspect_file` with `preview: false`, returning byte count and SHA-256 against the completed candidate archive index.

- Accept whole-valued JSON numbers in alignment placement, mask points and review crop coordinates. Return file SHA-256 pins for saved review comparison and crop PNGs.

### Added

- Review ordered panels at native scale and inspect verified defect boxes with bounded magnified detail. Opt-in review packets provide portable PNG and report pins for export.

- Measure independent feature coverage in protected previews using pinned native geometry, exact proposed samples, advisory color matches, and bounded evidence crops.

- Opt in to the r02 synthetic validation fixture and serve it under a configurable validation route prefix. The MCP runbook covers its exact preview oracle, owner gate and pinned continuation.

- Select native feature masks inside a pinned ROI with hard exclusions, ordered refinements, and optional matte and overlay evidence.

- Inspect PNG IHDR, alpha representation and color declarations. Use bounded header or hash mode for oversized encoded PNGs without decoding pixels.
- Compare and normalize pinned job PNGs to a reference color declaration with explicit untagged sRGB assumptions, verified sample-preserving relabels or RGB ICC transforms, and byte-exact alpha preservation.
- Analyze pinned native PNG regions with optional binary mask and aligned comparison, exact and tolerance counts, bounded components, and a verified job-local mismatch diagnostic.
- `record_edit` can verify protected-edit receipts. Operator-enabled automatic QC bundles collect pinned evidence from versioned records and receipts through the existing reviewed export flow.

- Opt-in `protected_edit` review receipts pin proposed images and coverage. Receipt-backed applies attest to the exact review and recover the same verified candidate and receipt after an interruption or lost response.
- `get_context` reports effective public binding policies, registered workflow and file limits, and a deterministic tool schema fingerprint.

- Fresh validation runs include a dedicated T17 external-overview release with pinned review inputs and exact grants for supersession and external archive readback through the normal MCP bootstrap.

- Fresh validation runs include synthetic Travel Kit inputs and independent pixel expectations, with MCP-only Phase 4 acceptance calls for T01–T20 and a pinned synthetic Asset mapping.

- Immutable, versioned edit provenance with pinned evidence and separate technical and artistic decisions. Configured QC export bundles add a hash index, generated Markdown summaries, and ordered named PNG previews.

- Bound, read-only release, candidate, QC, job and mapped Asset discovery with verified SHA-256 snapshots. Context reports registered capabilities, unavailable reasons, limits and job retention.
- Operator-configured external derivative paths and SHA-256 pins per project release, with verified archival and retry through the existing publication transaction.

- Operator opt-in for project-relative approval and publication of exact exported bytes. The existing lifecycle tools accept a project ID and enforce configured release and review paths.
- Inspection, exact edit previews, and saved review PNGs share a versioned decoded-pixel SHA-256 alongside file hashes.
- Pinned edit-mask revisions with editable geometry changes, bounded morphology, inward opacity, and verified native difference overlays.
- Advanced `review_images` with ordered panels, native crops, diagnostic views, selectable MCP PNG output, and exact named protection, exclusion, background and alpha checks with violation boxes and decoded-pixel pins.
- Replay pinned RGB/RGBA protected edits with `protected_composite_v1`, with separate decoded pixels, encoded bytes, ICC, protection, and alpha evidence.

- MCP initialization instructions direct Character MCP requests to `get_context`, which provides calls for loading the canonical protected-edit workflow and its named references through `get_tool_guide`. Both discovery tools advertise the MCP read-only hint.
- Prepare aligned donors with matte cleanup, inward feather, pinned restoration evidence, and exact old-silhouette restoration for protected preview.
- Read-only `inspect_file` for bound project and job files, with optional byte pinning, document readback, PNG pixel samples, and native MCP previews and crops.

- Opt-in bidirectional feature coverage with native region boxes, a review overlay, and selectable strict apply conditions.

- Opt-in exact protected-edit preview with full-resolution artifacts, native details, and decoded-pixel verification on apply.

- Opt-in `--serve-skills` prototype for the canonical Character MCP skill and its references via SEP-2640 with a compatible staging SDK.

- Typed MCP result envelopes for project input staging and candidate preparation, plus client guides for starting an isolated validation run, reading its fixture manifest, and independently checking stored files and decoded PNG pixels.
- Standalone Character MCP server with Streamable HTTP and standard request and lifecycle logging.
- Loopback endpoint at `http://127.0.0.1:8765/mcp` with a configurable port.
- Contribution, conduct, security, and release policies.
- Opt-in protected PNG editing with a review overlay, exact-input review ID, and protected-pixel verification.
- Opt-in landmark-based reference alignment and same-scale comparison with alpha-aware pixel evidence.
- Opt-in local ComfyUI generation with a bundled solid-color workflow, idempotent submission, and retained provenance.
- Native polygon and stroke mask building with exclusions, opacity maps, and geometry evidence.
- Protected donor alpha blending, optional opacity maps, and preview evidence for clipped donor coverage.
- Opt-in `qwen_reference` workflow with an ordered target and two references, submission recovery, and raw candidate provenance.
- Opt-in artifact tools for source inventories and native crops, byte-exact ordered staging, and deterministic replay or receipt verification. Plans are read-only and writes require the matching plan digest.
- Shared image workflow skill with local Claude Code and Codex plugins, a Pi package, and native Streamable HTTP setup.
- Opt-in candidate preparation with reviewed archive and seed writes, resumable batches, and verified receipts.
- Opt-in immutable owner-review packets with pinned selections, optional PNG overviews, and version 1 review manifests.
- Opt-in approved-set publication with caller-attested approval, an atomic active manifest switch, verified supersession archives, and retryable writes.
- Opt-in project and job binding with byte-exact project image staging into sealed job packets.
- Pinned project export for candidate PNGs and QC evidence, with resumable batch writes and an optional inline preview.
- Exact native crop placement preserves RGBA pixels at 1:1, with explicit padding and resize geometry and optional source opacity.
- Project exports enforce role-scoped destinations and operator-enabled Markdown. Receipts include read-back hashes and emitted preview dimensions.
- Completed staging retries verify sealed job packets after source files move. Operator mappings accept path-shaped Asset MCP IDs.
- Candidate preparation accepts an operator-bound project ID and exact authorized project-relative release and working directories. Reviewed project writes share export's lock and retain the existing candidate recovery flow.

The default server configuration advertises zero tools.
