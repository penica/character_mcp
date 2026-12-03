---
name: character-protected-edit
description: Use Character MCP to stage project inputs, export reviewed job results, edit, align, generate, and compare character images, prepare manifest-backed candidate batches, seal exact asset selections for owner review, and publish approved sets.
---

# Character MCP workflows

Read the reference for the requested outcome. Add a tool call only when the job needs it.

| Outcome | Tool and procedure |
| --- | --- |
| Stage pinned project images, place and edit a crop, then export a candidate and QC evidence | [Project job workflow](references/project-job.md) |
| Build a permission mask from owner-supplied native geometry | [`build_edit_mask`](references/build-edit-mask.md) |
| Change a masked region to an exact color or transfer pixels from a compatible aligned donor | [`protected_edit`](references/protected-edit.md) |
| Prepare an aligned donor, clean its matte or restore an old silhouette | Call `get_tool_guide` with `{"tool_name":"prepare_donor"}`, then use the returned preparation handoff with [`protected_edit`](references/protected-edit.md) |
| Reconcile an aligned donor’s PNG color declaration with the base | Call `get_tool_guide` with `{"tool_name":"normalize_image_color"}`, compare the pinned inputs, then use the verified job PNG in `prepare_donor` |
| Select incoming and outgoing geometry and check clipping, restoration and background drift | Load `select_native_feature` and `protected_edit` with `get_tool_guide`. Use the independent coverage inspection with the exact donor preview. |
| Inspect native samples, metadata or a region difference | Load `inspect_file` or `analyze_image_region` with `get_tool_guide`. |
| Place a native crop or align a reference using landmarks | [`align_reference`](references/align-reference.md) |
| Transfer a detail from a reference that is not yet aligned | [Align the reference](references/align-reference.md), check donor compatibility, then [preview and apply the edit](references/protected-edit.md) |
| Probe ComfyUI connectivity with `solid_color` or generate a reference-guided candidate | [`comfy_generate`](references/comfy-generate.md) |
| Compare existing PNGs or collect requested visual evidence | [`review_images`](references/review-images.md) |
| Archive working files and seed the next minor candidate batch | [Configured project](references/asset-lifecycle.md#prepare-a-configured-project-batch) or [standalone edit root](references/asset-lifecycle.md#prepare-the-next-working-batch) with `prepare_candidates` |
| Seal the owner's exact selection for review | [`prepare_approval_set`](references/asset-lifecycle.md#seal-the-exact-selection) |
| Publish a pinned set after the owner approves its exact publication review digest | [`publish_approved_set`](references/asset-lifecycle.md#publish-the-approved-set) |

Use PNG paths relative to the operator-configured edit root. Supply readable, single-frame 8-bit PNGs in the required mode, up to 32 MiB and 8,000,000 pixels per input. Use forward slashes and avoid absolute paths, traversal, and symlinks. Reuse root-relative artifact paths in subsequent calls under the same root.

Confirm the required tool is exposed by the configured server. The operator enables image tools with an edit root and enables generation with a local ComfyUI URL. The reference-guided workflow also requires `--enable-qwen-reference`. Use that configuration and the owner's supplied job inputs. Protected edits require explicit owner approval of the exact preview before apply. Visual approval stays with the owner. For publication, obtain a read-only plan and record the owner's explicit approval of its exact publication review digest as caller-attested evidence.

Report the outcome, root-relative artifacts and relevant hashes, technical verification, and any visual findings separately. When a call times out or the connection drops, retry preview once the connection is healthy. Before repeating a call that may have written artifacts, check the outcome. For protected apply, check with the operator and stop if the outcome stays uncertain. For generation, recover by submission key as described in its reference. For lifecycle writes, keep and retry the exact reviewed arguments. If candidate preparation returns `resume_required`, use the returned resume arguments. For publication, retry the same saved write with the original prior manifest pin even if the manifest has already switched. [Asset lifecycle recovery](references/asset-lifecycle.md#prepare-the-next-working-batch)

## Compatibility and migration

Start with `get_context({"detail":"compact"})` on endpoints that advertise the
option. Use the exact binding and check `enabled_operations` for the tool and
any project-scoped variant. Fetch tool details with
`get_tool_guide({"tool_name":"<tool name>"})` and use full `get_context({})`
for destination grants and limits. Check `tools/list` for available inputs.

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
