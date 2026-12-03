# Portable validation graphs

These files contain ComfyUI API prompt objects. Use their node IDs and
`inputs` fields to bind a copy of the graph. The packaged templates use
empty placeholders for inputs supplied at execution.

## Z-Image Turbo Union and fiqqf

[`z_image_turbo_union_v1.json`](z_image_turbo_union_v1.json) is the
server-owned template for `comfy_generate` with
`workflow_id: "structure_control"`. Its canonical SHA-256 is
`4853de6d5b5746993527a682da41a9adab54f164d99442ce42d0eb393d70e074`.
A job endpoint needs `--edit-root`, `--comfy-url` and
`--enable-structure-control`. Use the [MCP submit and recovery example](../docs/mcp-guides/comfy_generate.md#z-image-turbo-union-structure-control)
with pinned, job-relative PNGs.

| Preview suffix | Prepared input or operation |
| --- | --- |
| `fiqqf_00001` / `fiqqf_00002` | Contour A / B, `control.kind: "contour"` |
| `fiqqf_00003` / `fiqqf_00004` | Posture A / B, `control.kind: "pose"` |
| `fiqqf_00005` / `fiqqf_00006` | Depth A / B, `control.kind: "depth"` |
| `fiqqf_00007` | Native Qwen outpaint. Follow the [canvas outpaint guide](../docs/mcp-guides/canvas_geometry.md#outpaint-an-added-border) from `canvas_geometry` preparation through the regional generation handoff and protected apply. |

The [paired qualification](../docs/handoffs/structure-conditioning-readiness.md#disposable-public-mcp-qualification)
records the output pins and observations for frames 1–6. The owner-approved
local evidence manifest `qualification/issue-87-posture-recipes/SHA256.json`
pins the `fiqqf-preview-series/` files and the paired pose control maps,
outputs and receipts in `z-image-paired-pose/`. The Qwen preview has encoded
SHA-256 `76d8037ec0b51c1d48f5737ba7e00ce181b3a0670e0d446ac331978b2c2a9b45`.
Review geometry for each candidate. The paired pose run demonstrates a
raised-arm swap, and the depth pair retains extra interior edges. To
recreate the maps, follow the [synthetic drawing instructions](../docs/handoffs/structure-conditioning-readiness.md#recreate-the-controls),
using single-channel grayscale PNGs for contour and depth.

For operator use with the ComfyUI API, upload the prepared PNG to the
ComfyUI input store and use the returned input name in `map.inputs.image`.
Set the prompt in `positive.inputs.text` and the strength in
`control.inputs.strength` (default 1). Set `latent.inputs.width` and
`latent.inputs.height` to the map dimensions. Set `sample.inputs.seed`
and `sample.inputs.steps` for sampling. The paired run used
512 × 512, seed 42 and nine steps. The model selector values are in
`unet`, `clip`, `vae` and `patch`. With those selectors and node classes
available, the bound graph goes in the `prompt` field of the ComfyUI
`POST /prompt` request. The output node is `preview`. Use the Character
MCP route when you need job records and recoverable receipts.

## Experimental FLUX.2 reference-latent comparison and lcmbe

[`flux2_klein_9b_reference_latent_comparison_v1.json`](flux2_klein_9b_reference_latent_comparison_v1.json)
preserves the reference-conditioned variant of the [offline FLUX.2 study](../docs/handoffs/structure-conditioning-readiness.md#disposable-synthetic-qualification).
The pinned snapshots in `flux-reference-controls/` match the preserved
experiment histories and the repository's `structure_reference.py` graph
helper. For example, the pinned source `pose-42-a.graph.json` has encoded
SHA-256 `bfce67f35b2469ea17bc5de95a4b7f918b08215ca8fad9f736534b40507e4803`.
All nine reference trials use the same graph with different map, prompt or
seed values. The saved `lcmbe_00001–00003` previews are contour,
`00004–00006` pose, and `00007–00009` depth. Each trio is ordered text
baseline, reference A, reference B. The [execution record](../docs/handoffs/structure-conditioning-readiness.md#execution-record)
and the local manifest pin those outputs.

For an operator comparison, upload one 512 × 512 RGB map and bind
`load_reference_map.inputs.image` to its ComfyUI input name.
Set `encode_prompt.inputs.text` and `seed_noise.inputs.noise_seed`.
Leave both the empty canvas and scheduler at 512 × 512 with 12 Euler
steps and CFG 5. Use the same API prompt wrapper as above. The output
node is `preview_candidate`. For a matched text-only baseline, use
`structure_reference.py` with a ComfyUI `object_info` JSON file and the
same `--prompt` and `--seed`, omitting `--reference`.

This comparison uses an encoded reference image on both conditioning
branches. Contour and pose missed the requested swaps and depth failed
the second-seed repeat. For an existing FLUX MCP workflow with recoverable
receipts, use [`multi_reference_generate`](../docs/mcp-guides/comfy_generate.md#flux2-klein-image-workflows)
with two pinned inputs, one target and one appearance. It exposes
image-reference conditioning with its own versioned graph and recipe.
