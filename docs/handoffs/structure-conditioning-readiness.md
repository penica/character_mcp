# Pose, depth and contour readiness

[Issue #87](https://github.com/penica/character_mcp/issues/87) · [Daisy graph inventory and source hashes](daisy-comfy-readiness.md)

## Offline readiness matrix

Read-only snapshot on 2026-12-03 from local ComfyUI 0.47.0. The catalog had 1,139 classes and the queue was empty when sampled. Both `ControlNetLoader.control_net_name` and `ModelPatchLoader.name` returned empty lists. The snapshot predates approval and verification of the four local Z-Image files. See the [disposable public MCP qualification](#disposable-public-mcp-qualification) for the later results.

| Control | Map preparation | Dedicated generation | Installed reference candidate |
|---|---|---|---|
| Pose | Draw an OpenPose-style synthetic skeleton. `DWPreprocessor` is absent. Installed `SDPoseKeypointExtractor` and `SDPoseDrawKeypoints` need the unlisted `sdpose_wholebody_fp16.safetensors` for the Daisy SDPose workflow. The archived DW workflow selects `yolox_l.onnx` and `dw-ll_ucoco_384_bs5.torchscript.pt`; their cache status is unknown. | The archived Z-Image pose workflow consumes a prepared pose map. Its patch and base-model selections are blocked as detailed below. | FLUX.2 Klein via `ReferenceLatent`. Pose adherence untested. |
| Depth | Author a grayscale depth map. `DepthAnythingV2Preprocessor` is absent. The alternative `LoadMoGeModel` selector is empty, including the Daisy choice `moge_2_vitl_normal_fp16.safetensors`. The Lotus subgraph requires the two weights below. | Z-Image Union, Qwen InstantX Union, SD3.5 Depth and FLUX.1 Depth LoRA are blocked. A prepared map removes the Lotus dependency from a derived graph. | FLUX.2 Klein via `ReferenceLatent`. Depth order and polarity untested. |
| Contour | Core `Canny` resolves. Daisy WF09 is a map-preparation graph. Its thresholds are 0.4/0.8. A hand-drawn binary contour also works as a candidate input. | Z-Image Union, SD3.5 Canny and FLUX.1 Canny are blocked. | FLUX.2 Klein via `ReferenceLatent`. Contour adherence untested. |

### Exact dedicated-recipe blockers

| Archived source | Unavailable selections and relevant node evidence |
|---|---|
| `Pose to Image`, `Depth to Image`, and `Canny to Image (Z-Image-Turbo).json` | `ModelPatchLoader` → `Z-Image-Turbo-Fun-Controlnet-Union.safetensors`, `CLIPLoader` → `qwen_3_4b.safetensors`, `UNETLoader` → `z_image_turbo_bf16.safetensors`, `VAELoader` → `ae.safetensors`. The saved apply class `QwenImageDiffsynthControlnet` and the installed alternative `ZImageFunControlnet` both require a selected model patch. The Depth template also uses Lotus. |
| `image_qwen_image_instantx_controlnet.api.json` | `Qwen-Image-InstantX-ControlNet-Union.safetensors`, `qwen_image_fp8_e4m3fn.safetensors`, `Qwen-Image-Lightning-4steps-V1.0.safetensors`, and Lotus. The graph uses installed `ControlNetApplyAdvanced`, the resolved Qwen 2.5 VL encoder and `qwen_image_vae.safetensors`. The installed Qwen 2.1 and Edit 2511 weights have no demonstrated compatibility with this adapter. |
| `sd3.5_large_depth.api.json` and `sd3.5_large_canny_controlnet_example.api.json` | `sd3.5_large_fp8_scaled.safetensors` and respectively `sd3.5_large_controlnet_depth.safetensors` or `sd3.5_large_controlnet_canny.safetensors`. The Depth archive also uses Lotus. |
| `flux_depth_lora_example.api.json` | `flux1-dev-fp8.safetensors`, `flux1-depth-dev-lora.safetensors`, `clip_l.safetensors`, `t5xxl_fp16.safetensors`, `ae.safetensors`, and Lotus. The depth LoRA goes with the FLUX.1 graph. |
| `flux_canny_model_example.api.json` | `flux1-canny-dev.safetensors`, `clip_l.safetensors`, `t5xxl_fp16.safetensors`, `ae.safetensors`. This route uses a dedicated diffusion model and can be evaluated independently of the empty ControlNet selectors once its own weights resolve. |
| Lotus depth preprocessing in the archived graphs | `lotus-depth-d-v1-1.safetensors` and `vae-ft-mse-840000-ema-pruned.safetensors`. |

For a future dedicated qualification, use the prepared synthetic maps first. The Z-Image Union family offers a common base-and-patch candidate across all three archived templates. Recheck each selector and verify the graph's image-to-apply connection before a supervised run. Qualify extraction from source images separately.

## Image-conditioned alternatives and history

- **FLUX.2 Klein Base 9B FP8.** Daisy WF01 resolves. Its image input goes through `VAEEncode` and `ReferenceLatent` to both sampler conditioning branches. The starting latent comes from an independent empty canvas. The installed reference node appends `reference_latents` to conditioning. Daisy READINESS-01 independently verified a synthetic two-reference edit with this family. This establishes image conditioning and leaves pose, depth and contour fidelity open.
- **Qwen Image 2.1 and Edit 2511.** The preserved WF03 and FP8 Edit 2511 API graphs resolve their classes and weights. `TextEncodeQwenImage21` takes an `images` input and optional VAE. `TextEncodeQwenImageEditPlus` exposes reference slots `image1` through `image3` and optional VAE. Use these as possible follow-up comparisons after FLUX. Prompts naming a pose, depth or contour leave the job in the text baseline when no map reaches the encoder or sampler.
- **Qwen Image Layered Control.** The archived API graph and WF11 resolve `qwen_image_layered_control_bf16.safetensors`, `qwen_2.5_vl_7b_fp8_scaled.safetensors` and `qwen_image_layered_vae.safetensors`. The image feeds both branches through `ReferenceLatent`. The output is sliced from a layered latent and decoded into layers. The original template describes an input image and a prompt about its overall content. The graph provides evidence of layered decomposition and no verified pose, depth or contour contract.
- **Live history.** A read of up to 50 entries returned 11. Six successful Qwen 2.1 graphs lacked an image connection on `TextEncodeQwenImage21`. One successful Klein graph used an empty FLUX latent and a FLUX scheduler with no `ReferenceLatent`. No dedicated structure run or explicit structural reference run was found in the returned history. Prior FLUX reference evidence is from the separate Daisy READINESS-01 record in `08_ComfyUI/Validation`.

## Resource evidence

The live Intel Arc Pro B70 reported 31.25 GiB total and 14.14 GiB free XPU memory in one sample. Host RAM was 91.78 GiB total and 75.64 GiB free. The local model filesystem had 55 GiB available. The resolved FLUX diffusion model, encoder and VAE occupy 9,567,278,472, 8,664,848,742 and 249,519,092 bytes respectively. The Qwen Layered Control diffusion file alone is 40,861,043,888 bytes. File sizes measure disk use.

Daisy READINESS-01 recorded a 512×512 two-reference FLUX job at 12 steps, CFG 5 and Euler, with 61.721 s server time and about 27.0 GiB maximum sampled device use. This was whole-device sampling on a prior runtime. Current reference and dedicated-control time and memory requirements remain unknown.

## Serial synthetic qualification plan

For each row, run a fixed-prompt, fixed-seed baseline and A/B references one job at a time. Coordinate operator approval before production use. Start with contour, then pose, then depth. Create RGB 512×512 maps with flat backgrounds, same framing within each pair, and filenames such as `synthetic_contour_a.png`. Keep output size, scheduler, sampler, steps and seed fixed. Record graph and input hashes, actual device, timing, peak sampled use, output hashes and the measurement for each variant. Keep the synthetic results outside shared project roots.

| Map | A/B manipulation | Acceptance observation |
|---|---|---|
| Contour | White circle and square outlines on black, swapping their left/right positions. Prompt for two isolated geometric objects without specifying placement. | Both requested shapes appear and switch sides. Compare extracted output edges against both map variants using a fixed pixel tolerance and record the margin for the matching map. |
| Pose | Center one mannequin skeleton with raised left arm in A and raised right arm in B, using the same joint locations for hips and legs. Prompt for a full-body mannequin without a pose instruction. | Annotate visible shoulders, elbows and wrists in canvas coordinates and confirm the raised wrist switches sides. Record joint errors and flag mirrored or missing limbs. |
| Depth | Two overlapping geometric objects with the same outlines in both maps. Swap the foreground/background ordering and grayscale levels at the overlap, keeping the near-is-bright convention. Prompt for overlapping matte shapes without specifying order. | Annotate which object's contour continues across the overlap in each result. Both results should follow the indicated ordering. Add an inverted-polarity run if the ordering does not track the maps. |

For a dedicated adapter pilot, also compare the same graph with apply strength zero and with a fixed nonzero strength. A candidate passes only when A/B moves the intended feature in the expected direction and the baseline comparison supports the map's contribution. Pixel changes alone are insufficient. Repeat with a second seed before claiming a reliable control.

## Offline graph helper

`structure_reference.py` builds an API graph on standard output from a saved ComfyUI `object_info` snapshot. The graph adapts Daisy WF01's two conditioning branches and READINESS-01's synthetic sampling settings. Supply a fixture basename to connect an image reference, or omit it for the text baseline. Output uses `PreviewImage`. The helper checks registered classes, required input names and static choices. Actual file presence, image dimensions, tensor compatibility and runtime behavior require separate verification.

```bash
python structure_reference.py /tmp/object_info.json \
  --prompt 'A studio image of two geometric objects' \
  --reference synthetic_contour_a.png > /tmp/contour-a.graph.json
```

Offline tests cover sampler wiring, agreement with baseline settings, missing reference node and weight, and argument constraints. The baseline and all three reference variants also passed the captured live-schema check. The offline helper itself performs no GPU submissions or template modifications.

## Disposable synthetic qualification

The 2026-12-03 run used local ComfyUI 0.47.0 on an Intel Arc Pro B70 and the
repository's `structure_reference.py` graph. Each control used a text-only
baseline and A/B image references at seed 42. A passing pair was eligible for
a repeat with another seed. All jobs used 512×512 RGB output, 12 Euler steps,
CFG 5, `Flux2Scheduler` and an independent `EmptyFlux2LatentImage`.
The selected weights were `flux-2-klein-base-9b-fp8.safetensors`,
`qwen_3_8b_fp8mixed.safetensors` and
`full_encoder_small_decoder.safetensors`.

This is **image-reference conditioning via FLUX.2 Klein ReferenceLatent**.
ComfyUI loads the prepared RGB map, VAE-encodes it and appends the encoded
image to the positive and negative conditioning. The sampler has no
structure-specific residual input, control strength or schedule, pose parser,
depth-polarity setting or geometry constraint. It may copy appearance and
layout directly from the reference, reinterpret geometry or ignore it. A pass
applies to the tested fixture and prompt. Dedicated adapters need separate
compatibility and adherence tests.

The queue was checked before each prompt POST. Each job was submitted once
and reconciled by prompt ID. When a reference was used, its uploaded bytes
were read back and checked against the locally generated fixture. The executed
graph was checked against the submitted graph. The private evidence includes
both, the synthetic input PNGs, raw preview PNGs, full SHA-256 values, status
timestamps and device samples. Device use is sampled whole-device allocation,
including existing allocations. The experiments used only programmatically
drawn maps and local disposable ComfyUI inputs and previews.

### Recreate the controls

Use the graph helper with the prompt and seed below, and a synthetic PNG
basename for A or B. Omit the reference for each baseline. Draw each RGB map
on a black 512×512 canvas with Pillow `ImageDraw`. The coordinates are
inclusive and measured from the top left.

- **Contour.** Draw a white circle outline and white square outline, each
  5 px wide, in boxes `(72,176,232,336)` and `(280,176,440,336)`. In A the
  circle is on the left. In B it is on the right. Use the prompt “A flat graphic of
  exactly two isolated white solid geometric objects, one circle and one square,
  on a uniform pure black background. Both objects face the viewer directly,
  with crisp silhouettes. No text.”
- **Pose.** Draw a white 5 px head outline in `(227,71,285,129)` and a white
  7 px line from `(256,129)` through the neck at `(256,150)` to `(256,294)`.
  For each side let `s=-1` for image left and `s=1` for image right. Connect
  neck, shoulder `(256+46s,159)`, elbow `(256+95s,173 or 222)` and wrist
  `(256+117s,93 or 267)`. Use the first y values for the raised arm.
  Connect `(256,294)`, pelvis `(256+31s,294)`, knee `(256+46s,365)` and
  ankle `(256+58s,443)`. Use 7 px lines and radius-5 filled joint dots in
  `#ff715b` on image left and `#60d8ff` on image right. A raises the arm on
  image left, B on image right. Use the prompt “A studio image of one full-body white
  articulated human mannequin facing the camera, with its entire body and both
  hands and feet visible, on a uniform black background.”
- **Depth.** Draw a filled circle in `(101,138,331,368)` and filled rectangle
  in `(235,138,409,368)`, back object first in grayscale 112 and foreground
  in 224. A brings the circle forward. B brings the rectangle forward. The
  rectangle in the map is taller than it is wide. Use the prompt “An orthographic
  studio image of two overlapping matte geometric cutouts, a circle on the left
  and a square on the right, with clean contours on a black background. Visible
  parts of both cutouts, clearly showing which cutout occludes the other.”

### Geometry and matching-map checks

**Contour rejected at seed 42.** All three outputs put the circle on image
left and the square on image right. Both reference runs move and resize the
objects to closely match the fixture boxes. B fails to swap the shapes. The
prompt itself lists the circle first, which may contribute to this bias. The
test holds that prompt fixed so the maps have to drive the swap.

Edge matching uses grayscale, Gaussian blur radius 1, Pillow `FIND_EDGES`
thresholded at 32, and a 3 px excluded canvas border. Map recall is the
fraction of map edge pixels within 8 px in both axes of an output edge.
Output precision reverses those roles. Values below are recall / precision.
References improve box placement, and both outputs match A's outlines better
than B's.

| Seed 42 contour output | Map A | Map B |
|---|---:|---:|
| Text baseline | 0.062 / 0.068 | 0.312 / 0.240 |
| Reference A | 1.000 / 1.000 | 0.609 / 0.639 |
| Reference B | 1.000 / 1.000 | 0.623 / 0.651 |

**Pose rejected at seed 42.** The baseline and both references show both
wrists below the elbows. Both references widen the stance and lower the
wrists towards the map's lowered-wrist height. Neither raises the specified
wrist. All six arm joints are visible. Landmarks below are approximate
manual annotations in native canvas pixels, in shoulder, elbow, wrist
order. Errors are mean Euclidean distance across the six joints, using
image-side correspondences and no alignment.

| Seed 42 pose output | Image-left joints | Image-right joints | Error to A / B (px) |
|---|---|---|---:|
| Text baseline | (204,112) (192,180) (184,244) | (308,112) (320,180) (328,244) | 64.5 / 64.5 |
| Reference A | (200,148) (166,202) (154,266) | (312,150) (346,202) (358,266) | 44.5 / 44.5 |
| Reference B | (204,142) (178,198) (160,264) | (308,142) (334,198) (352,264) | 48.2 / 48.2 |

**Depth rejected as a reliable control.** At seed 42, A shows the circle's
curved rim and shadow crossing the right cutout. B replaces that arc with
the straight left edge of the right cutout. The baseline uses a hollow
square frame over a circle and its occlusion boundary falls outside both
map matches. At seed 137, the baseline and A show a circle in front.
B preserves the bright rectangular region and its straight left boundary,
but also draws the foreground circle arc and shadow across the rectangle.
This conflicting geometry fails the repeat. Its edge precision slightly
favors A, and edge recall alone gives a perfect score to both maps.

The depth scores use the same edge procedure as contour with threshold 12
to retain lower-contrast boundaries. Crop the thresholded map and output
edges to the overlap region `(218,164,355,343)` in Pillow's half-open
coordinates before matching. The scores are local edge agreement, so an
accidental boundary match can score well even when the overall geometry
differs. At seed 137 the baseline is an example of that for A.

| Depth output | Map A | Map B |
|---|---:|---:|
| 42 text baseline | 0.000 / 0.000 | 0.000 / 0.000 |
| 42 reference A | 1.000 / 0.776 | 0.430 / 0.219 |
| 42 reference B | 0.000 / 0.000 | 1.000 / 1.000 |
| 137 text baseline | 0.968 / 0.997 | 0.000 / 0.000 |
| 137 reference A | 1.000 / 0.972 | 0.425 / 0.028 |
| 137 reference B | 1.000 / 0.544 | 1.000 / 0.456 |
| 137 reference B, gray levels swapped | 1.000 / 0.667 | 1.000 / 0.330 |

The polarity check kept map B's regions and black background fixed and
swapped 112 and 224. The output reversed the tones but kept both boundaries,
including the foreground arc. This supports a response to the reference's
appearance. The experiment could establish neither consistent occlusion nor
a numeric depth or polarity contract.

### Execution record

All 13 submissions completed and the final queue was empty. No unrelated
queued work was observed. Server execution time comes from ComfyUI's
execution start and success messages. Wall time runs from prompt submission
through PNG retrieval and readback. Sampled whole-device use peaked at
17.23 GiB, with samples about two seconds apart.

| Trial | Server (s) | Wall (s) | Output PNG SHA-256 |
|---|---:|---:|---|
| contour-42-baseline | 10.106 | 12.103 | `b32e885c00bac8f9c21fbfde0229a9cd5b0df42e96a4ba454fb9b79a80e1b8c4` |
| contour-42-a | 13.997 | 14.380 | `530125a0564553ecca4f3c2aa69529e1f0299e12bc0712c351d717c1db57f887` |
| contour-42-b | 13.122 | 14.292 | `afb3117cbaecd2bc6f7b25530bf66cd563e20918c03c9e08df7eee58aac0872d` |
| pose-42-baseline | 9.457 | 10.110 | `6c6f1c597f6d6cfc85b572ac94b38e473b35020faa880680da36adf3d3194373` |
| pose-42-a | 13.016 | 14.127 | `7a38c5ac09e02b93fbd037b17e4cfae5385b257e913386ac41c5163e21b61ff2` |
| pose-42-b | 13.020 | 14.099 | `6ec3c09179c174663caa101dfc592b3e78514791019e7874fe74fdf8a48881d3` |
| depth-42-baseline | 9.467 | 10.126 | `52a143d6e5a1a26a4c738bdaf0cfd6f9947133c58796f7f91a1f77d39b55f6d5` |
| depth-42-a | 13.016 | 14.117 | `5d2ca3c2a76f34e6e28ffbc982efcf704abe77adb594dc624bb756a432915c47` |
| depth-42-b | 13.043 | 14.137 | `c7b86b2c0f2974d4c49a7cc430df0019019622fd80ba8078ad7b1bfa845322bc` |
| depth-137-baseline | 8.846 | 10.074 | `5fa5bd7f8cf4be4e560b1e0a77652125c8a6655e9bef2c000bc6dcb47c0811c1` |
| depth-137-a | 13.021 | 14.135 | `0b7fb7d415b97a96e8277b8c95f5080a0f888d36f7dccd1d2ded073b216e82a1` |
| depth-137-b | 13.006 | 14.128 | `7a229567a6ebed471342234acbc7dd317f4ab8b5ec6c9ea274af763c8fe82bd4` |
| depth-137-invert-b | 13.001 | 14.125 | `6e5c051e56ea0e3853be90da42d69320876b8ac3e4912382e1712f272cddf8db` |

### Qualification decision

Defer Character MCP contour, pose and depth tool claims for this route.
Reference images influenced shape placement, stance and local brightness.
The controlled geometry changes did not survive the full acceptance
sequence. Contour and pose failed at the first seed, so only depth
advanced to the second seed.

The live schema again listed no choices for either `ControlNetLoader` or
`ModelPatchLoader`. The [dedicated recipe inventory](#exact-dedicated-recipe-blockers)
records exact missing selections by family. Z-Image Turbo Union would cover
all three prepared-map cases after its patch, base, text encoder and VAE
resolve. The listed SD3.5 Canny/Depth, FLUX.1 Canny/Depth and Qwen InstantX
Union recipes also need their recipe-specific weights. Keep optional
map extraction separate from testing generation with prepared maps. Obtain
operator approval before production use.

## Dedicated Z-Image Turbo Union route

A disposable job server can expose `workflow_id: "structure_control"` on
`comfy_generate` with `--enable-structure-control`, `--edit-root`, and a loopback
`--comfy-url`. The caller supplies one prepared map and a UTF-8 prompt.
For example, the `control` object has `kind: "pose"`, `path: "pose.png"`,
`sha256` set to the lowercase SHA-256 of the PNG bytes, and optional
`strength` (greater than 0 through 2, default 1).

| Kind | Prepared 8-bit PNG |
| --- | --- |
| `pose` | RGB OpenPose-style skeleton |
| `depth` | L-mode grayscale, with the caller supplying the desired polarity |
| `contour` | L-mode binary contour, white edges on black |

Use an opaque single frame from 256 to 1024 pixels on each side, in multiples
of 16. The output uses the map dimensions. The tool preserves the uploaded bytes
and performs no map extraction, rescaling, inversion, or stacking. The Union
apply node consumes the map through its `image` socket. It exposes no control
type selector, so the declared kind is validated at admission and retained in
the receipt. Seed defaults to 0 and accepts unsigned 64-bit values. Steps default
to the archived 9 and accept 1 through 12.

The normalized graph is `z_image_turbo_union_v1` in
[`z_image_structure.py`](../../z_image_structure.py). The archived source files
and exact encoded SHA-256 pins are listed below.

| Preserved source | SHA-256 |
| --- | --- |
| Pose to Image (Z-Image-Turbo).json | `2f25fa1e633e754622299208d6124bb056a6852feb63024dddb0b10d07c0cead` |
| Depth to Image (Z-Image-Turbo).json | `d89850cbf3389c8ed0d004c13bd8b995422143442c50c79222937d7022197763` |
| Canny to Image (Z-Image-Turbo).json | `5dbfc16b37f1347950703ccb9b5f9c24c9e6feab65806de118e282d9d9680eb5` |

The recipe retains the archived Lumina2 encoder, AuraFlow shift 3,
`res_multistep`/simple sampler, CFG 1, denoise 1 and zeroed negative conditioning.
It uses the registered `ZImageFunControlnet` class with explicit full-span
conditioning and replaces the source image preparation branches with one
`LoadImage` and an exact-size batch-one latent. Template SHA-256 over canonical
JSON is `4853de6d5b5746993527a682da41a9adab54f164d99442ce42d0eb393d70e074`.

Preflight checks queue availability, registered node schemas and links, and
the four exact model selectors before uploading. The server persists the
caller UUID, registered backend, input pin, exact rendered graph and graph
digest before submitting the prompt with its own persisted prompt UUID.
Poll `comfy_generate` with `action: "status"` and the same submission key.
Graph-matched history and one exact-size output from `PreviewImage` are
required before a completed response returns `raw.png` and the pinned
`job.json`. A lost submit response can recover from history after restart.
The shared job-root lock serializes Character MCP admissions for that root.
The queue check cannot reserve the backend against clients with other roots.

The final read-only check on port 8188 resolved all four exact selectors and
passed the registered socket and link checks for all three rendered graphs.
ComfyUI reported version 0.47.0 and an Intel Arc Pro B70 XPU. Port 8876 was
occupied, so disposable Streamable HTTP fixtures used ephemeral TCP ports.
The disposable runtime results are recorded below.

### Reproduce the offline validation

From the repository root in the existing SEP-2640 environment:

```bash
VENV=/home/penica/.local/share/character-mcp/venv-sep2640
"$VENV/bin/ruff" check .
"$VENV/bin/python" -m unittest discover -s tests -p test_z_image_structure.py -v
"$VENV/bin/python" -m unittest discover -s tests -v
git diff --check
git diff --cached --check
```

The following command prints the exact rendered API graph for a synthetic
fixture and, with `CHECK_COMFY_SCHEMA=1`, checks live selectors and node
schemas using GET requests.

```bash
"$VENV/bin/python" - <<'PY'
import json
import os

from comfy_generation import ComfyHTTP
from flux_text_to_image import resolve_dependencies
from z_image_structure import render_graph

settings = {
    "workflow_id": "structure_control",
    "control": {"kind": "pose", "strength": 1.0},
    "prompt": "A wooden mannequin with raised arms against a plain backdrop",
    "seed": 42,
    "steps": 9,
}
graph = render_graph(settings, "fixture.png", [512, 512])
print(json.dumps(graph, indent=2))
if os.getenv("CHECK_COMFY_SCHEMA") == "1":
    print(resolve_dependencies(ComfyHTTP("http://127.0.0.1:8188"), graph, check_schema=True))
PY
```

### Disposable public MCP qualification

Six serial submissions used ComfyUI 0.47.0 on Intel Arc Pro B70 and the
four verified local Z-Image Turbo Union files approved by the owner.
Each pair held the prompt, seed
42, nine steps, 512 × 512 dimensions and strength 1 fixed. The same-key
retry recovered each exact completed result. A fresh MCP connection
verified each retained graph against ComfyUI history and reopened its
input and output pins.

| Control | A output SHA-256 | B output SHA-256 | Visual finding |
| --- | --- | --- | --- |
| Contour | `ce441b11067b4c6e7bcf77312f2e79ecbb55bb357128e8f49705cf2b24e0f5c2` | `e57131a4ba0d4dd8b13044783ea14bc010373ef0a88f731b2840b57ffa217b29` | The circle and square exchanged sides with the maps. |
| Pose | `122f558f7a3c4946d13959ffb8052f14c7d5194e1544eccf392b4fe53c49c7e5` | `77e8dc8c22eddcff7641d7d0fef5c757c8cda449663a99b8cd9ae390b01ca6e8` | The raised arm switched sides with the maps. |
| Depth | `d7846ac69d225b66dcb84710f934fb3ecfd5913856044a4815cf130c33148560` | `20caa68fbf8d2a8976181463872dc11361c9e1d147c49eb29501c2ec23202e18` | The overlap shading responded to the input. Both outputs retained extra interior edges, so exact occlusion remains unqualified. |

The initial RGB contour fixture was rejected before submission. Changing
the synthetic fixture to the required grayscale format preserved its
binary samples. Pose uses RGB. Depth uses grayscale. These tests qualify
the execution path and show bounded evidence of conditioning. Review
geometry and occlusion on each candidate before a protected edit.
