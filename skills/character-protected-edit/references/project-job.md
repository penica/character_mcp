# Edit a project crop and export a candidate

The operator starts a job-bound endpoint with `--edit-root /path/to/job --project-config /path/to/binding.json`. Keep that config outside both roots. The operator assigns the IDs, controls job access, and configures the exact candidate and QC directories. This example uses `character`, `test-edit`, `Wardrobe/Working`, and `Wardrobe/QC/Cuff trial`. Use the IDs and directory names assigned to your job. Generation is optional. For a generated donor, use the configured ComfyUI workflow and retain the actual padding and resize geometry. Qwen reference generation requires the operator to enable it. [ComfyUI reference](comfy-generate.md)

Replace angle-bracketed strings in these MCP argument objects with the values from your job and responses. The owner selects the source and editable region, decides whether clipped donor coverage is acceptable, and approves the exact protected-edit preview. The worker verifies source pins, carries forward paths and geometry, checks the saved pixels using the tool evidence, and exports to the agreed candidate and QC destinations. Candidate approval follows the [asset lifecycle](asset-lifecycle.md).

## Stage the inputs

Call `stage_project_inputs` with exact project paths and SHA-256 pins, or an operator-mapped `asset_id` and its pin in place of each project path.

```json
{
  "project_id": "character",
  "job_id": "test-edit",
  "inputs": [
    {"role": "base", "project_path": "Wardrobe/Approved/coat.png", "expected_sha256": "<approved PNG hash>"},
    {"role": "donor", "project_path": "Wardrobe/References/donor.png", "expected_sha256": "<donor PNG hash>"}
  ]
}
```

Check the roles, pins, and image dimensions in the plan. Call the same tool with the entire returned `write_arguments`. Use `inputs[0].job_path` for the base and `inputs[1].job_path` for the donor. If source provenance or a native crop is needed, call `artifact_source_packet` with the staged `ref` object copied verbatim into `originals`.

```json
{
  "task_id": "cuff-trial",
  "originals": [{"path": "<staged base path>", "sha256": "<staged base hash>", "role": "base"}],
  "piece_ids": ["coat"],
  "observations": [
    {"feature_id": "cuff", "piece_id": "coat", "view": "front", "purpose": "inspect cuff",
     "certainty": "observed", "limitations": [], "source_path": "<staged base path>", "box": [4, 3, 7, 5]}
  ]
}
```

To write the source packet, repeat those arguments with `"execution": "write"` and `"expected_plan_sha256": "<plan_sha256>"`. The native crop is in `artifacts.crops[0].path`.

## Place the donor

Call `align_reference` with the verified donor path and native base dimensions. This example places a 3 × 2 crop on an 11 × 9 base.

```json
{
  "source_path": "<staged donor path>",
  "target_width": 11,
  "target_height": 9,
  "placement": {"crop_box": [4, 3, 7, 5]}
}
```

For example, if the donor is a 6 × 4 canvas containing an unpadded 3 × 2 region offset by two columns and one row, use the following placement object. Supply both geometry fields whenever padding or resize is part of the source preparation. The opacity entry is optional and uses the same dimensions as the source PNG.

```json
{
  "crop_box": [4, 3, 7, 5],
  "source_canvas_size": [6, 4],
  "source_content_box": [2, 1, 5, 3],
  "opacity_path": "<job-relative L PNG>"
}
```

Check the returned geometry, interpolation, and pins. Use `output_path` as the aligned donor. If placement included opacity, its values are already baked into donor alpha. Omit the same map from `protected_edit`. [Placement details](align-reference.md#place-a-crop)

## Preview and apply

Call `build_edit_mask` with the owner-selected native geometry. The example permits the two-by-two area and excludes its right column.

```json
{
  "source_path": "<staged base path>",
  "editable": [{"polygon": [[4, 3], [5, 3], [5, 4], [4, 4]]}],
  "exclusions": [{"stroke": [[5, 3], [5, 4]], "width_px": 1}]
}
```

Call `protected_edit` for the owner preview.

```json
{
  "stage": "preview",
  "base_path": "<staged base path>",
  "mask_path": "<mask_path>",
  "exclusions_path": "<exclusions_path>",
  "donor_path": "<aligned output_path>",
  "donor_blend": "alpha"
}
```

Show the native overlay and explain any donor pixels outside permission or over exclusions. If the owner changes the geometry or donor, build or place the revised input and preview again. After explicit owner confirmation of this preview, pass the same edit inputs with its exact `review_id`.

```json
{
  "stage": "apply",
  "confirmed": true,
  "review_id": "<preview review_id>",
  "base_path": "<staged base path>",
  "mask_path": "<mask_path>",
  "exclusions_path": "<exclusions_path>",
  "donor_path": "<aligned output_path>",
  "donor_blend": "alpha"
}
```

Require `status: "verified"` and zero `changed_pixels_outside`. Record the saved `output_path` and `output_sha256`. Call `review_images` to collect the comparison and pixel report.

```json
{
  "base_path": "<staged base path>",
  "result_path": "<protected edit output_path>",
  "mask_path": "<mask_path>"
}
```

Check `verification.changed_pixels_inside`, `changed_pixels_outside`, and `changed_alpha_pixels` against the intended edit. Inspect the edited region and exclusions. Use the mask builder's `overlay_path`, the review's `artifacts.comparison.path`, and its `artifacts.evidence_path` for QC.

## Export and show the result

Call `export_job_results` with a fresh candidate filename and exact QC destinations. The plan pins outputs whose tools provided only a path. Copy known hashes when available.

```json
{
  "project_id": "character",
  "job_id": "test-edit",
  "outputs": [
    {"role": "candidate", "job_path": "<protected edit output_path>",
     "expected_sha256": "<protected edit output_sha256>", "destination": "Wardrobe/Working/coat-cuff.png"},
    {"role": "comparison", "job_path": "<comparison path>", "destination": "Wardrobe/QC/Cuff trial/comparison.png"},
    {"role": "overlay", "job_path": "<mask overlay_path>", "destination": "Wardrobe/QC/Cuff trial/overlay.png"},
    {"role": "report", "job_path": "<review evidence_path>", "destination": "Wardrobe/QC/Cuff trial/evidence.json"}
  ],
  "preview_role": "comparison"
}
```

Review the destination and hash of each output, then pass the returned `write_arguments` to the same tool. Use role `candidate` for the candidate PNG and other roles for QC evidence. If exporting Markdown, both the operator config and the request must set `allow_markdown: true`.

On `complete`, record each destination and its verified `destination_sha256`. Show the returned MCP PNG image block in chat. The receipt gives its dimensions and `reduced` flag and points to the full-resolution `preview.project_path` and `preview.sha256`. Report the comparison findings and owner decision with the candidate path and hash. On interruption or lock contention, retain the job files and retry the same reviewed `write_arguments`. On conflict, report the exact destination and its actual hash and review a new plan if the destination must change.
