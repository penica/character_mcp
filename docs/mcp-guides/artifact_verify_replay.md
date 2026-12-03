# artifact_verify_replay

Verify a pinned offline RGB fixture or an existing completed ComfyUI job record. All refs are job-root-relative objects with path and file sha256. Use a caller-chosen portable task_id of 1–64 characters.

| check_kind | Required besides task_id | Optional | Inapplicable |
| --- | --- | --- | --- |
| offline_fixture | recipe_id = masked_rgb_commit_v1, base_ref, patch_ref, mask_ref, expected_ref | frozen_from_row, expected_permission_pixels, expected_changed_pixels, srgb_intent | Omit receipt_ref and expected_prompt_id. Leave check_history false. |
| live_receipt | receipt_ref, expected_prompt_id from the retained job record | check_history (default false) | Omit recipe_id, all four image refs and all offline numeric options. |

Both modes accept schema_version = "1.0". execution defaults to plan, which checks without writing. For write, reuse the reviewed arguments with execution = write and expected_plan_sha256 from the successful plan.

Offline PNGs have equal native width and height. Base and expected are RGB, patch is RGBA and mask is L with only 0 and 255. This recipe copies patch RGB under permission, including RGB from fully transparent patch pixels. frozen_from_row is an integer in [0, height]. Rows with native y at or below that boundary (y >= frozen_from_row) must stay unchanged. Counts are integers from zero through canvas area. srgb_intent is an integer 0–3 when present.

A receipt is an existing pinned JSON job record with status = completed, prompt_id, executed graph, optional graph_sha256, inputs array and nonempty outputs array. Items carry path and sha256 pins of retained PNGs. Outputs must be RGB or RGBA. Use the original record and expected prompt ID issued by the execution workflow.

## Response and handoff

Read structuredContent or its JSON text counterpart. No MCP image block is included. Check status and blockers[] before continuing.

- status = verified is a successful plan. status = written adds artifacts["evidence.json"] and, for offline replay, artifacts["replay.png"], each a job-relative path. A repeated identical write verifies the sealed packet. On blocked, inspect blockers and run a fresh plan after fixing the reported discrepancy.
- Offline metrics include recipe_id, mode, width, height, permission_pixels, changed_pixels, changed_pixels_inside, changed_pixels_outside, changed_bounds (nullable native half-open box), frozen_from_row, frozen_changed_pixels, frozen_permission_pixels, srgb_intent, file_sha256, pixel_sha256, expected_pixel_sha256, file_match, pixel_match, expected_permission_pixels, expected_changed_pixels and encoder. For export, use artifacts["replay.png"] as job_path and metrics.file_sha256 as expected_sha256.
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
