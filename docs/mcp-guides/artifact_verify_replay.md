# artifact_verify_replay

Verify a pinned protected edit, an offline RGB fixture, or an existing completed ComfyUI job record. All refs are job-root-relative objects with path and file sha256. Use a caller-chosen portable task_id of 1–64 characters.

| check_kind | Required besides task_id | Optional | Inapplicable |
| --- | --- | --- | --- |
| offline_fixture | recipe_id = masked_rgb_commit_v1, base_ref, patch_ref, mask_ref, expected_ref | frozen_from_row, expected_permission_pixels, expected_changed_pixels, srgb_intent | Omit receipt_ref and expected_prompt_id. Leave check_history false. |
| offline_fixture | recipe_id = protected_composite_v1, base_ref, mask_ref, expected_ref, and exactly one of patch_ref or color | exclusions_ref, opacity_ref, donor_blend (default replace) | Omit legacy offline numeric options and receipt arguments. Leave check_history false. |
| live_receipt | receipt_ref, expected_prompt_id from the retained job record | check_history (default false) | Omit recipe_id and all offline refs and options. |

Both modes accept schema_version = "1.0". execution defaults to plan, which checks without writing. For write, reuse the reviewed arguments with execution = write and expected_plan_sha256 from the successful plan.

For masked_rgb_commit_v1, PNGs have equal native width and height. Base and expected are RGB, patch is RGBA and mask is L with only 0 and 255. This recipe copies patch RGB under permission, including RGB from fully transparent patch pixels. frozen_from_row is an integer in [0, height]. Rows with native y at or below that boundary (y >= frozen_from_row) must stay unchanged. Counts are integers from zero through canvas area. srgb_intent is an integer 0–3 when present.

## Protected composite replay

Use the original inputs and parameters from an applied `protected_edit`. Pin `base_path` as `base_ref`, `mask_path` as `mask_ref`, and the applied `output_path` / `output_sha256` as `expected_ref`. Pin `donor_path` as `patch_ref`, or supply the original `color` in #RRGGBB form. Forward any `exclusions_path` and `opacity_path` as `exclusions_ref` and `opacity_ref`. Use the same `donor_blend`. Review and coverage inputs have no effect on replay pixels.

Each pinned file is limited to 32 MiB. PNGs must be native size, single-frame, 8-bit, and at most 8,000,000 pixels. Base and donor support RGB/RGBA, and the expected result must match the base mode. Permission and exclusions are binary L PNGs. Opacity is grayscale L. Exclusions remove pixels from permission. A donor must have the same decoded ICC profile bytes as the base, and the output carries the base ICC, sRGB, gamma and chromaticity declarations when present. The compositor blends stored samples without a color-space conversion.

The `protected_composite_v1` recipe versions the protected compositor and PNG save rules. RGBA replacement into an RGBA base copies donor alpha inside effective permission. Alpha mode or an opacity map preserves base alpha, as does a solid color. An RGBA donor into an RGB base automatically uses donor alpha. When donor alpha and opacity both apply, their product gives the weight over 65025, with a single nearest-integer rounding of each RGB channel. One weight uses the same nearest-integer rule over 255. Replay shares the protected apply encoder and reports its Pillow and zlib versions. Older protected results that omitted color declarations can still pass with a file-match warning when pixels, protection and ICC agree.

- `input_integrity` is true once all required snapshots pass their file pins and the source inputs can be loaded. A blocked request can still have valid pins.
- `pixel_match` compares `pixel_sha256` with `expected_pixel_sha256` using `pixel_digest_version` = `character-mcp-pixels-v1`. The digest covers mode, dimensions, and every stored sample, including RGB under zero alpha.
- `file_match` compares `file_sha256` with the expected file pin. A byte difference is a warning if decoded pixels, protection, and ICC pass. For `masked_rgb_commit_v1`, a byte difference continues to block.
- `icc_profile_match` compares replay and expected ICC bytes to the base. `icc_profile_sha256` is the base ICC pin or null when absent.
- `counts` and `expected_counts` compare the replay and pinned result respectively to the base. Each includes `changed_rgb_pixels`, `changed_pixels_outside`, `changed_exclusion_pixels`, and `changed_alpha_pixels`. Changes outside effective permission or in exclusions block replay. Changes in alpha also block when `preserve_alpha` is true. `effective_permission_pixels` counts permission after exclusions.
- A write revalidates the files and binds the pins, parameters and evidence to the plan digest. A successful write publishes the newly encoded replay and the plan evidence.

A receipt is an existing pinned JSON job record with status = completed, prompt_id, executed graph, optional graph_sha256, inputs array and nonempty outputs array. Items carry path and sha256 pins of retained PNGs. Outputs must be RGB or RGBA. Use the original record and expected prompt ID issued by the execution workflow.

## Response and handoff

Read structuredContent or its JSON text counterpart. No MCP image block is included. Check status and blockers[] before continuing.

- status = verified is a successful plan. status = written adds artifacts["evidence.json"] and, for offline replay, artifacts["replay.png"], each a job-relative path. A repeated identical write verifies the sealed packet. On blocked, inspect blockers and run a fresh plan after fixing the reported discrepancy.
- Legacy masked RGB metrics include recipe_id, mode, width, height, permission_pixels, changed_pixels, changed_pixels_inside, changed_pixels_outside, changed_bounds (nullable native half-open box), frozen_from_row, frozen_changed_pixels, frozen_permission_pixels, srgb_intent, file_sha256, pixel_sha256, expected_pixel_sha256, file_match, pixel_match, expected_permission_pixels, expected_changed_pixels and encoder. For export, use artifacts["replay.png"] as job_path and metrics.file_sha256 as expected_sha256.
- Receipt metrics include local_check, prompt_id, graph_sha256 and receipt_files.inputs[] and .outputs[] with path, sha256, mode, width, height and pixel_sha256. live_history.status is unchecked, unavailable, missing or found. A found entry can include nullable graph_match and graph_sha256 when the history exposes a graph. Local verification and historical proof have independent outcomes. Optional history lookup happens after reproducible local checks and is outside the plan digest and stored evidence.

## Offline example

Pin four 4×3 synthetic images. Use RGB base, RGBA patch, L permission with one 255 pixel and RGB expected with exactly the permitted RGB sample changed. Encode expected with the same PNG encoder settings as the recipe. Save the plan arguments as replay_args.

~~~json
{"tool":"artifact_verify_replay","save":"replay_plan","arguments":{"task_id":"example-replay","check_kind":"offline_fixture","recipe_id":"masked_rgb_commit_v1","base_ref":"$fixture.base_ref","patch_ref":"$fixture.patch_ref","mask_ref":"$fixture.mask_ref","expected_ref":"$fixture.expected_ref","frozen_from_row":2,"expected_permission_pixels":1,"expected_changed_pixels":1}}
~~~

~~~json
{"tool":"artifact_verify_replay","save":"replay_write","arguments":{"$extend":"$replay_args","execution":"write","expected_plan_sha256":"$replay_plan.plan_sha256"}}
~~~

~~~json
{"tool":"artifact_verify_replay","save":"replay_retry","arguments":{"$extend":"$replay_args","execution":"write","expected_plan_sha256":"$replay_plan.plan_sha256"}}
~~~

Retry the identical resolved write.

## Existing receipt example

The execution reference must come from a completed execution that actually retains the supported record. Bind execution.receipt_ref and execution.prompt_id from that record and save this request as receipt_args. History is optional and requires a configured ComfyUI URL.

~~~json
{"tool":"artifact_verify_replay","save":"receipt_plan","arguments":{"task_id":"example-receipt","check_kind":"live_receipt","receipt_ref":"$execution.receipt_ref","expected_prompt_id":"$execution.prompt_id","check_history":true}}
~~~

~~~json
{"tool":"artifact_verify_replay","save":"receipt_write","arguments":{"$extend":"$receipt_args","execution":"write","expected_plan_sha256":"$receipt_plan.plan_sha256"}}
~~~

~~~json
{"tool":"artifact_verify_replay","save":"receipt_retry","arguments":{"$extend":"$receipt_args","execution":"write","expected_plan_sha256":"$receipt_plan.plan_sha256"}}
~~~

Retry the identical resolved write. An unavailable or missing history result carries only the local verification outcome.

## Protected composite example

Use refs from a protected edit with a donor, exclusions and opacity. Bind `apply` to the structured response from the confirmed apply.

```json
{"tool":"artifact_verify_replay","save":"protected_plan","arguments":{"task_id":"protected-alpha","check_kind":"offline_fixture","recipe_id":"protected_composite_v1","base_ref":"$fixture.base_ref","patch_ref":"$fixture.donor_ref","mask_ref":"$fixture.mask_ref","exclusions_ref":"$fixture.exclusions_ref","opacity_ref":"$fixture.opacity_ref","donor_blend":"alpha","expected_ref":{"path":"$apply.output_path","sha256":"$apply.output_sha256"}}}
```

Save the resolved arguments as `protected_args`. Review the plan before writing.

```json
{"tool":"artifact_verify_replay","save":"protected_write","arguments":{"$extend":"$protected_args","execution":"write","expected_plan_sha256":"$protected_plan.plan_sha256"}}
```
