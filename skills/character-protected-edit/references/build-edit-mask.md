# Build an edit mask

Use `build_edit_mask` with owner-supplied geometry on a root-relative RGB or RGBA source PNG. Points are native integer pixel centers `[x, y]` measured from the upper left. Each mark is a polygon with at least three vertices or a round-ended stroke with at least two points and a positive integer `width_px`. Keep all points within the source canvas.

For a source at least 8×5 pixels, call `build_edit_mask` with these arguments.

```json
{
  "source_path": "base.png",
  "editable": [{"polygon": [[2, 1], [5, 1], [5, 3], [2, 3]]}],
  "exclusions": [{"stroke": [[4, 1], [4, 3]], "width_px": 1}],
  "opacity_marks": [{"polygon": [[2, 1], [5, 1], [5, 3], [2, 3]], "opacity": 128}]
}
```

The tool unions editable marks and subtracts exclusions. Opacity starts at zero, accepts integers from 0 to 255, and is painted in list order. Opacity is cleared outside the resulting binary permission mask.

Expect `status: "built"`, `source_dimensions` as `[width, height]`, and `source_sha256`. View the inline overlay and use `overlay_path` for the saved version. The `overlay_legend` identifies cyan editable pixels and magenta exclusions. The `evidence_path` contains the original geometry, coordinate convention, source hash, and artifact hashes. Each returned artifact path has a corresponding SHA-256 field, such as `mask_sha256` for `mask_path`.

Pass `mask_path` to [protected edit](protected-edit.md). When returned, also pass `exclusions_path` to show the exclusions in the preview and measure donor overlap there. Use the optional `opacity_path` to control blend strength. The effective binary mask can also be used for [image review](review-images.md).

## Refine an existing mask

Pass the earlier `definition_ref` as `prior_definition`, or use the earlier `evidence_path` and `evidence_sha256` as its `path` and `sha256`. Keep the same source bytes. Supplied geometry groups replace their inherited groups. The `refinement` settings support add and subtract marks, morphology, and inward feathering. Exclusions win after all geometry operations. Explicit opacity marks override feather weights where painted, and the final opacity remains zero outside effective permission. Pass the returned `opacity_path` once to protected edit.

Open `difference_path` with its `difference_sha256` to inspect native changes in permission, opacity and exclusions. Retain the new `definition_ref` for later revisions. Call `get_tool_guide` with `{"tool_name":"build_edit_mask"}` for the full input contract, precedence and example.

## Use compact features

Set `recipe_version` to 3 and supply `compact_recipe.features` to use
directional opacity stops, quadratic strokes with variable width, per-feature
feathering or a pinned binary mask. Give each feature a stable ID and choose
its editable or hard exclusion role. Reopen the returned version 3
`definition_ref` with the same source and version, then pass
`compact_revisions` to replace or remove a named feature. Use
`get_tool_guide` with `{"tool_name":"build_edit_mask"}` for runnable compact
recipes and compositing precedence.
