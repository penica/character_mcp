# comfy_generate

Use this tool only on an endpoint where generation is configured. On submit, omitting `workflow_id` selects only the bundled `solid_color` connectivity probe. For any image recipe, send its explicit `workflow_id`. Submitting recipe inputs without the selector can fail validation. `qwen_reference` requires explicit operator enablement and the matching ComfyUI nodes and models. Check the discovered `workflow_id` choices. The bundled workflows construct their own graphs. Callers cannot supply graphs, job IDs, output paths or node overrides.

For submit, generate a fresh UUID as `submission_key` for each new request. For `solid_color`, optional `width` and `height` range from 1 through 512 and default to 64. `color` defaults to black and must be `#RRGGBB`. Omit the Qwen fields. The UUID below is for a disposable fixture.

<!-- example: solid comfy_generate -->
```json
{
  "action": "submit",
  "submission_key": "aaecb9db-197f-468a-8fe3-5592d83cc64b",
  "workflow_id": "solid_color",
  "width": 3,
  "height": 2,
  "color": "#c86e32"
}
```

For status, send the original key on the same job binding. Omit
`workflow_id` and all submit settings. The stored job determines the reported
workflow, including when polling after reconnecting. An unknown key returns
`status: "unknown"`.

```json
{"action":"status","submission_key":"aaecb9db-197f-468a-8fe3-5592d83cc64b"}
```

For `qwen_reference`, supply `target_path`, exactly two ordered `reference_paths` (primary then secondary), and a nonblank `prompt`. Paths are relative to the edit root and point to single-frame PNGs. The tool captures and uploads source bytes in target, primary, secondary order. Seed is an unsigned 64-bit integer, default 0. Steps is an integer from 1 through 50, default 25. Omit width, height and color. The UUID below is for a separate disposable job.

<!-- example: qwen comfy_generate -->
```json
{
  "action": "submit",
  "submission_key": "919751cb-3bb6-4911-908f-d857159217f4",
  "workflow_id": "qwen_reference",
  "target_path": "base.png",
  "reference_paths": ["donor.png", "padded.png"],
  "prompt": "Make the object green."
}
```

## Qualification, acceptance and readiness

- **Disposable recipe qualification** records execution using synthetic inputs on a specific build and backend. Match the recipe, receipt, graph and output pins when using that evidence. If advertised, fetch the operator-pinned report with `guide_calls.generation_readiness`.
- **Hosted acceptance** exercises the served MCP connection from a fresh client. Record the endpoint, reported build, discovery and guide results, and any receipts from the separately allocated disposable run. Follow the [fresh-client acceptance runbook](acceptance.md).
- **Live backend readiness** depends on the active ComfyUI service and the nodes and models required by the selected recipe. Discovery lists configuration and leaves runtime state unchecked. Where implemented, submission preflight checks current dependencies and a verified completion establishes execution for that job.

## Disposable generation validation

From the checkout you want to validate, use a fresh storage directory and a
free loopback port. Set `COMFY_URL` to the authorized local ComfyUI instance
and `UPSCALE_MODEL_PATH` to the actual approved file loaded by that instance
for the `RealESRGAN_x4plus.safetensors` selector.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
validation_storage=$(mktemp -d)
COMFY_URL=http://127.0.0.1:8188
UPSCALE_MODEL_PATH=/absolute/path/to/RealESRGAN_x4plus.safetensors
.venv/bin/python validation_server.py --storage-root "$validation_storage" \
  --port 18876 --server-version "$(git rev-parse HEAD)" \
  --comfy-url "$COMFY_URL" \
  --enable-qwen-reference --enable-native-inpaint \
  --enable-text-to-image --enable-image-to-image --enable-multi-reference-generate \
  --enable-upscale-detail --upscale-model-path "$UPSCALE_MODEL_PATH" \
  --enable-structure-control
```

1. In a fresh Streamable HTTP client, initialize at
   `http://127.0.0.1:18876/character-validation/mcp`. Confirm that
   `tools/list` returns `get_context` and `open_validation_run`. Call
   `open_validation_run({})`.
2. Initialize a new session at the returned `endpoint`. Call
   `get_context({"detail":"full"})` and confirm
   `binding.environment` is `validation`. Check that
   `generation_workflows` and the `comfy_generate` workflow selector in
   `tools/list` include `solid_color`, `qwen_reference`, `masked_inpaint`,
   `reference_inpaint`, `text_to_image`, `image_to_image`,
   `multi_reference_generate`, `upscale_detail`, and `structure_control`.
   Discovery also lists `generate_variations`, `regional_generation`, and
   `canvas_geometry`.
3. Use `get_fixture_manifest({})` to confirm the run ID and identify the
   disposable inputs. Discovery leaves backend readiness unchecked.
   The upscale recipe verifies the exact model file and ComfyUI selector
   during submission preflight.

For comparison, start a separate validation instance on another free port.
Without ComfyUI it advertises no generation workflows. With only
`--comfy-url` it advertises the bundled `solid_color` probe. Lifecycle
fixture mode remains self-contained.

```bash
.venv/bin/python validation_server.py --storage-root "$(mktemp -d)" --port 18877
```

For a synthetic check without a running ComfyUI instance, install
`requirements-dev.txt` and run the validation suite.

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m unittest discover -s tests -p test_validation_server.py -v
```

## FLUX.2 Klein text-to-image

For up to four serial candidates from the same prompt, see [generate_variations](generate_variations.md).

Use `text_to_image` to generate one raw PNG from a positive prompt on local ComfyUI. The operator enables the recipe on a job endpoint with an idle, authorized backend.

```bash
python server.py --edit-root /path/to/disposable-job \
  --comfy-url http://127.0.0.1:8188 --enable-text-to-image
```

Check `get_context({"detail":"full"})` for `workflows.text_to_image`. It lists the bundled recipe version, graph template pin, required nodes, exact model filenames, defaults, limits and qualification evidence. The recipe is `flux2_klein_9b_v1`. Its graph uses the 9B base FP8 model, the Qwen 3 8B FP8mixed text encoder, and the full-encoder small-decoder VAE. Euler, Flux2Scheduler, CFG 5, empty negative conditioning, and batch size 1 are fixed. The submission checks the current node registry and exact weight selectors. It records the backend-reported version and devices. Selector resolution establishes availability. A completed job additionally verifies backend history for the submitted graph and checks the raw PNG's format and dimensions.

```json
{
  "action": "submit",
  "submission_key": "df7f500a-937b-4393-9c95-abf2c51a37fc",
  "workflow_id": "text_to_image",
  "prompt": "A teal ceramic cube on a neutral tabletop",
  "width": 512,
  "height": 512,
  "steps": 12,
  "seed": 42
}
```

Generate a fresh UUID for each new request. Width and height must each be integers from 256 through 1024 in multiples of 16. Both default to 512. Steps must be an integer from 1 through 20 and defaults to 12. Seed is an unsigned 64-bit integer and defaults to 0. The nonblank prompt may contain up to 8192 UTF-8 bytes. The tool accepts only these recipe settings. The job output is a single RGB or RGBA PNG of at most 32 MiB.

```json
{
  "action": "status",
  "submission_key": "df7f500a-937b-4393-9c95-abf2c51a37fc"
}
```

On `dependency_error`, ask the operator to resolve the named `node_missing`, `model_missing` or `incompatible_runtime` blocker, then retry with the same UUID and settings. A busy queue or a preflight connectivity error can also be retried with that UUID. Character MCP writes the graph and backend prompt UUID to `character-mcp-comfy-<uuid>/job.json` before calling ComfyUI. If the prompt response is lost, poll by submission key. The server can recover matching history by the saved prompt UUID even after an MCP restart. An identical submit also checks that history and never issues a second POST. If history stays absent, inspect the backend queue and history for the recorded prompt UUID before authorizing a fresh request. A terminal `failed_validation` requires operator inspection of the backend. An `output_error` can be polled again after the reported history or output problem is resolved.

On `completed`, keep the job record and the original bytes at `outputs[0].path`. Verify the PNG with `outputs[0].sha256` and use the receipt verification call below to check its graph and raw file pin. The record includes `recipe_version`, `template_sha256`, `graph_sha256`, backend evidence, normalized settings and the graph sent to ComfyUI. Retain the job root when changing server flags so status still works. A completed result is a raw candidate. For placement on an existing approved image, use the [protected edit workflow](protected_edit.md) and its owner-reviewed preview. Artistic and production approval are separate decisions. The supplied graph passed a simulated MCP run and one serialized disposable run on ComfyUI 0.47.0 with Intel Arc Pro B70. The local run used 256 × 256, six steps and seed 870. The saved RGB PNG hash and same-key retry were verified. This is recipe evidence for that runtime. Discovery reports runtime state as unchecked. Use the job receipt for verified execution evidence.

The recipe comes from Daisy's preserved `08_ComfyUI/Workflows/Original_Templates/3d013ab8b5ea02fd/image_flux2_text_to_image_9b.api.json` (source SHA-256 `3d013ab8b5ea02fd1eb09cad1106b6c4b836db0908f06ee5951b120bc639a56e`). The bundled template removes editor metadata and sample prompt text. Submission binds the prompt, dimensions, steps, seed and job output prefix. It encodes CFG as a JSON float to match ComfyUI's validated history.

## FLUX.2 Klein image workflows

Enable either recipe on a job endpoint with `--enable-image-to-image` or
`--enable-multi-reference-generate`. Each switch requires `--edit-root` and
the operator's loopback `--comfy-url`. Compact `get_context` reports enabled
recipes, unchecked readiness, method and limitation. Full discovery adds
the template pin, limits, and dependency details.

| Workflow | Submit inputs alongside `action`, a fresh `submission_key` and `workflow_id` | Method and limits |
| --- | --- | --- |
| `image_to_image` | `prompt`, `source` with `path` and `sha256`. Optional `width`, `height`, `steps`, `seed` and `denoise`. | Lanczos resizes the source to the requested geometry before VAE encoding. A different aspect ratio stretches the source. Sampling uses the low-sigma tail with `round(steps * denoise)` transitions. Denoise defaults to 0.5 and must be positive, at most 1, and retain at least one transition. |
| `multi_reference_generate` | `prompt` and `references`, an ordered array of exactly two entries with `role`, `path` and `sha256`. Provide one `target` and one `appearance` at distinct paths. Optional `steps` and `seed`. | Appends two independently encoded reference latents in list order to both CFG branches. Each input and the output are 512 × 512. The first slot supplies canvas geometry. Role names label the prompt, so inspect the output for adherence. |

Pins contain job-root-relative paths and lowercase SHA-256 digests of the
encoded bytes. Use single-frame 8-bit RGB PNGs without transparency.
The tool validates the exact bytes before contacting ComfyUI. Both
recipes accept 1–20 steps (default 12), an unsigned 64-bit seed (default 0)
and a nonblank prompt. The 8192 UTF-8 byte limit includes the generated
role preamble when using two references. Image-to-image output width and
height default to 512 and accept integers from 256 through 1024 in
multiples of 16. The two-reference graph fixes the canvas and rejects
extra references, per-reference controls and denoise.

Queue admission, node and model checks, and prompt UUID recovery follow
the FLUX text-to-image workflow. Upload retries require the same settings
and PNG bytes, and resubmitting a key with reordered references is
rejected. Poll with the key alone to recover an accepted prompt after a
lost response. Completed records include the exact ordered input slot
pins, executed graph, pinned `record_ref`, and one raw PNG output pin.
Both public recipes passed local ComfyUI qualification on Intel Arc Pro
B70 through separate disposable MCP submissions. The 256 × 256
image-to-image run used denoise 0.75. The 512 × 512 two-reference run
retained target at slot 1 and appearance at slot 2. Both used eight steps
and seed 876. Same-key retries matched the completed records and a fresh
MCP connection verified their pinned input and output files and backend
receipts. Review the images separately for artistic adherence.

- Image-to-image output SHA-256 `19969f5447f74f3b4e469fcc1952a2913bca4080c636357cf76d422e12ed9dd9`
- Two-reference output SHA-256 `95ff8a7e29c888036f84f9818435e3263aa25f834bad1a9580805ff3c53da23e`

## Native Qwen inpainting

The operator enables `masked_inpaint` and `reference_inpaint` together with
`--enable-native-inpaint` on an endpoint with `--edit-root` and `--comfy-url`.
Check each recipe in `get_context({"detail":"full"})` for the template pin, required nodes,
model filenames, defaults, limits and qualification evidence.

```json
{
  "action": "submit",
  "submission_key": "bd01629b-ab01-4c7b-8eda-189cbcc1d253",
  "workflow_id": "reference_inpaint",
  "target_path": "working-target.png",
  "generation_mask": {"path": "working-mask.png", "sha256": "<encoded PNG SHA-256>"},
  "reference_paths": ["visual-reference.png"],
  "prompt": "Recolor the selected area to match the reference."
}
```

For `masked_inpaint`, omit `reference_paths`. For `reference_inpaint`, give
exactly one visual reference. Use distinct job-relative paths. The target and
visual reference are single-frame, opaque, 8-bit RGB PNGs whose edges are
positive multiples of 32. The reference may have its own dimensions. The
generation mask is a single-frame 8-bit L-mode PNG at the target's working
dimensions. White (255) enables denoising and black (0) retains the source
latent. The sampler uses the binary input with zero expansion and feathering.
Default steps are 16, with a range of 1–50. The unsigned 64-bit seed defaults
to 0. The nonblank prompt has a limit of 8192 UTF-8 bytes.

The server checks the idle queue, node registry and exact model selectors
before uploading. It validates, hashes and uploads the same byte snapshots
in target, generation mask, visual reference order. The graph encodes the
target, places the mask on its latent, and sends the optional reference to
a separate conditioning slot. The five [XPU controls](../handoffs/qwen-masked-qualification.md)
qualify the graph behavior. ComfyUI returns a temporary preview, which
Character MCP verifies against matching history and working dimensions and
retains byte-for-byte as `character-mcp-comfy-<uuid>/raw.png`.

Keep the original input bytes and completed `record_ref`. The record includes
the submission UUID, backend prompt UUID, graph and template pins, ordered
input pins, backend evidence, working size, and raw output pin. `resolved`
indicates dependency resolution. `runtime_validated` also confirms matching
history and raw PNG verification. Retry interrupted uploads with the same key
and unchanged files. After a lost prompt response, poll with the original
key to recover via the saved backend prompt UUID, including after a server
restart. Use [regional generation](regional_generation.md) for a protected
native placement and review. VAE decoding can change pixels around the
generation boundary, so use the reviewed `protected_edit` apply to produce
the authorized candidate.

The retained raw preview can be RGB or RGBA. Region restoration uses its RGB samples and preserves base alpha through protected compositing. A disposable public MCP run on ComfyUI 0.47.0 and Intel Arc Pro B70 verified both native recipes, exact PNG and graph history pins, and same-key retry.

## Status and receipt verification

Poll with the returned key, omitting generation options and workflow selection (explicit default `solid_color` is accepted even when looking up a Qwen job). For Qwen use `${qwen.submission_key}` in place of the solid key.

<!-- example: solid_status comfy_generate -->
```json
{
  "action": "status",
  "submission_key": "${solid.submission_key}"
}
```

Read `structuredContent` or the matching JSON text block. Use `status` and `recovery` when present. A recorded job supplies `record_path`, normalized `settings`, `seed`, and `inputs` with each snapshot's file hash and role. A pending prompt has `status: "submitted"` and a `prompt_id`. On completion, `outputs[0].path` and `outputs[0].sha256` pin the retained raw PNG, and `graph` identifies the submitted graph. A status call may download and retain that output. There is no inline image block. Use the path as `align_reference.source_path` when placing a crop, and trace the raw, aligned and protected result hashes separately. Downloads are byte-exact. Size is verified for `solid_color`, all three FLUX recipes and both native inpaint recipes. Inspect legacy `qwen_reference` output dimensions before selecting placement geometry.

Retry busy queue or submit-time connectivity failures with the same key and arguments. During an upload interruption, retry submit with the same key, settings and PNG bytes. Poll for submitted jobs, including recoverable lookup or output errors. An ambiguous prompt submission is durable and never resubmitted with the same key. Inspect ComfyUI queue and history before authorizing a new UUID. Unknown means the job key has no local record. Failed means ComfyUI reported a terminal execution error. An identical completed submit or status reuses the recorded job. Qwen and FLUX image submit retries check original input pins even after completion. Status uses the record.

Completed Qwen results include `record_ref`, the path and SHA-256 of the
retained server record. Copy it directly into `regional_generation` restore
as `job_pin`, or into `artifact_verify_replay` as `receipt_ref`.
See [regional generation](regional_generation.md) for the placement workflow.

For completions without `record_ref`, hash the bytes at `record_path` and give that path and hash as `artifact_verify_replay.receipt_ref` using `check_kind: "live_receipt"` and `expected_prompt_id` from `prompt_id`. The receipt must be completed and its pinned PNGs retained. Use `check_history: true` only to request an additional GET-only history check. Read local verification in `metrics.local_check` and optional history match in `live_history`. The verifier computes a canonical graph SHA-256 and separate file and pixel hashes. A staged packet is inert. Receipt verification performs no submission and establishes provenance for the retained output.

<!-- example: receipt artifact_verify_replay -->
```json
{
  "task_id": "solid-guide-receipt",
  "check_kind": "live_receipt",
  "receipt_ref": {
    "path": "${solid_status.record_path}",
    "sha256": "${solid_receipt.sha256}"
  },
  "expected_prompt_id": "${solid_status.prompt_id}",
  "check_history": true
}
```

Here `solid_receipt.sha256` is the independently read file hash for `solid_status.record_path`. Keep the returned `plan_sha256` if you want to repeat with `execution: "write"` and `expected_plan_sha256` to persist evidence.

<!-- example: generated align_reference -->
```json
{
  "source_path": "${solid_status.outputs.0.path}",
  "target_width": 11,
  "target_height": 9,
  "placement": {"crop_box": [4, 3, 7, 5]}
}
```

For a native crop that will be restored and reviewed through protected edit,
see [protected regional Qwen reference generation](regional_generation.md).


## Real-ESRGAN detail enlargement

The opt-in `upscale_detail` recipe accepts a pinned RGB PNG as `source`.
It produces a fixed 4× raw RGB candidate and uses the same submission UUID
for status and interrupted-response recovery. See the [canvas upscale
guide](canvas_geometry.md#real-esrgan-detail-enlargement) for operator
configuration, input bounds, dependency checks and receipt verification.

## Z-Image Turbo Union structure control

On the generation-enabled default validation binding, call
`get_tool_guide({"tool_name":"structure_control_fixture"})` for the
ready-to-run paired fixture. `get_fixture_manifest({})` provides the
pinned maps and complete `comfy_generate_arguments` for each variant.

Discover `structure_control` in `get_context.workflows`. It is enabled
per binding with `--enable-structure-control`. Submit a nonblank prompt
and one already prepared, pinned, job-relative control PNG. Pose uses RGB.
Depth uses grayscale with the intended polarity. Contour uses grayscale
with white edges and black background. Each edge must be 256–1024 pixels
in multiples of 16. The output retains the control map dimensions.
Strength defaults to 1 and accepts values greater than 0 through 2.
Steps default to 9 and accept 1–12. Seed defaults to 0.

For the saved Pose A fixture, stage the pinned RGB map as `pose-a.png`
under the job root. Use a fresh UUID for each new request. For another
map, replace the path and SHA-256 with its job-relative pin and choose the
matching control kind.

```json
{
  "action": "submit",
  "workflow_id": "structure_control",
  "submission_key": "46e44d7e-6877-43ae-8fa7-2e8045adc17f",
  "prompt": "A studio image of one full-body white articulated human mannequin facing the camera, with its entire body and both hands and feet visible, on a uniform black background.",
  "control": {
    "kind": "pose",
    "path": "pose-a.png",
    "sha256": "f590dde79c5cfb9e035193efd4e6409094555b67ba013d222a9f7a5721530321",
    "strength": 1.0
  },
  "seed": 42,
  "steps": 9
}
```

Poll `comfy_generate` with the same submission key.

```json
{"action":"status","submission_key":"46e44d7e-6877-43ae-8fa7-2e8045adc17f"}
```

For an uncertain response, keep polling the original UUID. On completion,
use `outputs[0]` for the job-relative PNG pin and `record_ref` with the
returned `prompt_id` for `artifact_verify_replay` live receipt verification.
A dependency blocker names the missing selector or node. An invalid PNG
must be corrected and repinned. The tool consumes a prepared map. It
provides no map extraction, preprocessing or multiple-map composition.

Disposable local XPU runs verified complete receipts for pose, contour
and depth pairs. Contour swaps and raised-arm swaps followed the maps.
Depth outputs showed overlap changes and retained extra interior edges.
Inspect every output before protected placement or candidate export.
See the [qualification report](../handoffs/structure-conditioning-readiness.md#disposable-public-mcp-qualification)
for hashes and deployment prerequisites.

See the [portable validation workflows](../../workflows/README.md) for the
`fiqqf` frame mapping, local evidence pins, and operator graph bindings.
