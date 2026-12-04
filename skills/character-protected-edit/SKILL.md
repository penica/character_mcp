---
name: character-protected-edit
description: Use Character MCP to stage project inputs, export reviewed job results, edit, align, generate, and compare character images, prepare manifest-backed candidate batches, seal exact asset selections for owner review, and publish approved sets.
---

# Character MCP workflows

Call `get_context({})` first for the bound project and job IDs and enabled operations.
Follow `first_call` for the workflow guide when present. Use the exact call in
`guide_calls` to open a reference for tool constraints or recovery.
Use `get_context({"detail":"full"})` for exact grants, path bases and limits.

| Outcome | Tool and procedure |
| --- | --- |
| Stage pinned project images, place and edit a crop, then export a candidate and QC evidence | [Project job workflow](references/project-job.md) |
| Bound a patch from owner-supplied native geometry | [`build_edit_mask`](references/build-edit-mask.md) returns `mask_path` for protected preview and a separate `opacity_path` when requested. |
| Change a masked region to an exact color or transfer pixels from a compatible aligned donor | [`protected_edit`](references/protected-edit.md) |
| Prepare an aligned donor, clean or feather its matte or restore old-only background | Load `prepare_donor` guidance, resolve strict-mode gaps, then send the returned `next_call` for [`protected_edit` preview](references/protected-edit.md). |
| Reconcile an aligned donor’s PNG color declaration with the base | Call `get_tool_guide` with `{"tool_name":"normalize_image_color"}`, compare the pinned inputs, then use the verified job PNG in `prepare_donor` |
| Select incoming and outgoing geometry and check clipping, restoration and background drift | Load `select_native_feature` and `protected_edit` with `get_tool_guide`. Use the independent coverage inspection with the exact donor preview. |
| Inspect native samples, metadata or a region difference | Load `inspect_file` or `analyze_image_region` with `get_tool_guide`. |
| Place a native crop or align a reference using landmarks | [`align_reference`](references/align-reference.md) |
| Transfer a detail from a reference that is not yet aligned | [Align the reference](references/align-reference.md), check donor compatibility, then [preview and apply the edit](references/protected-edit.md) |
| Probe ComfyUI connectivity with `solid_color` or generate a reference-guided candidate | [`comfy_generate`](references/comfy-generate.md) |
| Compare existing PNGs with mask counts or native crops | [`review_images`](references/review-images.md) |
| Find where a protected edit stopped | Use `resume_protected_workflow` with the original `preview_request_id` and bound IDs alone, or supply pinned receipt, record or bundle evidence. Recover a sealed preview with `protected_edit` using `stage: "recover_preview"` and the original `request_id`. Stop at the outstanding owner approval. |
| Check project or published release integrity | Use `validate_project` with granted `scope.mode: "repository"` or `scope.mode: "release"` and exact `scope.release_root`. Enable `persist` only for a requested report. |
| Check a reproducible PNG edit or completed generation | Use `artifact_verify_replay` with `offline_fixture` for pinned local PNG byte and pixel comparison, or `live_receipt` for a completed ComfyUI receipt. |
| Archive working files and seed the next minor candidate batch | [Configured project](references/asset-lifecycle.md#prepare-a-configured-project-batch) or [standalone edit root](references/asset-lifecycle.md#prepare-the-next-working-batch) with `prepare_candidates` |
| Prepare an exact release for owner review | Seal the ordered selection with [`prepare_approval_set`](references/asset-lifecycle.md#seal-the-exact-selection) using the existing project-relative candidate paths and hashes. Then pass its manifest path and SHA-256 to read-only `plan_publication_intent` for a configured project. Present `publication_intent` and `publication_intent_sha256` and wait for approval. |
| Publish after the owner approves the exact intent | Record the actual owner instruction with `record_project_owner_decision`. Pass `decision_ref` to [`publish_approved_set`](references/asset-lifecycle.md#publish-the-approved-set) to get the exact write arguments. Retain them for the same retry. |

## Generation workflow selection

| Enabled workflow | Inputs and outcome |
| --- | --- |
| `qwen_reference` | `target_path`, two ordered visual PNGs in `reference_paths` (primary, then secondary), and an edit `prompt`. Inspect the raw output before placement or compositing. |
| `masked_inpaint` | `prompt`, `target_path` and the pinned `generation_mask` for prompt-directed inpainting. |
| `reference_inpaint` | `prompt`, `target_path`, pinned `generation_mask` and exactly one RGB visual PNG in `reference_paths`, with both edges positive multiples of 32. |
| `multi_reference_generate` | `prompt` and exactly two distinct ordered 512 × 512 RGB PNG pins in `references` (one labeled target and one appearance, in supplied order). Inspect the raw output before downstream use. |

The generation mask directs where the model samples. Native binary permission,
after exclusions, bounds which final pixels may change. Opacity controls blend
weight within that permission.

For a native crop, use `regional_generation` with `request.action: "prepare"` and
pinned native inputs. Pass the returned `generation` fields to `comfy_generate`
with `action: "submit"`, a fresh `submission_key` and the prompt. Poll that key
until completed and retain `record_ref`. Call `regional_generation` with
`request.action: "restore"`, the prepare result's `plan` as `request.plan_pin`
and the completed `record_ref` as `request.job_pin`. Send the returned `preview`
arguments to `protected_edit` and show the proposal on the original canvas.
Supply a `request_id` on a configured job to recover the preview later or to
choose `preview_mode: "metadata"` or `"selected"`. In selected mode, supply
distinct `preview_roles`.
Obtain approval of that exact preview before apply. Apply verifies unchanged
pixels outside effective permission.

Use PNG paths relative to the operator-configured edit root. Supply readable, single-frame 8-bit PNGs in the required mode, up to 32 MiB and 8,000,000 pixels per input. Use forward slashes and avoid absolute paths, traversal, and symlinks. Reuse root-relative artifact paths in subsequent calls under the same root.

Confirm the required tool is exposed by the configured server. The operator enables image tools with an edit root and enables generation with a local ComfyUI URL. The reference-guided workflow also requires `--enable-qwen-reference`. Use that configuration and the owner's supplied job inputs. Protected edits require explicit owner approval of the exact preview before apply. Visual approval stays with the owner. For publication, obtain a read-only plan and record the owner's explicit approval of its exact publication review digest as caller-attested evidence.

Report the outcome, root-relative artifacts and relevant hashes, technical verification, and any visual findings separately. When a call times out or the connection drops, retry preview once the connection is healthy. Before repeating a call that may have written artifacts, check the outcome. For protected apply, check with the operator and stop if the outcome stays uncertain. For generation, recover by submission key as described in its reference. For lifecycle writes, keep and retry the exact reviewed arguments. If candidate preparation returns `resume_required`, use the returned resume arguments. For publication, retry the same saved write with the original prior manifest pin even if the manifest has already switched. [Asset lifecycle recovery](references/asset-lifecycle.md#prepare-the-next-working-batch)

## Compatibility and migration

Check `enabled_operations` for the tool and any project-scoped variant.
Check `tools/list` for available inputs.

For disposable validation, use a separate Streamable HTTP MCP connection to
`validation.connection.url`. Initialize it and send `validation.call`
(`open_validation_run({})`). Initialize another connection to the returned
`endpoint` and send its `first_call`. If routing is unavailable or unreachable,
ask the operator for a bootstrap URL reachable from your client. Older endpoints support the original protected
preview/apply and comparison calls. Use the same reviewed arguments and
owner decision for an existing transaction. For a new durable workflow,
preview with `save_review_receipt`, obtain the owner's decision for that
receipt, and retain the exact arguments for retry. See the [protected edit
reference](references/protected-edit.md).

Pass native points and half-open boxes as arrays of JSON numbers. Use whole
values for native pixel coordinates and retain fractional alignment landmarks.
Use the pinned mask paths and SHA-256 values with `coverage_inspection` when
the schema supports it. Keep independent ROI, permission, exclusions, source
and donor geometry, preservation, restoration and weight in their original
roles. Reopen or report advisory color matches separately from verified
findings. For bounded diagnostic sheets, use `review_images.presentation`
only when advertised. The [review reference](references/review-images.md)
describes the compatibility path.

For oversized PNGs, use `inspect_file` with `mode: "header"` or `mode: "hash"`
when supported. Use decoded inspection or bounded region analysis for native
pixel evidence. For an isolated synthetic r02 run, load the advertised
`r02_validation` guide from that run's context.

For HTTP 401, check the endpoint and refresh the bearer credential or complete the client's OAuth sign-in. For HTTP 403, ask the operator to confirm your access and scope. For HTTP 429, respect `Retry-After` when provided and back off before another request.

## Blender references

When the bound context advertises Blender transfer, use the exchange guide to
import pinned job references and stage structural derivatives. Transferred
masks are proposals and remain subject to the protected-edit preview and
approval workflow. Request the `import_blender_transfer` guide from
`get_tool_guide` using the exact callable selector returned by context.
