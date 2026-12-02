# First Four Character MCP Tools

**Status:** Implementation plan approved for protected editing after specification review. Tools 2–4 remain draft contracts. [Work tracking](https://github.com/penica/character_mcp/issues/1) · [Daisy handoff](handoffs/daisy-production-tooling.md)

## Common contract

Use the Daisy scripts as implementation references. Adapt the relevant logic into Character MCP modules and verify it from a fresh checkout with declared dependencies and synthetic job inputs. Daisy assets can be supplied as job inputs.

Each tool should complete a job step in one call where runtime and review allow. The calling agent supplies the assets and decisions the server cannot infer safely. Use documented defaults for routine options. Scope file access to configured project roots, write outputs under a job directory, and preserve the original inputs. Return a machine-readable status, artifact references, provenance, verification, and a specific recovery action when something fails. Share artifact references between tools so the agent can reuse results without reconstructing paths or metadata. Technical verification supports human review. Artistic and release approvals remain owner decisions.

## 1. Protected editing and verification

- **Scope.** Implement `protected_edit` using repository-owned Python and Pillow. Enable it only with an operator-configured edit root. The first release handles same-size 8-bit RGB/RGBA PNGs and native-size 8-bit binary L-mode PNG masks. White permits editing and an optional white exclusion mask takes precedence. Output pixels use hard boundaries. Feathering remains a future contract.
- **Inputs.** Both stages take root-relative base and mask paths, optional exclusions, and exactly one of a same-size, same-mode donor PNG or a solid `#RRGGBB` color. A solid color preserves the base alpha. Donor input must share the base ICC profile. Reject symlinks, out-of-root paths, nonbinary masks, empty effective masks, and incompatible images.
- **Review.** `preview` returns a cyan editable and magenta exclusion overlay and a SHA-256 review ID covering exact source bytes and edit settings. The calling agent obtains explicit owner approval of that overlay before calling `apply` with the ID and `confirmed=true`. The server validates the ID and records the caller's confirmation as an attestation. It does not authenticate the reviewer or grant release approval.
- **Apply and evidence.** Write into a new server-managed job directory, preserve inputs, reopen the saved PNG, and compare every channel with the original outside the effective mask. Publish the result only when no protected pixel changed. Return root-relative output path, review ID, input and output hashes, and outside-mask change count. Stale or invalid review requires a fresh preview.
- **Acceptance.** Use synthetic fixtures to verify solid and donor edits, exclusions, unchanged protected alpha, source immutability, stale or absent review, invalid input and path rejection, and no published artifact on verification failure. Exercise discovery and the two-step call through Streamable HTTP.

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
