# Select a native feature

Use `select_native_feature` to propose a full-canvas feature mask for hair,
openings, embroidery, or another independently observed feature. Pick the ROI and
hard exclusions in native pixel coordinates before choosing a predicate. Use
`analyze_image_region` to inspect stored colors or differences first if needed.

The tool is designed for a bound job root. Integrators register it with
`register_feature_selection(mcp, root)` from `feature_selection.py`.
All input and response paths are relative to that job root.

## Example request

For a disposable fixture, create an RGB PNG at `inputs/fixture.png` at least
64 × 64 with some `[24, 31, 40]` pixels, then substitute its file SHA-256.

```json
{
  "source": {"path": "inputs/fixture.png", "sha256": "<file SHA-256>"},
  "roi": [{"polygon": [[8, 8], [48, 8], [48, 48], [8, 48]]}],
  "exclusions": [{"stroke": [[30, 12], [30, 25]], "width_px": 3}],
  "selector": {"kind": "exact", "color": [24, 31, 40]},
  "refinements": [
    {"operation": "remove_small", "minimum_pixels": 3},
    {"operation": "dilate", "radius_px": 1}
  ],
  "feather_px": 3
}
```

Geometry accepts the same native integer pixel-center polygons and strokes as
`build_edit_mask`. Supply `exclusions: []` when no hard exclusions apply.
Every selection stays inside the painted ROI minus exclusions. The tool clamps
each one-pixel dilation pass before the next pass.

| Selector `kind` | Fields and behavior |
| --- | --- |
| `roi` | Start with the entire allowed region. |
| `exact` | `color` matches stored RGB or RGBA samples exactly. |
| `range` | Inclusive per-channel `minimum` and `maximum`, with the same RGB or RGBA length. |
| `distance` | `color` and inclusive Euclidean `max_distance` from 0 to 510 in stored 8-bit sample units. |
| `difference` | Pinned `comparison` with the same native mode and dimensions. Select where the greatest absolute channel difference exceeds `tolerance` (0 by default). Align the comparison before calling. |
| `alpha` | RGBA source and inclusive `minimum` and `maximum`, defaulting to 1 and 255. |

Three-channel colors select on RGB in either source mode. Four-channel colors
require RGBA. RGB values under zero alpha participate as stored. Color predicates
perform no color-profile conversion.

| Refinement `operation` | Fields and behavior |
| --- | --- |
| `union`, `intersect`, `subtract` | Compose with a second `selector`. |
| `invert` | Take the complement within the allowed region. |
| `add_marks`, `subtract_marks` | Paint `marks` with the same geometry as the ROI. |
| `keep_seeded` | Keep four-connected components containing any of up to 64 `seeds`. Every seed must be a selected native pixel center at this step. |
| `remove_small` | Remove four-connected components smaller than `minimum_pixels`. |
| `fill_holes` | Fill four-connected background components up to `maximum_pixels` when they cannot reach an excluded pixel, the outside of the ROI, or the canvas edge. Omit this step to preserve openings. |
| `erode`, `dilate` | Apply a square neighborhood with `radius_px` from 1 to 8. Erosion treats pixels beyond the canvas edge as zero. |

Use up to 16 ordered refinements and 4,096 total geometry points. Each input must
be a single-frame RGB or RGBA PNG of at most 16 MiB and 4,194,304 decoded pixels.
Set `feather_px` from 1 to 16 to return a separate inward matte. A value of 0
omits the matte. Feathering leaves the binary mask unchanged.

## Read the result and continue

- `count` counts selected pixels. `bbox` uses half-open native
  `[left, top, right, bottom]` bounds. An empty result has status `empty`,
  count 0, a null box, and an empty handoff.
- `artifacts` pins the ROI, exclusions, base selection, final mask, and
  cyan-selection/magenta-exclusion overlay. The optional matte is an L PNG.
  The masks are binary L PNGs. Image pins include both file and decoded
  pixel hashes.
- `evidence` pins `selection.json`, with the normalized request and ordered
  refinements. Artifact paths inside that file are relative to its packet.
  The response provides job-relative artifact paths.
- Choose `handoff.source_feature` for outgoing geometry or
  `handoff.donor_feature` for incoming geometry. Supply independently measured
  masks for both roles when reporting coverage. Use
  `handoff.review_as_permission` only after deciding that the proposed mask
  is the intended edit permission. The fragments use each downstream tool's
  actual argument names and require the remaining base, donor, and mask inputs
  for that workflow. Bidirectional coverage in `protected_edit` needs a donor.
  For [independent coverage](protected_edit.md#independent-coverage), pass both
  mask file hashes and a separate inspection ROI pin.
- Use `handoff.optional_matte` only where the feather should affect the blend.
  When `prepare_donor` already multiplied donor alpha by the matte, use its
  returned protected preview arguments without adding the matte again.
  Owner review and confirmation still go through `protected_edit`.

The call writes only an immutable packet under
`artifact-packets/feature-selection/<digest>/`. An identical retry verifies the
sealed files and returns the same references. If a pin fails, restore the pinned
file or inspect and submit the intended new bytes with their hash. For a packet
conflict, inspect the existing packet and restore the expected files before
retrying. Correct the reported geometry, selector, or seed before retrying an
invalid request. For an empty result, inspect the overlay and base selection
before adjusting the recipe.
