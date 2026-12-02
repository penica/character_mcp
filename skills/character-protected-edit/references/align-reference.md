# Reference alignment

Call `align_reference` with `source_path` for an RGB or RGBA PNG, positive integer `target_width` and `target_height` totaling at most 8,000,000 pixels, and `landmarks` with at least two corresponding pairs.

Each pair has `source` and `target` coordinates in `[x, y]` order. Use finite pixel-center coordinates with `[0, 0]` at the center of the upper-left pixel, and distinct points within each image. The fit uses uniform scale, rotation, and translation. If the tool rejects the fit, check the correspondences and supply landmarks that fit within one target pixel per pair.

Choose visible landmarks spread across the region. Use an extra correspondence when possible and inspect the silhouette and fine edges at the intended viewing scale. A two-point fit can have zero residual even when features elsewhere are misaligned.

On `status: "aligned"`, report `output_path`, `input_sha256`, and `output_sha256`. The output is RGBA on the requested canvas with transparent fill and the source ICC profile, if present. `transform` is the forward 2×3 source-to-target matrix. `landmark_residuals` gives the Euclidean errors in target pixels in input order.

For donor transfer, pass `output_path` as `donor_path` only if the result matches the base dimensions, mode, and ICC profile. An RGB base or a profile mismatch requires a compatible donor from the owner or a separately authorized preparation workflow. Then follow the [protected edit procedure](protected-edit.md).
