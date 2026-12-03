# build_edit_mask

Give `source_path` relative to the configured edit root and a nonempty `editable` group. Use an 8-bit RGB or RGBA PNG. Each mark is a polygon or a stroke. Positions are native integer pixel centers in `[x, y]` order, from the top left. All points must lie on the source canvas. Polygons include their rasterized boundaries, require three or more points, and must be simple with nonzero area. Repeating the start at the end is accepted. Strokes require two or more points and a positive integer `width_px`, with round ends. All groups combined accept at most 4,096 points.

Omit unused `exclusions` or `opacity_marks`, or pass null. Supplied groups must be nonempty. Exclusions subtract from the union of editable marks and must leave some permission. The optional opacity map starts at zero. Opacity marks use integer `opacity` values from 0 to 255, overwrite in array order, and are clipped to permission. Put `opacity` only on marks in `opacity_marks` and `width_px` only on strokes.

<!-- example: mask build_edit_mask -->
```json
{
  "source_path": "base.png",
  "editable": [{"polygon": [[4, 3], [6, 3], [6, 4], [4, 4]]}],
  "exclusions": [{"stroke": [[6, 3], [6, 4]], "width_px": 1}],
  "opacity_marks": [
    {"stroke": [[4, 3], [4, 4]], "width_px": 1, "opacity": 128},
    {"stroke": [[5, 3], [6, 3]], "width_px": 1, "opacity": 255}
  ]
}
```

Read `structuredContent.status` (built), `source_sha256`, `source_dimensions` and the `mask_path`, `overlay_path`, `evidence_path` and corresponding `*_sha256` fields. The optional `exclusions_path` and `opacity_path` and their hashes appear only with their respective groups. Hashes refer to file bytes. The JSON text block mirrors structured content. The native PNG image block shows a reduced overlay with cyan editable areas and magenta exclusions. The saved evidence JSON records the mark geometry and each artifact hash.

Pass `mask_path` to protected edit or image review. For a protected preview that shows exclusions separately, also pass `exclusions_path`. The mask already has exclusions removed. Pass `opacity_path` when you want RGB blending weighted inside permission. Binary mask and exclusions are L PNGs containing only 0 and 255. Opacity is a separate L PNG.

A repeated call writes a fresh job directory. Compare artifact hashes and decoded pixels for a fixture replay. The evidence hash covers the saved JSON bytes and can differ when the input path spelling or geometry representation changes.
