# ComfyUI Phase 1 coordinator handover

Development candidate. Track current acceptance and deployment under [#129](https://github.com/penica/character_mcp/issues/129). The phase uses synthetic assets. The documented qualification does not approve any Daisy geometry, candidate or release.

## Implementation and runtime

The runtime lane executed all nine configured recipes using a disposable Character MCP connection to the active ComfyUI GPU gateway. It recovered their exact receipt and PNG pins from a fresh connection after restarting the disposable server. See the [runtime report](comfyui-phase1-runtime.md) and [machine-readable qualification index](comfyui-phase1-evidence/qualification.json) for model SHA-256 values, sizes, executed graph digests, node selectors, dimensions, device evidence, measured elapsed time, memory sampling and limitations. Controlled cold timings, true allocator peaks and exact per-op dtype are unmeasured where the index says unavailable. Native XPU execution does not imply every operator ran on XPU.

| Qualified recipe | Current evidence |
| --- | --- |
| `solid_color` | Synthetic connectivity fixture |
| `text_to_image`, `image_to_image`, `multi_reference_generate` | FLUX.2 Klein execution and pinned outputs at tested sizes and settings |
| `qwen_reference`, `masked_inpaint`, `reference_inpaint` | Qwen Image 2.1 execution, receipt recovery and protected-path evidence |
| `structure_control` | Z-Image contour and pose adherence on the tested paired fixtures; depth runs completed with unresolved occlusion disagreement |
| `upscale_detail` | Pinned fixed 4× Real-ESRGAN lossless PNG output |

Existing SAM3.1 and BiRefNet returned proposed masks. Review and edited permission remain required. Qwen Edit 2511 with the multiple-angle and Lightning LoRAs ran eight requested orientations; the synthetic outputs showed rear and side geometry/elevation drift. Do not expose it as a reliable eight-view production recipe.

### Existing custom nodes

Phase 0 observed ten directories on the active custom-node search path. The current qualification used ComfyUI's existing node registrations. Directory presence does not establish that a node was used by a particular recipe.

| Directory | Observed revision |
| --- | --- |
| `ComfyUI-Civitai-Browser` | `e6616525f1ea2f37b9d498ba7da87dd4df7e5114` |
| `ComfyUI-Gallery` | `74639e68846f64c9f561f3a7745529de76376a97` |
| `ComfyUI-Lora-Manager` | `5f20f3430887462c1c473522c9ee3b3a423fb9d2` |
| `ComfyUI_IPAdapter_plus` | `a0f451a5113cf9becb0847b92884cb10cbdec0ef` |
| `Folder-Image-Picker` | `7562165b28c7f1a5a70f5f75ee998f0ed657a1bb` |
| `comfy-image-studio` | `unversioned` |
| `comfyui-krea2-ostris-edit` | `7756566160c4a1b24bb1bd9f0ff3ced1a83d7547` |
| `comfyui-llm-prompt-enhancer` | `176ccd9f8b27f09f302ddaabedbaf1bb491bb65e` |
| `comfyui-server-downloader` | `71a0aa7b4cab0d19bb4dff6ef054e1e650b70811` |
| `illustrious-source-seed` | `unversioned` |

### Exact model filenames in the qualification evidence

| Filename | Category | SHA-256 |
| --- | --- | --- |
| `Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors` | loras | `22226e8d05d354bb356627d428809f5afd7819399b077238a2b70a82883a904f` |
| `RealESRGAN_x4plus.safetensors` | upscale_models | `37f9a931c215f040aa6d50f711f2cb115f713c46df1d0d6469a8bd7bfe9a60bb` |
| `Z-Image-Turbo-Fun-Controlnet-Union.safetensors` | model_patches | `86c085c0d7853f12ce5183499934b54d08371c60f549c5a6b20615cd23989388` |
| `ae.safetensors` | vae | `afc8e28272cd15db3919bacdb6918ce9c1ed22e96cb12c4d5ed0fba823529e38` |
| `birefnet.safetensors` | background_removal | `9ab37426bf4de0567af6b5d21b16151357149139362e6e8992021b8ce356a154` |
| `flux-2-klein-base-9b-fp8.safetensors` | diffusion_models | `a9f5028c24a7a96f4f45beb883aad287d9bccc246227a6803edc898ddda42cf4` |
| `full_encoder_small_decoder.safetensors` | vae | `ea4273f02d1fafbf8e1d1c2cf6018ed8748652eb0bf34f2dd91171f16f15ab62` |
| `qwen-image-edit-2511-multiple-angles-lora.safetensors` | loras | `42426ded4e25fd22879d9e198b857556445ef4ca56e8da3246d0345155bb6765` |
| `qwen3vl_8b_w4a8.safetensors` | text_encoders | `7754425e55e7bea2bfde4dde59a4cc236cb44e5ee9c215ea66ef8d47012824eb` |
| `qwen_2.5_vl_7b_fp8_scaled.safetensors` | text_encoders | `cb5636d852a0ea6a9075ab1bef496c0db7aef13c02350571e388aea959c5c0b4` |
| `qwen_3_4b.safetensors` | text_encoders | `6c671498573ac2f7a5501502ccce8d2b08ea6ca2f661c458e708f36b36edfc5a` |
| `qwen_3_8b_fp8mixed.safetensors` | text_encoders | `abad16806e0cbabc54e0325d6565847443fe396d5f0be38bb3cd3fe75a1201d6` |
| `qwen_image_2.1_int8_convrot.safetensors` | unet | `cb74113cb03faecd79611b01fd7fd642f0aa60d6f0b95086abee214d75eaa57d` |
| `qwen_image_2.1_vae_bf16.safetensors` | vae | `bb21f7473051e1ac368515dd3f2e15cd44d7a11748ee8823e1ddca3e4876b7c9` |
| `qwen_image_edit_2511_fp8mixed.safetensors` | unet | `c9fdc158e46d3b61ef75f21ae866ca2fe808bf4a53643120d1c1e87c19280a4e` |
| `qwen_image_vae.safetensors` | vae | `a70580f0213e67967ee9c95f05bb400e8fb08307e017a924bf3441223e023d1f` |
| `sam3.1_multiplex_fp16.safetensors` | checkpoints | `9ba99c92703c2e8b4f47de2d34a539bb8e18923049e238b780d70dbe6368eb03` |
| `z_image_turbo_bf16.safetensors` | diffusion_models | `2407613050b809ffdff18a4ac99af83ea6b95443ecebdf80e064a79c825574a6` |

## Blender exchange boundary

The renderer and Character MCP remain independent. [Structural exchange v1](../mcp-guides/stage_structural_exchange.md) expects exact hashes on a standalone job root. The coordinator needs an authorized transfer to that root before using staging. The current implementation does not presume access to the Blender workspace or provide a cross-service file-transfer connector.

| Input | Accepted representation and preprocessing |
| --- | --- |
| Clay or beauty render | RGB/RGBA PNG, 8 or 16 bits per sample. Specify sRGB, linear-sRGB or embedded ICC, with straight alpha. 16-bit beauty is staged byte-exact. |
| Depth | Tightly packed little-endian float32 or float64 for camera-Z or ray distance in scene units. Relative depth accepts those arrays in [0,1] or gray8/16. Declare polarity and finite clipping endpoints for conditioning. |
| Camera/world normals | Packed signed XYZ float32/64 or opaque untagged RGB8. Declare the coordinate space in the role. Normals are encoded without implicit space conversion. |
| Object/material masks | Untagged gray8/16 ID map or packed little-endian uint32 with every observed ID declared. RGB24 conversion is categorical, with nearest-neighbor sampling if later resized. |
| Silhouette and regional selection | Exchange a coverage map as `alpha` (gray8/16 or unit float) or a categorical ID map. A rendering matte or segmentation is a proposed selection. Use native dimensions and a separately verified permission and exclusion mask for the protected edit. |
| Pose | World-space joint triples in `pose.v1` JSON. A prepared pose PNG with the registered recipe's expected drawing conventions is needed for Z-Image pose control. Direct JSON-to-pose rendering is outside v1. |

Every raster shares the declared canvas, at most 4,194,304 pixels. Specify top-left or bottom-left origin, world axes, scale, camera matrices and projection. The staged conditioning PNG is opaque and untagged for structural data, uses the same dimensions, and only flips bottom-left source rows. Source data stays byte-exact. EXR, Cryptomatte and RGB16 structural normals require an upstream export to a supported representation. The packet cap is 64 MiB with per-input limits documented in the guide.

## Independent coordinator acceptance

Run on the exact candidate SHA in a separate checkout with synthetic data.
Keep a record of the SHA, endpoints used, initialization responses,
`tools/list`, full `get_context`, guide responses, and returned file pins.
Use a fresh Streamable HTTP session for each endpoint and again after each
disposable restart. Reuse the original job root for recovery. Use the
[rollout preflight](comfyui-phase1-rollout.md#authorization-and-preflight)
for the storage reserve and GPU admission rules. The checks below use
retained runtime evidence and a simulated backend.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/ruff check .
.venv/bin/python -m unittest discover -s tests -v
```

1. **Project-bound readiness and review.** Start a synthetic project
   binding as shown in the [README](../../README.md#stage-files-from-a-configured-project).
   Set distinct synthetic project and job directories, use empty candidate,
   QC and revision lists, and save the config outside both. Copy the
   retained Phase 1A report into the disposable job at the exact
   [documented path](../mcp-guides/get_context.md#pinned-generation-readiness)
   and check its hash before starting. Use the server command from that
   guide with `--enable-geometry-review --server-version "$(git rev-parse HEAD)"`
   appended. On this local CLI instance `binding.environment` reports
   `production` by default, so validate the synthetic project and job IDs
   and the loopback address. Check that `tools/list` includes
   `compare_native_views` and `build_review_card`, and that the guide
   calls in `get_context` resolve. Follow
   `guide_calls.generation_readiness` and its exact `inspect_file` call.
   Expect nine historical verified recipes and no enabled generation in
   this invocation. Check the report SHA-256 independently. Remove the
   readiness pin on a disposable restart and confirm the readiness guide
   is no longer advertised.
2. **Standalone exchange.** Use the [standalone fixture and exact calls](../mcp-guides/stage_structural_exchange.md#validate-and-stage)
   on a separate free loopback port and root. Append
   `--enable-geometry-review --server-version "$(git rev-parse HEAD)"`.
   Confirm `stage_structural_exchange` is listed, follow its discovery
   guide call, and read the schema with `resources/read`. Validate and
   stage using the exact manifest SHA-256 and returned plan SHA-256.
   Repeat staging in a fresh session and compare the receipt pin.
   Independently hash each staged source and conditioning file using its
   packet-relative path. Retain the source manifest and packet receipt.
   Verify that startup rejects combining the structural flag with
   `--project-config`. Use a staged compatible beauty PNG or compatible
   derivative in the same standalone root for a native comparison and
   review card. Follow the [comparison guide](../mcp-guides/compare_native_views.md)
   and [review card guide](../mcp-guides/build_review_card.md) for accepted
   image modes, copyable requests, and output pins. Check view order, native
   dimensions, and the reported difference on a deliberately changed
   synthetic region. Generate a separate compatible QC fixture if the
   exchange member has a format the selected review tool cannot decode.
3. **Batch recovery with a fake backend.** Run the Streamable HTTP tests
   below. They start disposable servers and drive fake queue and history
   transitions. For an independent replay with that backend, use the
   [batch guide](../mcp-guides/generation_batch.md) and its exact request
   envelopes. The server requires `--edit-root`, `--comfy-url`,
   `--enable-generation-batches` and a versioned recipe flag such as
   `--enable-text-to-image`. Confirm the `generation_batch` guide and
   `request.action` choices from the live schema. Plan with a new UUID
   and record `plan_sha256` and source pins. Verify zero backend admissions
   before submit. Submit with the same UUID and plan pin. Disconnect the
   client, let an accepted fake prompt finish and confirm the next member
   starts. Pause, settle the active prompt, and verify pending work stays
   pending. Resume with the exact pin, restart only the disposable server,
   and verify recovery using the original attempt and prompt IDs.
   Reconcile a lost acknowledgement by exact queue/history match. Retry
   only a selected definitive failure with its current failed submission
   key. Export, independently hash the index, attempt receipts and output
   PNGs, and record the `state_ref` and `export_ref`.
4. **Record acceptance.** Attach the exact build, endpoint profiles,
   positive and negative checks, receipt pins and remaining gaps to #129.
   Keep the nine live recipe results tied to their [original runtime qualification](comfyui-phase1-runtime.md).
   A fake backend checks orchestration and recovery. Qualification of
   generation quality, artistic approval and release authorization remain
   separate decisions.

```bash
.venv/bin/python -m unittest discover -s tests -p test_generation_batch.py -v
.venv/bin/python -m unittest discover -s tests -p test_structural_exchange.py -v
.venv/bin/python -m unittest discover -s tests -p test_geometry_review.py -v
.venv/bin/python -m unittest discover -s tests -p test_discovery.py -v
```

### Transfer and downstream use

An operator or separately authorized ingest mechanism must place the exact
producer files and manifest under the standalone job, then rehash them
after transfer. Blender workspace paths and Asset MCP IDs are outside
the structural tool's input contract. A project-bound
`stage_project_inputs` call stages supported images into its own job and
cannot move a full structural packet into the standalone root. Returning
a result to a project-bound job also needs authorized transfer and new
job-relative references with verified hashes. The current tool implements
local validation and sealed staging. Cross-service ingest, automatic
project staging and promotion of a structural packet remain open.

A staged derivative can feed a registered recipe only when its representation
matches that recipe's input role. Use the [generation guide](../mcp-guides/comfy_generate.md)
and original submission UUID to recover the raw PNG and its receipt.
For project work, reopen verified bytes in the authorized project job,
use the existing [protected edit workflow](../mcp-guides/protected_edit.md),
then follow existing candidate/QC export and exact owner approval flows.
A structural mask or raw generation carries no edit permission.

## Readiness boundaries

| Capability | Current maturity |
| --- | --- |
| Reference-guided generation | Operational at qualified fixture settings. Model reference roles and actual adherence must be checked independently. |
| Masked regional editing | Operational with existing protected compositing and independent readback. Raw latent inpaint output is not the final protection guarantee. |
| Anatomical structure preservation | Deterministic masks, contour and landmark diagnostics are implemented. Synthetic conditioning results do not establish preservation of actual anatomy. |
| Consistent multi-angle generations | Missing qualification. The existing LoRA shows measurable drift. Deterministic eight-view review is implemented. |
| High-resolution lossless output | Lossless export and the installed enlargement path are available. Native high-resolution generation and visual quality beyond observed cases remain unqualified. |
| Protected-region preservation | Existing exact pixel-preservation workflow stays authoritative. Segmentation does not approve a permission mask. |
| Coordinated Blender GPU usage | Existing gateway reservation is outside this phase. This phase did not add or qualify combined Blender/ComfyUI GPU scheduling. |

The deferred estimator and model installations remain separate. Production rollout, use of Daisy benchmark references, new releases and changes to GPU scheduling require their respective authorization. Retain the previous build and binding configuration for rollback. See the [Phase 1 plan](comfyui-phase1.md) for storage headroom and the separate data-volume recommendation.
