# normalize_image_color

Compare a pinned job PNG with a pinned reference PNG's color declaration and
optionally save a normalized copy in the job root. The tool is available with
`--edit-root`. Supply `source` and `target` as `{path, sha256}` objects.
Both paths are job-relative and the SHA-256 covers the entire PNG. For a project
input, stage it into the job first. The target supplies only the color
declaration. Output dimensions, channel mode, and alpha come from the source.

| Color declarations | Supported result |
| --- | --- |
| Identical supported declarations and equivalent interpretations | `unchanged`, with original source bytes. |
| Compatible sRGB declarations, with or without canonical sRGB gAMA and cHRM fallback values | `relabel` to match the target's exact declarations while preserving native samples. |
| Untagged PNG whose intended space is known to be sRGB | Supply `source_assumption: "srgb"` or `target_assumption: "srgb"` for each applicable input. The output follows the target's actual declarations, including their absence if it is untagged. |
| Different supported RGB ICC profiles, or supported RGB ICC and sRGB | `icc_conversion` through Pillow ImageCms and Little CMS with relative colorimetric intent. RGB is converted even at transparent pixels. The alpha channel is copied exactly. |
| Standalone gAMA/cHRM | Identical declaration tuples can pass through. Differing standalone declarations produce a read-only comparison. |
| cICP | Valid declarations produce a read-only comparison. |
| RGB ICC with gAMA or cHRM fallback | A fallback on either input produces a read-only comparison, even when the declarations match. [PNG specification](https://www.w3.org/TR/png-3/#11iCCP) |

Use single-frame 8-bit RGB or RGBA, up to 16 MiB and 4,194,304 pixels
per input and output. Use explicit RGBA for transparency. Malformed or
non-RGB profiles, mixed ICC and sRGB declarations, invalid fallback values, invalid cICP,
contradictory sRGB fallback values, and unsupported transforms return an
actionable error. Untagged inputs need an explicit interpretation and tagged
inputs reject assumptions.

For disposable fixtures, save an untagged RGB or RGBA PNG as `donor.png` and an
sRGB PNG as `base.png` in the job root. Replace the two placeholder SHA-256
values with the pinned file digests.

~~~json
{"source":{"path":"donor.png","sha256":"$donor_sha256"},"target":{"path":"base.png","sha256":"$base_sha256"},"source_assumption":"srgb"}
~~~

The default `execution: "compare"` creates no files. The result gives `source`
and `target` with independent file and decoded-pixel pins and PNG headers.
`metadata_mismatches` lists each differing header field as
`{"field":"srgb_intent","source":null,"target":0}`, for example. It is empty
when the headers match. Differences describe the inputs, even when the target's
dimensions, color type or alpha representation have no effect on the output.

Valid declarations that the tool cannot normalize return `status: "compared"`
and an actionable `blocked_reason`. This result omits the output prediction,
plan digest and write arguments. Use a color-managed encoder to prepare fresh
pinned inputs in a supported RGB ICC or sRGB encoding.

Supported comparisons also provide `method` and the predicted `output` pin.
`changed_rgb_pixels` counts pixels
with any changed RGB channel, and `max_rgb_delta` is the maximum absolute
channel difference on the 0–255 scale. `changed_alpha_pixels` is zero on
success. ICC conversion identifies the engine and intent. A relabel preserves
decoded samples and encodes a fresh PNG using the target's color declaration.
Ancillary source metadata such as text and DPI can be omitted from rewritten PNGs.

To write, pass the returned `write_arguments` directly to
`normalize_image_color`. The server recomputes the comparison, verifies the
expected plan digest, checks reopened PNG samples, alpha and color metadata, and
publishes a sealed job packet at `artifact-packets/image-color/<plan_sha256>/`.
`status: "verified"` returns an `artifact` pin you can pass directly to
`prepare_donor` as `donor` or `restoration_image`. The artifact still needs to
be aligned to the native base canvas. Identical write retries verify the
existing packet. A changed input, assumption, or engine result requires a
fresh comparison. If a packet conflicts with existing bytes, inspect the
conflicting job-local packet before retrying.
