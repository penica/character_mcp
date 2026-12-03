# protected_edit

For preview and apply, use root-relative paths. Supply `stage`, an 8-bit RGB or RGBA `base_path`, a native-size binary L `mask_path`, and exactly one of `donor_path` or `color`. The latter accepts `#RRGGBB` and is normalized to lowercase. Optional binary `exclusions_path` subtracts from permission. A supplied `opacity_path` is a native-size L PNG with weights 0–255. It applies only inside permission.

## Recoverable previews

On a server configured with a project and job binding, choose a fresh
`request_id` for each review. Use 1–64 letters, digits, dots, underscores or
hyphens, beginning with a letter or digit. The ID is scoped to the bound project
and job. It makes the preview receipt and full proposed evidence automatic.

```json
{
  "stage": "preview",
  "request_id": "rear-review-01",
  "base_path": "base.png",
  "mask_path": "mask.png",
  "color": "#c86e32",
  "include_difference": true,
  "preview_mode": "metadata"
}
```

If the response disappears, reconnect to the same job and call:

```json
{"stage": "recover_preview", "request_id": "rear-review-01", "preview_mode": "metadata"}
```

- `missing` means the request has no durable reservation. Submit the original
  preview call.
- `pending` means a writer holds the request or the request was reserved and
  has yet to seal. Retry the original preview call with the original input bytes.
- `completed` returns the sealed review ID, apply key and receipt pin. Recovery
  verifies saved artifacts and works after the source PNGs move or change.
- `conflict` on a preview retry means the normalized review arguments or input
  bytes differ from the reservation. Restore the original inputs and arguments,
  or choose a fresh request ID for a new review.

An identical preview retry checks the source pins and reuses the saved review.
You can change `preview_mode` and `preview_roles` on retries or recovery.
`all` is the default and offers the review images in priority order, with the
compositor weight available by explicit selection. `metadata` sends zero
images. `selected` accepts an ordered `preview_roles` list, for example
`["proposed", "detail-1-proposed"]`. A returned `content_index` is the image's
index in MCP content, with index 0 reserved for the JSON text. A null index
means the saved image was omitted from the inline response.

The operator can set `protected_preview.max_response_bytes` (4,096 to
8,388,608, default 2,097,152) and `protected_preview.max_image_blocks`
(0 to 32, default 8) in project configuration. `get_context({"detail":"full"})` reports the
effective policy. The byte limit covers the serialized tool result, including
the mirrored JSON text and base64 image data. If the full metadata exceeds the
budget, `delivery.compact` is true and the response includes the review
identifiers and receipt inspection call.

Execute the returned `inspect_receipt` and each artifact's `inspect` by
calling its `tool` with its exact `arguments`. In a compact response, use
`inspect_receipt` and find the artifact calls under
`json.preview_artifacts`. The PNG calls verify the exact saved bytes in hash
mode, including images above the decoded inspection limit. For a visual read
within the inspection limits, use the same path and SHA-256 with
`mode: "decoded"` and `preview: true`, optionally with a native `crop`.

Show the sealed proposed image or relevant crops to the owner. For apply,
repeat the edit inputs, use the sealed `review_id`, `review_receipt` and
`apply_key`, set `confirmed: true`, and supply the owner's approval for the
exact receipt SHA-256. Use the existing durable apply contract below.

## Edit inputs


For a donor, use a PNG matching the base dimensions and exact ICC profile bytes. `donor_blend` defaults to `replace`. Equal-mode replacement without opacity copies every donor channel inside permission, including RGBA alpha. An RGBA donor over an RGB base automatically uses alpha blending. An RGB donor over an RGBA base needs `donor_blend: "alpha"` or opacity. Alpha blending preserves base alpha. In the color case, donor_blend has no effect on pixels but remains part of the review identity. `donor_feature_path` is forbidden with `color`.

Coverage is computed during donor preview before clipping and independently of the blend and opacity settings. The integer `coverage_threshold` defaults to 16 and ranges from 1 to 255. Nonopaque donor alpha at or above the threshold is meaningful, optionally intersected with the binary donor feature mask. An opaque donor needs that feature mask for coverage counts. The threshold is part of review identity even where it has no effect on coverage. Measured `donor_coverage.outside_permission` and `over_exclusions` include `pixels` and a half-open `bbox`, null if empty.

<!-- example: preview protected_edit -->
```json
{
  "stage": "preview",
  "base_path": "base.png",
  "mask_path": "${mask.mask_path}",
  "exclusions_path": "${mask.exclusions_path}",
  "donor_path": "${direct.output_path}",
  "donor_blend": "alpha",
  "opacity_path": "${mask.opacity_path}"
}
```

Replace each `${name.field}` with the exact field from that example's structured result. Preview ignores `review_id` and `confirmed`. Display its native PNG overlay (cyan permission, magenta exclusions and orange clipped donor when coverage is available) and obtain owner confirmation. The overlay displays mask and coverage geometry. Use an exact proposed preview to review the blend before applying.

<!-- example: applied protected_edit -->
```json
{
  "stage": "apply",
  "base_path": "base.png",
  "mask_path": "${mask.mask_path}",
  "exclusions_path": "${mask.exclusions_path}",
  "donor_path": "${direct.output_path}",
  "donor_blend": "alpha",
  "opacity_path": "${mask.opacity_path}",
  "review_id": "${preview.review_id}",
  "confirmed": true
}
```

To use solid color, preview the following, then repeat with `stage: "apply"`, the new `review_id` and actual owner confirmation.

<!-- example: color_preview protected_edit -->
```json
{
  "stage": "preview",
  "base_path": "base.png",
  "mask_path": "${mask.mask_path}",
  "color": "#c86e32"
}
```

Read `structuredContent.status` (awaiting_review or verified) and its mirrored JSON text block. `review_id` hashes the contract version, ordered input paths, input file hashes, normalized color, blend, threshold, proposed decoded-pixel digest and counts. `input_sha256` maps roles to encoded file hashes. Apply returns `confirmation: "caller_attestation"`, `output_path`, `output_sha256`, and `changed_pixels_outside: 0` from reopening the saved PNG and comparing every stored channel. Show a fresh preview and obtain confirmation again if inputs change. Retrying an unchanged verified apply writes a fresh result path. Use the result path in `review_images.result_path`.

Blending operates on stored RGB sample values. With donor alpha and opacity, the tool uses the product of the two weights divided by 65,025 and rounds each RGB channel once. A single weight uses Pillow compositing. Output preserves the base ICC profile bytes when present. There is no ICC conversion or linear-light blending. For a known opaque RGB replacement, `artifact_verify_replay` with `masked_rgb_commit_v1` offers separate encoded-file and decoded-pixel checks. That recipe uses an RGB base and expected PNG, a full-canvas RGBA patch, and a binary L mask. It copies patch RGB under permission, ignores patch alpha, and uses its own encoder options.

<!-- example: color_applied protected_edit -->
```json
{
  "stage": "apply",
  "base_path": "base.png",
  "mask_path": "${mask.mask_path}",
  "color": "#c86e32",
  "review_id": "${color_preview.review_id}",
  "confirmed": true
}
```

For this fixture, the color apply golden is an 11×9 RGB PNG. Put `[200,110,50]` at columns 4–5, rows 3–4, and `[20,30,40]` everywhere else. Save it as `golden.png` with the default Pillow PNG encoder and create a uniform 11×9 RGBA `solid-patch.png` of `[200,110,50,255]`. Each named `*_pin` below is the whole file reference object with `path` and independently hashed `sha256`.

<!-- example: golden_replay artifact_verify_replay -->
```json
{
  "task_id": "golden",
  "check_kind": "offline_fixture",
  "recipe_id": "masked_rgb_commit_v1",
  "base_ref": "${base_pin}",
  "patch_ref": "${patch_pin}",
  "mask_ref": "${mask_pin}",
  "expected_ref": "${golden_pin}",
  "frozen_from_row": 5,
  "expected_permission_pixels": 4,
  "expected_changed_pixels": 4
}
```

Check `metrics.file_match`, `metrics.pixel_match`, `metrics.file_sha256`, and `metrics.pixel_sha256`. Row 5 and all later rows are frozen. To retain verified evidence, repeat with `execution: "write"` and `expected_plan_sha256` from the plan.

## Exact proposed preview

For the solid-color fixture above, call `protected_edit` with these arguments after building the mask.

```json
{
  "stage": "preview",
  "base_path": "base.png",
  "mask_path": "${mask.mask_path}",
  "color": "#c86e32",
  "include_proposed": true,
  "include_difference": true,
  "review_boxes": [[3, 2, 7, 5]]
}
```

`include_proposed` adds full-resolution original and proposed PNGs and a labeled comparison. `include_difference` adds the full-resolution absolute RGB difference. `include_overlay` defaults to true. Up to four `review_boxes` add original and proposed crop pairs with exact stored samples. Use integer half-open coordinates within the base and up to 768 pixels per edge. Each option controls preview display only. When all extra options are omitted, preview returns the legacy overlay and creates no files.

The opt-in preview writes under a fresh job-relative `character-mcp-preview-…` directory. Each entry in `structuredContent.artifacts` carries a `role`, `path`, PNG file `sha256`, decoded `pixel_sha256`, `size`, `mode`, and `content_index`. The detail entries include their source `box`. The comparison entry records the display `scale`. Read `content[content_index]` for the native MCP PNG block. A null index means the full artifact remains available at its job-relative path. Inline PNGs have a total budget of 2 MiB before base64 encoding and a maximum edge of 1,560 pixels. The proposed artifact is review evidence. Apply returns the verified candidate at its own `output_path`.

Both stages return `review_contract_version: 3`, `pixel_digest_version`, `proposed_pixel_sha256`, and `counts`. Counts include `changed_rgb_pixels`, `changed_pixels_outside` effective permission, `changed_exclusion_pixels`, and `changed_alpha_pixels`. The outside and exclusion counts cover all stored channels. After owner review, use the existing apply call with the original edit inputs and `review_id` from this preview. Apply recomputes the proposal, reopens the encoded PNG, verifies its digest and counts, and returns `output_pixel_sha256` alongside the encoded `output_sha256`. Review IDs issued under contract 2 require a fresh preview and confirmation.

The decoded digest is `character-mcp-pixels-v1`. Its SHA-256 input is the ASCII version plus a NUL byte, the ASCII mode plus a NUL byte, width and height as two unsigned 32-bit big-endian integers, then the native row-major interleaved 8-bit samples. Supported modes are L, LA, RGB, and RGBA. RGBA includes the RGB values of transparent pixels. The digest excludes encoded PNG bytes, ICC data, and other metadata. The preview and apply separately pin input files by encoded SHA-256 and preserve the base ICC profile.

## Bidirectional feature coverage

Opt in with `source_feature_path` on a donor edit. Supply optional `donor_feature_path` and `preserve_feature_path` to identify the incoming feature and deliberate preservation. Each path is job-relative and each mask is a native-size binary 8-bit L PNG, subject to the same file and pixel limits as permission. Omit preservation for an empty mask. Use an explicit donor feature mask when donor alpha cannot distinguish feature from background. With no explicit donor feature mask, a donor with nonopaque alpha uses `coverage_threshold` to infer its feature. An opaque donor requires the explicit mask for this report.

The legacy `donor_coverage` preview fields and alpha-threshold default are available as before. In the new report, an explicit donor feature mask supplies D directly, including pixels below the legacy alpha threshold. This lets the report distinguish authored geometry from effective blend weight.

`feature_coverage.version` is 1. Both preview and successful apply return `feature_coverage.regions` with these names. Every region has `pixels` and `bbox`. Coordinates are native `[left, top, right, bottom]` with the right and bottom excluded. Empty regions have zero pixels and a null box.

| Region | Definition |
| --- | --- |
| `S` | Original feature geometry |
| `D` | Incoming feature geometry |
| `P` | Raw edit permission |
| `E` | Exclusions, empty when omitted |
| `W` | Pixels with positive effective compositor weight inside P minus E |
| `K` | Deliberate preservation |
| `effective_permission` | P minus E |
| `full_weight` | Pixels with full compositor weight inside P minus E |
| `changed` | Pixels with any stored RGB or alpha channel different from the base |

Compositor weight is full inside effective permission for replacement, including when replacement copies a transparent pixel. For alpha blending, it is the product of active donor alpha and opacity, with each omitted factor treated as full. W includes positive products even if RGB rounding or identical inputs leave the pixel unchanged. K supplies review intent. Use exclusions for guaranteed write protection.

The following region names are also selectable strict conditions. Outgoing means S minus K. Effective feature replacement is the intersection of outgoing, D and W.

| Condition | Region with a nonzero count that triggers it | Overlay |
| --- | --- | --- |
| `absent_effective_replacement` | Outgoing minus effective feature replacement | Yellow |
| `old_only` | Outgoing minus D | Pink |
| `partial_effective_replacement` | Effective feature replacement minus full-weight pixels | Cyan |
| `incoming_outside_effective_permission` | D minus effective permission | Orange |
| `incoming_over_exclusions` | D intersect E | Magenta |
| `outgoing_outside_permission` | Outgoing minus P | Red |
| `outgoing_blocked_by_exclusions` | Outgoing intersect P and E | Purple |
| `preservation_intersects_edit` | K intersect W | Green |
| `preservation_changed` | K intersect changed | White |

Preview saves a separate full-resolution artifact with `role: "coverage_overlay"` when `include_overlay` is true (the default). Show it with `coverage_overlay_legend`, which gives the exact hex colors. Later rows in the table cover earlier colors where regions overlap. The restoration colors described below render after partial replacement and before permission and exclusion diagnostics. The original permission overlay is also available. Check `artifacts[].content_index` for the PNG image block or use the job-relative `path` and file `sha256` for retrieval. Set `include_overlay: false` to omit both overlays.

Preview reports each nonempty condition in `feature_coverage.warnings`. `required_clear` defaults to an empty list. Select the conditions that must have zero pixels. The server treats the selection as an unordered set and returns it in `feature_coverage.required_clear`. It returns selected nonempty conditions in `feature_coverage.failures`. Changes to the selection or to any reviewed input path or file hash require a new review. The extra mask pins appear as `input_sha256.source_feature` and, when supplied, `input_sha256.preserve_feature`. Present the coverage, legend, and exact composite to the owner. Apply with identical edit inputs, the preview's `review_id`, and `confirmed: true`. Matching reviews with strict failures return an MCP error listing the failed conditions before saving a candidate.

### Prepared restoration

Pass the `next_call` returned by [prepare_donor](prepare_donor.md). For a
manual handoff, supply `restoration_path` as a native binary L PNG with
explicit `source_feature_path` and `donor_feature_path`. Its file pin
appears in `input_sha256.restoration` and its path and bytes are bound to
the review ID. This mask declares the old-only pixels intended for
restoration. It has no effect on compositing.

- `old_only` remains the geometric region (S minus K) minus D and remains
  selectable as a strict geometry check.
- `restored_old_only` intersects old-only, the declared restoration mask
  and full effective blend weight. It adds these pixels to effective
  replacement and appears in teal on the overlay. It describes full
  application of the declared restoration samples, including identical
  samples. The preparation tool verifies the restored RGB against the
  declared source.
- `unresolved_old_only` is old-only minus restored pixels. It includes
  undeclared, clipped, excluded, zero-weight or partial-weight restoration
  candidates and appears in rose on the overlay. Use it as the strict
  gate for remaining old-only pixels. It takes the place of the old-only
  warning when a restoration mask is supplied.

Without a restoration mask, existing coverage reports, warnings and
strict conditions retain their behavior.

## Independent coverage

Add `coverage_inspection` to a donor preview with explicit
`source_feature_path` and `donor_feature_path`. Select outgoing geometry from
the base and incoming geometry from the aligned donor independently. Use the
binary `artifacts.mask` pins from [native feature selection](select_native_feature.md)
for those roles, and use an independently chosen binary inspection ROI such as
`artifacts.roi`. The ROI limits these observations and leaves compositing and
the legacy coverage fields unchanged.

```json
{
  "coverage_inspection": {
    "roi": {"path": "inspection-roi.png", "sha256": "<ROI file SHA-256>"},
    "outgoing_sha256": "<source feature file SHA-256>",
    "incoming_sha256": "<donor feature file SHA-256>",
    "suspected_selector": {"kind": "distance", "color": [20, 30, 40], "max_distance": 8}
  }
}
```

All three pins must match the native-size binary L-mode masks. Keep
`mask_path`, `exclusions_path`, `preserve_feature_path`, `restoration_path`,
and any opacity PNG in their existing roles. The independent report records
encoded file pins under `inputs` and full-canvas binary pixel pins under
`geometry`. Omitted hard exclusions, preservation, and restoration have
empty geometry. The exact compositor-weight pin hashes full-canvas `I;16`
samples using the standard decoded pixel digest. Each numerator is zero
outside effective permission and otherwise donor alpha times opacity, with
unused factors set to 255. The denominator is 65025.

In `feature_coverage.independent.verified`:

| Finding | Scope and measurement |
| --- | --- |
| `incoming_clipping` | Incoming geometry outside effective permission. Check the separately pinned nonzero and full weight geometry for blend gaps. |
| `incoming_exclusion_overlap` | Incoming geometry on hard exclusions. |
| `outgoing_exclusion_overlap` | Outgoing geometry on hard exclusions after removing preservation. |
| `unresolved_outgoing` | Old-only geometry after removing preservation and declared restoration with full compositor weight. |
| `unchanged_outgoing_samples` | Exact unchanged proposed samples on old-only geometry after removing preservation. This verifies persistence of the stored samples at those coordinates. |
| `background_drift` | Exact proposed sample changes outside the union of incoming and outgoing geometry. |

Every observation intersects its scope with the ROI. Both `scope` and
`finding` carry a count, native half-open bounding box, and full-canvas binary
pixel pin. A zero count has a null box and the empty mask digest. Check the
scope count and pin to see what the measurement covered. `proposed_pixel_sha256`
binds the observations to the exact proposed composite.

The optional `suspected_selector` accepts the same stored-sample `exact`,
`range`, and `distance` predicates as native feature selection. It evaluates
the proposed composite within the ROI, skipping incoming, preserved, and
verified unchanged outgoing samples. The `suspected.color_remnants` observation
is advisory. A color match may also be background or another object. Omit the
selector to skip this observation. The existing `required_clear` conditions
retain their original behavior.

For each nonempty finding the preview saves a native binary crop and the
corresponding proposed image crop, named `coverage-<finding>-mask` and
`coverage-<finding>-proposed`. Each artifact has its own file and pixel pins
and a half-open `box` on the canvas. Crops are at most 256 pixels per edge.
For larger findings the crop begins at the first matching pixel in row-major
order. Use the full finding count and box to assess the entire finding.
Repeat the exact inspection arguments on apply. Durable review receipts keep
the independent report under `coverage.features.independent`, the ROI under
`inputs.inspection_roi`, and the crop pins under `preview_artifacts`.
Receipt-backed previews also save the full-canvas `I;16` samples as
`preview_artifacts.compositor_weight` with encoded and decoded SHA-256 pins.
The PNG uses the same denominator of 65,025 as the coverage report and is
available for pinned readback.

## Pinned review and durable apply

Add `"save_review_receipt": true` to a preview request to save a review receipt and full-size original and proposed PNGs. The tool also pins the comparison and any generated overlay, difference or detail crops. This implies `include_proposed: true`. The usual returned image size and inline byte limits still apply. The response includes the pinned `review_receipt` and a server-generated `apply_key`. Show the proposed edit with its coverage evidence and obtain explicit owner approval for that exact receipt SHA-256. A preview is pending review. The receipt and key carry no approval.

For example, preview a fixture with:

```json
{
  "stage": "preview",
  "base_path": "base.png",
  "mask_path": "mask.png",
  "color": "#c86e32",
  "save_review_receipt": true,
  "include_difference": true
}
```

After receiving the exact owner decision, substitute the returned fields and the actual approval evidence:

```json
{
  "stage": "apply",
  "base_path": "base.png",
  "mask_path": "mask.png",
  "color": "#c86e32",
  "confirmed": true,
  "review_id": "${preview.review_id}",
  "review_receipt": {"path": "${preview.review_receipt.path}", "sha256": "${preview.review_receipt.sha256}"},
  "apply_key": "${preview.apply_key}",
  "owner_approval": {
    "scope": "reviewed_protected_edit",
    "review_sha256": "${preview.review_receipt.sha256}",
    "evidence": "<actual owner decision or durable decision reference>"
  }
}
```

Each pin has a job-relative path and a SHA-256 digest. The digests and the key are 64 lowercase hexadecimal characters. Approval evidence is a nonblank string of up to 2,048 characters. The attestation records the caller's account of an owner decision for this protected edit. It grants no release or publication authority. Apply checks the pinned receipt, saved preview artifacts, original input bytes and verified composite. On success it returns `apply_receipt`, the original `review_receipt`, `apply_key` and the usual verified output and pixel fields.

Keep the exact apply arguments. On interruption, send them again with the same attestation. One key reserves one apply intent in this job root. A conflicting request fails. An interruption before commit can resume with the original pinned inputs and preview artifacts available. If a pin is stale, restore the pinned bytes or obtain approval of a fresh preview and key. Once committed, retries verify the sealed receipt and output and return the original result, even if source or preview files have moved. If committed bytes have changed, restore them from the pinned copy before retrying. Keep the receipt packets and internal reservation for the life of the job. Receipt-backed writes require a Linux job filesystem with directory locks, fsync and atomic no-replace rename. Legacy preview and apply requests retain their original responses and fresh-output behavior.

See the [version 1 receipt fields and exact evidence roles](../handoffs/daisy-back-r02-tooling.md#gate-3-receipts-and-gate-6-handoff).

## Strand and opacity diagnostics

Set `coverage_inspection.strands` to an object to enable these findings. The
existing independent inspection still requires the ROI and explicit incoming
and outgoing feature pins.

```json
{
  "samples": [[512, 693], [513, 693]],
  "deliberate_blend": {"path": "blend-intent.png", "sha256": "<sha256>"},
  "intentional_breaks": {"path": "strand-breaks.png", "sha256": "<sha256>"}
}
```

All three fields are optional. Supply at most 32 distinct native points inside
the ROI. The intent masks are pinned, native binary L PNGs. The findings and
pins are bound to the review identity and optional receipt. Repeat the same
inspection inputs on apply and obtain the usual explicit owner confirmation.

Read the following under `feature_coverage.independent.strands`.

- `verified` gives exact masks for incoming pixels with zero compositor weight,
  deliberate partial blend, and partial blend without declared intent. Read
  the existing independent verified findings for incoming clipping, unresolved
  outgoing pixels, and measured background drift. A blend declaration only
  labels partial weight. Exact clipping and unresolved outgoing findings are
  reported independently.
- `heuristic` reports a visible incoming tip with at most one visible 8-neighbor
  next to missing incoming geometry, and a one-pixel gap between opposite
  visible neighbors. The checks use nonzero compositor support and omit the
  ROI boundary and the one-pixel neighborhood of declared breaks. If a
  `suspected_selector` is supplied, changed background samples that match it
  are suspected contamination. The selector runs on proposed stored samples.
  Geometry, color matches and partial weight need visual interpretation.
- `suggested_permission_additions` gives counts, native half-open bounds,
  decoded mask hashes and up to 32 row-major points per category. Candidates
  come from independently measured clipping or unresolved outgoing geometry
  outside permission, with hard exclusions, preservation and declared breaks
  removed. Outgoing additions also need an authorized restoration source.
  Use the pinned diagnostic crop and the current mask definition to review a
  local change. For a version 3 definition, use the existing component ID and
  `compact_revisions` in a separate `build_edit_mask` call. Reprepare the donor
  if its alpha was clipped to previous permission, then obtain a fresh preview.
  Suggestions do not modify any recipe or mask.
- `samples` records native base, donor and proposed samples, binary permission
  and exclusion values, stored donor alpha, applied alpha, the opacity
  sample, and the exact integer weight over 65,025. Null factor values mean
  the factor was absent or, for matte, was unavailable to this compositor.
  Repeated attenuation is reported at partially weighted samples when both
  applied input maps have identical decoded pixels and the repeated factor is
  fractional. `matching_applied_factors` includes the shared decoded map pin.
  See the pinned donor preparation evidence for upstream matte and feather stages.

Each nonempty finding and suggestion has a native mask crop and a corresponding
proposed crop. The artifact box locates the crop on the canvas. Crops cover up
to 256 pixels per edge. Use the full mask count and bounds in the report to
determine when the crop shows only part of a finding.
