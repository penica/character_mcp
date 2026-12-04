# Fresh-client Character MCP acceptance

Use a fresh Streamable HTTP client session and the operator's production MCP URL. Keep the validation run URL and receipts in your private run log. All writes below are on the disposable run. Use production for read-only discovery and, after disposable acceptance, a staging plan.

Record hosted acceptance against the exact served endpoint and reported build. Record
[disposable recipe qualification and live backend readiness](comfy_generate.md#qualification-acceptance-and-readiness)
as separate outcomes. Keep recipe execution receipts tied to their disposable run.

## 1. Discover and open a disposable run

Call `get_context` with `{}` on production. Save its structured result as `P`. Record `server_version`, `contract_version`, `binding`, `path_bases`, `generation_workflows`, and `tools`. Record `authorized_destinations` from `get_context({"detail":"full"})`. Compare the inventory with MCP `tools/list`, including pagination if needed. Fetch this guide using `P.guide_calls.acceptance` (the `get_tool_guide` call with `{"tool_name":"acceptance"}`). Fetch individual guides with the corresponding entries in `guide_calls`. Use the live input schema for any client-side validation.

1. Save the original production URL. Open a new MCP connection at `P.validation.connection.url` and initialize. Call the exact `name` with the exact `arguments` from `P.validation.call`. If either field is null, mark disposable acceptance BLOCKED and stop. If bootstrap allocation fails, retain the error and ask the operator to check the validation service or run capacity.
2. Save the allocation response as `Run`. Switch the client again, to `Run.endpoint`. Initialize a new session and issue `Run.first_call` exactly. Save the result as `C`. Confirm `binding.environment` is `"validation"`, non-null project/job IDs, and that lifecycle paths for `prepare_approval_set` and `publish_approved_set` are project-relative on this endpoint. Compare `C.tools` with `tools/list`. Stop with BLOCKED if these prerequisites are absent.
3. On the run endpoint call `get_fixture_manifest` with `{}` and save the result as `F`. Match `F.run_id` to `Run.run_id`. Record `C.server_version`, `C.contract_version`, the inventory and the exact first call.

Each JSON block below is the argument object for the named tool. Replace a full quoted token like `"@C.binding.job_id"` with the actual prior response value, preserving its JSON type. Indices start at zero. Named lookups are defined where used. A call written as a field or object name means send that entire object as the arguments. Names such as `P` and `F` refer to MCP `structuredContent` (Python SDK `structured_content`). Text blocks may duplicate structured results or carry messages. Display PNGs from `content[]` entries of `type: "image"` and `mimeType: "image/png"`. Keep emitted preview dimensions, saved file hashes and decoded pixel hashes as separate evidence.

Project ID, job ID, run ID and endpoint come from the server. Task IDs and UUIDs in this guide are caller-chosen and scoped to a fresh run. Keep each UUID for one intent and all retries. Member IDs are case-sensitive and come from the fixture's release/selection contract. Use file pins and relative paths exactly as returned, including case and spaces.

For independent readback on Phase 1 endpoints, fetch `C.guide_calls.inspect_file` and call `inspect_file` with `root` set to `project` or `job` according to the artifact's path base and `path` set to its returned relative path. For example, read the starting active manifest on the project side.

```json
{"root":"project","path":"@F.lifecycle.release.active_manifest.path","expected_sha256":"@F.lifecycle.release.active_manifest.sha256"}
```

Record `sha256` and inspect `json`. Repeat for `F.lifecycle.release.members[]`, `prior_overview`, `old_candidate`, `sidecars[]` and `untouched[]`, comparing every `sha256` with its fixture pin. Use `inspect_fixture_file` for opaque sidecars such as AppleDouble files and other types outside the inspection guide. Inspect PNGs with optional `pixels: [[x,y],...]`. Compare `image.mode`, `image.width`, `image.height`, `image.samples[].value` and `image.pixel_sha256` independently from the stored-file `sha256`.

On an older validation endpoint, use `inspect_fixture_file` and omit
`expected_sha256`. Compare its legacy raw-pixel hashes only with other
legacy readbacks. On Phase 1 endpoints, inspect the fixture donor at native
scale with a magnified view of its half-open crop.

```json
{"root":"job","path":"@F.offline_replay.patch_ref.path","expected_sha256":"@F.offline_replay.patch_ref.sha256","crop":[4,3,7,5],"magnification":2,"pixels":[[5,3],[6,3]]}
```

Expect origin `[4,3]`, a 6×4 native PNG block, and samples
`[200,80,16,128]` and `[200,80,16,0]`. Each native pixel occupies a 2×2
block in the enlarged image.

Unless an expected negative is under test, stop the dependent path on `isError`, an unexpected status/state, any blocker, or a byte/pixel mismatch. Keep the exact request, response, path, pin and blocker. For plan/write operations, save the original reviewed write arguments and reuse them after reconnecting to the same run endpoint. For a stale plan, resolve the named input or destination and review a new plan. Preserve previous evidence.

## 2. Prepare, stage and seal artifact packets

Call `prepare_candidates`.

```json
{"project_id":"@C.binding.project_id","release_root":"@F.lifecycle.release.release_root","candidates_root":"@F.lifecycle.release.candidates_root","archive_names":["old_v.1.1-r03.png"]}
```

Expect `status: "planned"`, prior manifest pin matching the fixture, `candidate_version: "v1.2"`, two seeds and three archived files including the JSON and AppleDouble sidecars. Save and send `write_arguments` to the same tool. If it returns `resume_required`, send that response's `write_arguments`. Save the completed response as `Prep`. Require `verification: "verified"`, `verified_manifest: true`, two verified seeds and three verified archive entries. Inspect `Prep.archive_index_path` and compare `Prep.archive_index_sha256`; match its timestamp and rows to the receipt. Inspect every `Prep.files[].archived_path` against its `source_sha256` and confirm the old candidate and sidecar source paths are absent. For the AppleDouble row, call `inspect_file` with `root: "project"`, the exact returned path, `expected_sha256` set to the row's `source_sha256`, and `preview: false`. Expect `file_type: "archive_sidecar"`, matching byte count and SHA-256, and no content preview. The same readback applies to an indexed XMP row. Independently reopen seeds, active manifest, members, previous overview and untouched entries. Match the bytes to the starting pins or returned seed pins.

Name the row in `Prep.seeds[]` whose `source_path` equals `F.lifecycle.release.members[0].path` as `Seed`. Call `stage_project_inputs`.

```json
{
  "project_id":"@C.binding.project_id","job_id":"@C.binding.job_id",
  "inputs":[
    {"role":"prepared-seed","project_path":"@Seed.seed_path","expected_sha256":"@Seed.sha256"},
    {"role":"reference-a","project_path":"@F.references[0].path","expected_sha256":"@F.references[0].sha256"},
    {"role":"reference-b","project_path":"@F.references[1].path","expected_sha256":"@F.references[1].sha256"}
  ]
}
```

Require `status: "planned"`. Save and send `write_arguments`, then send the identical write again. Require `status: "verified"`, `byte_exact: true` and identical pinned inputs and evidence. Save the verified result as `S`. Reopen the job-side `S.evidence.path` and each `S.inputs[].ref.path` and check its matching `sha256`.

Call `artifact_source_packet` with:

```json
{
  "task_id":"validation-source",
  "originals":["@S.inputs[0].ref","@S.inputs[1].ref","@S.inputs[2].ref"],
  "piece_ids":["synthetic-piece"],
  "observations":[{"feature_id":"native-detail","piece_id":"synthetic-piece","view":"front","purpose":"Validate native alpha crop","certainty":"observed","limitations":["Synthetic fixture"],"source_path":"@S.inputs[1].job_path","box":[0,0,3,2]}]
}
```

Require `status: "planned"` and empty blockers. Make the same call with `execution: "write"` and `expected_plan_sha256` equal to the returned `plan_sha256`. Require `status: "written"`. Reopen the inventory at `artifacts.evidence_path`, the crop at `artifacts.crops[0].path` and the contact sheet at `artifacts.contact_sheet.path` on the job side. Compare the crop's RGBA pixels with `F.expected_pixels.placement_rgba_rows`.

Call `artifact_stage_packet` with:

```json
{
  "task_id":"validation-inert-stage",
  "expected_roles":"@F.packet.expected_roles",
  "slots":[
    {"slot":1,"role":"prepared-seed","ref":"@S.inputs[0].ref","expected_format":"PNG","node_id":"@F.packet.image_bindings[0].node_id","input_key":"@F.packet.image_bindings[0].input_key"},
    {"slot":2,"role":"reference-a","ref":"@S.inputs[1].ref","expected_format":"PNG","node_id":"@F.packet.image_bindings[1].node_id","input_key":"@F.packet.image_bindings[1].input_key"},
    {"slot":3,"role":"reference-b","ref":"@S.inputs[2].ref","expected_format":"PNG","node_id":"@F.packet.image_bindings[2].node_id","input_key":"@F.packet.image_bindings[2].input_key"}
  ],
  "prompt_ref":"@F.packet.prompt_ref","workflow_ref":"@F.packet.workflow_ref","prompt_binding":"@F.packet.prompt_binding"
}
```

Require `status: "planned"` and empty blockers. Repeat with `execution: "write"` and `expected_plan_sha256` from the returned `plan_sha256`. Require `status: "verified"`. Independently reopen the stored manifest, bound graph, UTF-8 prompt and staged images using the returned `receipts` paths. Match image and prompt byte pins and check the graph bindings in slot order. This packet is inert evidence. Generation below submits the server's named workflows.

## 3. Align, place and build permission

Call `align_reference` three times, once per argument object.

```json
{
  "source_path":"@S.inputs[1].job_path","target_width":11,"target_height":9,
  "landmarks":[{"source":[0,0],"target":[4,3]},{"source":[2,0],"target":[6,3]},{"source":[0,1],"target":[4,4]}]
}
```

```json
{
  "source_path":"@S.inputs[1].job_path","target_width":11,"target_height":9,
  "placement":{"crop_box":"@F.expected_pixels.placement_box"}
}
```

```json
{
  "source_path":"@F.offline_replay.patch_ref.path","target_width":11,"target_height":9,
  "placement":{"crop_box":[4,3,10,7],"source_canvas_size":[11,9],"source_content_box":[4,3,7,5]}
}
```

Require `status: "aligned"` and match each `input_sha256` to its pin. Landmark transform should translate by (4,3) with residuals numerically near zero. Name the second response `Direct`. For direct placement expect `placement.interpolation: "none"`, RGBA 11×9, six exact RGBA pixels in the fixture's row order at `[[4,3],[5,3],[6,3],[4,4],[5,4],[6,4]]` and transparent black at `[0,0]`. Compare its full decoded digest with the independently produced `F.offline_replay.patch_ref` via readback. For padded placement expect the reported source content box, target crop and `bicubic`; inspect pixels inside and immediately outside the box to establish resampled coverage bounded to that box. Reopen all three `output_path` files on the job side and match `output_sha256`.

Call `build_edit_mask` using native pixel centers. Save the result as `M`.

```json
{
  "source_path":"@S.inputs[0].job_path",
  "editable":[{"stroke":[[4,3],[5,3]],"width_px":1}],
  "exclusions":[{"stroke":[[5,3],[5,3]],"width_px":1}],
  "opacity_marks":[{"stroke":[[4,3],[5,3]],"width_px":1,"opacity":128}]
}
```

Require `status: "built"`, matching `source_sha256` and display the native overlay block. Inspect `M.mask_path`, `M.exclusions_path` and `M.opacity_path` in the job root at `[[4,3],[5,3],[0,0]]`. Expect L-mode samples `[255,0,0]`, `[0,255,0]` and `[128,0,0]` respectively. Match each file hash to its corresponding response pin and reopen `M.evidence_path` for the geometry and provenance.

## 4. Verify deterministic edits and generate the live donor

### Owner gate for every protected edit

Save the preview arguments, `review_id`, `input_sha256` and donor coverage. Require `status: "awaiting_review"`. Display the native PNG overlay to the owner, with clipped and excluded donor coverage identified. Pause for explicit approval of that exact preview. With approval, submit the same JSON with `stage: "apply"`, `review_id` set to the preview response's field, and `confirmed: true`. Without it, record BLOCKED and retain the exact preview and arguments for resume. If inputs changed, obtain a fresh preview and approval. For each apply require `status: "verified"`, `confirmation: "caller_attestation"` and `changed_pixels_outside: 0`.

### Deterministic RGBA target and RGB replay

Call `protected_edit` and follow the owner gate above.

```json
{
  "stage":"preview",
  "base_path":"@F.rgba_base.path",
  "mask_path":"@F.offline_replay.mask_ref.path",
  "exclusions_path":"@F.exclusion.path",
  "opacity_path":"@F.opacity.path",
  "donor_path":"@Direct.output_path","donor_blend":"alpha","coverage_threshold":64
}
```

For exact review on a Phase 1 endpoint, add `include_proposed: true`,
`include_difference: true` and `review_boxes: [[4,3,7,5]]` to the preview
call. Display the proposed composite and detail to the owner before
confirmation. Reopen the `proposed` artifact using its `path` and `sha256`
and require `image.pixel_sha256` to match `proposed_pixel_sha256`. After
apply, require that same digest in `output_pixel_sha256` and in the
independent readback of `output_path` pinned by `output_sha256`.

For the preview, expect five meaningful donor pixels, four outside permission and one over the exclusion at threshold 64. Inspect the applied `output_path` and match `output_sha256`. Expect RGBA 11×9 with samples `[112,64,44,109]` at [4,3], `[24,48,72,128]` at [5,3], and `[24,48,72,0]` at [0,0]. Compare with `F.expected_pixels.protected_edit_with_exclusion_and_opacity`. Call `review_images` with the same base as `base_path`, this applied `output_path` as `result_path`, `M.mask_path` as `mask_path`, and `crop_boxes: [[4,3,7,5]]`. Expect `verification.changed_pixels_inside: 1`, `verification.changed_pixels_outside: 0` and `verification.changed_alpha_pixels: 0`. Keep the comparison image and the structured evidence.

Call `artifact_verify_replay` with the complete object `F.offline_replay`. Expect `status: "verified"` and `metrics.file_match` and `metrics.pixel_match` true. Require two permitted and two changed pixels, zero outside and zero changes at or below row 4, and `metrics.pixel_sha256` equal to `F.expected_pixels.replay_pixel_sha256`. Repeat with `execution: "write"` and `expected_plan_sha256` from the response's `plan_sha256`. Require `status: "written"` and reopen the saved result at `artifacts["replay.png"]`. Use `inspect_fixture_file` for this legacy replay digest comparison. Match the stored byte hash and raw-pixel digest against the fixture and sample the two changed RGB pixels. This recipe copies RGB under binary permission even where patch alpha is partial.

### Generate, place and edit the prepared seed

If `C.generation_workflows` omits `solid_color`, record BLOCKED for this chain. Otherwise call `comfy_generate`.

```json
{"action":"submit","submission_key":"1f87706f-c11e-4bb3-9eb3-4f5b62a16281","workflow_id":"solid_color","width":3,"height":2,"color":"#C85010"}
```

Poll the same key with the following call, including after a submit timeout. A busy queue permits retrying the original submit when it clears. For `ambiguous`, retain the key and stop pending operator reconciliation. Report unavailable, terminal failure and output errors with the record and prompt ID where present. Use the generation guide's recovery for other statuses.

```json
{"action":"status","submission_key":"1f87706f-c11e-4bb3-9eb3-4f5b62a16281"}
```

Save the completed response as `G`. Poll again and match the original `prompt_id` and `outputs[0].sha256`. Independently inspect job-side `G.outputs[0].path` for the output pin, 3×2 dimensions and color [200,80,16] (with alpha 255 if RGBA). Inspect job-side `G.record_path`, save the result as `Receipt`, and compare its JSON prompt ID, settings, graph and output pin. Verify the retained receipt via `artifact_verify_replay`.

```json
{
  "task_id":"validation-solid-receipt","check_kind":"live_receipt",
  "receipt_ref":{"path":"@G.record_path","sha256":"@Receipt.sha256"},
  "expected_prompt_id":"@G.prompt_id","check_history":true
}
```

Require `status: "verified"` and `metrics.local_check: "verified"`. Report `live_history` separately. A found matching graph is live reconciliation evidence. Missing or unavailable history leaves live reconciliation unverified.

Call `align_reference` with:

```json
{"source_path":"@G.outputs[0].path","target_width":11,"target_height":9,"placement":{"crop_box":"@F.expected_pixels.placement_box"}}
```

Save as `Placed`. Require `input_sha256` equal to `G.outputs[0].sha256` and reopen the placed PNG by `output_path`, checking `output_sha256`, RGBA 11×9, opaque color at [4,3] and transparent black at [0,0]. Call `protected_edit` and follow the owner gate above. Save the applied response as `Edit`.

```json
{
  "stage":"preview","base_path":"@S.inputs[0].job_path","mask_path":"@M.mask_path",
  "exclusions_path":"@M.exclusions_path","opacity_path":"@M.opacity_path",
  "donor_path":"@Placed.output_path","donor_blend":"alpha","coverage_threshold":64
}
```

For the generated donor preview, expect six meaningful pixels, five outside permission and one over the exclusion. Inspect `Edit.output_path` job-side to match `Edit.output_sha256` and verify RGB [112,64,44] at [4,3] and unchanged [24,48,72] at [5,3] and [0,0]. Call `review_images` below and save as `Review`.

```json
{"base_path":"@S.inputs[0].job_path","result_path":"@Edit.output_path","mask_path":"@M.mask_path","crop_boxes":[[4,3,7,5]]}
```

Require `status: "complete"`, input pins matching the staged seed, edit and mask, one changed inside, zero changed outside and zero alpha differences. Display the native comparison. Inspect `Review.artifacts.comparison.path`, `Review.artifacts.crops[].path` and `Review.artifacts.evidence_path` in the job root. Save the comparison and report inspection responses as `Comparison` and `Report`.

### Qwen evidence on a separate track

If `qwen_reference` is absent from `C.generation_workflows`, report NOT RUN with the advertised workflow list. Otherwise call `comfy_generate` below and use the same polling and receipt verification procedure, with this UUID, the Qwen completion's own record and prompt ID, and task ID `validation-qwen-receipt`.

```json
{
  "action":"submit","submission_key":"c48eb551-89cd-428c-9ae4-63de887e8b99","workflow_id":"qwen_reference",
  "target_path":"@S.inputs[0].job_path","reference_paths":["@S.inputs[1].job_path","@S.inputs[2].job_path"],
  "prompt":"Create a simple blue detail using the ordered synthetic references.","seed":0,"steps":25
}
```

Verify the record's three slots and source pins in order. Inspect the raw output by its returned path and hash and record its actual dimensions. Keep Qwen output and history evidence separate from the generated solid donor and deterministic checks.

## 5. Export the exact candidate, seal review, and publish

### Export and independently verify the batch

Call `export_job_results` on the same validation endpoint.

```json
{
  "project_id":"@C.binding.project_id","job_id":"@C.binding.job_id","preview_role":"comparison",
  "outputs":[
    {"role":"candidate","job_path":"@Edit.output_path","expected_sha256":"@Edit.output_sha256","destination":"@F.lifecycle.mixed_review.selection[0].source_path"},
    {"role":"comparison","job_path":"@Review.artifacts.comparison.path","expected_sha256":"@Comparison.sha256","destination":"QC/front-v1.2-r01-comparison.png"},
    {"role":"report","job_path":"@Review.artifacts.evidence_path","expected_sha256":"@Report.sha256","destination":"QC/front-v1.2-r01-report.json"}
  ]
}
```

Check that all destinations are authorized and the candidate name differs from `Seed.seed_path`. Save `status: "planned"` and submit exactly its `write_arguments`. Save the result as `Export`. Require `status: "complete"` and `outputs[].state: "verified"`. Compare every `destination_sha256` to the intended source pin. Display the native export PNG and record `preview.project_path`, `preview.sha256`, emitted dimensions and `reduced`.

Independently reopen every `Export.outputs[].destination` on the project side. Match each returned file digest to `destination_sha256` and compare the candidate's decoded digest with the edit's. Reopen the report JSON and check its input pins and pixel counts. Verify the seed and original approved members, active manifest and prior overview still match their pins. Retry the identical write and verify the same hashes and native preview.

### Seal the exact exported candidate and carry-forward

Call `prepare_approval_set` with the fixture's entire `F.lifecycle.mixed_review` object, adding `selection[0].sha256 = Export.outputs[0].destination_sha256`. Verify that row's `source_path` equals the candidate export destination. Keep the fixture's ordered members, rear carry-forward proof and prior manifest pin. Expect `state: "planned"`; save and send its exact `write_arguments` and expect `state: "completed"`. Save as `Seal` and verify the same result on an identical write retry.

Reopen `Seal.review_manifest_path` on the project side and match `Seal.review_manifest_sha256`. Require `json.state: "pending_owner_review"` and match the selection and release version. For each member, inspect `Seal.packet_path` joined with `Seal.manifest.members[].review_copy_path` and compare the stored pin. For rear, confirm the prior active manifest pin and published member pin in `carry_forward_proof`. Reopen the packet's overview at `Seal.packet_path` joined with `Seal.manifest.overview.path`, check its hash and display the native PNG. Use a single slash for each path join.

### Owner publication gate and resume

Start with the read-only supersession plan below. Show the owner the stored overview, exact ordered selection, `publication_review` and `publication_review_sha256`. Include the proposed scope, prior manifest and paths that will be retired. Record BLOCKED if a publication decision is pending. Preserve the run endpoint and all packet, export and prior manifest pins. At resume, recheck the sealed and active pins and obtain fresh approval if the publication digest changes.

After explicit owner approval, repeat the plan with `owner_approval`. Supply `mode: "caller_attested"`, the exact `publication_review_sha256`, `review_manifest_sha256` and `release_version`, and the actual owner's `date` (YYYY-MM-DD), `scope`, `intended_use`, `limitations` (string array) and `evidence_reference`.

```json
{
  "release_root":"@Seal.manifest.release_root",
  "release_version":"@Seal.manifest.release_version",
  "review_manifest_path":"@Seal.review_manifest_path",
  "review_manifest_sha256":"@Seal.review_manifest_sha256",
  "publication_kind":"supersession",
  "expected_current_manifest_sha256":"@F.lifecycle.release.active_manifest.sha256",
  "derived_files":[
    {"review_path":"@Seal.manifest.overview.path","sha256":"@Seal.manifest.overview.sha256","published_path":"Test Set/overview_v.1.2.png","role":"overview"}
  ],
  "execution":"plan"
}
```

For the stale-source negative in step 6, save a staging plan for the prior front member before the supersession write. Use `stage_project_inputs` with:

```json
{
  "project_id":"@C.binding.project_id","job_id":"@C.binding.job_id","execution":"plan",
  "inputs":[{"role":"retiring-front-probe","project_path":"@F.lifecycle.release.members[0].path","expected_sha256":"@F.lifecycle.release.members[0].sha256"}]
}
```

Save those `write_arguments` for the negative case. Return to the attested publication plan result.

Expect `state: "planned"`. Check `members`, `derived_files`, `previous_manifest_sha256`, `new_manifest_sha256`, `archive` and `owner_approval`. Save the exact publication `write_arguments` and send them to the same tool. After a disconnect, resume with those exact arguments, including the original prior pin. Save `state: "completed"` as `Pub`. Retry identically and compare the full receipt. Keep `receipt_path`, if returned, and reopen it.

On the project side inspect `Pub.manifest_path` and match `Pub.new_manifest_sha256`. Verify `json.status` and the release version, the review packet pin, every member's SHA-256 at the release root plus its `published_filename`, and every `Pub.derived_files[].published_path` and `sha256`. Compare the front member's read-back SHA-256 to `Export.outputs[0].destination_sha256`, the rear member's to its prior pin, and the published overview's to the sealed overview. Inspect `Pub.archive.archived_manifest_path` against the original active pin. Reopen every `Pub.archive.archived_files` value's `archived_path` and compare its `sha256`, including the prior overview. Check that the retired originals are absent. A reader holding the old manifest can verify the exact archived members through this mapping. Verify the prepared seed, export and sealed packet are still accessible by their original pins.

### First publication on its own release

Inspect the first release's absence of `SET_MANIFEST.json` by joining `F.lifecycle.first_review.release_root` with that basename, and verify its selected source by the first selection row's path and SHA-256. Call `prepare_approval_set` with the entire `F.lifecycle.first_review` object, adding:

```json
{"overview":[{"member_id":"@F.lifecycle.first_review.expected_member_ids[0]","label":"Emblem"}]}
```

Plan, send the returned `write_arguments`, verify the sealed packet and show its own native overview as above. Save the verified result as `First`. Get the read-only first-publication review with:

```json
{
  "release_root":"@First.manifest.release_root","release_version":"@First.manifest.release_version",
  "review_manifest_path":"@First.review_manifest_path","review_manifest_sha256":"@First.review_manifest_sha256",
  "publication_kind":"first","execution":"plan",
  "derived_files":[{"review_path":"@First.manifest.overview.path","sha256":"@First.manifest.overview.sha256","published_path":"First Set/overview_v.1.0.png","role":"overview"}]
}
```

Require null `previous_manifest_sha256` and `archive`. Obtain separate owner approval for this review digest and repeat the plan with its attestation. Submit and retry the exact planned write, then reopen the active manifest, single member, overview and receipt with the same pin checks. A pending owner response for either release can be recorded independently.

## 6. Second layout and negative cases

Inspect the manifest, all three members, old candidate, sidecars and untouched entries of `F.lifecycle.prop_release`. Call `prepare_candidates` with:

```json
{
  "project_id":"@C.binding.project_id","release_root":"@F.lifecycle.prop_release.release_root",
  "candidates_root":"@F.lifecycle.prop_release.candidates_root","archive_names":["old_v.1.1-r03.png"]
}
```

Verify three seeds in `Working/Travel Kit` sourced from `Props/Travel Kit`. Perform the same plan, write, readback and retry as in step 2. Compare the archived hashes with the old candidate and sidecar pins, verify the approved inputs and untouched files, and verify each seed from its returned `source_path` and `sha256`. The two roots are distinct project-relative locations.

Run negatives on the validation endpoint. A captured expected blocker and the required readback constitute PASS. Record actual `isError`, `status` or `state`, structured blocker code/path/message when present, and text when the tool reports an MCP error. Each mutation below starts with a fresh copy of the referenced arguments.

| Case | Exact request or mutation | Expected evidence |
| --- | --- | --- |
| Wrong binding | Replace both IDs on the step 2 staging plan with `F.negative_requests.wrong_binding` fields. | Binding mismatch and the structured `get_context` recovery call. No stage write arguments. |
| Wrong pin | Replace step 2 stage `inputs[1].expected_sha256` with `F.negative_requests.wrong_sha256`. | A pinned source hash blocker for the reference. |
| Missing file | In the staging plan replace `inputs[1].project_path` with `F.negative_requests.missing_path`. | Missing source and the requested role/path. |
| Unsafe path | Use each `F.negative_requests.unsafe_paths[]` value as `path` for `inspect_fixture_file` with `root: "job"`. | Each path rejected without returned file bytes. |
| Stale edit preview | After a real preview approval, take its valid apply arguments and change only `coverage_threshold` from 64 to 65, keeping the prior review ID. Run this expected rejection before the correct apply. | Stale review error. Resume using the approved original arguments, or preview new arguments and obtain fresh approval. |
| Stale source before write | After supersession, send the saved `stage_project_inputs` write for `retiring-front-probe` from step 5 for the first time. | `stale_source` for the retired front path and no new sealed packet. The old bytes still verify via the publication archive. |
| Missing/duplicate review member | From the step 5 mixed review plan with the actual candidate pin, remove `selection[1]` while leaving both expected IDs. Separately append a duplicate of `selection[0]`. | Missing-member and duplicate-selection errors, respectively. |
| Carry-forward mismatch | Before supersession, change only `selection[1].sha256` to `F.negative_requests.wrong_sha256`. | Carry-forward/source verification rejects the wrong prior member pin. |
| Stale active manifest | After supersession, repeat the original mixed review **plan** with its original prior manifest pin but change the first overview label to `Stale manifest probe` so this requests a fresh packet. | Rejects the original active manifest pin. Verify the new active pin remains `Pub.new_manifest_sha256`. The identical completed review **write** is a separate replay of a sealed packet. |
| Missing approval and wrong review pin | Before publication, send the supersession plan without `owner_approval` and verify null `write_arguments`. Send an otherwise valid write request with `expected_plan_sha256` set and omit the attestation. Once actual approval exists, send a separate plan with that attestation and replace only the top-level `review_manifest_sha256` with `F.negative_requests.wrong_sha256`. | Required approval error on write and review-pin/attestation mismatch on plan. No files change. |
| Already prepared and replay digest | Immediately after a successful preparation, plan the same release again and expect a seed or timestamp collision. Separately retry the completed write with only `expected_plan_sha256` replaced by `F.negative_requests.wrong_sha256`. | Fresh plan cannot overwrite seeds. Mutated digest cannot replay the receipt. The original write verifies. |
| Same-minute archive collision | Immediately after step 2, repeat the preparation plan with `mappings: {"front_v.1.1.png":"probe-front_v.1.2.png","rear_v.1.1.png":"probe-rear_v.1.2.png"}` and remove `archive_names`. | With a distinct seed mapping in the same service minute, expect an occupied archive timestamp. If the minute rolled over, leave a successful plan unexecuted and use the developer clock test for this boundary. |
| Offline replay wrong pin | Call `artifact_verify_replay` with `F.offline_replay` but set `expected_ref.sha256` to `F.negative_requests.wrong_sha256`. | `status: "blocked"`, identifying the invalid expected artifact pin. |
| Live replay wrong prompt | Repeat the solid receipt verification with only `expected_prompt_id` set to `"wrong-prompt"`. | Local receipt mismatch. No new submit. |

### Late export conflict before the first write

Call `export_job_results` with the following plan and save its exact `write_arguments` without executing them yet.

```json
{
  "project_id":"@C.binding.project_id","job_id":"@C.binding.job_id",
  "outputs":[
    {"role":"probe-first","job_path":"@Review.artifacts.evidence_path","expected_sha256":"@Report.sha256","destination":"QC/preflight-first.json"},
    {"role":"probe-last","job_path":"@Edit.output_path","expected_sha256":"@Edit.output_sha256","destination":"QC/preflight-last.png"}
  ]
}
```

Call the same tool with this independent plan, then execute that plan's returned `write_arguments`.

```json
{
  "project_id":"@C.binding.project_id","job_id":"@C.binding.job_id",
  "outputs":[{"role":"probe-last","job_path":"@Review.artifacts.comparison.path","expected_sha256":"@Comparison.sha256","destination":"QC/preflight-last.png"}]
}
```

Retry the independent write and verify the identical bytes in place. Now execute the original two-output write. Expect `status: "conflict"` and a `destination_conflict` blocker for the last destination with the different stored hash. Inspect project-side `QC/preflight-first.json` and require that it is absent. Reopen `QC/preflight-last.png` and require `Comparison.sha256`. This conflict uses only public calls.

### Developer harness coverage

Run the repository suite with the existing environment's Python, `python -m unittest discover -s tests -v`, and `ruff check .`. Keep harness evidence separate from public MCP calls. Candidate preparation harness exercises interrupted journal resume, same-minute archive and receipt behavior and timestamp handling. Stage/export harness exercises stale stored bytes, no writes before preflight, interrupted writes and recovery. Publication harness exercises interruptions at the manifest switch, concurrent writers, and retry/reader consistency. Consult the corresponding `test_prepare_candidates_*`, `test_project_stage`, `test_project_export`, `test_publish_approved_set` and `test_streamable_http` tests for the exact cases. Record a harness case as covered only when its applicable test ran successfully.

## 7. Switch back to production for the Daisy plan

After disposable acceptance, switch back to the original production endpoint and initialize a fresh session. Call `get_context({})` again; confirm `binding.environment` is `"production"` and use the exact returned IDs. Use the operator's prior pinned staging request for the three Daisy inputs, in order (Body v1.2 Back candidate, approved rear Face v1.2, approved Hair v1.1). Preserve every original exact path or Asset MCP ID and SHA-256. Set `execution: "plan"` and replace only the binding with the discovered IDs. If the prior pinned request is unavailable, record BLOCKED and request it from the operator. Record the plan and any drift by role, path and pin. Leave any returned `write_arguments` unexecuted.

## Evidence matrix for handoff

For each row record PASS, FAIL, BLOCKED or NOT RUN, the exact response or receipt and relevant path/pin. Use FAIL when observed behavior differs from the expectation and BLOCKED when a prerequisite is missing. Mark dependent rows NOT RUN when a prior step prevented execution. Record owner-gate approvals and pending decisions independently.

| Check | Evidence kind | Retain |
| --- | --- | --- |
| Production and run discovery | Public MCP | Builds, inventories, binding IDs, exact first call, fixture and guide results |
| Revision preparation and staging | Public MCP and independent readback | Archive index and sidecar pins, untouched files, seed-to-stage pins, identical retry |
| Native crop and inert API packet | Public MCP and independent readback | Crop samples, staged slot order, UTF-8 prompt pin, bound graph |
| Alignment, permission and deterministic edit | Public MCP and independent readback | Geometry, mask/opacity samples, protected alpha and saved pixel digest, approval state |
| RGB replay | Public MCP and independent readback | Encoded and decoded digests, changed/frozen counts |
| Solid donor and export | Public MCP and independent readback | UUID, prompt ID, receipt and history, raw → placed → edited → exported pins, rendered comparison |
| Qwen | Public MCP and independent readback | Advertised capability, ordered source pins, result and receipt, separately reported history |
| Supersession and first publication | Public MCP and independent readback | Sealed digests, actual owner decision or pending gate, resume calls, active/archive/member/overview pins and retries |
| Second layout and expected blockers | Public MCP and independent readback | Three seeds, separate working location, per-case error and unchanged or absent output |
| Timing, interruptions and concurrency | Developer harness | Named tests and results |
| Daisy | Public MCP, production plan only | Exact input pins, discovered binding and drift or blocker |

Include a representative rendered native PNG in the report, along with its saved artifact path and stored hash and, if reduced, the emitted preview dimensions. Preserve the exact arguments for any authorized pending resume and identify the first outstanding acceptance row.
