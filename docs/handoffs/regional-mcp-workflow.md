# Regional master MCP handoff

Use the existing [Character MCP connection](https://mcp.hp-z4.penic.net/character/mcp)
for [issue #115](https://github.com/penica/character_mcp/issues/115). The binding is
`daisy / master-body`. Select `01_Character_Masters/Hips_Pelvis_and_Glutes` for
regional release operations and its `Candidates` and `QC` directories for
exports. Use dotted filename versions and asset IDs prefixed with
`DAISY-SHA256-` followed by the encoded hash. See the [production binding
and verification](regional-binding-proposal.md).

Connect a Streamable HTTP client, initialize it, and call `tools/list`. Each JSON object below is a `tools/call` parameter object. Replace angle-bracket placeholders with actual response values before sending. Copy an object described in prose as an object, preserving its fields and types. Read data from `structuredContent` and review returned PNG image blocks. On any blocked or error result, resolve the reported blocker before sending write arguments.

## Discover the binding and pin the sources

```json
{"name":"get_context","arguments":{}}
{"name":"get_context","arguments":{"detail":"full"}}
{"name":"discover_artifacts","arguments":{"scope":"release","path":"01_Character_Masters/Hips_Pelvis_and_Glutes"}}
{"name":"discover_artifacts","arguments":{"scope":"candidate","path":"01_Character_Masters/Hips_Pelvis_and_Glutes/Candidates"}}
{"name":"discover_artifacts","arguments":{"scope":"asset","asset_id":"hips-pelvis-glutes-v1-1"}}
{"name":"discover_artifacts","arguments":{"scope":"registry"}}
{"name":"inspect_file","arguments":{"root":"project","path":"MASTER_ASSET_REGISTRY.json","expected_sha256":"<catalogue registry SHA-256>","json_offset":0,"preview":false}}
{"name":"inspect_file","arguments":{"root":"project","path":"01_Character_Masters/Hips_Pelvis_and_Glutes/Master_Hips_Pelvis_Glutes_v1.1.png","expected_sha256":"c0fc01759bf7f6ed6b75c245799746661e864fbdef998b5ac1077ab93acd0b22","preview":false}}
{"name":"inspect_file","arguments":{"root":"project","path":"01_Character_Masters/Hips_Pelvis_and_Glutes/Master_Hips_Pelvis_Glutes_v1.1.md","expected_sha256":"fd837dfbe6a0d816c3e7706b2705630ce43cc52a7aeed74e04e45b432a2c8f4a","preview":false}}
```

Confirm the IDs in `binding`, the exact lifecycle root in `policies.lifecycle.authorized_release_roots` and the candidate, QC, governance and validator grants. Check `generation_workflows` before using generation. Release discovery can return `path_unavailable` before a first manifest exists. Confirm the condition with the operator and use candidate discovery for the working inventory. For subsequent releases page with `next_offset`, keeping the manifest pin consistent.

Follow the catalogue’s `next_offset` to find the registry pin. Follow `json_page.next_offset` using the same SHA-256 when looking up a row. Require the mapped entry's `verification: "verified"`, `expected_sha256` and observed `sha256` to match the legacy pin. Match `authority.authority.registry_asset_id` against the pinned registry document's `json` row, including exact path, SHA-256, `APPROVED_REGIONAL_ONLY` and approved scope for external hip, pelvis and gluteal geometry. Use the actual registry path granted by the operator if it differs from the example. Inspect the companion Markdown at its exact registry path and retain its independent pin. The same-name copy under `95_Unclassified/Unknown_Approval_Status/` has SHA-256 `7f7d86f89348bed99935bedd53c42980cee96d3455023f87778c0a0240378e14` and registry status `UNKNOWN`. A generic project-path stage carries its file pin alone. If the planned alias is missing or disagrees with the registry, ask the operator to repair the mapping.

Discover each supporting Body or Face alias using `scope: "asset"` and check its applicable approved source pin. Keep those references and their provenance separate from the regional authority. The following stage call uses the configured Body mapping. Check its current exact pin before sending. Add any Face reference with its separately confirmed alias and pin.

```json
{"name":"stage_project_inputs","arguments":{"project_id":"daisy","job_id":"master-body","inputs":[{"role":"regional-authority","asset_id":"hips-pelvis-glutes-v1-1","expected_sha256":"c0fc01759bf7f6ed6b75c245799746661e864fbdef998b5ac1077ab93acd0b22"},{"role":"support-body-back","asset_id":"master-body-back-v1-2","expected_sha256":"a35f1533623729cb98d24c8a17d085c986ba552853002a40fdb7e27539a6df43"}]}}
```

Send the returned `write_arguments` to `stage_project_inputs`. Require `status: "verified"` and `byte_exact: true`. Save `evidence` and `inputs[]`. Use each row's `job_path` for image tools and its `ref.path` and `ref.sha256` for pinned job inputs. Keep its authority metadata alongside the pin.

## Set up the first candidate batch and review edits

Use the operator-granted `Candidates` directory. Plan `v1.2`, candidate revision `r01`, with logical IDs `front`, `front-right`, `right`, `rear-right`, `rear`, `rear-left`, `left`, and `front-left` in that order. The tested filename convention is `<member>_v.1.2.png`. Confirm the owner-selected names and mapping before preparing review. Each target is 1536 × 1536. The first release starts from explicit pinned inputs and exports. `prepare_candidates` requires an existing active manifest to seed the next minor version, so it blocks at `SET_MANIFEST.json` before the first publication.

```json
{"name":"build_edit_mask","arguments":{"source_path":"<staged-target.job_path>","editable":[{"polygon":[[30,40],[50,40],[50,59],[30,59]]}],"exclusions":[{"stroke":[[50,40],[50,59]],"width_px":1}]}}
{"name":"inspect_file","arguments":{"root":"job","path":"<mask.overlay_path>","expected_sha256":"<mask.overlay_sha256>","crop":[28,38,52,62],"pixels":[[29,40],[30,40],[50,40]]}}
```

The example coordinates are disposable fixture geometry. Use owner-reviewed native bounds for each real target. Verify the cyan permission and magenta exclusion overlay. Retain the mask, exclusions and evidence path/hash pairs. For direct editing, pass those paths and the job-relative base and aligned donor to `protected_edit`. For configured reference generation, prepare a separate native binary generation mask and use a visual reference with RGB dimensions divisible by 32.

```json
{"name":"regional_generation","arguments":{"request":{"action":"prepare","workflow_id":"reference_inpaint","base":{"path":"<target.path>","sha256":"<target.sha256>"},"permission":{"path":"<mask.mask_path>","sha256":"<mask.mask_sha256>"},"exclusions":{"path":"<mask.exclusions_path>","sha256":"<mask.exclusions_sha256>"},"generation_mask":{"path":"<sampler-mask.path>","sha256":"<sampler-mask.sha256>"},"references":[{"path":"<reference.path>","sha256":"<reference.sha256>"}]}}}
{"name":"comfy_generate","arguments":{"action":"status","submission_key":"<submit UUID>"}}
{"name":"regional_generation","arguments":{"request":{"action":"restore","plan_pin":{"path":"<prepare.plan.path>","sha256":"<prepare.plan.sha256>"},"job_pin":{"path":"<completed.record_ref.path>","sha256":"<completed.record_ref.sha256>"}}}}
```

Before polling, call `comfy_generate` with the entire prepare response's `generation` object plus `action: "submit"`, a fresh UUID `submission_key` and the edit `prompt`. Poll or recover with the same UUID. Restore only from `status: "completed"`. Pass restore's `preview` object to `protected_edit`, adding `include_proposed: true` and `include_difference: true`. Check preview's `input_sha256` against the pinned base, mask, exclusions and restored `donor.sha256`. For apply, start from restore's preview arguments, remove `save_review_receipt`, set `stage: "apply"` and `confirmed: true`, and copy preview's `review_id`, `review_receipt` and `apply_key`. Supply `owner_approval` with `scope: "reviewed_protected_edit"`, `review_sha256` from the receipt, and the actual owner's `evidence`. Save apply's `output_path`, `output_sha256` and receipt. See the [full protected generation call sequence](../mcp-guides/regional_generation.md) for direct replay and the older two-reference workflow.

```json
{"name":"review_images","arguments":{"base_path":"<target.path>","result_path":"<apply.output_path>","mask_path":"<mask.mask_path>","exclusions_path":"<mask.exclusions_path>","expected_size":[1536,1536],"require_unchanged_alpha":true,"crop_boxes":[[28,38,52,62]],"native_crops":[{"path":"<apply.output_path>","box":[28,38,52,62],"label":"Candidate"}],"views":["overlay","difference"],"image_output":"native-1"}}
{"name":"inspect_file","arguments":{"root":"job","path":"<apply.output_path>","expected_sha256":"<apply.output_sha256>","crop":[28,38,52,62],"pixels":[[29,40],[30,40],[50,40]]}}
{"name":"inspect_file","arguments":{"root":"job","path":"<review.artifacts.evidence_path>","preview":false}}
```

Require `checks.passed`, zero `verification.changed_pixels_outside`, and a native crop with the requested `preview.box` and dimensions. Review the saved comparison, difference and native crops. Save the `path` and `sha256` from `artifacts.comparison`, `artifacts.views.difference`, `artifacts.native_crops[]` and the reopened report.

## Record and export

```json
{"name":"record_edit","arguments":{"project_id":"daisy","job_id":"master-body","record_id":"regional-front","version":1,"provenance":{"phase":"verified","candidate":{"root":"job","path":"<apply.output_path>","sha256":"<apply.output_sha256>"},"sources":[{"role":"regional-authority","ref":{"root":"job","path":"<authority.job_path>","sha256":"<authority.sha256>"},"authority":"<registry asset ID>","scope":"<approved scope>","status":"APPROVED_REGIONAL_ONLY"}],"technical":{"state":"passed","candidate":{"root":"job","path":"<apply.output_path>","sha256":"<apply.output_sha256>"},"independent_verification":{"root":"job","path":"<report.path>","sha256":"<report.sha256>"}},"next_action":{"action":"verify-export","instruction":"Export and reopen the reviewed front candidate and QC files by exact hash."}}}}
{"name":"export_job_results","arguments":{"project_id":"daisy","job_id":"master-body","outputs":[{"role":"candidate","job_path":"<apply.output_path>","expected_sha256":"<apply.output_sha256>","destination":"01_Character_Masters/Hips_Pelvis_and_Glutes/Candidates/Master_Hips_Pelvis_Glutes_Front_v.1.2-r01.png"},{"role":"comparison","job_path":"<comparison.path>","expected_sha256":"<comparison.sha256>","destination":"01_Character_Masters/Hips_Pelvis_and_Glutes/QC/Front_Comparison.png"}]}}
{"name":"inspect_file","arguments":{"root":"project","path":"<export.outputs[].destination>","expected_sha256":"<export.outputs[].destination_sha256>","preview":false}}
```

Send each returned `write_arguments` to its originating tool. For `record_edit`, retain the written `record_ref`. For export, require `status: "complete"` and `state: "verified"` for every output. Independently reopen the destination and retain its observed file SHA-256. Repeat for all eight members and export QC evidence to the QC grant. Append `record_edit` version 2 with `previous_sha256` from version 1, the complete provenance snapshot with `phase: "exported"`, the verified project refs in `export_pins` and the next action. Reopen the latest record in a fresh MCP session with `inspect_file` using its root, path and hash. Carry forward `json.provenance.next_action`. Record technical and artistic decisions separately.

## Seal the first review and publish

Use the following `prepare_approval_set` call with each candidate's verified project path and hash. Keep the listed seven native card members. A single native strip of eight panels exceeds the 16,777,216-pixel strip budget.

```json
{
  "name": "prepare_approval_set",
  "arguments": {
    "project_id": "daisy",
    "release_root": "01_Character_Masters/Hips_Pelvis_and_Glutes",
    "release_version": "v1.2",
    "candidates_path": "01_Character_Masters/Hips_Pelvis_and_Glutes/Candidates",
    "expected_member_ids": [
      "front",
      "front-right",
      "right",
      "rear-right",
      "rear",
      "rear-left",
      "left",
      "front-left"
    ],
    "selection": [
      {
        "member_id": "front",
        "source_path": "01_Character_Masters/Hips_Pelvis_and_Glutes/Candidates/Master_Hips_Pelvis_Glutes_Front_v.1.2-r01.png",
        "sha256": "<front SHA-256>",
        "published_filename": "Master_Hips_Pelvis_Glutes_Front_v.1.2.png",
        "source_revision": "r01"
      },
      {
        "member_id": "front-right",
        "source_path": "01_Character_Masters/Hips_Pelvis_and_Glutes/Candidates/Master_Hips_Pelvis_Glutes_Front_Right_v.1.2-r01.png",
        "sha256": "<front-right SHA-256>",
        "published_filename": "Master_Hips_Pelvis_Glutes_Front_Right_v.1.2.png",
        "source_revision": "r01"
      },
      {
        "member_id": "right",
        "source_path": "01_Character_Masters/Hips_Pelvis_and_Glutes/Candidates/Master_Hips_Pelvis_Glutes_Right_v.1.2-r01.png",
        "sha256": "<right SHA-256>",
        "published_filename": "Master_Hips_Pelvis_Glutes_Right_v.1.2.png",
        "source_revision": "r01"
      },
      {
        "member_id": "rear-right",
        "source_path": "01_Character_Masters/Hips_Pelvis_and_Glutes/Candidates/Master_Hips_Pelvis_Glutes_Rear_Right_v.1.2-r01.png",
        "sha256": "<rear-right SHA-256>",
        "published_filename": "Master_Hips_Pelvis_Glutes_Rear_Right_v.1.2.png",
        "source_revision": "r01"
      },
      {
        "member_id": "rear",
        "source_path": "01_Character_Masters/Hips_Pelvis_and_Glutes/Candidates/Master_Hips_Pelvis_Glutes_Back_v.1.2-r01.png",
        "sha256": "<rear SHA-256>",
        "published_filename": "Master_Hips_Pelvis_Glutes_Back_v.1.2.png",
        "source_revision": "r01"
      },
      {
        "member_id": "rear-left",
        "source_path": "01_Character_Masters/Hips_Pelvis_and_Glutes/Candidates/Master_Hips_Pelvis_Glutes_Rear_Left_v.1.2-r01.png",
        "sha256": "<rear-left SHA-256>",
        "published_filename": "Master_Hips_Pelvis_Glutes_Rear_Left_v.1.2.png",
        "source_revision": "r01"
      },
      {
        "member_id": "left",
        "source_path": "01_Character_Masters/Hips_Pelvis_and_Glutes/Candidates/Master_Hips_Pelvis_Glutes_Left_v.1.2-r01.png",
        "sha256": "<left SHA-256>",
        "published_filename": "Master_Hips_Pelvis_Glutes_Left_v.1.2.png",
        "source_revision": "r01"
      },
      {
        "member_id": "front-left",
        "source_path": "01_Character_Masters/Hips_Pelvis_and_Glutes/Candidates/Master_Hips_Pelvis_Glutes_Front_Left_v.1.2-r01.png",
        "sha256": "<front-left SHA-256>",
        "published_filename": "Master_Hips_Pelvis_Glutes_Front_Left_v.1.2.png",
        "source_revision": "r01"
      }
    ],
    "overview": [
      {
        "member_id": "front",
        "label": "front"
      },
      {
        "member_id": "front-right",
        "label": "front-right"
      },
      {
        "member_id": "right",
        "label": "right"
      },
      {
        "member_id": "rear-right",
        "label": "rear-right"
      },
      {
        "member_id": "rear",
        "label": "rear"
      },
      {
        "member_id": "rear-left",
        "label": "rear-left"
      },
      {
        "member_id": "left",
        "label": "left"
      },
      {
        "member_id": "front-left",
        "label": "front-left"
      }
    ],
    "native_overview_member_ids": [
      "front",
      "front-right",
      "right",
      "rear-right",
      "rear",
      "rear-left",
      "left"
    ]
  }
}
```

Seal with the returned `write_arguments`. Take `review_manifest_path`, `review_manifest_sha256` and `manifest.native_overview.path` and `sha256` from the sealed result. Review all eight full-resolution candidate pins and the planned lossless native derivative with the owner. Build the first publication intent using those exact bytes and the owner-selected derivative destination. The example uses the tested regional card naming pattern.

```json
{"name":"plan_publication_intent","arguments":{"project_id":"daisy","release_root":"01_Character_Masters/Hips_Pelvis_and_Glutes","publication":{"publication_kind":"first","release_version":"v1.2","review_manifest_path":"<sealed.review_manifest_path>","review_manifest_sha256":"<sealed.review_manifest_sha256>","derived_files":[{"review_path":"<sealed.manifest.native_overview.path>","sha256":"<sealed.manifest.native_overview.sha256>","published_path":"01_Character_Masters/Hips_Pelvis_and_Glutes/Master_Hips_Pelvis_Glutes_Overview_v.1.2.png","role":"native_overview"}]}}}
```

Call `record_project_owner_decision` with those same arguments plus `publication_intent_sha256` from the intent response, a unique `request_id`, and the following attestation populated from actual approval of the exact intent.

```json
{"mode":"caller_attested","decision":"approve","scope":"release_and_derivatives","owner":"<actual owner>","date":"<YYYY-MM-DD>","instruction":"<actual approval instruction>"}
```

For `publish_approved_set`, put the fields from the intent request's `publication` object at the top level, add `project_id`, `release_root` and the returned `decision_ref`. Review the publication plan, then send its `write_arguments` to the same tool. Preserve the receipt and exact write call for retry. Check `verification.active_files`, `manifest_path` and `new_manifest_sha256`. First publication has null `previous_manifest_sha256` and `archive`. The legacy PNG and companion retain their pins.

## Governance and validation

Use the exact paths and operations advertised in full context. The first
regional release uses exact publication destinations. The registry IDs come
from the verified published bytes and are bound by the reviewed publication
plan. Obtain the current governance target hash with a read-only inspection or
the previous operation's verified `after_sha256`.

```json
{"name":"govern_project","arguments":{"project_id":"daisy","job_id":"master-body","expected_before_sha256":"<registry SHA-256>","operation":{"kind":"record_release_transition","target":"<granted registry path>","publication_plan_sha256":"<publication.plan_sha256>","manifest":{"path":"<publication.manifest_path>","sha256":"<publication.new_manifest_sha256>"},"member":{"asset_id":"<published member asset_id>","artifact":{"path":"<published member path>","sha256":"<published member SHA-256>"}}}}}
{"name":"govern_project","arguments":{"project_id":"daisy","job_id":"master-body","expected_before_sha256":"<checksum document SHA-256>","operation":{"kind":"update_checksum","target":"<granted checksum path>","artifact":{"path":"<published artifact path>","sha256":"<published artifact SHA-256>"},"previous_sha256":null}}}
{"name":"govern_project","arguments":{"project_id":"daisy","job_id":"master-body","expected_before_sha256":null,"operation":{"kind":"create_markdown","target":"00_Project_Management/Hips_Pelvis_and_Glutes_v.1.2_Publication.md","content":"<verified release report>"}}}
{"name":"govern_project","arguments":{"project_id":"daisy","job_id":"master-body","expected_before_sha256":"<decision document SHA-256>","operation":{"kind":"decision","target":"<granted decision path>","entry_id":"regional-source","disposition":"recorded","subject":"Regional source authority","rationale":"<verified legacy registry identity and approved scope>"}}}
{"name":"govern_project","arguments":{"project_id":"daisy","job_id":"master-body","expected_before_sha256":"<progress document SHA-256>","operation":{"kind":"record_publication_status","target":"99_Reconstruction/RECONSTRUCTION_PROGRESS.md","manifest":{"path":"<publication.manifest_path>","sha256":"<publication.new_manifest_sha256>"},"publication_plan_sha256":"<publication.plan_sha256>","receipt":{"path":"<publication.receipt_path>","sha256":"<publication.receipt_sha256>"}}}}
{"name":"discover_artifacts","arguments":{"scope":"release","path":"01_Character_Masters/Hips_Pelvis_and_Glutes","limit":4}}
{"name":"validate_project","arguments":{"project_id":"daisy","scope":{"mode":"release","release_root":"01_Character_Masters/Hips_Pelvis_and_Glutes"},"persist":false}}
```

Send each governance plan's exact `write_arguments`; require `status: "verified"`. Chain `after_sha256` for additional operations on the same target. Repeat registry updates for eight members and checksum additions for all eight members and the card. Reconnect and verify registry and Markdown by exact pins using `inspect_file`. Reopen the granted checksum inventory with `inspect_file` and use its `text` and `sha256` fields to verify the retained legacy entry and all new entries. The release validator confirms supported release checks and panel readback. For the 10,752 × 1,536 native card use `inspect_file` with `mode: "hash"` and the exact derivative pin. Verify the legacy PNG, companion and supporting references by their original pins. Validate Body on the same connection by selecting its own exact release root.

```json
{"name":"validate_project","arguments":{"project_id":"daisy","scope":{"mode":"release","release_root":"01_Character_Masters/Master Character/Master Body"},"persist":false}}
```

## What was qualified

The disposable public MCP tests cover the configured binding, mapped authority, candidate and QC discovery, color overlay, native comparisons and crops, versioned record and fresh-client readback, hash-derived registry governance, and eight full-resolution published targets. The configured `reference_inpaint` path uses a fake ComfyUI backend that returns deterministic 512 × 512 pixels. It verifies staging, receipt binding, inverse placement and protected apply/replay at 1536 × 1536. The separate public `qwen_reference` test also uses a synthetic backend. Neither exercises real model inference, hardware throughput, or artistic fidelity. Native 1536 × 1536 model output remains unqualified because the test executes a 512 × 512 regional recipe against a synthetic backend and production model access was outside this assignment. Production HTTPS verified binding discovery, the registry catalogue and all registry files, plan-only staging, and authorized read-only validation. The disposable mutation and independent live read-only checks complete the engineering work. The regional manifest remains unavailable before first publication. Owner art, the actual owner decision, first publication and external ChatGPT connector acceptance remain separate. See the [final engineering acceptance](regional-lifecycle-acceptance.md#final-engineering-acceptance).
