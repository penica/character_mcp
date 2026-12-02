# Reference alignment

Call `align_reference` with `source_path` for an RGB or RGBA PNG, positive integer `target_width` and `target_height` totaling at most 8,000,000 pixels, and either `landmarks` or `placement`.

## Place a crop

Use half-open integer boxes in `[left, top, right, bottom]` order. `placement.crop_box` locates the crop on the target canvas. A native-size unpadded source needs only the crop box. At 1:1, the source RGBA values, including RGB under zero alpha, are copied exactly unless opacity is applied. Pixels outside the box are transparent black.

If generation resized or padded the source, supply both `source_canvas_size` as `[width, height]` and `source_content_box` as the original content bounds within that canvas. Use the actual PNG dimensions and the recorded generation geometry. Placement trims the padding before bicubic resampling in premultiplied RGBA. If you supply `opacity_path`, use a job-relative L PNG matching the source canvas. The tool trims it and multiplies it into source alpha once before any resampling. Use `donor_blend: "alpha"` and omit that opacity map when calling `protected_edit`. Supply the independent permission mask and exclusions as usual.

The `placement` response includes `crop_box`, `target_canvas_size`, `source_canvas_size`, `source_content_box`, `interpolation` (`none` or `bicubic`), and `opacity_sha256` when opacity is used. `input_sha256` pins the source PNG. The forward transform maps source canvas pixel centers and `landmark_residuals` is empty. See the [placement calls in the project workflow](project-job.md#place-the-donor).

## Align with landmarks

Supply `landmarks` with at least two corresponding pairs.

Each pair has `source` and `target` coordinates in `[x, y]` order. Use finite pixel-center coordinates with `[0, 0]` at the center of the upper-left pixel, and distinct points within each image. The fit uses uniform scale, rotation, and translation. If the tool rejects the fit, check the correspondences and supply landmarks that fit within one target pixel per pair.

Choose visible landmarks spread across the region. Use an extra correspondence when possible and inspect the silhouette and fine edges at the intended viewing scale. A two-point fit can have zero residual even when features elsewhere are misaligned.

On `status: "aligned"`, report `output_path`, `input_sha256`, and `output_sha256`. The output is RGBA on the requested canvas with transparent fill and the source ICC profile, if present. `transform` is the forward 2×3 source-to-target matrix. `landmark_residuals` gives the Euclidean errors in target pixels in input order.

For donor transfer, pass `output_path` as `donor_path` when the result matches the base dimensions and ICC profile. The RGBA output blends automatically onto an RGB base. On an RGBA base, use `donor_blend: "alpha"` to preserve the base alpha. Resolve profile mismatches with a compatible donor from the owner or a separately authorized preparation workflow. Follow the [protected edit procedure](protected-edit.md).
