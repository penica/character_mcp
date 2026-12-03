# Protected regional Qwen generation

Run the whole workflow through Character MCP on a disposable job root. The
endpoint advertises `regional_generation` when Qwen reference generation or
native Qwen inpaint is enabled. Call `get_context({})`, then use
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
   `exclusions` and `opacity` when present, and `donor` with the original prepare inputs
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
   `mask_ref` and `exclusions_ref`. If used, supply prepare's opacity pin as
   `opacity_ref`. Use restore's `donor` as `patch_ref`
   and apply's output path and SHA-256 as `expected_ref`. Look for
   `status:"verified"` and both `metrics.file_match` and
   `metrics.pixel_match` true.

Prepare and restore seal packets under `artifact-packets/qwen-regional-v1/<digest>/`.
The plan captures the original context request and clipped native half-open
crop. The pilot expands the effective-permission bounds by 16 native pixels,
scales the longest crop edge to 512 with Lanczos, and centers it on a white
512 × 512 working image. It flattens target alpha onto white for conditioning.
The legacy `qwen_reference` graph takes three image inputs and may change
any working pixel. That plan records `generation_mask=null`. Restore requires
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

## Native inpaint preparation

Use the same sequence, with these fields in the prepare request.

```text
{
  "request": {
    "action": "prepare",
    "workflow_id": "reference_inpaint",
    "base": BASE_PIN,
    "permission": PERMISSION_PIN,
    "exclusions": EXCLUSION_PIN,
    "opacity": OPACITY_PIN,
    "generation_mask": GENERATION_MASK_PIN,
    "references": [VISUAL_REFERENCE_PIN]
  }
}
```

For `masked_inpaint`, omit `references`. Independently pin a native-size
8-bit binary L-mode generation mask. White requests denoising. The crop
contains both the effective permission and all white generation-mask pixels.
Prepare applies the same placement as the target with nearest-neighbor
mask resampling and black padding. It records both source and working
mask pins, transform, polarity, and zero expansion and feathering. Supply
the visual reference as an 8-bit RGB PNG with both edges positive multiples
of 32. If supplied, opacity is a separately pinned native-size 8-bit
L-mode PNG. It affects the protected composite and remains independent of
the sampler mask.

Use the returned `generation` object as in step 2. Restore checks the
completed receipt against the staged inputs and exact recipe, then verifies
the plan's source pins and inverse transform. Generation context can extend
outside effective permission. The reviewed composite honors native permission,
hard exclusions and opacity and preserves base alpha.

The public Streamable HTTP tests use a simulated backend. See the [XPU
qualification record](../handoffs/qwen-masked-qualification.md) for the five
disposable graph controls and [issue #87](https://github.com/penica/character_mcp/issues/87)
for serialized public live acceptance.

For canvas extension, use the [pinned outpaint handoff](canvas_geometry.md)
to build the native canvas and both masks, then verify the applied result
against the original source rectangle.
