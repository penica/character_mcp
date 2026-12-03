# Prepare a donor and restore the old silhouette

If a pinned donor or restoration image has a different color declaration from
the base, compare it against the base with the job-only color normalization tool.
Use the verified output ref after checking the reported sample changes.
[Color normalization](normalize_image_color.md)

`prepare_donor` is available on an edit-root endpoint. All file arguments use
`{"path":"job-relative.png","sha256":"<64 lowercase hex characters>"}`. Use
native target dimensions and single-frame 8-bit PNGs, up to 8,000,000 pixels
and 32 MiB per input. Run `align_reference` beforehand when needed. Color input
images must be RGB or RGBA with matching ICC, sRGB, gamma and chromaticity
declarations. The tool blends stored RGB samples and preserves base alpha and
color declarations in the proposed and applied composites.

Required inputs are `base`, `donor`, `permission`, `source_feature` (S) and
`donor_feature` (D). Optional `preservation` (K) and `exclusions` default to
empty. Masks use L samples of 0 or 255. Old-only is (S minus K) minus D,
measured before permission and exclusion clipping. Effective permission is
permission minus the union of exclusions and K.

| `restoration` | Additional fields | Exact RGB replacement |
| --- | --- | --- |
| `preserve_base` (default) | None | Leaves old-only samples in place and reports them as unresolved. |
| `solid_color` | `solid_color` as `#RRGGBB` and binary `external_restoration` | Intersects the authorized external mask with old-only and effective permission. Mark external background only. |
| `reference_plate` | `restoration_image` and binary `restoration_support` | Copies the target-native clean plate samples where the support authorizes old-only restoration. |
| `explicit_patch` | `restoration_image` and binary `restoration_support` | Copies caller-authored target-native patch samples where the support authorizes old-only restoration. |

Plate and patch RGB samples must be clean and aligned. Their support is clipped
to effective permission and old-only. RGBA restoration sources are eligible
only at alpha 255. The caller attests source suitability through the respective
mask. A flat color cannot infer material hidden by the old feature. Unrestored
old-only pixels, including those outside permission or under exclusions, remain
unresolved. Use K to declare intentional preservation explicitly.
`strict: true` returns `status: "blocked"`, evidence, and a null `next_call`
when any old-only pixels are unresolved. The default `strict: false` returns
a warning and permits preview. Empty effective permission also blocks the
next call while retaining the diagnostics.

## Matte and inward feather

Donor RGBA uses straight alpha, with implicit 255 for RGB. Optional `matte`
is a grayscale L weight. With the default `matte_mode: "multiply"`, compute
the nearest integer to alpha × matte / 255 and clip to D and effective
permission. Omit the matte if RGBA alpha already contains it and no
decontamination is needed. With `matte_mode: "unmix_only"`, supply RGBA with
the matte baked into its alpha, the original mixing matte, and the known
`donor_background`. The matte then supplies the unmixing weight and zeros
pixels where a foreground cannot be recovered. To remove a known flat background from
mixed RGB edge samples, provide `donor_background` as `#RRGGBB` and supply the
actual mixing matte. For positive matte m, undo the mixing as
`clamp(round((255*C - (255-m)*B)/m), 0, 255)` per channel. This assumes mixing
in stored sample space and cannot recover foreground from zero matte.

`feather_width` is an integer from 0 to 16, default 0. For positive width w,
start with the nonzero clipped alpha support. Count how many of the first w
successive 3×3 square erosions still contain each support pixel, with zero
padding at the canvas boundary. The 8-bit ramp is round(255 × (1 + count) /
(w + 1)) inside support and zero outside. Multiply the clipped alpha by
that ramp and round to the nearest 8-bit sample. Restoration uses full weight
and bypasses feathering. Restoration and the incoming feature are disjoint.

## Preview and apply

For example, with `ref(name)` returning the fixture's path and SHA-256, call
`prepare_donor` with these arguments:

```python
{
    "base": ref("base.png"), "donor": ref("aligned.png"),
    "permission": ref("permission.png"), "source_feature": ref("source.png"),
    "donor_feature": ref("donor_feature.png"), "matte": ref("matte.png"),
    "restoration": "solid_color", "solid_color": "#274057",
    "external_restoration": ref("external.png"), "feather_width": 1,
}
```

Submit `next_call.arguments` to `next_call.name` verbatim. Compare the preview's
`input_sha256` and `proposed_pixel_sha256` with the corresponding fields under
`next_call`. Reprepare on a mismatch. Existing `protected_edit` binds the actual
input bytes and composite to its review ID. Show the exact preview to the owner.
After explicit confirmation, repeat the preview arguments with
`stage: "apply"`, `confirmed: true` and the preview's `review_id`. The prepared
RGBA donor carries the final weight. Keep `donor_blend: "alpha"` and leave
`opacity_path` unset.

The handoff passes original permission, exclusions, source geometry S,
incoming geometry D, optional preservation K, and the packet's explicit
`restored` mask to the [coverage preview](protected_edit.md#bidirectional-feature-coverage).
Prepared alpha already clips to permission minus exclusions and K, so
the preview can measure the original geometry while preserving K. The packet's
`permission` artifact records the clipped mask for diagnostic review.
`old_only` gives the original restoration candidates. Compare
`restored_old_only` and `unresolved_old_only` with the preparation packet's
`restored` and `unresolved` regions. Strict preparation also sets
`required_clear: ["unresolved_old_only"]` in the preview call.

After apply, use the result path and file hash for pinned inspection and
diagnostic review. For `protected_composite_v1` replay, use the original
base and permission pins, optional original exclusion pin, the prepared
RGBA donor as `patch_ref`, and the applied output as `expected_ref`. Set
`donor_blend: "alpha"`. The replay reconstructs the pixels from those inputs.
Coverage and restoration claims are recorded in the prepared packet and preview.

Contract 1.0 returns the pinned inputs, parameters, change counts, and region
counts and half-open native boxes. `preserved` marks zero-weight pixels.
`unresolved` can overlap it. `restoration_rgb_exact` checks the restored region,
while the restored count indicates whether there was anything to replace.
The durable packet contains prepared donor, effective alpha, effective
permission, D, proposed composite, old-only, restored, preserved and unresolved
masks, a labeled comparison, and JSON evidence. Each PNG carries a byte SHA-256
and `character-mcp-pixels-v1` decoded digest. The comparison carries scale and
panel boxes and is sent inline if its encoded PNG fits within 2 MiB.
`evidence` pins the durable JSON copy of the result. Input paths, hashes, image
modes and dimensions must match. Fix the indicated input and retry. A successful
retry writes a fresh packet under the job root.

## Incoming opacity and selected-pixel evidence

Supply `incoming_opacity` as a pinned, target-size grayscale L PNG. The tool
multiplies it into incoming alpha after matte, feature and permission clipping,
and feathering. At this stage the product rounds to the nearest 8-bit value.
Authorized exterior restoration still installs the exact restoration RGB at
full weight. The returned `protected_edit` preview call uses the prepared
alpha directly and leaves `opacity_path` unset.

Use `samples` for up to 32 distinct native `[x,y]` points. The pinned evidence
JSON records the raw donor and alpha, matte sample and mode, alpha after matte,
feather sample, alpha before incoming opacity, incoming opacity and resulting
incoming alpha. It also records exterior restoration, the prepared RGBA sample,
the exact final weight over 65,025, and proposed RGB or RGBA. The packet's
prepared donor byte pin and proposed pixel pin link these stages to the
downstream preview.

Repeated attenuation identifies matching decoded maps used at separate
attenuation stages and reports them only at selected pixels where the shared
factor is fractional and incoming coverage survives. The evidence includes
the pixel hashes of the applied factor maps. A matte passed for
`unmix_only` is used for RGB unmixing and zero-support gating, so it does not
count as a second fractional multiplication. Equality at one coordinate
does not establish reuse of a factor map.
