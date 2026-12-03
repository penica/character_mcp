# Local generation acceptance and release procedure

[Issue #87](https://github.com/penica/character_mcp/issues/87) · [Inventory and implementation plan](local-generation-expansion.md)

## Runtime results

These are disposable MCP results using the existing ComfyUI 0.47.0 Intel
Arc Pro B70 runtime. Runtime receipts verify graph and file identity.
The protected image steps separately verify deterministic decoded pixels.

| Workflow | Result | Scope |
| --- | --- | --- |
| `text_to_image` | PASS | FLUX.2 Klein text generation, exact file readback and retry recovery. |
| `image_to_image` | PASS | FLUX.2 Klein RGB image input and 0.75 denoise, 256 × 256 native output. |
| `multi_reference_generate` | PASS | Exact target and appearance slots, ordered inputs and history. Two references at 512 × 512. |
| `generate_variations` | PASS | Two consecutive seeds, serialized backend work, distinct raw outputs and exact completed retry. |
| `regional_generation` with Qwen | PASS | Native crop and restore, exact approved protected apply and deterministic replay. |
| `masked_inpaint` | PASS | Native sampler mask, independent stored file verification and job recovery across MCP restart. |
| `reference_inpaint` | PASS | Native mask plus independent visual reference, exact approved protected apply and deterministic replay. |
| `canvas_geometry` outpaint | PASS | Native Qwen border and source-box byte equality at the decoded RGBA level. |
| `upscale_detail` | PASS | Pinned Real-ESRGAN 4× from 64 × 64 to 256 × 256, graph receipt and repeat verification. |
| `structure_control` contour | PASS | Prepared binary maps exchanged circle and square locations in paired outputs. |
| `structure_control` pose | PASS | Prepared RGB skeleton maps exchanged raised-arm sides in paired outputs. |
| `structure_control` depth | PASS execution, limited adherence | Prepared grayscale depth maps changed overlap shading. Exact occlusion remained unqualified because both outputs retained interior edges. |

The individual receipt pins and limits are in the [generation tool guide](../mcp-guides/comfy_generate.md),
[variation guide](../mcp-guides/generate_variations.md),
[regional record](local-generation-expansion.md#coordinator-regional-validation),
[canvas guide](../mcp-guides/canvas_geometry.md) and
[Z-Image qualification report](structure-conditioning-readiness.md#disposable-public-mcp-qualification).

The protected fixture suite covers rectangular and irregular masks,
holes, boundaries, pinned placement, exclusions and alpha. Check
the reopened saved candidate in `artifact_verify_replay` using
`protected_composite_v1`. Use `live_receipt` for generator graph and history
checks. A generation receipt does not establish exact artistic adherence
or bit-identical replay of model execution. The protected compositor
remains independently reproducible.

## Combined fresh-client check

Build `d93a379faa14987e1bc13aac11cc5b533937d81a`, MCP contract 1.0,
served a disposable loopback HTTP validation binding with separate job
and synthetic project roots. A fresh MCP SDK client discovered the
combined catalogue and opened the four generation and canvas guides.
It prepared a 64-pixel outpaint border, submitted native Qwen
inpainting and restored its pinned output. Under the existing
disposable-test authorization it applied the reviewed proposal,
verified exact original RGBA samples and opaque border pixels, and
replayed the saved PNG exactly. It exported the candidate with the
returned plan/write arguments, repeated the export, and independently
verified the project copy and the unchanged active fixture manifest.

- Generation PNG SHA-256 `76d8037ec0b51c1d48f5737ba7e00ce181b3a0670e0d446ac331978b2c2a9b45`
- Exported candidate SHA-256 `b1ab5ec872cc92dfbec3aabef239c96a024786f5981ad686bb66731b51e3f4c8`
- Starting and reopened active manifest SHA-256 `e257edadcd5c9d79d2cc237d87e1d462ca60f1704961a7514a2c385c6e93210b`

The combined branch passed 45 focused developer tests and 303 full-suite
tests, with one environment-specific Skills SDK skip. The disposable
loopback run is separate from the production Character MCP connection.
An independent ChatGPT run needs an operator-provided validation URL
for the exact combined build. The validation bootstrap accepts all the
qualified generation opt-ins and supplies prepared A/B control maps on
default disposable runs when structure control is enabled.

### Fresh posture fixture and restart

The operator enabled the local validation bootstrap with all generation
flags. A fresh Streamable HTTP client opened a run, read all nine
workflow IDs, and passed the two pose argument objects from
`get_fixture_manifest.structure_control.pose` directly to
`comfy_generate`. ComfyUI executed both controls. Exact retries returned
the completed records, and another client verified each input, output
and executed graph against backend history. After restarting only the
disposable MCP bootstrap on the bundled-JSON build, a fresh client
reopened the same run and recovered both jobs using the original keys.
Both pinned images were returned as native MCP PNG content.

- Pose A PNG SHA-256 `b3cc882579ca66453ec33640040c1442172b8137fc1749b782da8efb1fbd81f1`
- Pose B PNG SHA-256 `4abfb36c4d14abbec5b3a3d2596a63bdc1cec9334f458a08fb80a1f155a763fb`
- Template canonical SHA-256 `4853de6d5b5746993527a682da41a9adab54f164d99442ce42d0eb393d70e074`

## Character posture recipe

The maintainer identified the structure-generation trials as useful
references for future character posture work. Preserve both recipe
records and their synthetic reference outputs. For a requested posture,
use Z-Image Turbo Union `structure_control` with `control.kind: "pose"`
and a pinned RGB OpenPose-style map. The qualified recipe uses a 512 × 512
canvas, nine steps, seed 42 and strength 1. Its paired fixture held the
prompt constant while changing which arm the map raised. The generated
mannequin followed that switch in both runs. The graph and PNG hashes
are recorded in the [qualification report](structure-conditioning-readiness.md#disposable-public-mcp-qualification).

In the saved ComfyUI `ComfyUI_temp_fiqqf_*` series, frames 1–2 are the
Z-Image contour pair, 3–4 are the posture pair, and 5–6 are the depth
pair. Frame 7 shares the temporary prefix and came from the separate
Qwen outpaint fixture. The archived copies were checked against their
generation receipt SHA-256 values.

The earlier FLUX.2 Klein reference-latent trial generated the
`ComfyUI_temp_lcmbe_0000*` previews. Preserve it as a comparison
recipe. That run did not reproduce the requested raised-arm switch
reliably. For character work, use the resulting image as a pose draft
or donor, then review identity, anatomy, and the intended change.
An existing character edit still uses the protected preview and
approval workflow.

## Fresh coordinator entry point

Connect to an operator-provided disposable binding. Call
`get_context({})` and confirm the binding's `environment` is validation
before running the acceptance workflow. Inspect
`workflows` for effective enablement, then call
`get_tool_guide({"tool_name":"comfy_generate"})`.
For a protected edit, retrieve the guide for `regional_generation`,
prepare the pinned source and exact permission mask, submit the
returned generation arguments with a fresh UUID and poll that same
UUID. Pass the completed generation `record_ref` into restore, inspect
the proposed composite, and obtain owner confirmation for that review.
After the confirmed apply, replay and independently inspect the saved
candidate before export. Moving a generated candidate to publication
requires the existing separate set review and publication decision.

## Model qualification and API scope

The existing Qwen and FLUX runtime came from the approved local environment.
The owner approved these additional exact files for disposable qualification.
Each installed file was verified before exclusive placement and appeared in
the expected loader's selectors without restarting ComfyUI.

| Loader directory and filename | Encoded bytes | SHA-256 |
| --- | ---: | --- |
| `diffusion_models/z_image_turbo_bf16.safetensors` | 12,309,866,400 | `2407613050b809ffdff18a4ac99af83ea6b95443ecebdf80e064a79c825574a6` |
| `text_encoders/qwen_3_4b.safetensors` | 8,044,982,048 | `6c671498573ac2f7a5501502ccce8d2b08ea6ca2f661c458e708f36b36edfc5a` |
| `vae/ae.safetensors` | 335,304,388 | `afc8e28272cd15db3919bacdb6918ce9c1ed22e96cb12c4d5ed0fba823529e38` |
| `model_patches/Z-Image-Turbo-Fun-Controlnet-Union.safetensors` | 3,101,572,408 | `86c085c0d7853f12ce5183499934b54d08371c60f549c5a6b20615cd23989388` |
| `upscale_models/RealESRGAN_x4plus.safetensors` | 66,857,836 | `37f9a931c215f040aa6d50f711f2cb115f713c46df1d0d6469a8bd7bfe9a60bb` |

FLUX variations use the bounded text-to-image group. The multi-reference
recipe takes exactly two ordered inputs. The native reference-inpaint
recipe takes one visual reference. The structure recipe takes one
prepared map and does not compute skeletons, depth or contours from
photographs. Backend-specific options are listed and unsupported
controls fail before submission. No provider cancellation or cloud
execution is part of this release.

## Rollout and rollback proposal

Keep the existing production binding, ComfyUI deployment, job directories
and project authority. Record the current production commit, installed
build directory, service drop-ins and effective workflow flags before
staging a new Character MCP build side by side. Keep the existing Python
environment where supported by the pinned requirements. Qualify the exact
new build and desired flags on a separate validation binding first.
Disclose workflow flags, readiness, graph pins, limits and model paths
through the authorized configuration and discovery surfaces.

Following separate production authorization, switch only Character MCP
to the tested build and opt-in flags. Verify the existing authenticated
HTTPS connection, binding, tool contract, discovery, read-only project
resolution and existing ComfyUI availability. Keep approval and publication
scope unchanged. If a check fails, restore the previous Character MCP
drop-in and executable, reload the manager and restart Character MCP.
Confirm the previous build and binding over the same connection. Keep
the previous job and project roots and receipts available to both builds.
ComfyUI requires no restart for these model additions.

The installed file scope was limited to the four pinned Z-Image files and
the single pinned Real-ESRGAN file approved for disposable qualification.
Production feature activation and any further model or node changes
require separate authorization. Daisy artwork was outside these tests.
