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

`structuredContent.artifacts.comparison.path`, `crops[].path` and `evidence_path` are under the same edit root. Each comparison records a shared panel scale and half-open `panel_boxes.base` and `panel_boxes.result` in sheet coordinates. Each crop also records the original `box`. Panels scale down to at most 768 pixels on the longest side with Lanczos. The native PNG image block is a comparison preview capped at 512 pixels on the longest side. The JSON text block matches the saved report and structured evidence. Sheets render the stored samples with no ICC conversion. Compare the verification counts from native pixels, independently of preview sampling. Input PNGs and saved PNG artifacts report the root-relative path, file `sha256`, decoded `pixel_sha256`, `pixel_digest_version`, `size` as [width, height], and `mode`. The digest version is `character-mcp-pixels-v1`. Reopen the returned paths and file pins with `inspect_file` to verify the decoded digests.

A repeated call without `presentation` saves a fresh comparison directory. Compare pixels and report fields if checking legacy replay. Out-of-bounds crops and invalid masks are MCP errors. Correct them or omit the optional fields.

## Diagnostic review

The four legacy arguments retain their meanings. Add any options below to the
same call. The base and result define the exact checks. The panel list defines
display order and can include references on other grids. The tool does not
align images or infer corresponding pixels.

```json
{
  "base_path": "base.png",
  "result_path": "clean.png",
  "mask_path": "permit.png",
  "panels": [
    {"label": "Candidate", "path": "clean.png"},
    {"label": "Reference", "path": "reference.png"},
    {"label": "Original", "path": "base.png"}
  ],
  "layout": "grid",
  "native_crops": [
    {"label": "Reference detail", "path": "reference.png", "box": [11, 2, 14, 5]},
    {"label": "Candidate detail", "path": "clean.png", "box": [3, 1, 4, 2]}
  ],
  "views": ["overlay", "difference", "amplified_difference", "change", "permission",
            "exclusions", "alpha", "background_deviation"],
  "protected_masks": {"silhouette": "silhouette.png", "face": "face.png"},
  "exclusions_path": "exclusions.png",
  "background": {"mask_path": "background.png", "rgba": [10, 20, 30, 0]},
  "expected_size": [800, 4],
  "require_unchanged_alpha": true,
  "image_output": "native-1"
}
```

- `panels` takes up to seven paths with distinct labels. `layout` is
  `side_by_side` by default, or `grid` for row-major placement. Grid without
  explicit panels displays Base and Result. Read `artifacts.panels.panels[]`
  for ordered labels, paths and half-open sheet boxes, and
  `artifacts.panels.scale` for the common display scale. Equal scale preserves
  relative native sizes across different image dimensions. The legacy comparison
  remains available through `artifacts.comparison`.
- `native_crops` takes up to eight labeled, independent requests. Each box
  fits its own source and is saved at 1× in the original RGB or RGBA mode,
  including hidden RGB samples. Read `artifacts.native_crops[]` for file metadata,
  `source_path` and the native `box`. `inputs.panels` and
  `inputs.native_crops` carry the corresponding source pins.
- `views` selects native-size diagnostic PNGs keyed by name in
  `artifacts.views`. Overlay composites the result above the base with the
  result alpha halved and rounded up. Difference takes the greater of each
  absolute RGB-channel delta and the absolute alpha delta. Amplified difference
  multiplies those values by eight and clips at 255. Change and background
  deviation are binary maps with white for differences. Alpha is the absolute
  alpha delta. Permission and exclusions reproduce their binary masks.
  Pixel-comparison views require same-size aligned inputs. The permission,
  exclusions and background-deviation views require their corresponding inputs.
- `image_output` defaults to the legacy reduced `preview`. Select
  `comparison`, `panels`, a requested view name, or `native-N` with a
  one-based crop index for the exact saved PNG as a native MCP image block.
  Native image output is capped at 8 MiB. Retry with a smaller crop,
  `preview`, or `none` to return evidence without an inline image.
- `protected_masks` takes up to eight region names mapped to binary L PNG
  paths. A value of 255 selects pixels that must equal the base, as it does in
  `exclusions_path`. Permission uses the opposite convention and checks
  pixels outside the white region. Masks are on the base grid. For
  `background`, white selects result pixels that must exactly match the
  supplied four 8-bit RGBA channels. Choose the background region explicitly.
  `expected_size` checks result dimensions. `require_unchanged_alpha`
  checks the entire result alpha plane, with implicit 255 for RGB.
- `checks.passed` aggregates the requested checks. Each region reports
  `checked_pixels`, `violation_pixels` and one enclosing native half-open
  `violation_box` or null. Region keys are `checks.protected_masks.<name>`,
  `checks.outside_permission`, `checks.exclusions`, `checks.background`
  and `checks.alpha`. Regions may overlap and are evaluated independently.
  The result records `checks.dimensions_match` when an expected size is
  supplied. A dimension mismatch makes requested region checks unavailable.
  A completed diagnostic call still saves evidence when checks fail.

Each source is an 8-bit single-frame PNG within the 8,000,000-pixel and
32 MiB per-file limits. Distinct RGB/RGBA inputs share a 33,554,432-pixel budget. Saved diagnostic
PNGs carry file and decoded digests, mode, size and scale. The JSON report has
an `evidence_path` and is also returned as text and structured data.
Correct invalid arguments or resolve storage errors before retrying. A failed call leaves
no new review directory.

The example uses files generated by the disposable Streamable HTTP fixture.
From a checkout with the development dependencies installed, run
`.venv/bin/python -m unittest discover -s tests -p test_streamable_http.py -k diagnostic -v`.

## Bounded boundary review and export

Use `presentation` to save a replayable job packet. The panel order is the
order supplied in `panels`. Use the original and current images as the base
and result when those are the images whose pixels you need to verify. Use
`native_crops` for exact stored samples from any reference panel.

<!-- example: boundary_review review_images -->
```json
{
  "base_path": "original.png",
  "result_path": "current.png",
  "panels": [
    {"label": "Original", "path": "original.png"},
    {"label": "Reference", "path": "reference.png"},
    {"label": "Previous", "path": "previous.png"},
    {"label": "Current", "path": "current.png"}
  ],
  "layout": "grid",
  "views": ["overlay", "amplified_difference"],
  "presentation": {
    "native_scale": true,
    "sheet_size": [2048, 2048],
    "overlay_opacity": 0.35,
    "difference_gain": 12,
    "magnification": 6,
    "grid": true,
    "rulers": true,
    "defect_boxes": [{"label": "Clipped edge", "box": [2, 1, 5, 4]}]
  },
  "image_output": "detail-1"
}
```

- `native_scale: true` renders comparison panels and paired crops at 1×.
  Otherwise sheets share a scale capped by the 768-pixel panel limit and the
  available sheet dimensions. `sheet_size` is the maximum `[width, height]`
  including labels and gaps. Each edge accepts 1–4096 and defaults to 4096.
  Each rendered sheet is limited to 8,000,000 pixels. Increase the bound,
  choose grid layout, or use smaller crops if a requested scale fails to fit.
  Independent native crops and diagnostic views retain their native dimensions.
- `overlay_opacity` ranges from 0 to 1 and defaults to 0.5. It multiplies
  result alpha before compositing, rounding halves up.
  Integer `difference_gain` ranges from 1 to 32 and defaults to 8 for
  `amplified_difference`. Verification counts use exact native samples.
- Supply up to eight labeled `defect_boxes` from verified upstream findings,
  such as a region mismatch box or protected coverage finding on the same
  grid. The tool checks the coordinates against both images and makes no
  independent defect classification. Each box yields a paired crop in
  `artifacts.defects` and a nearest-neighbor comparison in `artifacts.details`.
  Requesting magnification or enabling grid or rulers also generates details
  for explicit `crop_boxes`, before the defect details. One call accepts
  up to eight explicit comparison crops and eight combined details.
- Integer `magnification` ranges from 1× to 16× and defaults to 4×. The
  optional grid marks internal native pixel boundaries and requires at least
  2× magnification. Rulers label zero-based source coordinates outside the
  panels. Each artifact gives its native half-open `box`, rendered
  `panel_boxes`, and `scale`. Select `defect-N` or `detail-N` (one-based)
  to return the exact saved PNG as MCP image content, within the 8 MiB limit.
- Any supplied `presentation`, including `{}`, enables sealed packet
  publication under `artifact-packets/image-review/<artifact_id>/`. The ID
  binds the inputs, presentation, report and rendered PNG pins. Identical
  requests yielding identical bytes verify and reuse the same packet.
  The PNG byte budget is 128 MiB per packet. The response includes the
  report's `evidence` path and encoded SHA-256. The saved JSON omits its
  own pin. All paths use the job root.

Pass the returned pins to `export_job_results` on a project-bound server.
Use an authorized QC destination for each output. The example uses the
first detail PNG and the report. Send the export plan's exact
`write_arguments` to copy and verify both files. Use the export receipt
to map job paths in the report to destination paths.

```json
{
  "project_id": "test",
  "job_id": "review",
  "outputs": [
    {
      "role": "review-report",
      "job_path": "${boundary_review.evidence.path}",
      "expected_sha256": "${boundary_review.evidence.sha256}",
      "destination": "QC/evidence.json"
    },
    {
      "role": "boundary",
      "job_path": "${boundary_review.artifacts.details[0].path}",
      "expected_sha256": "${boundary_review.artifacts.details[0].sha256}",
      "destination": "QC/detail-1.png"
    }
  ],
  "preview_role": "boundary"
}
```

Run the synthetic TCP review and export check with
`.venv/bin/python -m unittest discover -s tests -p test_streamable_http.py -k review_presentation -v`.
