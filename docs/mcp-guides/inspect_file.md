# inspect_file

Read a PNG, JSON, or Markdown file from the project or job bound to the current
MCP endpoint. It also verifies the stored bytes of indexed project candidate
archive sidecars. Start Character MCP with both `--edit-root` and `--project-config`
or use a disposable validation run. The operator supplies the roots and grants
access to the endpoint. The call takes no project ID or job ID because the
endpoint already selects them.

Use exact relative paths from a manifest, an earlier tool result, or the
operator. The tool rejects absolute paths, traversal, links, nonregular files,
hidden names outside the archive sidecar contract below, and ambiguous case or
Unicode spellings. The bound roots define read access. The directory allowlists
and Markdown option for exports govern writes. The tool creates no files and reports relative paths. JSON and Markdown
return the selected document's contents, so give the endpoint access only to
documents its callers can read.

| Input | Meaning |
| --- | --- |
| `root` | Required. `project` selects the project binding and `job` selects the edit or staging binding. |
| `path` | Required. Path relative to that root, up to 4,096 UTF-8 bytes and 64 components. Ordinary file extensions are `.png`, `.json`, and `.md`, case-insensitively. For sidecars use the exact indexed archive path. |
| `expected_sha256` | Optional 64-character lowercase file SHA-256. A mismatch fails before parsing or decoding. |
| `pixels` | Up to 64 native integer `[x,y]` points in request order. The top-left pixel is `[0,0]`. |
| `crop` | Optional PNG box `[left,top,right,bottom]` in native integer coordinates, with right and bottom excluded. Requires `preview: true`. |
| `magnification` | Integer 1–16, default 1. Values above 1 require a crop and use nearest-neighbor enlargement. |
| `preview` | Defaults to true for PNG delivery. False returns metadata and any requested samples without an image. With a crop, the image block shows that crop. Set false for archive sidecar readback. |
| `mode` | `decoded` is the default. For PNG paths, `header` returns the encoded pin and bounded PNG declarations, and `hash` returns the encoded pin alone. Both omit the preview and require omitting pixel and crop options. |

In decoded mode, the file-byte cap is 16 MiB for PNG and 1 MiB for each UTF-8 document.
PNGs must be single-frame and within 4,194,304 decoded pixels. Native
samples and crops support RGB, RGBA, and Pillow grayscale modes
`1`, `L`, `LA`, and `I;16`. Preview sides are capped at 512 pixels and
the PNG block is capped at 2 MiB before base64 encoding. An oversized
full preview is reduced with Lanczos. A crop that exceeds the cap at
the requested magnification fails so callers can select a smaller
box or magnification.

`structuredContent` contains `schema_version` (currently `1.0`),
`root`, `path`, `file_type`, `sha256`, and `byte_count`. Read
`json` for the parsed JSON value and `markdown` for decoded text,
including original newlines. File SHA-256 always covers the stored bytes.

For PNGs, `image` gives `width`, `height`, `mode`, `has_alpha`,
`has_alpha_channel`, `has_transparency_metadata`, `icc_profile`
(`null` or `{bytes,sha256}`), and `samples` as `{x,y,value}`
objects. Sample values are native channel arrays or grayscale integers.
Alpha flags describe the encoded channel or transparency metadata.
`image.png_header` adds IHDR dimensions, numeric `bit_depth`, PNG
`color_type`, and `interlace`. PNG color types are 0 grayscale, 2 RGB,
3 indexed, 4 grayscale with alpha, and 6 RGBA. The header also gives
`alpha_representation` (`none`, `channel`, `color_key`, or `palette`),
`icc_profile`, `srgb_intent`, `gamma`, `chromaticity`, `cicp`, and
`animated`. ICC size and SHA-256 describe the decompressed profile.
Gamma and chromaticity use the PNG fixed-point values divided by 100,000.
Chromaticity lists the white, red, green, and blue xy coordinates in order.
Missing declarations are null. Pillow's native decoded mode can differ
from IHDR, for example when decoding 16-bit RGB to 8-bit channels.
`image.pixel_digest_version` is `character-mcp-pixels-v1`.
`image.pixel_sha256` hashes the ASCII version and mode, each followed by a
NUL byte, then width and height as two unsigned 32-bit big-endian integers,
then the row-major bytes from Pillow's `Image.tobytes()`. Indexed PNGs use
their decoded RGBA colors for this digest. The file pin covers the stored
palette, profiles, and other metadata.

The response contains a JSON text block and optionally a native MCP
`image/png` block. `preview` gives `kind` (`full` or `crop`),
the native `box` and `origin`, and the block's `width`, `height`,
`mode`, and `sha256`, plus `magnification` and `reduced`.
Its `pixel_digest_version` and `pixel_sha256` describe the delivered PNG pixels.
The block is a display PNG with source profiles and ancillary text
omitted. A reduced preview uses RGBA. Use the original `image.samples`
or a native crop for exact channel comparisons.

Failures set MCP `isError` and provide `structuredContent.code` and
`message`. `binding_unavailable` means the operator must restore the
bound root. For `forbidden_path`, choose a safe, exact relative path.
For `oversize`, reduce the file, the requested image region, the
magnification, or the number of samples as indicated. For `hash_mismatch`,
restore the intended bytes or independently confirm a new pin.
For `file_changed`, retry after the file settles with the intended pin.
Other codes are `file_unavailable`, `invalid_pin`, `invalid_region`,
`unsupported_type`, `unsupported_mode`, and `invalid_content`.
SDK input validation reports schema violations as MCP errors.

## Encoded PNG modes

`mode: "hash"` streams the entire snapshot within 128 MiB to report its
encoded pin and exact byte count. The payload is opaque, including for a
malformed PNG. `mode: "header"` uses the same encoded pin and additionally
validates the signature, IHDR values, and scanned pre-IDAT chunk lengths
and CRCs. The response carries the declarations in top-level `png_header`.
The scan is capped at 2 MiB and 4,096 pre-IDAT chunks, with a 1 MiB cap
on decompressed ICC. IDAT contents and later chunks are outside header
validation. Encoded modes return no decoded pixel pin, samples, or image
block. A `notices` list appears when the available evidence shows a decoded
size limit would be exceeded. Use hash mode if the pre-IDAT scan exceeds
its budget.

~~~json
{"root":"job","path":"large.png","mode":"header"}
~~~

Use the returned `sha256` as `expected_sha256` to check the same file on
a subsequent call. Keep `mode: "decoded"` and set `preview: false` for
a decoded pixel pin without image delivery.

## Candidate archive sidecars

For an AppleDouble (`._<asset>`) or XMP entry, copy `files[].archived_path`
and `files[].source_sha256` from the completed `prepare_candidates` result.
Call `inspect_file` with `root: "project"`, the archived `path`,
`expected_sha256` set to the source pin, and `preview: false`. Omit
`pixels` and `crop` and keep `magnification` at 1. The path must name a direct entry in
`<configured candidate directory>/Archive/<timestamp>/`. The completion
marker must match the archive index, and the index must contain the exact entry.

The response has `file_type: "archive_sidecar"` and the standard path,
byte count, and SHA-256 fields. The tool reads the stored bytes independently
and compares their count and SHA-256 with the index and any supplied SHA-256 pin.
It returns metadata in one text block. The sidecar payload is opaque even when
its name ends in `.png`. Ordinary archived JSON still uses document inspection.
Sidecars and archive indexes have a 16 MiB read cap. Completion markers have a
1 MiB read cap.

For `archive_sidecar_metadata_only`, set `preview: false` and remove pixel
options. For `archive_sidecar_unverified`, use the exact path from a completed
receipt or ask the operator to restore the matching index and completion marker.

## Disposable MCP fixture

On a local validation bootstrap, call `open_validation_run({})`,
connect to the returned `endpoint`, then call `get_fixture_manifest({})`.
Use the following tool calls within that run. Substitute each entire
`$fixture` string with the corresponding value from the fixture manifest.

~~~json
{"name":"inspect_file","arguments":{"root":"project","path":"$fixture.references.0.path","expected_sha256":"$fixture.references.0.sha256","pixels":[[1,0]]}}
~~~

Expect `image.samples[0].value` of `[200,80,16,128]` and a 3×2 PNG block.

~~~json
{"name":"inspect_file","arguments":{"root":"job","path":"$fixture.offline_replay.patch_ref.path","expected_sha256":"$fixture.offline_replay.patch_ref.sha256","crop":[4,3,7,5],"magnification":2,"pixels":[[5,3],[6,3]]}}
~~~

Expect origin `[4,3]`, a 6×4 PNG block, and exact RGBA values
`[200,80,16,128]` and `[200,80,16,0]`. Each original pixel becomes a
2×2 block. The same call with `magnification: 1` returns the 3×2 native crop.

~~~json
{"name":"inspect_file","arguments":{"root":"project","path":"$fixture.lifecycle.release.active_manifest.path","expected_sha256":"$fixture.lifecycle.release.active_manifest.sha256"}}
~~~

Read the active manifest from `structuredContent.json`.
Existing validation callers can continue using `inspect_fixture_file`
with its original preview and digest contract.

For larger JSON documents, pass `json_offset: 0` to `inspect_file`. Read
`json_page.next_offset` until it is null. Keep using the original file pin
so a changed registry cannot mix snapshots across pages. Use `json_field`
to page an exact top-level array or object within a registry. Each page
returns up to `json_limit` entries within the response budget.

For long Markdown, use `markdown_offset: 0` and an optional `markdown_limit`
of 1–65,536 Unicode characters. The default is 32,768 characters per page.
Follow `markdown_page.next_offset` with the original `expected_sha256`.
Concatenate successive `markdown` fields unchanged to read the complete file.
The returned SHA-256 and byte count describe the complete UTF-8 document.

```json
{"root":"project","path":"Releases/Regional/DEVELOPMENT_PLAN.md","preview":false,"markdown_offset":0}
```
