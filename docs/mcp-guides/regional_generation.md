# Protected regional Qwen reference generation

Run the whole workflow through Character MCP on a disposable job root. The
endpoint advertises `regional_generation` when Qwen reference generation is
enabled. Call `get_context({})`, then use
`guide_calls.regional_generation` to reopen this guide. File pins use
`{"path":"job-relative.png","sha256":"<64 lowercase hex characters>"}`.

1. Call `regional_generation` with
   `{"request":{"action":"prepare","base":BASE_PIN,"permission":MASK_PIN,"exclusions":EXCLUSIONS_PIN,"references":[PRIMARY_PIN,SECONDARY_PIN]}}`.
   Use RGB or RGBA sRGB PNGs, which may be untagged when known to be sRGB.
   Masks are native-size binary L PNGs, with 255 selecting pixels. Omit
   `exclusions` if there are none. Empty effective permission is rejected.
   Optionally set `context` to an integer from 0 to 128 native pixels, or
   provide `crop_box:[left,top,right,bottom]` in native half-open coordinates.
   An explicit box must be inside the image and contain the whole effective
   permission. The default uses 16 pixels of context and clips at the edges.
   Save the returned `plan` pin and `transform`.
2. Call [comfy_generate](comfy_generate.md) with all fields from
   prepare's `generation` object, plus `action:"submit"`, a fresh UUID
   `submission_key`, and an edit `prompt`. Poll with
   `{"action":"status","submission_key":KEY}`. Recover ambiguous submissions
   using the same key. On `status:"completed"`, keep `record_ref` from the
   result. Preserve it as returned.
3. Call `regional_generation` with
   `{"request":{"action":"restore","plan_pin":PREPARE_PLAN,"job_pin":COMPLETED_RECORD_REF}}`.
   Restore requires the server's canonical generation record for that
   submission key and checks its pin, executed graph and retained file hashes with
   the existing receipt verifier. It also checks the ordered input paths and
   hashes against the prepare plan. Retry prepare and restore with identical
   arguments to recover the same packets. Restore rejects stale bytes and
   receipts for another plan.
4. Pass restore's `preview` object to [protected_edit](protected_edit.md).
   Add `include_proposed:true` and `include_difference:true` to inspect the
   proposal. Compare preview's `input_sha256` entries for `base`, `mask`,
   `exclusions` when present, and `donor` with the original prepare inputs
   and restore's `donor` pin. If any pin differs, recover the
   intended bytes before obtaining approval.
5. After owner review, copy restore's `preview` object, remove
   `save_review_receipt`, set `stage:"apply"` and `confirmed:true`, and copy
   preview's `review_id`, `review_receipt` and `apply_key`. Set
   `owner_approval.scope` to `"reviewed_protected_edit"`, set
   `owner_approval.review_sha256` to preview's `review_receipt.sha256`, and
   include the owner's evidence in `owner_approval.evidence`. Apply with
   those arguments. Keep the candidate's `output_path` and `output_sha256`.
6. For a disposable verification, call
   [artifact_verify_replay](artifact_verify_replay.md) with `task_id` set to
   a portable label, `check_kind:"offline_fixture"`,
   `recipe_id:"protected_composite_v1"`, and `donor_blend:"alpha"`.
   Use prepare's original base, permission and exclusion pins as `base_ref`,
   `mask_ref` and `exclusions_ref`. Use restore's `donor` as `patch_ref`
   and apply's output path and SHA-256 as `expected_ref`. Look for
   `status:"verified"` and both `metrics.file_match` and
   `metrics.pixel_match` true.

Prepare and restore seal packets under `artifact-packets/qwen-regional-v1/<digest>/`.
The plan captures the original context request and clipped native half-open
crop. The pilot expands the effective-permission bounds by 16 native pixels,
scales the longest crop edge to 512 with Lanczos, and centers it on a white
512 × 512 working image. It flattens target alpha onto white for conditioning.
The Qwen graph takes three image inputs. The plan records
`generation_mask=null`. Qwen may change any working pixel. Restore requires
a 512 × 512 result, discards generated alpha, crops out the recorded padding and
resizes back to the native crop. It rejects a no-op inside effective permission.
The protected composite uses only the native permission minus hard exclusions
and preserves base alpha.

The job record pins the uploaded PNGs, actual graph, prompt and parameters,
backend prompt ID and raw output. The restore packet pins the plan, job record,
raw result and aligned donor. Protected-edit receipts separately pin the
review and applied candidate. The workflow assumes sRGB samples and rejects
ICC-tagged PNGs. See [normalize_image_color](../../normalize_image_color.py)
for the existing color-normalization implementation.

The automated disposable fixture exercises these calls over Streamable HTTP
against a simulated ComfyUI response and independently checks the reopened
PNG. Local Qwen GPU inference and fresh independent client acceptance are
pending. See the [readiness inventory](../handoffs/daisy-comfy-readiness.md)
for backend, model and node evidence.
