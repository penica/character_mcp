# build_edit_mask

Give `source_path` relative to the configured edit root. For a legacy build, include a nonempty `editable` group. To use version 3, see [Compact editable masks](#compact-editable-masks). Use an 8-bit RGB or RGBA PNG. Each mark is a polygon or a stroke. Positions are native integer pixel centers in `[x, y]` order, from the top left. All points must lie on the source canvas. Polygons include their rasterized boundaries, require three or more points, and must be simple with nonzero area. Repeating the start at the end is accepted. Strokes require two or more points and a positive integer `width_px`, with round ends. All groups combined accept at most 4,096 points.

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

## Revise a pinned definition

Supply `prior_definition` as `{"path": ".../evidence.json", "sha256": "..."}`. Use the previous response's `definition_ref`, or build that object from `evidence_path` and `evidence_sha256` for a legacy version 1 build. The prior evidence and its mask, exclusions and opacity PNGs are checked against their pins. Use the same source PNG bytes and dimensions. Restore the pinned inputs if a file is missing or changed. Every successful build keeps its own definition and artifacts in a fresh job directory, so an earlier definition can still be reopened or used to branch.

The tool applies these rules in order.

1. Load the prior recipe. A supplied `editable`, `exclusions` or `opacity_marks` array replaces that group. On a revision, an empty array clears the group. Omission or null inherits it. A fresh call can start with `editable` or `refinement.add`.
2. Union the editable geometry with `refinement.add`, then cut out `refinement.subtract`. A nonempty array appends to the corresponding inherited array. An empty array resets it. Subtract wins when the marks overlap.
3. Apply the `refinement.morphology` array in order using square pixel neighborhoods and treating off-canvas pixels as zero. Each step is `{"operation": "dilate", "radius_px": 1}` or uses `"erode"`. Use up to four steps and integer radii from 1 to 8. A supplied array replaces the prior array, and an empty array clears it. Dilation can refill pixels cut out by subtract.
4. Subtract hard exclusions after all geometry operations. The resulting L mask contains 0 and 255 and must contain at least one permitted pixel.
5. Calculate inward opacity inside the effective region. `refinement.feather_px` is an integer from 0 to 32. `refinement.feather_overrides` contains polygons or strokes with a `feather_px` field. The last covering override sets the local width. Supplied settings replace their inherited counterparts. Use width 0 and an empty override list to clear inherited feathering. Distance is measured in square-neighborhood pixel steps to the nearest pixel outside effective permission, including hard exclusions and off-canvas pixels. The first permitted ring has distance 1. Widths 0 and 1 give opacity 255, and larger widths give `min(255, floor(255 * distance / width))`. The point cap includes inherited and new geometry and overrides.
6. Paint explicit `opacity_marks` in order over the feather map, including explicit zero values. Without feather settings that produce a map, explicit marks start from zero as in a legacy call. Clip the final map to effective permission. Send `opacity_path` once to `protected_edit` along with `mask_path` and the optional `exclusions_path`.

For a 10×10 black RGB fixture named `source.png`, start with the following call to `build_edit_mask`.

```json
{
  "source_path": "source.png",
  "editable": [{"polygon": [[1, 1], [6, 1], [6, 6], [1, 6]]}],
  "exclusions": [{"stroke": [[3, 0], [3, 7]], "width_px": 1}]
}
```

Call `build_edit_mask` again, substituting the returned evidence path and SHA-256 for the placeholders.

```json
{
  "source_path": "source.png",
  "prior_definition": {"path": "<evidence_path>", "sha256": "<evidence_sha256>"},
  "refinement": {
    "add": [{"stroke": [[7, 1], [7, 6]], "width_px": 1}],
    "subtract": [{"stroke": [[1, 1], [1, 6]], "width_px": 1}],
    "feather_px": 3,
    "feather_overrides": [{"stroke": [[5, 1], [5, 6]], "width_px": 1, "feather_px": 0}]
  },
  "opacity_marks": [{"stroke": [[2, 2], [4, 2]], "width_px": 1, "opacity": 96}]
}
```

Refined calls return a version 2 evidence definition with the complete effective recipe, verified artifact hashes and `definition_ref`. Revisions also return `difference_path`, `difference_sha256` and `difference_legend`. The saved RGBA overlay is full native size. When the longest side is at most 768 pixels, the response also includes it as a second image after the usual permission overlay. Green shows added permission, red shows removed permission, yellow shows changed opacity on retained permission, and magenta shows changed exclusions. Colors take precedence in that order. Evidence counts report each region independently. Missing opacity is treated as full strength inside permission for this comparison.

On a configured job binding, call `inspect_file` with `{"root":"job","path":"<difference_path>","expected_sha256":"<difference_sha256>"}` to reopen the pinned overlay. Use the same call with the evidence path and hash to read the definition in `structuredContent.json`. Read `geometry`, `prior_definition`, `difference_counts` and `verification` there. The fixture adds six pixels, removes six pixels, and has zero opacity outside permission. For a full client run, see the [Phase 2 handoff](../handoffs/production-pilot-improvements.md#mask-refinement-handoff).

## Compact editable masks

Compact recipes use the same native pixel centers, binary permission mask and
separate 8-bit opacity map as the original calls. Keep the returned
`definition_ref` to revise a named component later.


Set `recipe_version` to 3 and supply `compact_recipe.features` on a fresh
call. Give each feature a distinct case-sensitive `id` of 1–64 letters,
digits, underscores or hyphens, starting with a letter or digit. Set
`role` to `editable` or `exclusion`. Under `shape`, use a legacy polygon
or constant-width stroke, a quadratic stroke, or a pinned binary mask.

This call builds a synthetic neck band and a curved taper on a 10×10
`source.png`.

```json
{
  "source_path": "source.png",
  "recipe_version": 3,
  "compact_recipe": {
    "features": [
      {
        "id": "neck",
        "role": "editable",
        "shape": {"polygon": [[1, 1], [6, 1], [6, 4], [1, 4]]},
        "gradient": {
          "start": [1, 1], "end": [6, 4],
          "stops": [
            {"position": 0, "opacity": 32},
            {"position": 500, "opacity": 160},
            {"position": 1000, "opacity": 255}
          ]
        }
      },
      {
        "id": "taper",
        "role": "editable",
        "shape": {
          "start": {"point": [2, 6], "width_px": 4},
          "segments": [{"control": [5, 9], "end": {"point": [8, 6], "width_px": 1}}]
        },
        "feather_px": 2
      },
      {
        "id": "hard-cut",
        "role": "exclusion",
        "shape": {"stroke": [[4, 0], [4, 9]], "width_px": 1}
      }
    ]
  }
}
```

To import an existing native mask, set `shape` to
`{"mask_ref":{"path":"<job-relative mask PNG>","sha256":"<file SHA-256>"}}`.
The tool verifies the pin on every build or replay. The PNG must be
source-sized, single-frame, 8-bit L with values 0 and 255 and no transparency
declaration. Choose the feature role explicitly. To carry over permission
from a legacy build, import its returned `mask_path` and `mask_sha256`.
Import its exclusions as a separate `exclusion` feature to keep them hard
when adding other editable shapes.

Compact inputs use their own recipe. Legacy groups and refinement arguments
are available on version 1 and 2 calls. In version 3 the tool first unions
all hard exclusions, then subtracts them from each editable feature before
calculating opacity. Feature feathering uses the same square-neighborhood
distance and floor rounding as legacy feathering, applied to each feature’s
remaining support. If a feature has both feathering and a gradient, its
weight is `floor(feather × gradient / 255)`. Across overlapping editable
features, the highest weight wins. Unstyled features contribute 255 on
their support. Opacity stays zero outside the resulting binary permission.

Pass the returned version 3 `definition_ref` as `prior_definition` and
repeat `recipe_version: 3` to replay it. To change one component, include
`compact_revisions` with its existing ID and full replacement. To remove an
entry, set its replacement to null. The tool preserves the ID and list
position of a replacement and keeps all other components in the saved
recipe. Leave at least one editable feature.

```json
{
  "source_path": "source.png",
  "recipe_version": 3,
  "prior_definition": {"path": "<evidence_path>", "sha256": "<evidence_sha256>"},
  "compact_revisions": [
    {
      "id": "taper",
      "replacement": {
        "role": "editable",
        "shape": {
          "start": {"point": [2, 6], "width_px": 4},
          "segments": [{"control": [5, 8], "end": {"point": [8, 6], "width_px": 1}}]
        },
        "feather_px": 2
      }
    }
  ]
}
```

The previous definition and artifacts stay available by pin. A revision
returns the existing difference overlay and records the complete new
recipe. The response and evidence include `mark_counts` with the numbers of
features, coordinate points, gradient stops and imported masks.

### Directional opacity

The start and end points define a gradient axis. The tool projects each
covered pixel center onto that axis. Position 0 is the start and position 1000
is the end. Supply 2–16 stops in strictly increasing order with both endpoints. Opacity holds at the first and last stop outside their interval.
Between stops, the tool interpolates linearly and rounds down to the lower
integer. Two stops provide a single linear ramp. Additional stops give
independent ramps and plateaus on the same axis.

### Curved and tapered strokes

Each quadratic segment has a control point and an endpoint. Start and end
widths are integer diameters from 1 to 256 native pixels. Use 1–32 segments. The centerline is sampled at 16 equal
parameter steps per segment, and width interpolates linearly over that
parameter. Each successive pair of samples defines a straight sweep of disks
with linearly changing radius. A pixel belongs to the stroke when its center
falls inside or on one of those disks. This includes round endpoints, and the
raster is clipped to the source canvas. To draw a straight taper, use a control
point at the midpoint and choose different start and end widths.

### Limits and measured recipes

The compact format accepts up to 64 features and 4,096 coordinate points,
including curve controls and gradient endpoints. The total imported file
budget is 32 MiB. The raster work budget is 32,000,000 pixel positions.
Polygon, straight-stroke and imported-mask features count their full canvas.
Curved features count the footprint bounding rectangle and the clipped
bounding rectangle of each sampled chord sweep.

The synthetic regression fixtures compare every pixel with independent
oracles and replay equivalent legacy horizontal-run marks. On the 16×14
neck fixture, one editable feature with three stops replaces the editable
shape and 93 separate opacity marks. Including the hard exclusion, the
recipe goes from 95 marks to two features, with declared coordinates
dropping from 192 to six plus one mask pin. The curved taper goes from 12
horizontal strokes with 24 coordinates to one two-segment feature with five
coordinates. The neck has 93 permitted pixels and the taper has 64. Every
pixel in the permission and opacity artifacts matched its oracle.
The recorded Daisy traces had 21, 21 and 57 opacity marks. Those counts
describe the original workflow. The synthetic fixture counts measure the
reduction shown here.
