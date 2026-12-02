# First Four Character MCP Tools

**Status:** Draft for maintainer review. [Work tracking](https://github.com/penica/character_mcp/issues/1) · [Daisy handoff](handoffs/daisy-production-tooling.md)

## Common contract

Use the Daisy scripts as implementation references. Adapt the relevant logic into Character MCP modules and verify it from a fresh checkout with declared dependencies and synthetic job inputs. Daisy assets can be supplied as job inputs.

Each tool should complete a job step in one call where runtime and review allow. The calling agent supplies the assets and decisions the server cannot infer safely. Use documented defaults for routine options. Scope file access to configured project roots, write outputs under a job directory, and preserve the original inputs. Return a machine-readable status, artifact references, provenance, verification, and a specific recovery action when something fails. Share artifact references between tools so the agent can reuse results without reconstructing paths or metadata. Technical verification supports human review. Artistic and release approvals remain owner decisions.

## 1. Protected editing and verification

- **Scope.** Adapt the Daisy masking toolkit's relevant logic into Character MCP for background replacement or aligned interior editing on an immutable PNG. Take a base, an edit definition, and the hand-picked mask with explicit exclusions.
- **Call and result.** A preview request returns an overlay and a reference to the exact inputs reviewed. An apply request consumes that reference and the review decision, writes a new image, reopens it, and returns the output, hashes, and outside-mask change count. Any outside-mask change fails verification. Byte-level input changes invalidate prior review.
- **Acceptance.** Synthetic tests cover an inside-only edit, a changed protected pixel including alpha, mask exclusion, mismatched dimensions, and stale review. Verify source hashes remain unchanged and failure produces no verified output.
- **Decide.** Who may confirm the overlay review and how confirmation is conveyed.

## 2. Reference alignment and resizing

- **Scope.** Place a source on a fixed target canvas using paired landmarks. Start with a landmark-based similarity transform. Leave perspective and local warp for separate designs.
- **Call and result.** Supply the source, canvas geometry, and landmark pairs. Return the aligned image, transform, landmark residuals, and source/output hashes. Use an antialiased resampler and preserve alpha.
- **Acceptance.** Recover known translation, rotation, and scale from synthetic fixtures. Reject degenerate landmarks and verify dimensions, edge behavior, and residuals using explicit tolerances.
- **Decide.** Confirm the first transformation and its acceptance tolerances.

## 3. Local ComfyUI generation

- **Scope.** Run a workflow from an operator-configured allowlist on the local ComfyUI instance. Supply workflow ID, references, and supported parameter overrides.
- **Call and result.** Check service and queue state, submit once, and return a job reference. Allow status lookup by that reference when the run outlasts the call. On completion, retain inputs and hashes, settings including seed, the executed graph, and raw outputs. Repeated requests with the same submission key recover the existing job rather than submit again.
- **Acceptance.** Use a fake ComfyUI service to verify busy and unavailable behavior, retries, terminal failures, and provenance. Verify an approved synthetic workflow on the local instance before enabling the tool for production jobs.
- **Decide.** Select the initial workflow and define the queue policy and job retention.

## 4. Review images and evidence

- **Scope.** Generate same-scale comparisons and optional detail crops from a base and result. Accept an optional mask or prior verification reference.
- **Call and result.** Return the labeled comparison, crop artifacts, original hashes, and machine-readable report. Include exact pixel results when applicable and state when geometry prevents a pixel comparison.
- **Acceptance.** Test identical inputs, a known pixel difference, equal crop coordinates at equal scale, and dimension mismatch. Verify evidence references the actual files and leaves them intact.
- **Decide.** Confirm the default layout, maximum preview size, and crop coordinate convention.

## Proposed sequence

Start with protected editing, then add review evidence to validate the shared artifact contract. Add alignment next and local generation after the permitted workflow and queue policy are agreed. Keep implementation tasks unstarted until each contract and its acceptance criteria are approved and recorded in `TASKS.md`.
