# Phase 4 pilot acceptance

Use the [pilot requirements](../handoffs/production-pilot-improvements.md) and
[canonical acceptance guide](acceptance.md). The calls below target the combined
contracts. Confirm each capability against the actual endpoint before use.
Run on two independent disposable validation runs, each with a separate
job root and project root. Use run A for the 7×5 Travel Kit repair, record and
bundle. Use run B for the 11×9 Test Set supersession, First Set first publication
and legacy RGB fixture. Use additional fresh runs for destructive fault tests.
The production artwork trial has its own acceptance and owner decisions.

The [combined Travel Kit regression](travel-kit-release-candidate.md) also
carries the same restored candidate through synthetic lifecycle on a disposable
operator-enabled binding. Keep run B and any production approval-gate
fixtures fresh and unapproved until their own explicit decision.

Each object below is the argument body for the named tool. Save aliases from
`structuredContent`. Replace a whole `"@Alias.field"` with the field value,
including an object, array or number when applicable. Brackets select a
zero-based array item or a quoted object key. When instructed to
override fields, copy the saved resolved arguments and change exactly those
fields before sending. Keep the resolved requests, file pins, image blocks and
responses with the run ID. For every pinned file read call `inspect_file`
using the correct `root`, the file's `path`, and its `sha256` as
`expected_sha256`.

## T01 · Discover the binding and authority

Initialize Streamable HTTP on the validation bootstrap, capture `tools/list`,
call `get_context` and `open_validation_run` with `{}`, then initialize a
fresh session at the returned `endpoint`. Repeat provisioning for B and
use B's own aliases and pins throughout that run. On each run capture
`tools/list` including schemas, execute the returned `first_call`, then save the result of
`get_context({"detail":"full"})` as C. Call `get_fixture_manifest({})` as F. Confirm the run ID,
server version, validation environment, binding IDs, advertised path bases,
authorized destinations and actual tool list. Save the client and protocol
versions. Fetch the guide for each capability used with
`get_tool_guide({"tool_name":"protected_edit"})`, replacing the name for each
tool. Record the advertised contract versions, including any discrepancy with
the schemas. Stop writes if the validation binding cannot be established.

Call `discover_artifacts` on A with each of these argument objects.

```jsonl
{"scope":"release","path":"Props/Travel Kit","limit":1}
{"scope":"candidate","path":"Working/Travel Kit"}
{"scope":"qc"}
{"scope":"job","path":"fixtures"}
{"scope":"asset","asset_id":"props/case.png"}
```

On paged results, call again with `offset: next_offset` until null. Require
`status: "ok"`, the three release members in manifest order, the original
manifest pin, and a verified Asset entry whose `path`, `expected_sha256`
and `sha256` match `F.asset_refs.travel_kit_case` (or
`F.lifecycle.prop_release.members[0]` on a fixture with the same mapping).
Record the returned authority and its scope. If an authorized Asset MCP
category listing is available, compare the exact ID and any published pin.
Record that external cross-check separately. Inspect the mapped project file.
The following stage plan must resolve the same mapping without guessing paths.

```json
{"project_id":"@C.project_id","job_id":"@C.job_id","inputs":[{"role":"case-authority","asset_id":"props/case.png","expected_sha256":"@F.lifecycle.prop_release.members[0].sha256"}]}
```

Repeat Asset discovery with `asset_id: "props/unmapped.png"`. Require `code: "unmapped_asset"` and blocked
resolution and no mapped entry. Also ask for `scope: "release", path: "Working/Travel Kit"`
and require rejection. Check `C.capabilities.discovery` and
`C.authorized_destinations` against the observed scopes and root checks.

## T02–T03 · Inspect pinned inputs and native pixels

On A call `inspect_file` with each of the following.

```jsonl
{"root":"project","path":"@F.pilot.project_base.path","expected_sha256":"@F.pilot.project_base.sha256","pixels":[[0,0],[3,1],[5,2]]}
{"root":"project","path":"@F.lifecycle.prop_release.active_manifest.path","expected_sha256":"@F.lifecycle.prop_release.active_manifest.sha256"}
{"root":"job","path":"@F.pilot.expectations_ref.path","expected_sha256":"@F.pilot.expectations_ref.sha256"}
```

<!-- phase-1:crop -->
```json
{"root":"job","path":"@F.pilot.job.raw_donor.path","expected_sha256":"@F.pilot.job.raw_donor.sha256","pixels":[[3,2],[4,1]],"crop":[2,1,5,3],"magnification":2}
```

Check the base pin against the job copy, `image.mode: "RGBA"`, 7×5 dimensions,
alpha and ICC metadata, `json.members` (case, strap, latch), and equality of
the expectations document's `json` with `F.pilot.expectations`. Inspect the
job refs under `F.pilot.job` used below, including all masks and opacity.
The last call must return `image.samples[].value` of `[200,120,20,128]` and
`[240,16,192,255]`, `preview.origin: [2,1]`, and a 6×4 native PNG.
Repeat with magnification 1 and compare each of the six native pixels to
its 2×2 block. Verify each PNG block against `preview.sha256`. Repeat with
`expected_sha256: "@F.negative_requests.wrong_sha256"` and require
`hash_mismatch`. A crop extending past x=7 must return `invalid_region`.

## T04–T05 · Measure incoming and outgoing coverage

Save this A call to `protected_edit` as the Raw arguments.

```json
{"stage":"preview","base_path":"@F.pilot.job.base.path","mask_path":"@F.pilot.job.permission.path","exclusions_path":"@F.pilot.job.exclusion.path","donor_path":"@F.pilot.job.raw_donor.path","source_feature_path":"@F.pilot.job.source_feature.path","donor_feature_path":"@F.pilot.job.donor_feature.path","donor_blend":"alpha","include_proposed":true,"required_clear":["outgoing_outside_permission"]}
```

Require `status: "awaiting_review"`, `donor_coverage.meaningful_pixels: 2`,
and `feature_coverage.regions.incoming_outside_effective_permission` and
`incoming_over_exclusions` both `{"pixels":0,"bbox":null}`.
`feature_coverage.regions.outgoing_outside_permission` must be
`{"pixels":1,"bbox":[5,2,6,3]}`. Require that condition in
`feature_coverage.failures`. Render the `coverage_overlay` artifact with
its legend. Record the job inventory before and after the apply probe.

### Synthetic edit approval gate

Before every `protected_edit` apply, including expected rejections using
`confirmed: true`, present the exact preview, pins, counts, coverage and
review ID and obtain explicit authorization for that disposable test.
For the strict negative, obtain authorization to exercise the rejection
with the displayed failure. With that authorization, repeat Raw with
`stage: "apply"`, `confirmed: true` and `review_id` from its preview. Require
an MCP error naming `outgoing_outside_permission` and no new candidate.
If authorization is pending, mark apply-dependent checks BLOCKED and keep
the preview evidence. The regression harness uses a synthetic attestation in
its own disposable fixture.

## T06–T07 · Revise the mask and verify inward opacity

Call `build_edit_mask` on A and save the built result as M0.

```json
{"source_path":"@F.pilot.job.base.path","editable":[{"stroke":[[1,2],[4,2]],"width_px":1},{"stroke":[[3,1],[4,1]],"width_px":1}]}
```

Verify M0's `mask_sha256` or full native L samples against the fixture's raw
`permission`. Revise as M1.

```json
{"source_path":"@F.pilot.job.base.path","prior_definition":{"path":"@M0.evidence_path","sha256":"@M0.evidence_sha256"},"refinement":{"add":[{"stroke":[[4,2],[5,2]],"width_px":1}]}}
```

Read back M0 and M1 using `mask_path` and `mask_sha256`. Compare every native
sample of M1 to `F.pilot.job.refined_permission`. The sole addition is [5,2].
Verify `definition_ref`, `difference_path` / `difference_sha256` and the
saved `json.difference_counts` with `permission_added: 1` and zero
`permission_removed`, `opacity_changed` and `exclusions_changed`. Retry the revision with the wrong prior
definition pin and require an MCP error with the original definition intact.

Branch from M1 for the feather probe, save as Feather.

```json
{"source_path":"@F.pilot.job.base.path","prior_definition":"@M1.definition_ref","exclusions":[{"stroke":[[3,1],[3,1]],"width_px":1}],"refinement":{"feather_px":2}}
```

Read `opacity_path` with `opacity_sha256` as a native L PNG. The complete
7×5 oracle is 127 at [4,1] and [1,2] through [5,2], 0 everywhere else
(including [3,1]). Every permitted point is one square-neighborhood step
from a zero, giving floor(255/2). Compare all pixels against the permission
and exclusion PNGs and require zero opacity outside effective permission.
Keep this diagnostic ramp separate from the donor's alpha recipe below.

## T08 · Check exact preview, apply and stale review

Call `protected_edit` on A with these baseline inputs.

<!-- phase-1:preview -->
```json
{"stage":"preview","base_path":"@F.pilot.job.base.path","mask_path":"@F.pilot.job.permission.path","exclusions_path":"@F.pilot.job.exclusion.path","donor_path":"@F.pilot.job.prepared_input.path","donor_feature_path":"@F.pilot.job.donor_feature.path","opacity_path":"@F.pilot.job.opacity.path","donor_blend":"alpha","include_proposed":true,"include_difference":true,"review_boxes":[[0,0,6,3]]}
```

Compare `proposed_pixel_sha256` to `F.pilot.expectations.initial.decoded_pixel_sha256`.
Render original, overlay, proposed, comparison, difference and native detail
artifacts through `artifacts[].content_index` (zero-based in the full
`content` array, including its initial text block). Reopen by job `path` and
file `sha256`. After the synthetic edit gate, copy these resolved arguments
with `stage: "apply"`, `confirmed: true`, and the preview's `review_id`.
First add `coverage_threshold: 17` to a copy and require a fresh-preview error
with no output. Submit the approved unmodified apply arguments and require
`status: "verified"`, `counts.changed_rgb_pixels: 4`, and the same oracle
digest in `output_pixel_sha256`. Reopen `output_path` with `output_sha256`
and compare `image.pixel_sha256` and the oracle's samples.

## T09–T12 · Prepare, restore and independently verify the generated edit

On A call `prepare_donor` with the following and save as D.

```json
{"base":"@F.pilot.job.base","donor":"@F.pilot.job.raw_donor","permission":{"path":"@M1.mask_path","sha256":"@M1.mask_sha256"},"source_feature":"@F.pilot.job.source_feature","donor_feature":"@F.pilot.job.donor_feature","preservation":"@F.pilot.job.deliberate_preservation","exclusions":"@F.pilot.job.exclusion","matte":"@F.pilot.job.opacity","restoration":"solid_color","solid_color":"#14283c","external_restoration":"@F.pilot.job.restoration_region","feather_width":0,"strict":true}
```

The authorized flat patch covers only the three known synthetic backdrop
points. Require `prepared`, `restoration_rgb_exact: true`, and
`regions.old_only` and `regions.restored` both
`{"pixels":3,"bbox":[1,2,6,3]}`, with zero `regions.unresolved.pixels`.
Check that the restored mask selects exactly [1,2], [4,2], [5,2].
At those points the prepared donor is [20,40,60,255]. Raw [4,1] is
[240,16,192,255], but its prepared alpha is 0. Require zero prepared alpha
also at excluded [3,1]. For the unresolved-material negative, repeat with
`restoration: "preserve_base"` and remove `solid_color` and
`external_restoration`. Require `blocked`, three unresolved pixels and
`next_call: null`. Also repeat the positive with original permission from
`F.pilot.job.permission` to require one unresolved point, [5,2], and a null
handoff. Restore the authorized geometry and support before applying.

At [3,2], the raw donor alpha and matte are both 128. Their product divided
by 255 rounds to 64 in `artifacts.effective_alpha`. Blending stored RGB
[200,120,20] over [100,80,60] with 64/255 yields [125,90,50] by nearest
integer rounding. Base alpha remains 177. At [2,2] the weight is 255 and
the result is [200,120,20,177]. Submit `D.next_call.arguments` verbatim to
`D.next_call.name`. Compare its `input_sha256` to
`D.next_call.input_sha256` and its `proposed_pixel_sha256` to both
`D.next_call.proposed_pixel_sha256` and the independent restored oracle.
Require zero `feature_coverage.regions.unresolved_old_only.pixels` and no
strict failures. The generated donor already carries the matte. Sending
`opacity_path` again would attenuate the sample twice.

After the synthetic edit gate, use the handoff arguments with
`stage: "apply"`, `confirmed: true` and the preview's `review_id`. Save
the verified response as Apply. Reopen using `inspect_file`.

```json
{"root":"job","path":"@Apply.output_path","expected_sha256":"@Apply.output_sha256","pixels":[[0,0],[3,1],[4,1],[1,2],[2,2],[3,2],[4,2],[5,2]]}
```

The independent 7×5 oracle is [20,40,60,203] everywhere except [0,0]
[32,96,160,0], [3,1] [8,160,96,91] and y=2 at x=1 through 5, where
alpha is 177 and RGB is respectively backdrop, [200,120,20], [125,90,50],
backdrop, backdrop. The initial result differs only at [5,2], where
[100,80,60,177] remains. Hash the oracle as ASCII
`character-mcp-pixels-v1` and `RGBA`, each terminated by NUL, then width
and height as unsigned big-endian 32-bit integers, then the native row-major
samples. Compare to the independently authored
`F.pilot.expectations.restored.decoded_pixel_sha256`, the pinned
`F.pilot.job.expected_restored` image readback, `Apply.output_pixel_sha256`
and the reopened `image.pixel_sha256`. Compare full before/after planes to
the oracle. Five RGB pixels changed. Require `counts.changed_pixels_outside`,
`counts.changed_exclusion_pixels` and `counts.changed_alpha_pixels` all
zero, including unchanged hidden RGB at [0,0].

## T13 · Replay the protected composite

On A call `artifact_verify_replay` using this plan. Keep the resolved
arguments as ReplayArgs.

```json
{"task_id":"travel-kit-alpha","check_kind":"offline_fixture","recipe_id":"protected_composite_v1","base_ref":"@F.pilot.job.base","patch_ref":{"path":"@D.artifacts.prepared_donor.path","sha256":"@D.artifacts.prepared_donor.sha256"},"mask_ref":{"path":"@M1.mask_path","sha256":"@M1.mask_sha256"},"exclusions_ref":"@F.pilot.job.exclusion","expected_ref":{"path":"@Apply.output_path","sha256":"@Apply.output_sha256"},"donor_blend":"alpha"}
```

Require `verified`, `metrics.input_integrity`, `metrics.pixel_match` and
`metrics.icc_profile_match` true. Both `metrics.pixel_sha256` and
`metrics.expected_pixel_sha256` must match the independent restored digest.
Check `metrics.counts` and `metrics.expected_counts` against T12 and record
`metrics.file_match` separately. Repeat with the independently pinned
`F.pilot.job.expected_initial` as `expected_ref` and require `blocked` with
a decoded mismatch, then retry with a wrong donor pin and require integrity
failure. Neither negative writes a packet.

For durable verification evidence, send ReplayArgs with `execution: "write"`
and `expected_plan_sha256` from the successful plan. Save the written
response as Replay. Reopen `Replay.artifacts["replay.png"]` pinned by
`Replay.metrics.file_sha256` and `Replay.artifacts["evidence.json"]`. For
the latter, save the inspector result as Evidence and
compare the JSON metrics to the plan and oracle. Retry the identical write.

## T14 · Review same-scale panels and native diagnostics

Call `review_images` on A and save as Review.

```json
{"base_path":"@F.pilot.job.base.path","result_path":"@Apply.output_path","mask_path":"@M1.mask_path","exclusions_path":"@F.pilot.job.exclusion.path","panels":[{"label":"Original","path":"@F.pilot.job.base.path"},{"label":"Restored","path":"@Apply.output_path"},{"label":"Oracle","path":"@F.pilot.job.expected_restored.path"}],"layout":"side_by_side","native_crops":[{"label":"Restored detail","path":"@Apply.output_path","box":[1,1,6,3]},{"label":"Oracle detail","path":"@F.pilot.job.expected_restored.path","box":[1,1,6,3]}],"views":["difference","amplified_difference","change","permission","exclusions","alpha"],"expected_size":[7,5],"require_unchanged_alpha":true,"image_output":"panels"}
```

Require `status: "complete"`, `checks.passed` and
`checks.dimensions_match`, with zero `violation_pixels` and null
`violation_box` for `checks.outside_permission`, `checks.exclusions`
and `checks.alpha`. Verify `artifacts.panels.panels[]` order, same-size
panel boxes and common `artifacts.panels.scale` of 1. Hash the inline PNG
against `artifacts.panels.sha256`. Reopen `artifacts.native_crops[]` by
path and pin. Verify their 5×2 size, source pins in `inputs.native_crops`,
box, scale 1, equal decoded digest and oracle pixels. Read back the selected
`artifacts.views` and `artifacts.evidence_path`. The alpha view is all zero
and the change view selects exactly the five points in T12. To exercise
native crop delivery, repeat with `image_output: "native-1"` and match the
inline PNG to that call's first crop pin. For a negative, set only
`result_path` to the raw donor. Require a completed report with
`checks.passed: false` and nonzero alpha and exclusion violations.

## T15–T16 · Resume from a pinned record and export a bundle

On A plan `record_edit`.

```json
{"project_id":"@C.project_id","job_id":"@C.job_id","record_id":"travel-kit-repair","version":1,"provenance":{"phase":"verified","candidate":{"root":"job","path":"@Apply.output_path","sha256":"@Apply.output_sha256"},"technical":{"state":"passed","candidate":{"root":"job","path":"@Apply.output_path","sha256":"@Apply.output_sha256"},"independent_verification":{"root":"job","path":"@Evidence.path","sha256":"@Evidence.sha256"}},"donor_history":[{"root":"job","path":"@D.evidence.path","sha256":"@D.evidence.sha256"}],"mask_history":[{"root":"job","path":"@M1.definition_ref.path","sha256":"@M1.definition_ref.sha256"}],"next_action":{"action":"export-bundle","instruction":"Export the independently verified case and its comparison, then confirm project readback."}}}
```

Use the verified phase only after
the independent readback and replay pass. Require `planned`, then send
the exact `write_arguments` and save `written` as Record. Reconnect in a
fresh MCP session at A's endpoint. Inspect `Record.record_ref` using
`root`, `path` and `expected_sha256`. Read `json.provenance.next_action`
from this file and use its candidate pin for the export. Confirm technical
state and pending artistic state. Save the record's write arguments for retry.

Check `C.authorized_destinations.evidence_bundles`. The following profile
uses `qc_root: "QC/Bundles"`, group `review: "Review"`, and
`generated_markdown: true`. If unavailable, record the bundle check BLOCKED.
The ordinary candidate export can be tested by using the first output
alone and omitting `bundle` and `preview_roles`.

<!-- phase-1:export -->
```json
{"project_id":"@C.project_id","job_id":"@C.job_id","outputs":[{"role":"candidate","job_path":"@Apply.output_path","expected_sha256":"@Apply.output_sha256","destination":"Working/Travel Kit/case_v.1.2-r02.png"}]}
```

For the bundle route, use this plan body.

```json
{"project_id":"@C.project_id","job_id":"@C.job_id","bundle":{"bundle_id":"case-repair","record_ref":"@Record.record_ref","generate_markdown":true},"outputs":[{"role":"candidate","job_path":"@Apply.output_path","expected_sha256":"@Apply.output_sha256","destination":"Working/Travel Kit/case_v.1.2-r02.png"},{"role":"comparison","job_path":"@Review.artifacts.panels.path","expected_sha256":"@Review.artifacts.panels.sha256","group":"review","destination":"QC/Bundles/case-repair/Review/comparison.png"}],"preview_roles":["comparison","candidate"]}
```

Call `export_job_results`, require `planned`, review the exact destinations
and pins and use `write_arguments`. Save `complete` as Export and require
all `outputs[].state: "verified"`. Compare `previews` and image-block order
to `preview_roles`. In a fresh session reopen each `outputs[].destination`
on the project side with `outputs[].destination_sha256`. Read
`bundle-index` as JSON and match each `json.members[]` path and pin,
and read `edit-summary` as Markdown. Check the copied `edit-record` against
`Record.record_ref.sha256`. Compare the project candidate's native digest
and samples again to the full restored oracle and its byte pin to Apply.
Reopen the original Travel Kit active manifest by its original pin.

Append version 2 with the same `record_id`, `previous_sha256` from
`Record.record_ref.sha256` and the full version 1 provenance. Update
`phase` to `exported`, add `export_pins` as `{root:"project",path,sha256}`
refs from the independently inspected outputs, and set `next_action` to
`{"action":"await-selection","instruction":"Present the verified candidate and evidence for artistic selection."}`.
Plan and write as for version 1; reopen the new record.

## T17 · Seal and publish on a separate validation run

Use B's C and F. When the default validation routes for both lifecycle tools
identify the project root, omit `project_id` from the lifecycle examples for
Test Set and First Set. Retain the binding IDs on project export. On a
configured binding using the project-ID route, verify that both lifecycle
tools identify the project root and that the target release is authorized.
Use `project_id` as shown. If neither route can reach the project release,
mark that case BLOCKED.

Confirm the initial Test Set manifest, two approved members
and prior overview against `F.lifecycle.release`. Use the independently
authored legacy expected PNG as a synthetic front candidate. Call
`export_job_results` and send its exact `write_arguments`.

```json
{"project_id":"@C.project_id","job_id":"@C.job_id","outputs":[{"role":"candidate","job_path":"@F.offline_replay.expected_ref.path","expected_sha256":"@F.offline_replay.expected_ref.sha256","destination":"Test Set/Candidates/front_v.1.2-r02.png"}]}
```

Save the complete result as Front. Discover the candidate directory and
independently reopen the destination at `Front.outputs[0].destination_sha256`.
Call `prepare_approval_set` with the mixed selection and both member pins.

```json
{"project_id":"@C.project_id","release_root":"Test Set","release_version":"v1.2","expected_current_manifest_sha256":"@F.lifecycle.release.active_manifest.sha256","expected_member_ids":["front","rear"],"selection":[{"member_id":"front","source_path":"@Front.outputs[0].destination","source_revision":"r02","sha256":"@Front.outputs[0].destination_sha256","published_filename":"front_v.1.2.png"},"@F.lifecycle.mixed_review.selection[1]"],"overview":[{"member_id":"front","label":"front"},{"member_id":"rear","label":"rear"}]}
```

Verify the first item's `source_path` equals the export destination. Require `state: "planned"`,
then send `write_arguments` and save `state: "completed"` as Seal. Reopen
`Seal.review_manifest_path` on the project side with
`Seal.review_manifest_sha256`. Require `json.state: "pending_owner_review"`.
For each member reopen `Seal.packet_path` joined with
`Seal.manifest.members[].review_copy_path` using the member's `sha256`.
Verify the rear member's `carry_forward_proof` against the original active
manifest and prior member pin. Reopen and show the sealed overview using
`Seal.packet_path` joined with `Seal.manifest.overview.path` and its SHA-256.

### Publication approval gate

Call `publish_approved_set` with the body below and omit `owner_approval` for the
read-only plan. Save the result as PublicationReview. Present the sealed packet, overview, `publication_review` and
`publication_review_sha256` to the owner, including the scope, prior manifest,
archive and retirements. Keep the actual evidence reference. If approval is
pending, mark publication BLOCKED. On resume revalidate both the sealed and
active pins and obtain a fresh decision if the publication review digest
changes. Supersession and first publication require independent decisions.

After approval, repeat the plan with the attestation and save its write arguments.

```json
{"project_id":"@C.project_id","release_root":"Test Set","release_version":"@Seal.manifest.release_version","review_manifest_path":"@Seal.review_manifest_path","review_manifest_sha256":"@Seal.review_manifest_sha256","publication_kind":"supersession","expected_current_manifest_sha256":"@F.lifecycle.release.active_manifest.sha256","owner_approval":{"mode":"caller_attested","publication_review_sha256":"@PublicationReview.publication_review_sha256","review_manifest_sha256":"@Seal.review_manifest_sha256","release_version":"@Seal.manifest.release_version","date":"@Owner.date","scope":"@Owner.scope","intended_use":"@Owner.intended_use","limitations":"@Owner.limitations","evidence_reference":"@Owner.evidence_reference"},"derived_files":[{"review_path":"@Seal.manifest.overview.path","sha256":"@Seal.manifest.overview.sha256","published_path":"Test Set/overview_v.1.2.png","role":"overview"}]}
```

Review `state: "planned"`, members, derivatives, archive, prior pin and
owner approval, then send the exact `write_arguments`. On completion save
as Pub and independently inspect `Pub.manifest_path` at
`Pub.new_manifest_sha256`. Verify active status, release version and review
pin. Inspect each published member at its release-root path with its member
pin, including the front export pin and the prior rear pin. Inspect
`Pub.derived_files[].published_path` at its sealed SHA-256. Inspect
`Pub.archive.archived_manifest_path` at the original active pin and every
`Pub.archive.archived_files` value's `archived_path` at its `sha256`,
including the old overview. Confirm the retired originals are absent and
the candidate and sealed packet retain their pins.

For first publication, call `prepare_approval_set` with
`F.lifecycle.first_review` plus `project_id: "@C.project_id"` and
`overview: [{"member_id":"emblem","label":"Emblem"}]`. Plan, write and
read back as above. Reuse the read-only publication body
with the first packet's fields, `release_root:
"First Set"`, `publication_kind: "first"` and derivative destination
`"First Set/overview_v.1.0.png"`. Omit `expected_current_manifest_sha256`.
Require null `previous_manifest_sha256` and `archive`. Obtain separate owner approval for the first publication digest, then repeat the plan and write. Inspect the active
manifest, member and derivative with the same checks.

### External overview variant

Open a fresh run through the normal T01 bootstrap. Fetch its own C and F and
save `F.lifecycle.external_overview` as X. If X or either project-ID lifecycle
route is absent, mark this variant BLOCKED and use a fresh run on a build that
includes the fixture. Use `C.project_id` for both lifecycle calls in this
variant. The bootstrap binds two exact path and SHA-256 grants to X's release:
`X.prior_overview` exists and `X.replacement.published_path` starts vacant.
The replacement pin is computed when the run is created.

Reopen `X.active_manifest`, `X.prior_member`, `X.prior_overview` and
`X.candidate` with `inspect_file` on the project side. Verify the active
manifest's `derived_overview` equals `X.prior_overview`. Inspect the replacement
path and require `file_unavailable`.

Send `X.review` plus the current project ID to `prepare_approval_set`.

```json
{"project_id":"@C.project_id","release_root":"@X.review.release_root","release_version":"@X.review.release_version","expected_current_manifest_sha256":"@X.active_manifest.sha256","expected_member_ids":"@X.review.expected_member_ids","selection":"@X.review.selection","overview":"@X.review.overview"}
```

Require `state: "planned"`, send its exact `write_arguments`, and save the
completed response as ExternalSeal. Reopen the sealed manifest at its returned
pin and require `pending_owner_review`. Reopen the sealed member and show the
sealed overview using the returned packet path and manifest refs. Require the
overview path and SHA-256 to match `X.replacement.review_path` and
`X.replacement.sha256`.

Follow the **Publication approval gate** above with a separate, actual owner
decision for this packet and external replacement. First run the body below without `owner_approval` and save the result as ExternalReview. Present the sealed
manifest pin and selection ID, the member and overview, the prior manifest and
retiring overview pins, the proposed replacement path and pin, and the exact publication review and its digest. If the
decision is pending, stop and mark publication BLOCKED. Save the actual
decision as ExternalOwner and use its evidence reference in
`publish_approved_set`.

```json
{"project_id":"@C.project_id","release_root":"@X.review.release_root","release_version":"@X.review.release_version","publication_kind":"supersession","review_manifest_path":"@ExternalSeal.review_manifest_path","review_manifest_sha256":"@ExternalSeal.review_manifest_sha256","expected_current_manifest_sha256":"@X.active_manifest.sha256","owner_approval":{"mode":"caller_attested","publication_review_sha256":"@ExternalReview.publication_review_sha256","review_manifest_sha256":"@ExternalSeal.review_manifest_sha256","release_version":"@X.review.release_version","date":"@ExternalOwner.date","scope":"@ExternalOwner.scope","intended_use":"@ExternalOwner.intended_use","limitations":"@ExternalOwner.limitations","evidence_reference":"@ExternalOwner.evidence_reference"},"derived_files":["@X.replacement"]}
```

Before sending the exact plan above, send a copy with `.extra.png` appended to
`derived_files[0].published_path`. Require an explicit external-authorization
blocker despite the shared prefix. To check the digest grant, keep the exact
authorized destination and substitute the sealed member's `review_copy_path`
and `sha256` for the derivative's source. Require an operator-authorized SHA-256
blocker. Reopen the prior pins and confirm both replacement paths remain
unavailable.

Send the original plan. Require `state: "planned"` and check its derivative
path and digest against X. Check that `archive.archived_manifest_sha256` matches
the prior pin and that `archive.archived_files[X.prior_overview.path]` maps to
the prior overview SHA-256 under `archive.archive_path/_project_relative/`.
Send the exact plan's `write_arguments` and require `state: "completed"`.
Inspect the active manifest, published member and external replacement at
their returned pins. Inspect the archived manifest and each archive entry
using its returned path and original digest. Confirm the old external PNG is
unavailable at its original path and the sealed packet and candidate still
match their pins. Retry the original write arguments and compare the receipt.

## T18 · Retry and conflict recovery

- Retry each successful record, bundle export, replay, review sealing and
  publication with its original resolved write arguments. Compare the
  receipt and reopen pins. For publication keep the original
  `expected_current_manifest_sha256`. The current active manifest is the
  outcome of that write.
- On A re-plan version 1 with only its next-action instruction changed.
  Require `version_conflict` on the conflicting attempt and verify the
  original `record_ref`. For a bundle conflict, reuse the completed bundle
  ID with a changed comparison destination that still falls in the same
  group. Require the conflict and reopen the unchanged index and members.
- On A plan a separate ordinary `export_job_results` with the following
  arguments after the successful candidate export.

```json
{"project_id":"@C.project_id","job_id":"@C.job_id","outputs":[{"role":"candidate","job_path":"@F.pilot.job.raw_donor.path","expected_sha256":"@F.pilot.job.raw_donor.sha256","destination":"Working/Travel Kit/case_v.1.2-r02.png"}]}
```

Require `outputs[0].state: "conflict"` and
`blockers[].code: "destination_conflict"`. Reopen the original candidate at
the applied pin. For a wrong-binding negative, use
`F.negative_requests.wrong_binding` in place of the two IDs and require
`binding_mismatch`. After supersession on B, re-plan the original mixed
selection with its old active pin and a changed overview label. Require the
stale prior pin to block a fresh seal and the new active pin to remain intact.

For partial installation or lock contention retry the same saved write
arguments. Check per-output state, all expected index members and the active
manifest before claiming completion. Use the local suite for deterministic
interruption, competing writers, and filesystem faults. Relevant harnesses
cover record and bundle recovery, project export, candidate preparation and
publication's manifest switch. Attach the exact test names and results.
An identical successful MCP retry alone does not establish fault coverage.

## T19 · Verify the alternate layout and working directory

On A (or a fresh A-type run for archive probes) use `prepare_candidates`.

```json
{"project_id":"@C.project_id","release_root":"Props/Travel Kit","candidates_root":"Working/Travel Kit","archive_names":["old_v.1.1-r03.png"]}
```

Inspect the three active members and old candidate/sidecar pins first.
Review the plan, then submit its exact `write_arguments` with
`execution: "write"`. If it returns `resume_required`, use that response's
`write_arguments`, which set `action: "resume"` and
`execution: "write"`. Verify three
seeds under Working/Travel Kit at `seeds[].seed_path` and their returned
pins. Reopen source members, archive index at `archive_index_path` /
`archive_index_sha256`, and `files[].archived_path` at `source_sha256`.
For archived AppleDouble and XMP sidecars, call `inspect_file` with
`root: "project"`, the exact archived path, `expected_sha256` set to the
source pin, and `preview: false`. Compare the returned SHA-256 and byte count
with the completed archive index.
Verify the original active manifest and untouched entries by their original
pins. Retry the original write. Repeat the plan with
`candidates_root: "Props/Travel Kit/Candidates"` and require policy rejection.

## T20 · Check compatible calls and schemas

On B submit `F.offline_replay` unchanged to `artifact_verify_replay`.
Require `verified`, `metrics.file_match` and `metrics.pixel_match`, two
changed pixels, zero outside changes and zero frozen changes. Compare
`metrics.pixel_sha256` to `F.expected_pixels.replay_pixel_sha256` (legacy
raw digest). Verify RGB [200,80,16] at [4,3] and [5,3], [24,48,72] everywhere
else. Add `execution: "write"` and the returned `expected_plan_sha256`
and retry the identical write.

On A call the legacy overlay-only preview.

```json
{"stage":"preview","base_path":"@F.pilot.job.base.path","mask_path":"@F.pilot.job.permission.path","color":"#14283c"}
```

Require `awaiting_review` and an inline overlay. Check the original
path-based schema and the default overlay-only response without a proposed
artifact. Reopen Apply via the legacy `inspect_fixture_file` call below.

```json
{"root":"job","path":"@Apply.output_path","pixels":[[3,2],[5,2]]}
```

Require the original file pin and `image.pixel_sha256` equal to
`F.pilot.expectations.restored.raw_pixel_sha256`. Compare native samples to
T12. In `tools/list` check integer coordinate schemas for mask marks,
native pixels and boxes and alignment placement, and numeric landmark
coordinates. Repeat T03 using a whole-valued JSON coordinate (for example
`3.0` for the first x) with a client that preserves its encoding, then send
a fractional coordinate such as `3.5` and require rejection. Compare the
reopened framed digest from `inspect_file` to preview, apply and T13,
and keep the legacy digest separately.

## Fixture and build prerequisites

- The Travel Kit fixture includes independent expected PNGs, a literal sample
  oracle, and pinned geometry. The case member has an exact configured Asset
  mapping under `F.asset_refs.travel_kit_case`.
- Fresh validation runs on the combined build enable the synthetic
  `evidence_bundles` profile at `QC/Bundles`. On other bindings check
  `C.authorized_destinations.evidence_bundles` before using indexed export.
- Fresh validation runs include the dedicated T17 external-overview fixture
  and both exact grants. Existing run endpoints retain their original fixtures.
  Publication in an independent run requires its own owner decision.
- Source contracts reviewed in the sibling worktrees were `pilot-unified`
  at `4e17cdd`, `pilot-donor-preparation` at `6ed12ad`,
  `pilot-donor-integration` at `63f9b99`, `pilot-edit-records` at
  `1d261e2`, the records profile in `pilot-records-fixture` at `d5c7fed`, and
  `pilot-lifecycle-derivative` at `cef9cc4`. Verify the installed inventory
  and schema before executing a route that spans these contracts.

For local verification use an existing environment with the declared
dependencies. Run the fixture and combined TCP tests, or start the validation
bootstrap on a free loopback port with a new storage directory.

```bash
.venv/bin/python -m unittest discover -s tests -p test_pilot_validation_fixture.py -v
.venv/bin/python -m unittest discover -s tests -p test_streamable_http.py -k travel_kit -v
```

```bash
pilot_storage=$(mktemp -d)
.venv/bin/python validation_server.py --storage-root "$pilot_storage" --port 18876 --server-version "$(git rev-parse HEAD)"
```

Connect to `http://127.0.0.1:18876/character-validation/mcp`. Keep local
TCP, developer harness and deployed MCP evidence separate.

## Verdicts

See the [completed deployed T01–T20 matrix](../handoffs/pilot-deployed-acceptance.md) for the recorded acceptance run.

Duplicate the matrix for each tested build. Assign PASS only when all
applicable checks in that row have observed evidence. An expected rejection
needs both the error and the preserved state. Use FAIL for a discrepancy,
BLOCKED for an unavailable dependency or gate, and NOT RUN for an untested
row. Capture the build, client, contract versions, tool schemas, resolved
requests, original and observed pins/counts, rendered evidence and any
limitation. Keep private run URLs and unredacted evidence in the authorized
handoff.

| ID | Check | Developer harness | Local MCP | Deployed MCP |
| --- | --- | --- | --- | --- |
| T01 | Binding, discovery and Asset mapping | NOT RUN | NOT RUN | NOT RUN |
| T02 | Pinned inspection | NOT RUN | NOT RUN | NOT RUN |
| T03 | Native crop and exact enlargement | NOT RUN | NOT RUN | NOT RUN |
| T04 | Incoming coverage | NOT RUN | NOT RUN | NOT RUN |
| T05 | Outgoing coverage and strict apply rejection | NOT RUN | NOT RUN | NOT RUN |
| T06 | Pinned mask revision | NOT RUN | NOT RUN | NOT RUN |
| T07 | Inward feather | NOT RUN | NOT RUN | NOT RUN |
| T08 | Exact preview/apply and stale-review rejection | NOT RUN | NOT RUN | NOT RUN |
| T09 | Generated donor and restored silhouette | NOT RUN | NOT RUN | NOT RUN |
| T10 | Contamination and unresolved restoration | NOT RUN | NOT RUN | NOT RUN |
| T11 | Partial alpha without double feathering | NOT RUN | NOT RUN | NOT RUN |
| T12 | Protected pixels and base alpha | NOT RUN | NOT RUN | NOT RUN |
| T13 | Alpha replay and separate file equality | NOT RUN | NOT RUN | NOT RUN |
| T14 | Labeled panels and native diagnostics | NOT RUN | NOT RUN | NOT RUN |
| T15 | Pinned record resume | NOT RUN | NOT RUN | NOT RUN |
| T16 | Bundle and independent project readback | NOT RUN | NOT RUN | NOT RUN |
| T17 | Separate-root publication, archive and external overview | NOT RUN | NOT RUN | NOT RUN |
| T18 | Retry, conflict and interruption | NOT RUN | NOT RUN | NOT RUN |
| T19 | Alternate prop layout | NOT RUN | NOT RUN | NOT RUN |
| T20 | Legacy calls and numeric schemas | NOT RUN | NOT RUN | NOT RUN |
