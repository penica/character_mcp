# Analyze a native image region

Availability requires an edit root. Stage any project files into the job first.
Each input is a job-relative PNG path and its lowercase file SHA-256. The tool
returns the file and decoded-pixel pins for every input. Coordinates use the
full source canvas with a top-left origin. Omit `box` to analyze the full image,
or supply a nonempty half-open box `[left, top, right, bottom]`. Whole-valued
JSON numbers are accepted.

Replace the paths and hashes with pins from your job.

```json
{
  "source": {"path": "source.png", "sha256": "<source SHA-256>"},
  "comparison": {"path": "aligned.png", "sha256": "<comparison SHA-256>"},
  "mask": {"path": "permission.png", "sha256": "<mask SHA-256>"},
  "box": [100, 120, 180, 240],
  "tolerance": 2,
  "sample_limit": 16,
  "color_limit": 8,
  "component_limit": 32,
  "diagnostic": true,
  "save_report": true
}
```

Omit `comparison` for source statistics. Omit `mask` to include every pixel in
the box. A mask uses full-canvas mode `1` or `L` and only values 0 and 255,
with white selecting pixels. The comparison must match the source canvas and
native mode. Supported native modes are `1`, `L`, `LA`, `I;16`, `RGB`, and
`RGBA`. Statistics compare stored samples directly, including RGB under zero
alpha. Alpha statistics describe the stored A channel when present.
`has_transparency_metadata` reports a PNG transparency key separately. Pixel
analysis makes no color-profile or perceptual-equivalence judgment.

Each image is limited to 16 MiB encoded and 4,194,304 decoded pixels. The server
takes one pinned snapshot per distinct input reference. It partitions the
resolved box into nonoverlapping tiles starting at the box origin. Tiles are
normally 256 × 256, with clipped edges. Narrow regions can use longer tiles up
to the same 65,536-pixel area limit.

The top-level `covered_pixels` counts all pixels inside the resolved box and
`analyzed_pixels` counts pixels selected by the mask. The `tiles` array lists
every tile in row-major order, including empty selections, with its native
`box`, `covered_pixels` and `analyzed_pixels`. With a comparison, each tile also
reports its own `difference`, using the same definitions and native coordinates
as the global difference. `sample_limit` applies independently to each tile
and to the global sample list.

The global statistics include per-channel minima, maxima and means, and the
most frequent native tuples with counts. Tuples use native channel order in
all modes. Color ties sort by ascending tuple. `color_limit` defaults to 8 and
accepts 0–32. An empty selection produces empty channel and color statistics
and null alpha.

With a comparison, `exact_mismatch_count` counts any change in stored samples.
`mismatch_count` counts pixels whose largest absolute channel delta exceeds
`tolerance` (0 by default, range 0–65535 native units). `within_tolerance_count`
includes identical pixels. `max_delta` covers the full selected region and is
null for an empty selection. `bbox` encloses the above-tolerance pixels in full
canvas coordinates, or is null when none exist. `samples` returns the first
above-tolerance pixels in row-major order with both native tuples and their
maximum delta. `sample_limit` defaults to 16 and accepts 0–64.

Set `component_limit` to 1–256 to report four-connected above-tolerance
components in order of their first row-major pixel. Each reported component has
its complete pixel count and full-canvas box. Components connect through tile
edges wherever above-tolerance pixels share a horizontal or vertical side.
`truncated` indicates additional global components. The mismatch statistics
and diagnostic cover the entire selected region. The default of 0 omits
components.

Set `diagnostic: true` to write a crop-sized binary PNG with white above-tolerance
pixels. Masked-out pixels are black. The image origin is the first two
coordinates in the returned `box`. The response gives the job-relative path,
file SHA-256 and decoded pixel SHA-256. The server verifies the saved bytes
under `artifact-packets/region-analysis/`.

Set `save_report: true` to write `analysis.json` and return its job-relative path
and SHA-256 in `report`. The JSON contains the structured response excluding
its own pin. When requested together, the JSON and mismatch PNG are sealed in
one verified packet, and the JSON includes the mismatch PNG pin. Identical
requests against the same pins reuse the verified packet. The default call
only reads inputs.

On a stale pin, restore the pinned bytes or verify the new file and submit its
new pin. For alignment or mask errors, stage corrected inputs and use their
pins. For a packet conflict, inspect the packet and ask the operator
to restore its verified contents before retrying. Input pins, scope and
thresholds describe technical evidence. Feature selection is a separate task.
