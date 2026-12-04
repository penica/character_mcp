# Compare pinned native views

Call `compare_native_views` with 1–8 ordered pairs of aligned 8-bit RGB or RGBA job PNGs. Use `inspect_file` to obtain input pins on a bound endpoint. Each pin contains a job-relative `path` and lowercase `sha256`. All masks must be pinned full-canvas 8-bit grayscale PNGs with values 0 and 255, as produced by `build_edit_mask`. RGB pictures need explicit silhouette masks. For RGBA, a missing silhouette mask selects alpha greater than or equal to `alpha_threshold` (default 128).

Run this in a fresh disposable job directory to generate synthetic PNGs and copyable JSON arguments for both tool calls.

```bash
python - <<'PY'
from hashlib import sha256
from pathlib import Path
import json
from PIL import Image, ImageDraw

def pin(name, image):
    path = Path(name)
    image.save(path)
    return {"path": name, "sha256": sha256(path.read_bytes()).hexdigest()}

reference = Image.new("RGBA", (64, 64))
candidate = reference.copy()
ImageDraw.Draw(reference).rectangle((12, 8, 39, 50), fill="#78683a")
ImageDraw.Draw(candidate).rectangle((14, 8, 41, 50), fill="#7a6837")
region = Image.new("L", reference.size)
ImageDraw.Draw(region).rectangle((0, 0, 63, 5), fill=255)
view = {
    "label": "Front",
    "reference": pin("reference.png", reference),
    "candidate": pin("candidate.png", candidate),
    "landmarks": [{"label": "upper corner", "reference": [12, 8], "candidate": [14, 8]}],
}
compare = {
    "views": [{
        **view, "crop": [8, 6, 48, 56], "scanlines": [{"axis": "row", "index": 30}],
        "background": {"mask": pin("background.png", region), "rgba": [0, 0, 0, 0]},
    }],
    "canny_settings": {"sigma": 1, "low": 40, "high": 100},
    "measure_appearance": True, "assume_srgb": True, "overlays": True,
}
card = {
    "views": [view],
    "presentation": {"layout": "regional", "crop": [8, 6, 48, 56], "native_scale": True},
}
for name, arguments in [("compare_native_views", compare), ("build_review_card", card)]:
    Path(name + ".json").write_text(json.dumps(arguments, indent=2) + "\n")
PY
```

Start the server with `--edit-root /path/to/disposable-job --enable-geometry-review --port 8876`. Initialize at `http://127.0.0.1:8876/mcp`, call `get_context({})`, then use the names above with the matching JSON objects as arguments.

## Measurements

- Geometry uses the same native half-open `crop` for both images in each view. Silhouette and contour report intersection, pixel areas, candidate-minus-reference area change, IoU and Dice. Empty denominators return null.
- Contour selects foreground pixels with an eight-neighbor background, including the exterior of the canvas. A one-pixel halo prevents crop edges from creating artificial contours. Distances use boundary pixel centers inside the crop. Each direction reports the nearest Euclidean distance mean, nearest-rank p95 and maximum. Symmetric HD95 is the maximum of the two directional p95s. An empty boundary yields an explicit unavailable result. The exact separable squared distance transform uses the lower-envelope algorithm. [Felzenszwalb and Huttenlocher](https://cs.brown.edu/people/pfelzens/papers/dt-final.pdf)
- Optional Canny applies Pillow Gaussian smoothing at `sigma`, then Sobel L2 gradients, quantized nonmaximum suppression and 8-connected hysteresis. It uses stored grayscale within each cropped silhouette and zero outside that silhouette. The outer pixel of the crop is excluded from gradient sampling. Thresholds are Sobel magnitude units, with 0 < low ≤ high ≤ 1443. The edge map gets its own overlap and boundary results.
- Landmark pairs are caller observations. Results include native displacement vectors, lengths and crop membership. Rows return native `[x_start, x_stop)` segments and columns return `[y_start, y_stop)` segments inside the crop.
- Appearance uses only fully opaque pixels in the intersection of both silhouettes and the optional `appearance_mask`. It returns per-channel RGB absolute mean, RMS and maximum errors and mean and maximum CIEDE2000 over sRGB converted to D65 Lab. Compatible untagged samples require `assume_srgb: true`. Normalize ICC-tagged or conflicting inputs before this call. Texture reports zero-mean normalized grayscale correlation and the RMS of the difference after separate z-score normalization. Constant luminance yields an explicit unavailable texture score. [Sharma, Wu and Dalal](https://www.ece.rochester.edu/~gsharma/ciede2000/)
- The exact background check compares candidate RGBA against `background.rgba` inside the supplied mask over the full native canvas. Transparent pixels retain stored RGB for the check. Results include checked and violated counts and a native mismatch box. An empty mask checks zero pixels.
- With `overlays`, the server saves an immutable evidence packet. Silhouette, contour and Canny overlays use red for reference only, cyan for candidate only and white for overlap. RGB overlay opacity encodes maximum absolute channel error. White pixels in the background overlay mark exact mismatches. Use `save_maps: true` to also pin each side’s binary silhouette, contour and requested Canny maps. Each map uses the native crop and its origin is recorded in the comparison evidence.

## Bounds

Each input is at most 16 MiB encoded, 4,194,304 decoded pixels and 4096 pixels per edge. A call allows 32 Mi distinct decoded input pixels and 8 Mi measured pixels, summed over all crop areas plus each full canvas with a background check. Limits also include 32 landmarks and 16 scanlines per view, 8192 total returned segments, and 64 MiB of PNGs per packet.

For a crop of `P` pixels with `B` boundary pixels, overlap, Canny, color and the distance transform use O(P) work and memory. Exact distance quantiles sort the measured samples in O(B log B) time. Snapshot decoding and optional background checks add linear full-canvas work. A local synthetic 512×512 pair with Canny, color and overlays took 1.32 s on the development host. Work depends on pixels, contour density and color diversity.
