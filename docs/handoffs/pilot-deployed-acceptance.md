# Deployed pilot acceptance

[Issue #33](https://github.com/penica/character_mcp/issues/33) · [Public MCP runbook](../mcp-guides/pilot-phase-4-acceptance.md) · [Validation bootstrap](https://mcp.hp-z4.penic.net/character-validation/mcp)

The disposable service is running build `d4e37e712079a9da50f6cc5536ccc52f128aac59`, contract `1.0`, from [PR #40](https://github.com/penica/character_mcp/pull/40). Both MCP SDK 2.3.0 and upstream pin `77001c96` passed 180 tests with one SDK-specific skip each. Older fixture manifests and configuration reopened byte-identically on both SDKs. PR #39 supplied the combined implementation. The upgrade revalidated the same Travel Kit review ID, input pins and decoded proposal digest, plus the same two earlier publication manifest pins. Production artwork and the production service were left as found.

## Final evidence

| Check | Developer harness | Deployed HTTPS MCP | Evidence |
| --- | --- | --- | --- |
| T01 Discovery | PASS | PASS | Fresh bootstrap, assigned binding, context and advertised capabilities, canonical workflow and registered tool discovery. The 21 tool names are listed below. |
| T02 Exact inspection | PASS | PASS | Pinned project and job files, manifests, masks, and five saved preview images independently reopened. |
| T03 Native crop | PASS | PASS | A 3×2 native crop enlarged to 6×4 with all blocks identical to their corresponding native sample. Wrong pin and out-of-bounds requests rejected. |
| T04 Incoming coverage | PASS | PASS | Two incoming donor pixels, zero clipped or excluded. |
| T05 Outgoing coverage | PASS | PASS | The authorized confirmed probe returned outgoing_outside_permission for [5,2]. All 24 discovered job inventory paths stayed identical and the error returned no output_path. |
| T06 Mask refinement | PASS | PASS | Pinned prior revision, only [5,2] added, difference artifact reopened, wrong prior pin rejected. |
| T07 Inward feather | PASS | PASS | Six nonzero samples matched the oracle and every excluded or off-permission pixel had zero opacity. |
| T08 Exact preview and apply | PASS | PASS | Saved PNG SHA-256 matched the reviewed PNG byte-for-byte. The independent decoded-pixel digest and counts matched. The deployed unconfirmed probe was rejected. Confirmed stale-review scenarios were covered by the developer harness. |
| T09 Smaller silhouette removal | PASS | PASS | Reopened saved output matched the independently authored full-image oracle and all sampled restored positions. A separate live Qwen PNG passed alignment into a protected preview. |
| T10 Flat background restoration | PASS | PASS | Three old-only pixels reopened as exact RGB [20,40,60]. The designated clean background stayed unchanged. Earlier strict preparation blocked the unresolved old-only pixel. |
| T11 Single partial-opacity blend | PASS | PASS | Native [3,2] reopened as [125,90,50,177], matching the independently calculated 64/255 blend with unchanged alpha. |
| T12 Exclusions and base alpha | PASS | PASS | The applied output and diagnostic review found zero changes outside permission or inside exclusions and zero base-alpha changes. The excluded latch reopened as [8,160,96,91]. |
| T13 Alpha replay | PASS | PASS | protected_composite_v1 independently matched both the file SHA-256 and the decoded-pixel digest. The replay evidence packet was written and read back. |
| T14 Diagnostic review | PASS | PASS | Three ordered labeled panels, exact checks, a native detail crop, and verified file and decoded digests for the saved proposal. |
| T15 Persistent record | PASS | PASS | Two versions for the applied candidate were verified. A fresh session reopened both records and recovered await-selection from version 2. An alternate version 1 returned version_conflict. |
| T16 Export and independent readback | PASS | PASS | Fresh HTTPS session verified the exact Travel Kit candidate, diagnostic comparison, sealed record, controlled Markdown summary and index. Two native preview blocks and the complete receipt were returned. |
| T17 Separate-root publication | PASS | PASS | Three exact owner-approved packets published. Fresh sessions reopened active manifests, members, overviews, prior manifests and all applicable archives. The prior external overview was retired after archive verification. |
| T18 Retries and recovery | PASS | PASS | Fresh sessions reproduced all three publication receipts. Record, export, generation, replay, review sealing and candidate preparation retries were verified. Conflicting candidate bytes were rejected. Interruption and concurrency fault injection ran on local synthetic fixtures. |
| T19 Alternate layout | PASS | PASS | Travel Kit preparation produced three verified next-minor seeds in its separate working folder. All three archived files, including AppleDouble, were independently rehashed after the upgrade. The active manifest stayed pinned. |
| T20 Existing callers | PASS | PASS | Legacy RGB replay and raw fixture digest, overlay-only edit response, coordinate validation and supported schemas passed. |

The solid-color run produced the exact 3×2 PNG and reconciled its recorded graph against live ComfyUI history. The Qwen run produced a 256×256 PNG and verified three ordered input pins, a matching live graph and an identical status retry. The actual Qwen PNG passed alignment into a protected preview with two intended RGB changes and zero off-permission, exclusion or alpha changes. The Qwen preview remains a diagnostic. The owner-facing Travel Kit oracle uses its separately pinned deterministic fixture.

## Approved actions and verified outputs

The owner authorized only the five exact disposable actions after independent inspection. No production service or Daisy artwork change was authorized or made.

| Action | Reviewed pin | Verified result |
| --- | --- | --- |
| Travel Kit protected apply | `58f09873a3b3c3d1deca3e5ab74e0ae668767c28fad863422b4befcf30dde607` | `Working/Travel Kit/case_v.1.2-r02.png`, file SHA-256 `673c813abaaeec14accea2faef8116cbd27597b342bccb76f6f120691c73c03d`. Decoded SHA-256 `228e172ea9804f19985d61644416bac38e05c0f2ba3b9ad3d324fe84174c725b`. Five RGB changes, zero outside, exclusion and alpha changes. |
| Strict rejection probe | `ff86668c2a59f5c18436a98a2dd1129f73d60457734339514ec9de26ba7ae004` | Rejected for `outgoing_outside_permission`, no candidate path, inventory unchanged. |
| Test Set v1.2 supersession | `5362aefd9d1935449a089ac95ae579df1f23201f5ee5963ad7e80d07f605d4d8` | Active manifest `800f0fe385baaba24f00b2d2a309ef8520459100473100a40752e1fb5f2d8e61`. Verified selected front, carried-forward rear and reviewed overview. Prior manifest, both members and prior overview verified in the v1.1 archive. |
| First Set v1.0 initial publication | `1bf77d5bbe390685da09bd06ad031f23dd527ca4c6b433b8121839319427aed5` | Active manifest `c8c8bbd5138b596af47e13245e53536dfbc72312572808830d65519d493525ed`. Verified emblem and overview. No prior manifest or archive. |
| External Overview Set v1.2 supersession | `f12306741f4beb324c549420d3cbe93f0fd06dc07f8e17ae8c46795c607c9469` | Active manifest `09b717fc6c10946adc967b3db86e35c6019e9993973be6201abd8b6532a620b4`. Verified badge, replacement external overview, archived prior manifest, prior badge and prior external overview. Rejected ungranted prefix and wrong digest, and confirmed retirement and identical retry. |

## Scope and rollout

Disposable HTTPS acceptance is complete. A production rollout remains a separate decision. Start with a read-only smoke check on the intended production binding. Enable lifecycle writes only for the operator-authorized release scope after checking existing manifests, destinations, and exact external derivative grants. Preserve the previous service definition and prepared rollback. Repeat contract discovery and pinned readback after deployment.

The deployed exercise did not inject faults into a running service. Interruption, contention, and manifest-switch fault coverage comes from the isolated developer harness. Qwen receipt and placement used synthetic inputs. Image quality and artistic approval for a Daisy revision remain separate. Codex used MCP workflow discovery. Native SEP-2640 skill discovery remains client-dependent.

## Callable validation inventory

`align_reference`, `artifact_source_packet`, `artifact_stage_packet`, `artifact_verify_replay`, `build_edit_mask`, `comfy_generate`, `discover_artifacts`, `export_job_results`, `get_context`, `get_fixture_manifest`, `get_tool_guide`, `inspect_file`, `inspect_fixture_file`, `prepare_approval_set`, `prepare_candidates`, `prepare_donor`, `protected_edit`, `publish_approved_set`, `record_edit`, `review_images`, `stage_project_inputs`.
