# review_images

Supply root-relative `base_path` and `result_path` for two 8-bit RGB or RGBA PNGs. For crops, give `crop_boxes` as a list of integer `[left, top, right, bottom]` native-pixel boxes. The exclusive right and bottom edges and all boxes must fit both images. Omitted, null or empty `crop_boxes` produce no crops. Optional `mask_path` is a base-sized binary L PNG with 255 for permission. Use the effective mask from `build_edit_mask` for inside/outside counts.

<!-- example: review review_images -->
```json
{
  "base_path": "base.png",
  "result_path": "${applied.output_path}",
  "mask_path": "${mask.mask_path}",
  "crop_boxes": [[4, 3, 7, 5]]
}
```

Read `structuredContent.inputs.base` and `inputs.result` for paths, file hashes, dimensions and modes, and `inputs.mask` for the supplied mask path and file hash. Equal dimensions yield `verification.available: true`, totals for changed, unchanged and alpha-changed pixels, plus inside/outside counts when a mask is supplied. Dimensions may differ. In that case the result still has status complete, comparisons are saved, and `verification` only has `available: false` and `reason: "dimension_mismatch"`. Exact pixel checks compare stored RGBA samples, including RGB under zero alpha. RGB inputs have implicit alpha 255.

`structuredContent.artifacts.comparison.path`, `crops[].path` and `evidence_path` are under the same edit root. Each comparison records a shared panel scale and half-open `panel_boxes.base` and `panel_boxes.result` in sheet coordinates. Each crop also records the original `box`. Panels scale down to at most 768 pixels on the longest side with Lanczos. The native PNG image block is a comparison preview capped at 512 pixels on the longest side. The JSON text block matches the saved report and structured evidence. Sheets render the stored samples with no ICC conversion. Compare the verification counts from native pixels, independently of preview sampling. Inputs, the saved comparison, and each crop report file `sha256`, `pixel_sha256`, and `pixel_digest_version`. Saved comparison and crop rows include their PNG `size` and `mode`. Reopen the returned paths and file pins with `inspect_file` to verify the decoded digests.

A repeated call saves a fresh comparison directory. Compare pixels and report fields if checking replay. Out-of-bounds crops and invalid masks are MCP errors. Correct them or omit the optional fields.
