# ComfyUI Production Expansion Phase 1

Approved scope and tracking are recorded in [issue #129](https://github.com/penica/character_mcp/issues/129). The [Phase 0 baseline](https://chatgpt.com/space/page_19775c7607ac81918c0769ca7c40bf2d) covers the active HP Z4 stack, existing qualification and deferred installers.

## Work and dependencies

- [x] A · Reopen current production discovery. Reproduce all nine recipes on a disposable binding through the live gateway. Include exact executed graph, model, input and output pins, device, timing, memory and recovery data. Readiness must distinguish installed, configured, tested and production-qualified.
- [x] B · Qualify Z-Image contour, pose and depth after receipt and telemetry capture work. Use matched controls, fixed seeds, zero-strength and no-control comparisons. Measure adherence, polarity and alignment independently.
- [x] C · Qualify SAM3.1 and BiRefNet with installed nodes. Exercise prompted selection where supported, narrow structures, holes, transparent edges and exclusions. Validate the mask handoff with manual corrections and separate permission authority.
- [x] D · Identify exact Qwen Edit 2511, multiple-angle LoRA and Lightning pins and licenses before running. Score eight orientations against a synthetic asymmetric reference and distinguish rotation, reflection, duplicate views and camera elevation.
- [x] E · Implement deterministic native-region segmentation and geometry/appearance QC. Verify against independent numeric fixtures, with exclusions and explicitly authorized changes.
- [x] F · Implement ordered multi-view review and reference cards. Reuse deterministic review layout and E metrics where useful. Test scale, provenance, crop and order using pinned sources.
- [x] G · Implement durable generation batches on a synthetic backend. Reuse per-generation keys and receipts. Check ambiguity, restart, pause, active jobs, and selective retry before gateway integration qualification.
- [x] H · Implement and document the producer-neutral structure exchange specification. Verify precision, coordinate declarations and input/output pins. Unsupported formats require an explicit finding and a separate proposal where a dependency is needed.
- [x] Integrate code and run the complete local suite plus disposable public MCP acceptance. Publish evidence, exact deploy and rollback instructions, and an independent coordinator workflow. Production deployment is separately authorized.

E/F, G and H proceed independently. A–D use one serialized GPU lane. E/H method contracts should share native-coordinate and artifact-pin conventions at integration. G may use fake jobs while A–D hold the live lane. Do not equate any GPU output with artistic or production acceptance.

## Operational limits

Use only the existing models, nodes, worker and handoff gateway. Preserve the existing Blender setup. Do not change GPU scheduling. Do not resume a paused Daisy batch and do not stage Daisy images for this qualification. Check disk free, queue, and evidence budget before each group. Preserve earlier evidence and avoid new model copies. Capture cold timings only when model state is known rather than evicting an active workload. Distinguish sampled peaks from actual allocator peaks.

Keep backend graph/API experimentation limited to versioned, reviewed fixture recipes and local disposable artifacts. The public Character MCP interface must continue to reject arbitrary caller-supplied graphs. Store production credentials, host-sensitive endpoint details and owner project files outside Git.

## Phase 1 storage intake

Initial readback on 2026-12-04 showed 91,867,394,048 bytes available (about 85.6 GiB) on the shared ext4 volume. Recompute before every batch. Keep a working reserve of at least 23 GiB for rollback and existing operations. Estimate fixture bytes, peak scratch, output files, retained graph pins, logs and images before submission. Cap individual synthetic sweeps to the planned sample count and stop submitting if actual spend exceeds the estimate. Retain the completed evidence. Avoid repeating large model files in evidence packages.

For future growth, add a dedicated SSD for model or validation data after identifying and approving the drive. A 1 TB volume is an initial sizing option based on the 170 GiB model inventory and headroom for isolated staging and retained evidence. Verify current growth and backups before purchase or migration. The existing non-root disks are outside this phase; no mounts or deletions are needed.

## Release candidate evidence

- [Runtime results and quality limits](comfyui-phase1-runtime.md)
- [Combined fresh-client acceptance and exact MCP requests](comfyui-phase1-fresh-acceptance.md)
- [Coordinator and interoperability handover](comfyui-phase1-coordinator.md)
- [Exact rollout and rollback procedure](comfyui-phase1-rollout.md)

The requested Phase 1 workstreams completed on disposable fixtures. Depth occlusion fidelity, consistent Qwen eight-view geometry, controlled cold-start measurements and true allocator peaks remain unqualified. Production rollout requires separate owner authorization.
