# Issue #87 FLUX.2 image recipes

The isolated recipe module exports `build_img2img_graph` and
`build_multi_reference_graph`. Both render server-owned ComfyUI API
templates and return a graph with save node `9`. The caller supplies a
server-generated output basename and server-staged PNG upload basenames.
The staging layer owns file authorization, PNG validation, hash checks,
upload naming and upload lifecycle. Each build reloads the template so
per-job changes stay local to the returned graph.

## Contracts

- **Image-to-image** takes one RGB source PNG, prompt, denoise, width,
  height, steps and seed. Defaults are 512 × 512, denoise 0.5, 12 steps and
  seed 0. Each edge must be a multiple of 16 in 256–1024. Lanczos scaling
  with cropping disabled resizes the source to the requested dimensions.
  A different requested aspect ratio stretches the source. Those same
  dimensions feed Flux2Scheduler. VAEEncode output feeds the sampler's
  starting latent. SplitSigmasDenoise output 1 feeds the sampler the low
  sigma tail of the schedule. The installed implementation retains
  `round(steps * denoise)` transitions. Denoise must be in (0, 1] and
  retain at least one transition. Nearby values can select the same tail.
- **Two references** takes a prompt and an ordered list with exactly one
  `target` and one `appearance`, each bound to a different PNG upload.
  The original graph scales the first image to a quarter megapixel and
  takes the canvas dimensions from it. The second image goes directly to
  its own VAEEncode. For this version, the staging layer must verify two
  512 × 512 RGB PNGs, as used in the Daisy run. Each reference latent is
  appended in list order to both CFG branches. The role names are
  **prompt semantics**. The graph has two ordered visual conditioning
  inputs with fixed wiring. Swapping the list swaps the uploaded images
  and the first/second role descriptions in the prompt.
- Both graphs use Euler, Flux2Scheduler, CFG 5, empty negative text and a
  single output. Steps are 1–20 and seed is an unsigned 64-bit integer.
  The rendered positive prompt is limited to 8192 UTF-8 bytes, including
  the two-reference role preamble. The signatures reject unsupported
  controls such as guidance and sampler overrides, masks, and multi-reference
  denoise. The reference entries reject extra fields such as crop and weight.

## Graph pins

| Graph | File SHA-256 | Canonical graph SHA-256 |
| --- | --- | --- |
| `flux2_klein_9b_img2img_v1` | `0f5ef7236740e4289441ab737e9615c8256c553aa3fd468703722b31002355a7` | `9fa6d4e5099d9374cf7da50274f260636e244ecd0bf91af1442f47d7a9643043` |
| `flux2_klein_9b_multi_reference_v1` | `7cc892df6d3b5f3927f1718afdd131daa1142feb865f1644eeff9552540175dc` | `37d1d058483fcee3a19273cfa5094ae0ffc929cdb7d45a0e9ae82e40e32fbe3d` |

Image-to-image derives from the integrated `flux2_klein_9b_v1.json` template
(file SHA-256 `6a36a52fdd0f74cb1817cfd8439fc8df1cc741591ef2ecfa21478336252498ff`).
It replaces the empty latent with LoadImage → ImageScale → VAEEncode and
inserts the sigma split between Flux2Scheduler and SamplerCustomAdvanced.

Daisy READINESS-01 retained `reference-edit.api.json` and
`reference-edit.json` in the local ComfyUI output evidence directory
`Daisy_READINESS_01_20261201T132602Z`. The graph bytes matched the run
record SHA-256
`ab2d9ab761d61654c61e211eb60c6d27117d5098a0bd3c03bcc3de9a1a1a6042`.
The record reports success in 61.721 server seconds and the retained
output matched its SHA-256
`923ab99b4e16ce803e5031c580f2d935dfaee31250911f59b4046a396c73cc33`.
All 23 nodes match the archived graph in class, input fields and edges.
The template strips export metadata and substitutes only the save prefix,
upload basenames, prompt and seed. The builder also exposes the existing
scheduler step input.

The loopback ComfyUI 0.47.0 Intel Arc Pro B70 backend was queried via GET
`/system_stats` and `/object_info`. Both templates passed checks for node
classes, required fields, linked port types, scalar bounds and enumerated
selectors. LoadImage filenames are per-job bindings verified at staging.
Exact model selections resolved:

- `UNETLoader.unet_name` → `flux-2-klein-base-9b-fp8.safetensors`
- `CLIPLoader.clip_name` → `qwen_3_8b_fp8mixed.safetensors` with type `flux2`
- `VAELoader.vae_name` → `full_encoder_small_decoder.safetensors`

The installed `SplitSigmasDenoise` source confirms output 1 returns the low
sigma tail. The installed `ReferenceLatent` source confirms each node
appends one latent to the conditioning list.

## Verification and integration

In the existing `venv-sep2640`, run:

```bash
venv=~/.local/share/character-mcp/venv-sep2640/bin
"$venv/python" -m unittest discover -s tests -p test_flux_image_recipes.py -v
"$venv/python" -m unittest discover -s tests -v
"$venv/ruff" check .
git diff --check
git diff --cached --check
```

The focused suite passed all six tests. The full suite ran 287 tests
with one skip. Ruff and both Git whitespace checks passed.

The six focused tests cover source-to-sampler flow, denoise-to-sampler
flow, shared geometry, output plumbing, both reference chains, order
reversal, independent image replacement, and invalid roles, counts,
uploads and controls. The coordinator still needs to wire the recipes
into the generation lifecycle and expose typed discovery and contracts.
Reuse existing job-scoped staging, upload and status recovery. Store the
ordered roles and source pins along with normalized settings, template and
rendered graph pins, backend identity and raw PNG evidence. Verify output
geometry and the graph reported by ComfyUI.

Live candidate qualification remains pending. After the current queue
qualifications, exercise synthetic image-to-image with fixed seed and
settings and two denoise values that retain different numbers of steps.
For the reference recipe, hold one image fixed while replacing the other,
then reverse both slots and role descriptions. Check runtime, output size
and whether each change affects the intended result. The historical run
confirms execution of one ordering. No new ComfyUI jobs or uploads were
submitted in this checkout. Role adherence, bounded variations and fresh
MCP client acceptance are open.
