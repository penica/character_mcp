# Deployed pilot acceptance

[Issue #33](https://github.com/penica/character_mcp/issues/33) · [Public MCP runbook](../mcp-guides/pilot-phase-4-acceptance.md) · [Validation bootstrap](https://mcp.hp-z4.penic.net/character-validation/mcp)

The disposable service is running build `d4e37e712079a9da50f6cc5536ccc52f128aac59`, contract `1.0`, from [PR #40](https://github.com/penica/character_mcp/pull/40). Both MCP SDK 2.3.0 and upstream pin `77001c96` passed 180 tests with one SDK-specific skip each. Older fixture manifests and configuration reopened byte-identically on both SDKs. PR #39 supplied the combined implementation. The upgrade revalidated the same Travel Kit review ID, input pins and decoded proposal digest, plus the same two earlier publication manifest pins. Production artwork and the production service were left as found.

## Evidence and remaining approvals

| Check | Developer harness | Deployed HTTPS MCP | Evidence |
| --- | --- | --- | --- |
| T01 Discovery | PASS | PASS | Fresh bootstrap, assigned binding, context and advertised capabilities, canonical workflow and registered tool discovery. The 21 tool names are listed below. |
| T02 Exact inspection | PASS | PASS | Pinned project and job files, manifests, masks, and five saved preview images independently reopened. |
| T03 Native crop | PASS | PASS | A 3×2 native crop enlarged to 6×4 with all blocks identical to their corresponding native sample. Wrong pin and out-of-bounds requests rejected. |
| T04 Incoming coverage | PASS | PASS | Two incoming donor pixels, zero clipped or excluded. |
| T05 Outgoing coverage | PASS | BLOCKED | Preview found one missed original sample at [5,2], with bbox [5,2,6,3), and selected the strict failure. The confirmed rejection probe awaits explicit authorization. |
| T06 Mask refinement | PASS | PASS | Pinned prior revision, only [5,2] added, difference artifact reopened, wrong prior pin rejected. |
| T07 Inward feather | PASS | PASS | Six nonzero samples matched the oracle and every excluded or off-permission pixel had zero opacity. |
| T08 Exact preview and apply | PASS | BLOCKED | Preview matched the independent decoded digest and changed exactly five RGB pixels. Unconfirmed apply was rejected; confirmed apply awaits approval. |
| T09 Smaller silhouette removal | PASS | BLOCKED | Exact proposal matched all restored samples. Independently reopening an applied result awaits approval. |
| T10 Flat background restoration | PASS | BLOCKED | Proposal matched the exact flat background oracle. Strict preparation blocked an unresolved old-only pixel. Applied-byte readback awaits approval. |
| T11 Single partial-opacity blend | PASS | BLOCKED | The proposed decoded digest matched the single-blend oracle. Apply and independent native readback await approval. |
| T12 Exclusions and base alpha | PASS | BLOCKED | Proposed outside, exclusion and alpha change counts were all zero. Applied-byte readback awaits approval. |
| T13 Alpha replay | PASS | BLOCKED | Local Streamable HTTP matched decoded and encoded output on a fixture-confirmed protected edit. Deployed replay awaits an applied result. |
| T14 Diagnostic review | PASS | PASS | Three ordered labeled panels, exact checks, a native detail crop, and verified file and decoded digests for the saved proposal. |
| T15 Persistent record | PASS | PASS | A fresh MCP connection reopened the immutable record and read its next action. Verified candidate provenance remains part of the approval-dependent run. |
| T16 Export and independent readback | PASS | PASS | The exact synthetic publication candidate was exported in the separate lifecycle run. Four indexed proposal artifacts were verified independently in a fresh session. The Travel Kit candidate export awaits apply. |
| T17 Separate-root publication | PASS | BLOCKED | API sealed all three exact packets. The external overview packet used a fresh public fixture with precise grants. The prior and new release bytes will be verified after the three owner publication decisions. |
| T18 Retries and recovery | PASS | BLOCKED | Deployed generation, record, bundle, revision-preparation, replay and packet retries preserved pins. Fault injection passed in the harness. A deployed publication retry awaits approval. |
| T19 Alternate layout | PASS | PASS | Travel Kit preparation produced three verified next-minor seeds in its separate working folder. All three archived files, including AppleDouble, were independently rehashed after the upgrade. The active manifest stayed pinned. |
| T20 Existing callers | PASS | PASS | Legacy RGB replay and raw fixture digest, overlay-only edit response, coordinate validation and supported schemas passed. |

The solid-color run produced the exact 3×2 PNG and reconciled its recorded graph against live ComfyUI history. The Qwen run produced a 256×256 PNG and verified three ordered input pins, a matching live graph and an identical status retry. The actual Qwen PNG passed alignment into a protected preview with two intended RGB changes and zero off-permission, exclusion or alpha changes. The Qwen preview remains a diagnostic. The owner-facing Travel Kit oracle uses its separately pinned deterministic fixture.

| Pending decision | Exact pin | Scope |
| --- | --- | --- |
| Travel Kit protected apply | `58f09873a3b3c3d1deca3e5ab74e0ae668767c28fad863422b4befcf30dde607` | Apply the exact reviewed synthetic proposal, then verify saved pixels and export the candidate. |
| Test Set v1.2 supersession | `5362aefd9d1935449a089ac95ae579df1f23201f5ee5963ad7e80d07f605d4d8` | Publish the two selected synthetic members and reviewed overview, then verify superseded archive and retry. |
| First Set v1.0 initial publication | `1bf77d5bbe390685da09bd06ad031f23dd527ca4c6b433b8121839319427aed5` | Publish the one selected synthetic member and reviewed overview, without a prior archive. |
| External Overview Set v1.2 supersession | `f12306741f4beb324c549420d3cbe93f0fd06dc07f8e17ae8c46795c607c9469` | Publish the reviewed synthetic member and externally located overview, with retirement and archive readback. |

Validation endpoints for individual runs, write arguments and receipts stay with the coordinator. Continue from each independently pinned packet after the actual owner decision. The negative confirmed coverage probe follows the separate authorization step in the runbook.

## Callable validation inventory

`align_reference`, `artifact_source_packet`, `artifact_stage_packet`, `artifact_verify_replay`, `build_edit_mask`, `comfy_generate`, `discover_artifacts`, `export_job_results`, `get_context`, `get_fixture_manifest`, `get_tool_guide`, `inspect_file`, `inspect_fixture_file`, `prepare_approval_set`, `prepare_candidates`, `prepare_donor`, `protected_edit`, `publish_approved_set`, `record_edit`, `review_images`, `stage_project_inputs`.
