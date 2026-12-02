# Protected PNG edit

Use `protected_edit` for an exact-color edit or for pixel transfer from an aligned donor. Resolve the mask, exclusions, and donor compatibility before previewing.

- Supply `base_path` for an RGB or RGBA PNG, `mask_path`, and `exclusions_path` when the owner supplied exclusions. Both masks must match the base dimensions and use L mode with values 0 and 255 only. White in the edit mask selects pixels. White in the exclusions mask protects pixels even where the edit mask selects them. The effective editable area must contain at least one pixel.
- Supply exactly one of `color` in `#RRGGBB` form or `donor_path` for an aligned PNG matching the base dimensions, mode, and ICC profile. Solid color preserves the base alpha. Donor transfer copies the donor's pixels within the effective editable area. If geometry needs alignment, use [alignment](align-reference.md) and check the resulting donor's compatibility before preview.

1. Call with `stage: "preview"` and the edit arguments. Keep those arguments and the response's `review_id` and `input_sha256`.
2. Require `status: "awaiting_review"` and show the returned PNG overlay to the owner. Cyan indicates editable pixels and magenta indicates exclusions. If the interface cannot display the overlay, arrange for the owner to view it. Wait for explicit approval of that exact preview.
3. Call with `stage: "apply"`, the identical edit arguments, the preview's `review_id`, and `confirmed: true`. If inputs change or the tool requests a fresh preview, preview again and get fresh approval.
4. Require `status: "verified"` and `changed_pixels_outside: 0`. Report `output_path`, `output_sha256`, and the outside-mask result from the saved PNG. The response's `confirmation: "caller_attestation"` records the caller's attestation of owner approval.

The apply response supplies containment verification. If the owner requests additional evidence, use [image review](review-images.md) with the original base and the verified output.
