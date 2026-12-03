# Canvas geometry through Character MCP

`canvas_geometry` is available with a job root. Use single-frame 8-bit RGB
or RGBA PNGs and pin each job-relative path with its encoded SHA-256. Geometry
preparation writes content-addressed PNGs and a plan under
`artifact-packets/canvas-geometry-v1/<digest>/`. Retry with the same arguments
to recover the same packet.

## Outpaint an added border

Call `canvas_geometry` with the following shape. Replace `SOURCE_PIN` with
the source file pin.

```text
{
  "request": {
    "action": "prepare_outpaint",
    "source": SOURCE_PIN,
    "margins": [24, 0, 0, 16],
    "generation_overlap": 8
  }
}
```

Margins are native pixels in left, top, right, bottom order. Use at least one
positive margin. Preparation places the original at native size, records its
half-open `transform.source_box`, and fills the added border with opaque
black. The source rectangle retains every RGB and alpha sample, including
RGB under zero alpha. The native-size binary permission mask allows changes
only in the added border. The separately pinned generation mask includes
that border and can extend up to 128 pixels into the original on extended
sides. Overlap defaults to zero.

With native inpaint enabled and an eligible sRGB source,
`regional_state:"ready_for_prepare"` accompanies
`regional_arguments`. Send that object directly to `regional_generation`.
Availability of this handoff follows the endpoint configuration. ComfyUI
performs its dependency checks during submission. For
`operator_enable_required`, the operator can enable native inpaint on a job
endpoint using `--comfy-url` and `--enable-native-inpaint`. For
`normalize_source`, review the color normalization and start a new canvas
plan with the normalized PNG pin. Use the original plan for any claim about
the source it pins.

Follow the [regional prepare, submit, restore, review, apply and replay sequence](regional_generation.md).
Keep the canvas plan alongside the regional plan. The generation receipt
covers the working output. Regional restore returns an aligned donor and the
preview call. Compare preview input hashes with the canvas and permission
pins and restored donor before asking the owner to approve. Protected apply
changes RGB only inside the permission mask and preserves the canvas alpha.

After apply, call `canvas_geometry` again with
`{"request":{"action":"verify","plan_pin":CANVAS_PLAN,"candidate":APPLIED_PNG_PIN}}`.
Construct the candidate pin from apply's `output_path` and `output_sha256`.
Verification reloads the original pinned PNG and compares its exact decoded
samples against the candidate's source rectangle. It checks dimensions,
mode, color declarations, opaque border alpha and the staged file pins.
`checks.border_changed` records whether the added area differs from the
staged fill. Keep the protected-edit receipts as evidence of review and
approval.

## Deterministic enlargement

Call `canvas_geometry` with
`{"request":{"action":"upscale","source":SOURCE_PIN,"method":"lanczos","scale":2}}`.
Scale is an integer from 2 through 8 and defaults to 2. Source and output
limits include 4,096 pixels per edge and the shared decoded pixel and file
byte limits. The enlarged PNG is `artifacts.canvas`. Its status is
`interpolated`, with method `deterministic_interpolation` and the Pillow
version and Lanczos resampler recorded in the transform. Verify with the
returned plan and output pins to rerun interpolation and compare samples.
The request method `model_based` returns `unavailable` and a recovery step.

## Optional same-size detail generation

A separate native inpaint pass can generate detail on the enlarged baseline
or another eligible canvas. Pin the canvas as `base` and supply a native
binary `permission` for exactly the selected detail area. Supply a separate
native binary `generation_mask` that can include surrounding context. Call
`regional_generation` with `action:"prepare"` and
`workflow_id:"masked_inpaint"` inside `request`. Follow the same review,
apply and replay sequence. This pass retains canvas dimensions and alpha and
preserves exact pixels outside permission. Keep the interpolation baseline
and protected-edit receipts under their original pins. The synthetic fixture
exercises this route with a simulated generation result. Visual detail
quality remains subject to review of a real output.

## Disposable runtime verification

The protected outpaint workflow was exercised through a local MCP HTTP client
with native Qwen inpainting on Intel XPU. The synthetic 192 × 128 RGBA source
was extended to 256 × 128 with 12 pixels of generation context overlap.
The original rectangle, including RGB under transparent pixels, matched exactly
on independent readback. The added border was opaque and 5,716 RGB pixels
changed. The saved candidate recorded zero RGB changes outside permission and
zero alpha changes against the prepared base. Deterministic replay matched
both the decoded pixels and encoded file.

- Raw generation SHA-256 `85b62f59b1b1dc8c2fb548edb9439042b7a43355915016de38f3ee52447d2465`
- Saved candidate SHA-256 `553abd3b14b29260a376d26a401a3c61e5fc3525227505ea28207afb35053cf8`
