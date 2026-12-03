# r02 color and bounded PNG handoff

For gate 2 integration, use `png_snapshot.read_pinned_png(root, path, sha256)` for the
16 MiB job-relative byte snapshot and `with png_snapshot.decode_png(raw) as
(image, header)` for loaded native pixels. The image is closed on exit. Use
`png_snapshot.NATIVE_MODES` when restricting exact samples to RGB, RGBA and
grayscale. Pillow's native decoded mode can differ from encoded IHDR type and
bit depth. Palette indices and 16-bit RGB reduced by Pillow are separate policy
decisions for an analysis tool. The decoder uses a 4,194,304 pixel budget and
rejects APNG before loading. Errors inherit from `ValueError`. Keep the existing
`file_inspection.check_png` hook for legacy validation calls.

Compute decoded pins with `pixel_digest.decoded_pixel_sha256(image)` and
`PIXEL_DIGEST_VERSION`. The file pin is the SHA-256 of the entire encoded
snapshot. Header and hash inspection have a separate 128 MiB encoded budget.
Header mode scans at most 2 MiB and 4,096 pre-IDAT chunks. Neither encoded mode
returns a pixel pin or constitutes validation of IDAT. Region analysis should
use the decoded budget and derive every sample and pixel pin from the same
verified snapshot.

When merging gates 1/10 and 2, replace gate 2's competing inspection decoder or
`native_image` wrapper with these shared APIs. Keep gate 2's region-specific mode
checks and the expanded `inspect_file` schema from gates 1/10. The shared content
parser and decoder are in `png_snapshot.py`, and existing no-symlink snapshot
and atomic publication code are reused from `artifact_io.py`.

## Verification

Disposable fixture TCP verified a large PNG over both decoded limits, opaque
hash mode, malformed headers, sRGB and ICC declarations, exact relabeled
samples, and a real linear-RGB to sRGB ICC transform. Both saved normalization
results were accepted by `prepare_donor` against the tagged base. The ICC fixture
uses generated sRGB primaries with identity tone curves and independently
expected transformed channel values. Ruff and the complete released MCP
2.3.0 and upstream SDK `77001c96f9507be0f4d009b83210a384a5e08bda` suites
passed (182 passes and one SDK-specific skip each). Local MCP initialization
and tool listing verified the two default, 14 edit-root and 19 bound tools
without ComfyUI. Ephemeral loopback ports were used because 8876 was occupied.
Integrated deployed HTTPS acceptance is tracked in gate 11.
