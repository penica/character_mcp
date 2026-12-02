---
name: character-protected-edit
description: Preview, obtain owner approval for, and verify a masked PNG edit with Character MCP. Use for protected edits, mask previews, or checks that pixels outside the editable region stayed unchanged.
---

# Protected character editing

## When to activate

Use this workflow for a solid-color edit or aligned donor edit with a supplied mask. If the mask, exclusions, or donor alignment are unresolved, obtain those inputs before previewing.

## Workflow

Use the Character MCP `protected_edit` tool. All file arguments are PNG paths relative to the operator-configured edit root. The base must be RGB or RGBA. Use base-sized L-mode masks containing only 0 and 255. White in the edit mask selects editable pixels. White in the optional exclusions mask protects those pixels even if the edit mask selects them.

1. Call `protected_edit` with `stage: "preview"`, `base_path`, `mask_path`, and exactly one of `color` (a `#RRGGBB` solid color) or `donor_path` (an aligned PNG matching the base dimensions, mode, and ICC profile). Include `exclusions_path` when the owner supplied exclusions. Save the input arguments and the response's `review_id` and `input_sha256`.
2. Require `status: "awaiting_review"`. Show the returned PNG overlay to the owner. Cyan indicates editable pixels and magenta indicates excluded pixels. Ask the owner to explicitly approve this exact preview. If the interface cannot display it, arrange for the owner to view it before requesting confirmation. Stop at preview until the owner confirms.
3. Call `protected_edit` with `stage: "apply"`, the identical file and edit arguments, the preview's `review_id`, and `confirmed: true`. Require `status: "verified"` and `changed_pixels_outside: 0`. Report the root-relative `output_path`, `output_sha256`, and protected-pixel verification. The `confirmation: "caller_attestation"` field records the caller's attestation of the owner's approval.
4. For optional visual evidence, call `review_images` with the original `base_path` and the verified `output_path` as `result_path`. Optional `crop_boxes` are integer `[left, top, right, bottom]` rectangles within both images, with exclusive right and bottom edges. When supplying `mask_path` for evidence, use the effective editable mask if exclusions were used. Expect `status: "complete"`, a comparison image, `verification`, and `artifacts` containing `comparison.path`, `crops`, and `evidence_path`.

## Guardrails and error handling

If inputs change or the tool requests a fresh preview, preview again and get fresh owner approval before applying. If preview times out, retry preview once the connection is healthy. If apply times out or the connection drops before you get its result, the server may already have saved an artifact. Check the job result with the operator before retrying apply. If the outcome stays uncertain, stop and report it.

For HTTP 401, check the configured endpoint and refresh the bearer credential or complete the client's OAuth sign-in. For HTTP 403, ask the operator to confirm your access and scope. For HTTP 429, respect `Retry-After` when provided and back off before another request. If an apply outcome is uncertain, check with the operator before resubmitting.
