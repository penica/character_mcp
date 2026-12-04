# ComfyUI Phase 1 runtime qualification

[Issue #129](https://github.com/penica/character_mcp/issues/129)

The synthetic runtime qualification used an isolated Character MCP
Streamable HTTP validation run at build
`1cb49d1c9326118a716b9dac5f08b887d4301089`, contract 1.0, with its own job
and synthetic project roots. All submissions went through the existing
loopback gateway on port 8188. The gateway reported ComfyUI 0.47.0
(`a277b5bf213e8a44fa34817b7770b54f86ef4cea`), Python 3.14.4, PyTorch
2.15.0+xpu and Intel Arc Pro B70 `xpu:0` with 33,557,450,752 bytes of
reported VRAM. Free disk and an empty pending/running queue were checked
before every submission. The qualification used one serial lane.

## A · Generation recipes and readiness

A fresh SDK session discovered the bootstrap, created a disposable run
and discovered all nine recipes. A read-only discovery call on the
canonical production connection reported the same nine recipes on
`b92cfb87be075121ae825033287b515da80aefe3`, contract 1.0.
Each recipe completed on the disposable connection. A separate SDK
session recovered all nine prompt IDs through `comfy_generate` status and
reopened their output bytes against the exact SHA-256 using `inspect_file`.
The verification harness compared history graphs and reopened submitted
input pins at the gateway. The synthetic FLUX and Qwen smoke recipes
used four steps, seed 42, and images up to 512 × 512. They establish
execution at the observed settings. Backend execution times were 0.041 s
for solid color, 1.100 s for upscale, 44.079 s for text-to-image, 2.446 s
for image-to-image, 8.202 s for multi-reference, 42.927 s for Qwen reference,
7.313 s for masked inpaint, 8.363 s for reference inpaint and 52.175 s for
the first contour run.

The operator stages the build-bound readiness JSON under
`fixtures/phase129` in the disposable job. An independent client can use
the staged path and SHA-256 with the existing `inspect_file` tool. The
report records configuration, observed installation, verification and
production qualification separately. Observed installation follows a
completed matching execution. A missing observation yields an unknown
installation state. Production qualification is unassessed.

The opt-in discovery guide links the full report and summarizes the recorded
recipe receipts. The active backend remains unchecked even when the recorded
build matches. [Pinned readiness discovery](../mcp-guides/get_context.md#pinned-generation-readiness)

## B · Structure

The bundled `structure_control` used the existing synthetic A/B maps,
seed 42, 512 × 512, nine steps and strength 1. The positive prompt
stayed fixed per pair. Contour IoU at luma 96 was 0.9472 for the intended
A order and 0.9469 for B. Reversing the expected order dropped those
scores to 0.7771 and 0.7819. The pose wrist regions at luma 100 switched
from image-left high (562 pixels) and image-right low (589) to
image-right high (1,354) and image-left low (1,487). Opposite wrist
regions had zero foreground samples in both frames.

Depth A favored the intended circle arc at the overlap, with mean edge
responses 50.59 versus 1.80 at the square seam. Depth B retained both
strong seams (244.36 at the circle arc and 242.60 at the square seam).
The depth maps affected the image, but this pair did not qualify reliable
occlusion ordering. Absolute distances and foreground geometry recovered
from the output remain unassessed.

The public tool rejects strength zero at input validation. The separate
gateway trials preserve the same recipe pins and sampling parameters and
modify the reviewed bundled graph locally. No control routes the base
model directly into the sampling shift. For alignment, shift the map 48
pixels right without changing the canvas. For polarity, invert the
grayscale contour and depth maps, including the background. Pose stays
RGB and uses the paired arm-side switch.

The zero-strength and no-control outputs were identical after RGB
decoding for all three prompts. The active A outputs differed from
no control by 114.28, 32.89 and 84.95 mean RGB levels for contour,
pose and depth respectively. The 48-pixel contour map shift moved
the measured foreground box 48–49 pixels right, and the shifted-frame
IoU was 0.9580 versus 0.4919 at the original frame. For pose the shifted
wrist boxes caught 1,032 high-left and 996 low-right pixels, compared
with 426 and 413 at the original boxes. For shifted depth the circle
arc response rose from 2.90 at the original frame to 17.01 at the
shifted frame. Inverting contour polarity preserved the shape order
but reduced IoU to 0.8867. Inverting depth raised the circle-arc response
from 50.59 to 135.89 and brought the two exposed-region means to within
0.59 levels of each other. It did not reverse the occlusion edge.

## C · SAM3.1 and BiRefNet

The synthetic mug contains an antialiased edge, a narrow tube, a handle
hole and a separate green distractor. The ground-truth alpha used to
composite that fixture provides independent expected values. SAM used a
text prompt, threshold 0.5 and two refinement iterations. BiRefNet used
single-image foreground removal.

| Model | Binary IoU at 128 | Alpha MAE / 255 | Partial-edge alpha MAE / 255 | Narrow tube mean / 255 |
| --- | ---: | ---: | ---: | ---: |
| SAM3.1 multiplex FP16 | 0.9832 | 1.1065 | 43.0207 | 188.84 |
| BiRefNet | 0.9963 | 0.4175 | 9.5569 | 254.00 |
| Oracle | 1.0000 | 0 | 0 | 253.80 |

Both excluded the distractor in the measured region. In this fixture SAM
underselected the thin tube and had higher antialiased edge error.
The external masks were reopened and pinned as selections. A manual
tube addition and hole subtraction produced editable derivatives.
A separate MCP `build_edit_mask` call supplied permission and a hard
exclusion. The corrected selections were intersected with permission
and clipped against the exclusion before being used as opacity in
`protected_edit` previews. Both previews returned review IDs and the
harness verified no bounded opacity outside the hand-built permission
or within exclusions. Corrected IoU was 0.9864 for SAM and 0.9960 for BiRefNet.
The trial ended at preview.

## D · Qwen Edit 2511 multiple-angle

The official Qwen base, fal multiple-angle and lightx2v Lightning
repositories declare Apache-2.0. The installed base matched the
Comfy-Org FP8 mixed-precision distribution. The installed fal camera
LoRA and lightx2v four-step BF16 adapter matched the exact LFS SHA-256
values at the linked revisions. The lightx2v publisher also lists
4-step FP32, 8-step BF16 and FP32, and merged FP8 variants. Those
variants and the original Qwen BF16 distribution did not run in this
trial. Using the separate Lightning adapter on a pre-distilled merged
weight would change the tested stack. [Qwen model card](https://huggingface.co/Qwen/Qwen-Image-Edit-2511/tree/6f3ccc0b56e431dc6a0c2b2039706d7d26f22cb9) [Comfy-Org FP8 distribution](https://huggingface.co/Comfy-Org/Qwen-Image-Edit/tree/f68ace85e60b4a02a323e394253731947657b7d2) [fal model card](https://huggingface.co/fal/Qwen-Image-Edit-2511-Multiple-Angles-LoRA/tree/e3066224ab74263f4a5b6179cd1a3b0a15577e44) [lightx2v model card](https://huggingface.co/lightx2v/Qwen-Image-Edit-2511-Lightning/tree/107d238d68b8387e32843d0b4a2e24ceb0d3ad86)

The graph applied Lightning then the angle LoRA, both at strength 1,
with AuraFlow shift 3, Euler/simple, four steps, CFG 1, seed 42,
512 × 512 and native Qwen Edit Plus reference conditioning. Only the
azimuth instruction varied. Elevation was eye level and distance was
medium shot. The reference has differently colored panels, an off-center
red square and a cream circle, and a raised magenta tab. All eight
requests completed and their byte hashes differed. The smallest
pairwise RGB MAE was 17.17 / 255, and the smallest pairwise MAE after
horizontally flipping one member was 15.91 / 255. No pair was
pixel-identical or an exact horizontal reflection. The first graph
spent 99.525 s in backend execution. The next seven spent 7.329–7.372 s
each. The first graph's sampled device-memory maximum was 31,799 MiB.

| Requested azimuth | Visual evidence |
| --- | --- |
| Front | Both front marks retain their ordering. The result closely matches the supplied view including the visible blue side and roof. |
| Front-right quarter | More of the blue panel is visible and both front marks remain on the teal face. |
| Right side | Blue panel dominates, with slight teal leakage, altered scale and a narrow visible roof. |
| Back-right quarter | The blue panel and teal panel switch sides in frame. A red front marker reappears on the teal face and the tab changes apparent placement. Rear geometry is uncertain. |
| Back | The image shows a dark underside and retains the red marker on a side panel. The requested eye-level back view is unqualified. |
| Back-left quarter | A new door, red roof and altered overall silhouette appear. Identity and orientation are unqualified. |
| Left side | A new green wall with a door appears beside the marked front. The requested side-only geometry is unqualified. |
| Front-left quarter | The marked front stays recognizable and a teal side appears on the left. The tab remains visible. |

Pixel checks can detect a duplicate or exact horizontal reflection.
They cannot establish 3D consistency. The texture and geometry of
previously unseen faces cannot be inferred from this single reference.
The visible roof and underside also make exact camera elevation
unqualified. Keep these outputs as proposals for review. No release
or production readiness follows from the sample.

## Reproduce and recover

Use the installed Character MCP environment. Point a disposable
validation server at the gateway with the recipe switches in the [generation
guide](../mcp-guides/comfy_generate.md#disposable-generation-validation).
Set its storage root to `$PHASE1_EVIDENCE/validation`. The scripts accept
`PHASE1_EVIDENCE`, `PHASE1_BOOTSTRAP`, and, for local staged gateway
inputs, `PHASE1_GATEWAY_INPUT`. Confirm sole use of the GPU lane.
Optional Intel device sampling uses
`xpu-smi dump --device 0 --metrics memory.used --interval 1 --number 1800`
with its stdout captured as `gpu.csv` in the evidence directory. The
collector interprets that instrument's time-of-day as UTC for this host.

Run these in sequence from the checkout using the existing Python.

```bash
python scripts/phase1-qualification/run.py
python scripts/phase1-qualification/extra.py masks
python scripts/phase1-qualification/extra.py angles
python scripts/phase1-qualification/extra.py structure
python scripts/phase1-qualification/collect.py
python scripts/phase1-qualification/measure.py
python scripts/phase1-qualification/verify.py
```

The runner writes each intent before POST and recovers with its original
UUID. A raw graph with an existing intent is reopened from history and
never POSTed again by the script. If history stays unavailable, inspect
the gateway and retain the original intent. To retry a confirmed failed
experiment, retain its evidence and choose a new case or run namespace
explicitly. A nonempty or unknown queue stops new submissions. Leave
other gateway work intact.

History timestamps measure backend execution, while observer time
includes polling and transfer. Intel device samples report only the
largest sample in that execution window. True allocator peaks and
controlled cold/warm measurements were unavailable. Early recipes ran
before live device sampling began. No model was evicted to obtain a
cold benchmark.

## Evidence and verification

[Qualification index](comfyui-phase1-evidence/qualification.json) records
all model SHA-256 values and file sizes, source and output pins,
executed-graph digests, statuses, backend and observer timings, sampled
memory, and measured comparisons. The full local evidence archive retains
the executed graphs, exact sample PNGs, tool calls, raw backend history,
preflight snapshots, failed strength-validation calls and the initial
mask-preview replay conflict. The handoff verifier now reuses the saved
permission paths. A fresh client repeated the verification against the
same run after restarting only the disposable Character MCP server.
The gateway queue was empty after the final trial.

[Structure comparison](comfyui-phase1-evidence/structure-contact.png) ·
[Mask selections](comfyui-phase1-evidence/mask-contact.png) ·
[Qwen views](comfyui-phase1-evidence/angle-contact.png)

Repository verification used the existing development environment. The
baseline suite ran 343 tests with one skip. The four focused qualification
tests and Ruff passed.
