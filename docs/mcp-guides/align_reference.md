# align_reference

Use an 8-bit RGB or RGBA PNG relative to the configured edit root. Supply positive integer `target_width` and `target_height` within 8,000,000 pixels, and exactly one of `landmarks` and `placement`. Omit the other or pass null.

Landmarks are corresponding `source` and `target` coordinates in `[x, y]` order, with the upper-left pixel center at `[0, 0]`. Fractional coordinates are supported. Supply at least two finite pairs with distinct points on each side. Coordinates may extend off canvas. The similarity transform uses uniform scaling, rotation and translation, with at most one pixel of residual per pair.

<!-- example: landmark align_reference -->
```json
{
  "source_path": "donor.png",
  "target_width": 11,
  "target_height": 9,
  "landmarks": [
    {"source": [0.25, 0], "target": [4.25, 3]},
    {"source": [2, 1], "target": [6, 4]}
  ]
}
```

Placement uses integer `[left, top, right, bottom]` boxes with exclusive right and bottom edges. A 3×2 donor at `[4,3,7,5]` occupies columns 4–6 and rows 3–4. Omit both source geometry fields when the decoded source is already the crop size.

<!-- example: direct align_reference -->
```json
{
  "source_path": "donor.png",
  "target_width": 11,
  "target_height": 9,
  "placement": {"crop_box": [4, 3, 7, 5]}
}
```

For padded or resized input, supply both `source_canvas_size` as `[width, height]` and `source_content_box` inside that canvas. The former must match the decoded source. The tool crops the content box and resizes it to the target box as needed. Optional `opacity_path` is a source-canvas-sized L PNG. The tool multiplies donor alpha by the matching opacity crop before resizing. Use `donor_blend: "alpha"` downstream and omit the opacity map there.

<!-- example: padded align_reference -->
```json
{
  "source_path": "padded.png",
  "target_width": 11,
  "target_height": 9,
  "placement": {
    "crop_box": [4, 3, 7, 5],
    "source_canvas_size": [7, 6],
    "source_content_box": [1, 1, 6, 5],
    "opacity_path": "padded-opacity.png"
  }
}
```

Alignment saves transparent RGBA outside the placement or sampled source. Landmark resampling and placement resizing use bicubic interpolation on premultiplied samples. Direct placement skips resizing. The tool copies the source ICC profile bytes when present.

Read `structuredContent.status` (aligned), `output_path` and the encoded PNG hashes `input_sha256` and `output_sha256`. The two rows of `transform` map source pixel centers to target pixel centers as a 2×3 affine matrix. `landmark_residuals` is empty for placement. In placement mode, `placement` records both canvases and boxes, interpolation, and the opacity file hash when used. Text content carries the same data. Forward `output_path` as `protected_edit.donor_path` and keep its hash as a pin.

Each successful retry saves a fresh artifact. Compare encoded hashes or independently decode and compare pixels when checking replay. For geometry errors, correct the mode inputs or box bounds and retry.

The guides share a disposable fixture. Create unprofiled PNGs in the configured edit root using these exact stored samples. The repository test `tests/test_image_guides.py` creates the files and runs the marked requests in handoff order.

| Path | Mode | Size | Uniform samples |
| --- | --- | --- | --- |
| `base.png` | RGB | 11×9 | 20, 30, 40 |
| `donor.png` | RGB | 3×2 | 200, 110, 50 |
| `padded.png` | RGBA | 7×6 | 200, 110, 50, 128 |
| `padded-opacity.png` | L | 7×6 | 128 |
