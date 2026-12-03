# Protected PNG edit

On a project-bound job, set a caller-chosen `request_id` on preview to seal
recoverable evidence. After disconnect, call
`protected_edit({"stage":"recover_preview","request_id":"your-id","preview_mode":"metadata"})`
on the same job. Reuse the original preview arguments for a missing or pending
request. Use the returned `inspect_receipt` and artifact `inspect` calls to
verify exact files. When the response is compact, the receipt contains every
artifact's inspection call. For inline images, recover with
`preview_mode: "selected"` and ordered `preview_roles` such as `["proposed"]`.
Obtain approval for the exact sealed receipt before applying. See the
[recoverable preview contract](../../../docs/mcp-guides/protected_edit.md#recoverable-previews).

Use `protected_edit` for an exact-color edit or for pixel transfer from an aligned donor. Resolve the mask, exclusions, and donor compatibility before previewing.

- Supply `base_path` for an RGB or RGBA PNG, `mask_path`, and `exclusions_path` when the owner supplied exclusions. Use [mask building](build-edit-mask.md) if the owner provides geometry. Both masks must match the base dimensions and use L mode with values 0 and 255 only. White in the edit mask selects pixels. White in the exclusions mask protects pixels even where the edit mask selects them. The effective editable area must contain at least one pixel.
- Supply either `color` in `#RRGGBB` form or an aligned `donor_path` matching the base dimensions and ICC profile. Use [alignment](align-reference.md) if the donor needs a transform.
- Same-mode donors default to `donor_blend: "replace"`, which copies all channels. An RGBA donor on RGB automatically uses alpha blending. Use `donor_blend: "alpha"` to blend an RGB or RGBA donor onto either base mode while preserving base alpha.
- Optional `opacity_path` supplies native-size L-mode weights. It enables donor alpha blending and multiplies donor alpha by the supplied weights. It also weights solid color, which preserves base alpha. Effective binary permission bounds all writes.

1. Call with `stage: "preview"` and the edit arguments. Keep those arguments and the response's `review_id` and `input_sha256`.
2. Require `status: "awaiting_review"` and show the returned PNG overlay to the owner. Cyan indicates editable pixels and magenta indicates exclusions. Orange identifies meaningful donor coverage that permission will clip. If the interface cannot display the overlay, arrange for the owner to view it. Wait for explicit approval of that exact preview.
3. Call with `stage: "apply"`, the identical edit arguments, the preview's `review_id`, and `confirmed: true`. If inputs change or the tool requests a fresh preview, preview again and get fresh approval.
4. Require `status: "verified"` and `changed_pixels_outside: 0`. Report `output_path`, `output_sha256`, and the outside-mask result from the saved PNG. The response's `confirmation: "caller_attestation"` records the caller's attestation of owner approval.

The apply response supplies containment verification. If the owner requests additional evidence, use [image review](review-images.md) with the original base and the verified output.

For native strand diagnosis, fetch the `protected_edit` tool guide and use
`coverage_inspection.strands` with independently pinned incoming and outgoing
geometry. Review the verified findings, heuristic masks and proposed local
permission additions. Use the `prepare_donor` guide for incoming opacity
independent of exterior restoration and for upstream matte evidence.

## Transparent donor example

Copy the actual mask, exclusions, and opacity paths returned by `build_edit_mask`, and the donor `output_path` returned by `align_reference`, into this `protected_edit` preview call.

```json
{
  "stage": "preview",
  "base_path": "base.png",
  "mask_path": "character-mcp-mask-JOB/mask.png",
  "exclusions_path": "character-mcp-mask-JOB/exclusions.png",
  "opacity_path": "character-mcp-mask-JOB/opacity.png",
  "donor_path": "aligned-donor.png",
  "donor_blend": "alpha",
  "coverage_threshold": 64
}
```

In the preview, `donor_coverage.threshold` reports the cutoff (valid range 1–255, default 16). When `donor_coverage.available` is true, `meaningful_pixels` counts donor pixels at or above the threshold before clipping or weighting with opacity. The `outside_permission` and `over_exclusions` objects each have `pixels` and `bbox`. Boxes are native `[left, top, right, bottom]` with exclusive right and bottom edges, and are null for empty regions. Excluded pixels also count toward outside permission. For a fully opaque donor, supply an optional binary `donor_feature_path` to measure coverage in its white region. Without it, coverage has `available: false` and `reason: "opaque_donor_requires_feature_mask"`. A feature mask also restricts coverage for a transparent donor.

After owner approval, copy the exact preview `review_id` and reuse its edit arguments in the apply call.

```json
{
  "stage": "apply",
  "base_path": "base.png",
  "mask_path": "character-mcp-mask-JOB/mask.png",
  "exclusions_path": "character-mcp-mask-JOB/exclusions.png",
  "opacity_path": "character-mcp-mask-JOB/opacity.png",
  "donor_path": "aligned-donor.png",
  "donor_blend": "alpha",
  "coverage_threshold": 64,
  "review_id": "COPY_PREVIEW_REVIEW_ID",
  "confirmed": true
}
```

Retain the preview's `donor_coverage` with the apply response's `output_path`, `output_sha256`, and `changed_pixels_outside`. To review containment separately, pass the original `base_path`, the verified `output_path` as `result_path`, and the effective `mask_path` to `review_images`.

## Check outgoing feature coverage

On donor edits, pass a native binary `source_feature_path` to measure the original feature and optional `preserve_feature_path` to identify deliberate preservation. Pass an explicit `donor_feature_path` when donor alpha includes background. During preview, show the `coverage_overlay` artifact with `coverage_overlay_legend` and inspect `feature_coverage.regions.old_only` for original feature geometry outside the donor and deliberate-preservation masks. Use exclusions for write protection. Look at the exact proposed composite to evaluate the pixels.

Coverage warnings are advisory by default. To require a clear region, include its name in `required_clear`, such as `["old_only"]`, before review. Resolve any `feature_coverage.failures` before applying and obtain approval of the fresh preview. Repeat the same selection and inputs on apply. Use `get_tool_guide` for `protected_edit` to get all condition names and region formulas.

## Pinned review and durable apply

For a job that needs durable apply or provenance, set `save_review_receipt: true` on preview. The tool saves the full original and proposed PNGs and returns `review_receipt` and `apply_key`. Show the proposed image and relevant coverage evidence. Ask the owner to approve that exact review receipt SHA-256.

Apply the same edit arguments with `stage: "apply"`, `confirmed: true`, the returned `review_id`, `review_receipt`, and `apply_key`, and `owner_approval: {"scope": "reviewed_protected_edit", "review_sha256": "<review_receipt.sha256>", "evidence": "<actual owner decision or reference>"}`. Keep both receipt pins and the verified output pin. After an interrupted or lost response, repeat the identical apply call. An unfinished apply needs the original pins. A completed apply verifies its saved candidate and receipt before returning the original result. Call `get_tool_guide` with `{"tool_name":"protected_edit"}` for full arguments and examples.
