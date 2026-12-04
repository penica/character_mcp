# Phase 1B qualification evidence

Issue [#142](https://github.com/penica/character_mcp/issues/142). Prior transfer acceptance [c8664766](https://github.com/penica/character_mcp/blob/main/docs/acceptance-c8664766.md) remains preserved. PR #141 merged as `7e2676393615c9fb5ec1b93372feb609e15420e6`. No production rollout was made for these documentation changes.

## Builds and runtime

- Production and initial disposable Character MCP `992ec0d047ad0f963783827eb1cf4b551b7ea237`.
- Production and disposable Blender MCP `3f69aabb7c7da3b9abf64bbb98b1ee86cb36cb3d`.
- Transport `mcp-artifact-transfer/v1`. Structural manifest version 1. ComfyUI 0.47.0, PyTorch 2.15.0+xpu, Intel Arc Pro B70, 33,557,450,752 bytes backend-reported VRAM, 98,543,386,624 bytes backend-reported system RAM.
- The existing loopback handoff gateway handled each prompt and verified an empty queue before batch start. ComfyUI reported XPU execution and CPU offload. Offload is part of the installed runtime. Neither production server nor the gateway was restarted.
- Shared filesystem had about 82 GiB free before qualification. The disposable scope retains a 23 GiB reserve and permits no dependency or model installs.

## Role and consumer matrix

| Role | Transfer and staging | Available generation route | Limits |
|---|---|---|---|
| Beauty, clay | Byte-preserving RGB/RGBA PNG transfer. Structural beauty has explicit sRGB interpretation. Clay is a separate pinned image. | FLUX image-to-image or ordered appearance input after exact recipe-mode and size checks, Qwen reference after eligibility checks. | RGB8 for FLUX; multi-reference requires 512-square inputs. Clay is image guidance. |
| Depth | Grayscale PNG or LE float source via structural manifest; `depth_linear_v1` emits L8 with explicit near, far and polarity. | Z-Image `structure_control` kind depth. | Map edge 256–1024, each divisible by 16, one control. GPU consumption verified. Geometry adherence requires paired analysis. |
| Camera/world normals | High-precision signed XYZ LE or compatible RGB8 input; a staged conditioning PNG may be emitted. | UNSUPPORTED as true normal guidance in the installed MCP recipe. | Preserve coordinate space, axis conventions and source precision. A PNG alone is insufficient. |
| Contour/silhouette | Native L8. A contour can travel as a binary edge-mask proposal under the existing role, with the control kind in metadata. Silhouettes remain separately pinned. | Z-Image contour takes binary L8 white edges on black; directly consumes the pinned imported proposal selected as control. | No dedicated contour transport role. Extract contour using verified geometry, and keep mask permission separate. |
| Pose | JSON coordinates, plus separately pinned RGB8 raster under `pose_conditioning`. | Z-Image pose consumes only the RGB8 conditioning raster. | Pose projection, occlusion and left/right convention must survive rasterization. |
| Object/material IDs | Grayscale PNG or LE uint32 with assigned IDs and a matching manifest. | UNSUPPORTED as categorical conditioning in the installed MCP recipe. Derive reviewed binary masks for regional operations. | Preserve categorical values. Lossless stage does not authorize an edit. |
| Alpha/coverage | Grayscale coverage with explicit range, optionally separately staged L8. | Binary reviewed derivatives can guide protected regional editing or Qwen masked execution. | Continuous alpha is not an edit-permission mask. |
| Multiple controls | Transfer and stage each source independently. | UNSUPPORTED for simultaneous depth, pose, contour, appearance or masks on the installed Z-Image recipe. | Qwen has separate masked and reference recipes with their own schemas. |
| EXR | Archival support is distinct from staging. | UNSUPPORTED for native decoding in this phase. | Use pinned Blender exports in supported raw or PNG formats. |

## Disposable pilot

A 48-square prior transfer fixture correctly failed size validation. A new Blender MCP CPU render at 256-square was exported, imported and staged with exact pins. `comfy_generate` consumed the staged depth PNG with strength 1, seed 42, 9 steps, CFG 1, res_multistep/simple. The gateway admitted the prompt to Arc and the cold ComfyUI job completed in 68 seconds.

- Input conditioning SHA-256 `151b048db0781ca7c450ed5339c014da58aa36225a1af8f8673d7239a81c9935`
- Graph SHA-256 `d464e5ba5fbaf0c9fbcf6d0d9088afff9b0c97c904b88811fa16c0ba0441ade8`
- RGB PNG SHA-256 `81b4d3199d0df28b59e302117784c8e9eb2a2c9e100bfd83c5c6dd9d90ee1fb1`
- Generation receipt SHA-256 `d9afd9fa65fd944acfbfa9ac682e2b6e4747884f6e55c8142347da5ae7ea272b`
- An exact request retry recovered the output. A fresh client after Character restart recovered the original receipt and verified backend prompt history.
- A new UUID with identical settings produced a different file and different RGB samples. Maximum absolute differences by channel were 23, 32 and 17 on the 0–255 scale for this pair.

## Eight-view contour pilot

Eight 384-square renders and Blender mesh-derived binary contours were produced through Blender MCP. Character staged eight structural packets and executed a durable one-seed contour batch, strength 1.35, on XPU. The service restarted while the batch still had submitted and waiting members. It then completed all eight without another submit. Verified all eight backend history receipts and showed no candidate-pair duplicate or mirror match at a mean maximum-channel delta threshold of 2. That check does not establish semantic orientation or cross-view appearance consistency.

| View | Diagnostic silhouette IoU | Symmetric HD95 in native px |
|---|---:|---:|
| 000 | 0.808 | 26.63 |
| 045 | 0.943 | 43.74 |
| 090 | 0.767 | 45.00 |
| 135 | 0.952 | 22.36 |
| 180 | 0.934 | 6.08 |
| 225 | 0.946 | 17.46 |
| 270 | 0.925 | 13.00 |
| 315 | 0.852 | 61.00 |

The candidate masks were derived independently from output RGB via `select_native_feature`, with dark-background range inversion and small-component removal. Use these as diagnostic measurements because shading and background drift can affect the selection.

- Batch plan SHA-256 `315540f91ac3591acce4340e0e8ba6e2ff481b9be8842030181f0da4aa491f4e`
- Completed batch export index SHA-256 `23ad6bea723f9527c635670b103f9aee5b1fa851fc87d78c243d840e63e67df5`
- Review card SHA-256 `95a736372d0ee4620b9dea07244be29e3ecc2891f0a99499b6a59bb212a9f932`
- Synthetic protected edit preview used a pinned transferred region mask with a separately traced hard exclusion. Reopened proposal evidence recorded 4,745 changed RGB pixels, zero outside-permission changes, zero exclusion changes and zero alpha changes. Apply requires approval of the exact preview.

## Exact workflow shape

Through Blender MCP, use `execute_blender_code({"code":"<synthetic fixture script>"})` and `blender_artifact_exchange` with `register_source`, `plan` and `commit`. Use the exported transfer ID and manifest hash in Character `import_blender_transfer` (default plan, then commit with `expected_plan_sha256`). Call `stage_transferred_structure` with `operation:"validate"` and repeat with `operation:"stage"` and its returned plan hash. For depth use `members.float_depth.conditioning_ref`; for contour and pose use the matching `artifacts[].ref` from the exact import.

```json
{"action":"status","submission_key":"da78bd05-0c5b-54f2-8ba4-4bfa1c7562da"}
```

This `comfy_generate` request reopens the existing pilot on its disposable binding. A new test uses `action:"submit"`, a fresh UUID, `workflow_id:"structure_control"`, prompt, seed, steps, and `control:{"kind":"depth","path":"<conditioning_ref.path>","sha256":"<conditioning_ref.sha256>","strength":1.0}`. Never resubmit an ambiguous request under a new UUID.

```json
{"request":{"action":"inspect","batch_key":"0464e512-7878-5a82-84d5-fa5f0bd57664"}}
```

This `generation_batch` call recovers the eight ordered contour pilot outputs and receipts. Verify each attempt with `artifact_verify_replay` using `check_kind:"live_receipt"`, its `record_ref` as `receipt_ref`, `prompt_id` as `expected_prompt_id`, and `check_history:true`. Read the output via `inspect_file` with `root:"job"`, the pinned output path and `expected_sha256`.

Do not restart ComfyUI or the gateway for rollback. Pause admissions, allow submitted prompts to settle, and restore only the disposable service version and binding while preserving artifacts and receipts. Production deployments remain distinct and use the accepted independent service runbooks.

## Protected-edit apply

The owner selected “Approve this exact disposable preview” for the pinned synthetic receipt `26c837662a4e87d43e57d8c39a2c98407a6ef5196152348766e15a49f15fb301`. Apply returned verified and an unchanged retry recovered the same result. Reopening the saved 384-square RGBA PNG verified 4,745 changed RGB pixels and exactly zero changed pixels outside permission, in the exclusion or in alpha. The PNG SHA-256 is `13c62ff7859cdda1b0f4741639b3f6f10b3e21dc91c0cd05f08982c0f32c52bd`. The apply receipt SHA-256 is `14e0b9dd864c382c775473a1e962fbe3d1b2db193fd14b796e6249a128e10779`.

## Model and graph dependencies

| Model | SHA-256 |
|---|---|
| ae.safetensors | afc8e28272cd15db3919bacdb6918ce9c1ed22e96cb12c4d5ed0fba823529e38 |
| z_image_turbo_bf16.safetensors | 2407613050b809ffdff18a4ac99af83ea6b95443ecebdf80e064a79c825574a6 |
| Z-Image-Turbo-Fun-Controlnet-Union.safetensors | 86c085c0d7853f12ce5183499934b54d08371c60f549c5a6b20615cd23989388 |
| qwen_3_4b.safetensors | 6c671498573ac2f7a5501502ccce8d2b08ea6ca2f661c458e708f36b36edfc5a |

Resolved nodes include UNETLoader, CLIPLoader, VAELoader, ModelPatchLoader, LoadImage, ZImageFunControlnet, ModelSamplingAuraFlow, CLIPTextEncode, ConditioningZeroOut, EmptySD3LatentImage, KSampler, VAEDecode and PreviewImage. The controlled template SHA-256 is `4853de6d5b5746993527a682da41a9adab54f164d99442ce42d0eb393d70e074`.

## Controlled comparison and eight-view results

The accepted-build runs used the pinned 640 × 960 maps made from two articulated variants. The separate matched-control build `7e1f0b35b75d9c62e0f71c513b3a605d482699a7` adds a true bypass and permits zero strength. It ran only in the disposable Character instance. All comparisons used seeds 42, 314 and 2718, nine steps, CFG 1, and res_multistep/simple. The same-model baseline omits the patch, map load and upload. At strength zero the patch is still installed. All 18 patched zero runs differed from their same-seed bypass by 206,624–337,241 pixels of 614,400. The comparison establishes a material difference without isolating the patch mechanics from GPU nondeterminism.

| Comparison | Diagnostic median IoU at 0.65 | Diagnostic median IoU at 1.35 | Median HD95 at 1.35 | Classification |
|---|---:|---:|---:|---|
| Matched baseline, no control | 0.173 | N/A | N/A | QUALIFIED baseline execution |
| Contour | 0.391 | 0.941 | 18.68 px | QUALIFIED_WITH_LIMITATIONS |
| Pose | 0.244 | 0.298 | 223.65 px | FAILED pose adherence target |
| Near-white depth | 0.335 | 0.672 | 139.71 px | QUALIFIED_WITH_LIMITATIONS |
| Far-white depth | 0.325 | 0.683 | 129.48 px | QUALIFIED_WITH_LIMITATIONS |
| Paired depth-order swap | 0.465 | 0.915 | 13.61 px | QUALIFIED_WITH_LIMITATIONS |

The masks for measurements come from generated RGB, independently of reference masks. The contour run at 1.35 matched the correct articulated variant by silhouette overlap in all six paired outputs and passed the predefined median IoU and improvement criteria. At 0.65 some extra generated geometry follows the prompt. The pose route generated valid XPU outputs. At 1.35 it matched the one-raised-arm pattern for three of three seeds but the second pose for only one of three. Approximate human wrist annotations had median displacement 19.49 px among the eight of 12 visible and reliable correspondences. Missing or malformed limbs account for the remaining four wrist observations.

The depth-swap fixture kept the articulated pose fixed and placed an overlapping box and sphere in opposite front/back orders. Visual readback at 1.35 found the required front object and overlap junction for three of three seeds per ordering. At 0.65 the outputs sometimes stacked the objects or lost the junction. Near-white and far-white both produced conditioning, and the measurements do not establish an interchangeable polarity convention. Use the exact stated map polarity and inspect occlusion evidence.

The higher-resolution eight-view batch completed in order at 640 × 960, all eight exact receipt hashes verified against backend history, and no direct or mirror duplicate matched the configured threshold. Camera metadata and visible front/rear accessories establish the ordered front/rear relationship on this fixture. Appearance varied across views and some side and oblique outputs introduced props. Geometry is approximate. This does not qualify appearance or exact shape consistency for an authoritative turnaround.

| Angle | Silhouette IoU | Symmetric HD95 |
|---|---:|---:|
| 000 | 0.951 | 3.00 px |
| 045 | 0.962 | 11.18 px |
| 090 | 0.692 | 164.21 px |
| 135 | 0.829 | 111.89 px |
| 180 | 0.945 | 12.81 px |
| 225 | 0.945 | 28.00 px |
| 270 | 0.965 | 26.00 px |
| 315 | 0.843 | 113.16 px |

- Higher-resolution batch UUID `8c09bab4-63d8-5661-b661-e52f8a7a6bd2`, plan `b9da0fdeb30fb49bd05939e9c494dd8767b30772c31a21d7d3e76da300beee13`, export index `dd71a3569a347dc96074e62a60b2249e9550b3b68f11cda3ba0fe7dc9c7ee532`.
- Its eight-view card SHA-256 `e1ce7397e85eb46da6841b314cc755ef081241d691b03267366773a37ba08c33`, evidence SHA-256 `c9333f4c27d618d8b311e8582d541c710997267fa6debb29a53bd7a7aae8117c`.
- Depth-order swap batch UUID `277c85a9-be71-5131-bce9-9671ec2438a1`, plan `dd8a590db40ce79e05540ef1265ba3fe17f6dc5359f36ee9e906fbaabe2db625`, export index `daae646842d946c4c1d1094d57939bf35b8791ffb861d0c0302efff5a4fb2b19`.
- Matched-control batch UUIDs `598c3bdd-3260-5880-9537-a18cd61d4184` and `b32dabb3-da19-558a-8a55-59df7ed3ad14`, export indices `420a5886ea8020f8a13874be26d09c5efb08d64058361fdcb8abcccebdb7b265` and `104c2f4de98e4c5f7bd015fecf6f7f4c94eb9024db0f365b26ab445d1d9a5748`.

## GPU coordination and regression

The 89 matched, paired and higher-resolution batch jobs used the existing ComfyUI gateway, plus 10 jobs in the two early pilots. Warm 640 × 960 history times for controlled positive depth, contour, and pose were 4.50–6.53 seconds, and warm bypass/zero groups were 3.53–10.20 seconds including a graph-mode transition. Samples observed up to 24.04 GB of GPU memory in use and at least 80.99 GB of system RAM free. These are sampled figures rather than allocator maxima. ComfyUI used the B70 XPU for inference with normal CPU model offload. With zero running and zero pending jobs, the gateway remained available to the next owner under its existing handoff policy. ComfyUI can retain resident models while idle. No forced unload or service restart was used.

Exact retries and readback after restart were QUALIFIED for completed generation and autonomous batch progression. The selective retry contract passed disposable Streamable HTTP tests with an injected definitive backend failure. The live tool also rejected an attempted selective retry of a successful member. No real GPU execution failure occurred. Native EXR decoding, direct normal conditioning, categorical segmentation conditioning, and simultaneous structural controls are UNSUPPORTED in this tested recipe. Direct appearance-plus-structure generation and artistic production replacement are NOT_TESTED.

Ruff and nine focused local unit/Streamable HTTP tests passed. The initial local full suite was terminated at its command time limit. The hosted disposable lifecycle workflow passed. See PR #143 for the complete hosted regression status and required checks.

The only enabling code change is the Character MCP candidate in PR #143. The Blender repository adds a synthetic fixture example and retains the same Blender runtime build. An eventual Character code deployment requires the owner's separate authorization. For disposable rollback, let admitted jobs settle, pause new admissions, restore the pinned original Character launcher, and restart only the disposable Character instance. New baseline/zero receipts remain evidence, while the older build cannot create those modes. Both peer services retain independent deployment and rollback.

Material ID 4 was extracted independently from the pinned 640 × 960 Blender categorical map by exact decoded label equality. Character MCP imported the resulting binary proposal, verified its source lineage and built a reviewed-mask candidate with 6,477 selected pixels. The binary mask SHA-256 is `6cc10ce2e731889cc323fb261736c41cdd2ecf12c1d155adcb00b7c8288f9b3d`.

Both pinned SDK schema fixtures were regenerated from fresh Streamable HTTP catalogs. Only `comfy_generate`, `generate_variations` and `get_context` changed. Both catalogue tests passed locally after the refresh. The complete runtime evidence is stored on HP Z4 in `/var/lib/mcp-acceptance-evidence/phase1b` with SHA-256 inventories. The deployment candidate remains in PR #143. There was no production code redeployment.

For operator rollback of this disposable candidate, confirm the queue is empty and pause active batch admissions through MCP. Restore `/var/lib/mcp-phase1b/launch.accepted.py` over `/var/lib/mcp-phase1b/launch.py` and restart only `mcp-phase1b-character.service`. Check the original build and binding with a fresh `get_context({})`. Retain the job root and its 2-way mailbox and receipts. For later production deployment and rollback follow the independent service runbooks and preserve the earlier accepted build and effective configuration.

- [Coordinator procedure](comfyui-phase1b-coordinator.md)
- [Character exchange deployment and rollback](blender-character-exchange.md)
- [Blender deployment and rollback](https://github.com/penica/blender-mcp/blob/main/docs/deployment.md)
