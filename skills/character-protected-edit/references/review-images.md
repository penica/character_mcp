# Image comparison and evidence

Call `review_images` with `base_path` and `result_path` for RGB or RGBA PNGs. For a previous step's result, reuse its root-relative artifact path. Add `crop_boxes` only for requested detail regions. Each box is an integer `[left, top, right, bottom]` rectangle in native pixels with exclusive right and bottom edges. Each box must be nonempty and fit both images.

For inside/outside counts, supply `mask_path` for a base-sized binary L-mode PNG with white pixels marking the effective editable area. For a protected edit with exclusions, use a mask that already removes the excluded pixels. If that mask is unavailable, omit `mask_path`, use the visual comparison, and retain the original edit's `changed_pixels_outside` as the containment result.

On `status: "complete"`, use the inline PNG for a reduced preview. The saved same-scale comparison is at `artifacts.comparison.path`. Requested crop sheets are at `artifacts.crops[].path`, with encoded PNG SHA-256 values in `artifacts.comparison.sha256` and `artifacts.crops[].sha256`. The JSON report is at `artifacts.evidence_path`. Report the relevant SHA-256 values from `inputs.base.sha256`, `inputs.result.sha256`, and `inputs.mask.sha256` when present.

For equal dimensions, `verification` reports `total_pixels`, `changed_pixels`, `unchanged_pixels`, and `changed_alpha_pixels`. A supplied mask adds `changed_pixels_inside` and `changed_pixels_outside`. The comparison counts exact RGBA values, treating RGB as opaque. With different dimensions, `verification.available` is false with `reason: "dimension_mismatch"`, and the visual artifacts remain available. Report pixel evidence separately from what you observe in the comparison. The owner decides visual approval.

If a visible correction was requested and the count inside the effective mask is zero, report that the edit had no effect in that region. For reference-guided edits, review the result against the approved reference for likeness or fit and against the original base for preservation. Keep the output as a candidate until the owner approves it for its intended scope.

Use the saved comparison and crop rows’ `sha256` for byte verification. The `pixel_sha256` uses `character-mcp-pixels-v1` and matches the decoded digest from `inspect_file` on a bound endpoint.


## Diagnostic packets

Load `get_tool_guide` with `{"tool_name":"review_images"}` for the current
callable example. When `tools/list` advertises `presentation`, provide it to
seal the comparison and its report as a replayable packet. Use native
half-open boxes for labeled crops and pass verified upstream finding boxes
for paired detail views. Output selectors such as `detail-1` refer to
artifacts requested in the same call. Compare the returned image and saved
file pins, and use the pinned report and detail PNGs in a QC export plan.

The original request without `presentation` still supports the existing
comparison and exact checks. Use its `artifacts.evidence_path` for readback.
A sealed diagnostic packet supplies the report's `evidence` path and hash.
