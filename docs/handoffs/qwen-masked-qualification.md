# Qwen Image 2.1 masked edit qualification

Five disposable previews on ComfyUI 0.47.0 with Intel Arc Pro B70 XPU
demonstrated sampler-masked denoising and separately controllable visual
reference conditioning at 256 × 256. The [isolated graph builder](../../qwen_masked_graph.py)
produces the exact graphs recorded in backend history for all five runs.

## Graph and coordinates

- The target supplies the source pixels for `VAEEncode` and image slot 1 of
  `TextEncodeQwenImage21`. Slot 2 supplies a separate visual reference.
  `resolution=0` keeps each input's dimensions when both edges are multiples
  of 32. The installed encoder VAE-encodes each image and adds the ordered
  `reference_latents` to both conditioning branches. The Qwen model maps them
  to `ref_latents` and splices them into its input sequence. The sampler uses
  both conditioning sockets. CFG 1.0 uses the positive prediction only.
- The generation mask is a separate binary grayscale PNG at the target's
  working size. `LoadImage` provides RGB and `ImageToMask` reads red. White
  becomes 1 for denoising and black becomes 0 for retaining the source
  latent. The fixture used identity placement, zero expansion and zero
  feathering. It used opaque RGB images.
- `SetLatentNoiseMask` writes `noise_mask` on the encoded source latent.
  `common_ksampler` forwards it as the denoise mask. Core mask preparation
  bilinearly downsamples the 256 × 256 raster to the model's 16 × 16 latent
  grid. `KSamplerX0Inpaint` gates the denoiser input and restores the
  source in the protected part of the predicted latent at each step.
  `VAEDecode` feeds the temporary raw PNG directly to `PreviewImage`.
- Model selectors were `qwen_image_2.1_int8_convrot.safetensors`,
  `qwen3vl_8b_w4a8.safetensors`, and `qwen_image_2.1_vae_bf16.safetensors`.
  CPU prefix caching, seed 8787, 16 Euler steps, simple scheduling, CFG 1 and
  denoise 1 were fixed for the controls.

The graph adapts the existing `qwen_reference` recipe from Daisy's head
integration execution. The sampler-mask path also appears in Daisy's archived
InstantX API graph. Installed source was inspected in `comfy_extras/nodes_qwen.py`,
`comfy_extras/nodes_mask.py`, `nodes.py`, `comfy/sample.py`,
`comfy/samplers.py`, `comfy/sampler_helpers.py`, `comfy/utils.py`,
`comfy/model_base.py`, and `comfy/ldm/qwen_image21/model.py` at revision
`4ff9e8438fef74e5953a852e9ce22b738f0c837a`. The archived InstantX graph still
requires the absent `qwen_image_fp8_e4m3fn.safetensors` and
`Qwen-Image-InstantX-ControlNet-Inpainting.safetensors`. The archived FLUX Fill
inpaint graph still requires its Fill UNet, CLIP-L, T5XXL and AE weights.
Qwen Edit 2511 and its Edit Plus encoder resolved as an installed fallback.
Qwen 2.1 completed the controls without that fallback.

## Controls and readback

The target contained two light-gray rectangles on a dark-gray field. The prompt
asked to recolor both rectangles using the exact solid color shown in the second
image. Cyan and orange swatches were separate RGB PNGs. The left mask touched
the canvas edge and had a 32 × 32 hole. Each control ran serially after an idle
queue check. Measurements use lossless decoded PNGs and compare RGB with the
all-black-mask output. A pixel counts as changed in the table if at least one
channel differs by more than 10 on the 0–255 scale.

| Generation mask | Swatch | Changed inside | Changed outside | Mean RGB in left / right interior |
| --- | --- | ---: | ---: | --- |
| All black | Cyan | 0 | 0 | (138, 138, 138) / (138, 138, 138) |
| Left with hole | Cyan | 13,312 / 13,312 | 3,016 | (52, 175, 186) / (138, 138, 138) |
| Right | Cyan | 14,336 / 14,336 | 2,519 | (138, 138, 138) / (2, 197, 219) |
| Left with hole | Orange | 13,312 / 13,312 | 3,861 | (199, 117, 26) / (138, 138, 138) |
| All white | Cyan | 29,166 / 65,536 | 0 | (0, 199, 218) / (0, 199, 218) |

Interior means erode the rectangle regions by 8 px and exclude the hole with
the same margin. The all-black control differed from the original target by
0.85 mean absolute RGB levels. None of the three regional runs crossed the
10-level threshold in protected pixels at least 16 px from an editable pixel.
In the center 24 × 24 of the hole, the cyan and orange left-mask runs differed
from the black-mask control by mean absolute RGB levels of 13.81 and 17.50.
The reference swap moved the left interior's mean absolute distance to the
cyan swatch from 38.80 to 160.10 and to orange from 144.53 to 23.23.

The evidence qualifies latent-level masking and visual conditioning on this
fixture. The VAE reconstruction and boundary effects require the existing
protected composite for exact RGB and alpha preservation. Integration should
pin the generation mask, native permission, hard exclusions and inward blend
weights independently and retain the working and inverse transforms. Public
generation integration and fresh-client acceptance remain open under
[issue #87](https://github.com/penica/character_mcp/issues/87).
