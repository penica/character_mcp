# protected_edit

Use root-relative paths. Supply `stage`, an 8-bit RGB or RGBA `base_path`, a native-size binary L `mask_path`, and exactly one of `donor_path` or `color`. The latter accepts `#RRGGBB` and is normalized to lowercase. Optional binary `exclusions_path` subtracts from permission. A supplied `opacity_path` is a native-size L PNG with weights 0–255. It applies only inside permission.

For a donor, use a PNG matching the base dimensions and exact ICC profile bytes. `donor_blend` defaults to `replace`. Equal-mode replacement without opacity copies every donor channel inside permission, including RGBA alpha. An RGBA donor over an RGB base automatically uses alpha blending. An RGB donor over an RGBA base needs `donor_blend: "alpha"` or opacity. Alpha blending preserves base alpha. In the color case, donor_blend has no effect on pixels but remains part of the review identity. `donor_feature_path` is forbidden with `color`.

Coverage is computed during donor preview before clipping and independently of the blend and opacity settings. The integer `coverage_threshold` defaults to 16 and ranges from 1 to 255. Nonopaque donor alpha at or above the threshold is meaningful, optionally intersected with the binary donor feature mask. An opaque donor needs that feature mask for coverage counts. The threshold is part of review identity even where it has no effect on coverage. Measured `donor_coverage.outside_permission` and `over_exclusions` include `pixels` and a half-open `bbox`, null if empty.

<!-- example: preview protected_edit -->
```json
{
  "stage": "preview",
  "base_path": "base.png",
  "mask_path": "${mask.mask_path}",
  "exclusions_path": "${mask.exclusions_path}",
  "donor_path": "${direct.output_path}",
  "donor_blend": "alpha",
  "opacity_path": "${mask.opacity_path}"
}
```

Replace each `${name.field}` with the exact field from that example's structured result. Preview ignores `review_id` and `confirmed`. Display its native PNG overlay (cyan permission, magenta exclusions and orange clipped donor when coverage is available) and obtain owner confirmation. The overlay displays mask and coverage geometry. Use an exact proposed preview to review the blend before applying.

<!-- example: applied protected_edit -->
```json
{
  "stage": "apply",
  "base_path": "base.png",
  "mask_path": "${mask.mask_path}",
  "exclusions_path": "${mask.exclusions_path}",
  "donor_path": "${direct.output_path}",
  "donor_blend": "alpha",
  "opacity_path": "${mask.opacity_path}",
  "review_id": "${preview.review_id}",
  "confirmed": true
}
```

To use solid color, preview the following, then repeat with `stage: "apply"`, the new `review_id` and actual owner confirmation.

<!-- example: color_preview protected_edit -->
```json
{
  "stage": "preview",
  "base_path": "base.png",
  "mask_path": "${mask.mask_path}",
  "color": "#c86e32"
}
```

Read `structuredContent.status` (awaiting_review or verified) and its mirrored JSON text block. `review_id` hashes the contract version, ordered input paths, input file hashes, normalized color, blend, threshold, proposed decoded-pixel digest and counts. `input_sha256` maps roles to encoded file hashes. Apply returns `confirmation: "caller_attestation"`, `output_path`, `output_sha256`, and `changed_pixels_outside: 0` from reopening the saved PNG and comparing every stored channel. Show a fresh preview and obtain confirmation again if inputs change. Retrying an unchanged verified apply writes a fresh result path. Use the result path in `review_images.result_path`.

Blending operates on stored RGB sample values. With donor alpha and opacity, the tool uses the product of the two weights divided by 65,025 and rounds each RGB channel once. A single weight uses Pillow compositing. Output preserves the base ICC profile bytes when present. There is no ICC conversion or linear-light blending. For a known opaque RGB replacement, `artifact_verify_replay` with `masked_rgb_commit_v1` offers separate encoded-file and decoded-pixel checks. That recipe uses an RGB base and expected PNG, a full-canvas RGBA patch, and a binary L mask. It copies patch RGB under permission, ignores patch alpha, and uses its own encoder options.

<!-- example: color_applied protected_edit -->
```json
{
  "stage": "apply",
  "base_path": "base.png",
  "mask_path": "${mask.mask_path}",
  "color": "#c86e32",
  "review_id": "${color_preview.review_id}",
  "confirmed": true
}
```

For this fixture, the color apply golden is an 11×9 RGB PNG. Put `[200,110,50]` at columns 4–5, rows 3–4, and `[20,30,40]` everywhere else. Save it as `golden.png` with the default Pillow PNG encoder and create a uniform 11×9 RGBA `solid-patch.png` of `[200,110,50,255]`. Each named `*_pin` below is the whole file reference object with `path` and independently hashed `sha256`.

<!-- example: golden_replay artifact_verify_replay -->
```json
{
  "task_id": "golden",
  "check_kind": "offline_fixture",
  "recipe_id": "masked_rgb_commit_v1",
  "base_ref": "${base_pin}",
  "patch_ref": "${patch_pin}",
  "mask_ref": "${mask_pin}",
  "expected_ref": "${golden_pin}",
  "frozen_from_row": 5,
  "expected_permission_pixels": 4,
  "expected_changed_pixels": 4
}
```

Check `metrics.file_match`, `metrics.pixel_match`, `metrics.file_sha256`, and `metrics.pixel_sha256`. Row 5 and all later rows are frozen. To retain verified evidence, repeat with `execution: "write"` and `expected_plan_sha256` from the plan.

## Exact proposed preview

For the solid-color fixture above, call `protected_edit` with these arguments after building the mask.

```json
{
  "stage": "preview",
  "base_path": "base.png",
  "mask_path": "${mask.mask_path}",
  "color": "#c86e32",
  "include_proposed": true,
  "include_difference": true,
  "review_boxes": [[3, 2, 7, 5]]
}
```

`include_proposed` adds full-resolution original and proposed PNGs and a labeled comparison. `include_difference` adds the full-resolution absolute RGB difference. `include_overlay` defaults to true. Up to four `review_boxes` add original and proposed crop pairs with exact stored samples. Use integer half-open coordinates within the base and up to 768 pixels per edge. Each option controls preview display only. When all extra options are omitted, preview returns the legacy overlay and creates no files.

The opt-in preview writes under a fresh job-relative `character-mcp-preview-…` directory. Each entry in `structuredContent.artifacts` carries a `role`, `path`, PNG file `sha256`, decoded `pixel_sha256`, `size`, `mode`, and `content_index`. The detail entries include their source `box`. The comparison entry records the display `scale`. Read `content[content_index]` for the native MCP PNG block. A null index means the full artifact remains available at its job-relative path. Inline PNGs have a total budget of 2 MiB before base64 encoding and a maximum edge of 1,560 pixels. The proposed artifact is review evidence. Apply returns the verified candidate at its own `output_path`.

Both stages return `review_contract_version: 3`, `pixel_digest_version`, `proposed_pixel_sha256`, and `counts`. Counts include `changed_rgb_pixels`, `changed_pixels_outside` effective permission, `changed_exclusion_pixels`, and `changed_alpha_pixels`. The outside and exclusion counts cover all stored channels. After owner review, use the existing apply call with the original edit inputs and `review_id` from this preview. Apply recomputes the proposal, reopens the encoded PNG, verifies its digest and counts, and returns `output_pixel_sha256` alongside the encoded `output_sha256`. Review IDs issued under contract 2 require a fresh preview and confirmation.

The decoded digest is `character-mcp-pixels-v1`. Its SHA-256 input is the ASCII version plus a NUL byte, the ASCII mode plus a NUL byte, width and height as two unsigned 32-bit big-endian integers, then the native row-major interleaved 8-bit samples. Supported modes are L, LA, RGB, and RGBA. RGBA includes the RGB values of transparent pixels. The digest excludes encoded PNG bytes, ICC data, and other metadata. The preview and apply separately pin input files by encoded SHA-256 and preserve the base ICC profile.
