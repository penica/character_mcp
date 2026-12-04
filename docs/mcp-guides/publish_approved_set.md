# publish_approved_set

Project callers can also preflight and retain an exact scoped owner decision.
The project intent checks original candidate bytes in addition to the sealed
copies. Project publication checks those source pins under the write lock
before the manifest switch. See the [project owner decision guide](project_owner_decision.md).

Publish an owner-reviewed set under the endpoint's default lifecycle root as reported by `get_context.path_bases.publish_approved_set`. Publication switches SET_MANIFEST.json as its commit point. Use the read-only plan to show the owner the exact proposed publication before requesting approval.

| publication_kind | Required besides release_root, review_manifest_path, review_manifest_sha256, release_version | Optional or inapplicable |
| --- | --- | --- |
| first | No active manifest at the release root | Omit expected_current_manifest_sha256 and prior_derived_pins. |
| supersession | expected_current_manifest_sha256 from the current active manifest | prior_derived_pins when a legacy derivative lacks a file hash. |

## Publish with a pinned project decision

Use the [project owner decision guide](project_owner_decision.md) to seal a
selection, present the exact publication intent and record the actual owner
instruction. Copy the complete `publication` object from the intent call into
the top level of `publish_approved_set`. Add the same `project_id` and
`release_root`, and the `decision_ref` returned by
`record_project_owner_decision`. Omit `owner_approval`.

For example, the first publication plan with a sealed native overview uses
these arguments after substituting real pins and the sealed packet path.

```json
{
  "project_id": "fixture",
  "release_root": "Release",
  "review_manifest_path": "<sealed v1.0 review manifest path>",
  "review_manifest_sha256": "<sealed v1.0 review manifest SHA-256>",
  "release_version": "v1.0",
  "publication_kind": "first",
  "derived_files": [{
    "review_path": "NATIVE_OVERVIEW.png",
    "published_path": "Previews/overview_v1.0.png",
    "sha256": "<sealed native overview SHA-256>",
    "role": "native overview"
  }],
  "decision_ref": {"request_id": "owner-first", "sha256": "<decision record SHA-256>"}
}
```

For supersession to v1.1, seal a new packet and obtain a fresh decision for the
supersession plan. Keep the grants for both external paths through archive and
retirement. Include `prior_derived_pins` for historical derivatives whose
manifest entries lack hashes.

```json
{
  "project_id": "fixture",
  "release_root": "Release",
  "review_manifest_path": "<sealed v1.1 review manifest path>",
  "review_manifest_sha256": "<sealed v1.1 review manifest SHA-256>",
  "release_version": "v1.1",
  "publication_kind": "supersession",
  "expected_current_manifest_sha256": "<active v1.0 manifest SHA-256>",
  "derived_files": [{
    "review_path": "NATIVE_OVERVIEW.png",
    "published_path": "Previews/overview_v1.1.png",
    "sha256": "<sealed v1.1 native overview SHA-256>",
    "role": "native overview"
  }],
  "decision_ref": {"request_id": "owner-v1-1", "sha256": "<new decision record SHA-256>"}
}
```

Save the plan's `write_arguments` and submit them unchanged. A retry before
the manifest switch rechecks the current effective policy, prior active
manifest, original candidate files, sealed packet and derivative pins. A retry
after the switch verifies the decision against the saved review and checks the
active outputs and archive. Use the same write arguments after a lost response,
including after a restart. The receipt includes `decision_ref`,
`decision_attestation`, `publication_review` and its digest. The manifest
records the decision under `approval` alongside `decision_ref`.
Documentation updates follow publication separately.

## Review and write with inline approval

1. Call with `execution: "plan"` (the default) and omit `owner_approval` and `expected_plan_sha256`. Use the completed `prepare_approval_set` receipt for the review manifest path and SHA-256. The release version uses canonical `vX.Y`.
2. Present the sealed packet, `publication_review` and `publication_review_sha256` to the owner. The review binds the route and release root, the version and kind, sealed member names and hashes, derivative source references, roles, paths and hashes, the prior manifest and supplied pins, the archive mapping, exact retirements, and applicable operator path and naming policy. The digest is SHA-256 of canonical UTF-8 JSON with sorted object keys, compact separators and unescaped Unicode. Attestation fields are outside this review payload.
3. On actual approval, repeat the plan with `owner_approval`. Supply `mode: "caller_attested"`, the exact `publication_review_sha256`, matching `review_manifest_sha256` and `release_version`, and the owner's `date` (YYYY-MM-DD), `scope`, `intended_use`, `limitations` (string array) and `evidence_reference`. The caller verifies the instruction and records it for the server.
4. Save the returned `write_arguments` and submit them unchanged. They include `execution: "write"` and `expected_plan_sha256`, the transaction pin covering the reviewed plan and attestation. Repeat the same arguments on interruption. A change to the publication review requires a fresh owner decision for its new digest.

Before attestation, `write_arguments`, `plan_sha256` and `new_manifest_sha256` are null. The attested plan calculates the new manifest pin. A read-only plan with a stale review digest returns an MCP error. Keep the same root binding and applicable policy until the transaction completes so exact retries can resume it.

Optional derived_files rows require published_path, sha256, role and exactly one of review_path (relative to the sealed review packet) or project_path (relative to the endpoint's default lifecycle root when using that route). published_path and prior_derived_pins[].path use the active route's path base. Each prior pin row also requires sha256.

On an operator-enabled project endpoint, pass the exact `project_id` used to seal the packet. Discover the route under `get_context.path_bases["publish_approved_set.with_project_id"]`. The project route accepts sealed `review_path` derivatives only. By default, active destinations and prior files must be inside the selected `revision_roots` directory and outside other configured release, candidate and QC directories.

## Acknowledge the guide on guarded writes

The operator can opt in by adding this allowlist to the project JSON. The
default is an empty map. Each entry uses the canonical guide for the named
write tool. Enable either entry or both. The full `get_context` response
reports the effective map in `guide_acknowledgment`. On a configured endpoint,
the publication entry covers both project and default lifecycle routes.

```json
{
  "guide_acknowledgment": {
    "publish_approved_set": "publish_approved_set",
    "govern_project": "govern_project"
  }
}
```

1. Save and submit the approved plan's exact `write_arguments`.
2. On `status: "blocked"` with `code: "GUIDE_ACKNOWLEDGMENT_REQUIRED"`, call
   the tool and arguments in `next_call`. Read the guide and copy
   `structuredContent.guide_ack`.
3. Replay the same `write_arguments`, adding `guide_ack` at the top level.
   Keep the existing plan and owner approval pins.

Acknowledgments expire after ten minutes. The signing key lives in the server
process, so a restart invalidates its outstanding challenges and
acknowledgments. For expiry, a changed guide, or a restart during an unfinished
write, submit the exact write again and use the fresh `next_call`. Reconnect
and refresh `tools/list` if a cached tool schema rejects the acknowledgment
field. If the required guide is unavailable, the endpoint returns
`GUIDE_ACKNOWLEDGMENT_UNAVAILABLE`. The operator must restore the packaged guide
before the write can proceed. Exact authorized retries of verified completed
transactions return their saved receipts without a new acknowledgment.
The acknowledgment records guide delivery and preserves the separate owner
approval requirement.

## Configure filename version tokens

Set `publication_version_token` in the operator-owned project JSON for calls using `project_id`. Restart the configured endpoint to apply a configuration change.

| Setting | Selected member destinations | New derivative destinations |
| --- | --- | --- |
| `legacy` (default, including the default lifecycle route) | One lowercase `v.X.Y` token in the basename | Exact supplied basename |
| `dotted` | One lowercase `v.X.Y` token | One lowercase `v.X.Y` token |
| `undotted` | One lowercase `vX.Y` token | One lowercase `vX.Y` token |

The token must match `release_version`. For Daisy-style naming, configure `"publication_version_token": "dotted"` and supply paths such as `Turnarounds/overview_v.1.2.png`. The server validates exact destinations and keeps their spelling. Historical manifest paths and byte-identical derivatives carried at the same path retain their spelling. External derivative destinations still need exact operator grants.

## Migrate saved callers and journals

- An old caller can submit a read-only plan. A new inline-approved write requires `owner_approval.publication_review_sha256`, even when the caller has a pre-upgrade transaction pin. Generate a fresh plan, obtain approval and save the new write arguments.
- Exact retries of completed legacy writes return the original historical receipt, including after supersession, without replaying publication or touching files. Use the receipt's pins for historical readback.
- An unfinished legacy journal continues to block competing writes. Keep its saved write arguments, including the original attestation and `expected_plan_sha256` (the transaction ID), and change only `execution` to `"plan"` to get its frozen recovery review. If the caller copy was lost, the operator can recover the original arguments from `.publication/<transaction>.intent.json` and add the transaction pin from its filename. Present the recovery review to the owner, supply a new attestation with the recovery digest and the actual new decision evidence, and repeat the recovery plan before submitting its write arguments. This works on either side of the manifest switch. Recovery preserves the frozen destinations and manifest bytes, even when today's naming policy would choose different names. The current path grants still apply. The server stores the new decision alongside the original intent in a `.review.json` record before resuming the transaction. Preserve the journal and staged or archived files throughout.

## External overview on a configured project

For a disposable validation run, the normal bootstrap provisions the release
and both grants. Follow the [independent T17 external-overview calls](pilot-phase-4-acceptance.md#external-overview-variant)
using the fixture manifest and a separate owner decision.

Use separate project and job directories and keep the operator-owned JSON outside both. Extend the binding with the exact selected release and each external file path and pin. The example uses project-relative paths and placeholder digests. Replace both digests with 64 lowercase hexadecimal characters before starting the server. Obtain the old digest by verifying the existing file against the active manifest. Use the sealed review overview digest for the new destination.

```json
{
  "project_id": "sample-project",
  "job_id": "overview-review",
  "project_root": "/path/to/disposable/project",
  "candidate_dirs": ["Release/Candidates"],
  "qc_dirs": [],
  "revision_roots": ["Release"],
  "allow_project_lifecycle": true,
  "external_release_derivatives": {
    "Release": {
      "Turnarounds/overview-v1.0.png": "<old overview SHA-256>",
      "Turnarounds/overview-v1.1.png": "<sealed review overview SHA-256>"
    }
  }
}
```

Start or restart the endpoint after editing the config. The grants apply only to the named release and exact case-sensitive paths and hashes. External files must be outside all configured release, candidate and QC directories. Assign each external path to one release. Keep release and derivative directories under exclusive operator control during publication. The server serializes its project writes and reopens paths without following symlinks.

```bash
.venv/bin/python server.py --port 18876 --edit-root /path/to/disposable/job --project-config /path/to/operator/project.json
```

Connect via Streamable HTTP at `http://127.0.0.1:18876/mcp`. Use the [configured project review calls](../../skills/character-protected-edit/references/asset-lifecycle.md#review-and-publish-a-configured-project) to seal a review for `v1.1` with an overview and the original active manifest SHA-256. You can seal it before adding the new destination grant, then restart and use the same packet. Save the completed review as `seal`. Use `inspect_file` to verify the current overview in place.

```json
{"tool":"inspect_file","arguments":{"root":"project","path":"Turnarounds/overview-v1.0.png","expected_sha256":"<old overview SHA-256>"}}
```

Use the pin of the original active manifest as `prior.sha256`. Start with this read-only plan and save its review for the owner.

```json
{"tool":"publish_approved_set","save":"external_plan","arguments":{"project_id":"sample-project","release_root":"Release","release_version":"v1.1","publication_kind":"supersession","review_manifest_path":"$seal.review_manifest_path","review_manifest_sha256":"$seal.review_manifest_sha256","expected_current_manifest_sha256":"$prior.sha256","derived_files":[{"review_path":"$seal.manifest.overview.path","sha256":"$seal.manifest.overview.sha256","role":"overview","published_path":"Turnarounds/overview-v1.1.png"}]}}
```

If the legacy entry lacks a digest, include `"prior_derived_pins": [{"path":"Turnarounds/overview-v1.0.png","sha256":"<old overview SHA-256>"}]` in the plan arguments. This pin must also match the operator grant. Omit the row when the manifest already contains its SHA-256.

After approval, repeat the plan with the attestation in `owner_approval`, binding `external_plan.publication_review_sha256`. Save the attested result as `external_plan`. Verify that the plan lists the prior overview in `archive.archived_files` and the replacement in `derived_files`. A declared prior derivative must be authorized and byte-verified even if the owner elects to publish a successor without a replacement. The new destination must be vacant unless it is the exact same active path and pin being carried forward. The archive keeps the original manifest byte for byte and records the external overview under its `_project_relative` subtree. Use the returned archive path for readback.

```json
{"tool":"publish_approved_set","save":"external_write","arguments":"$external_plan.write_arguments"}
```

The transaction verifies the archive before replacing the active manifest and verifies the archive and new active files again before retiring old paths. Preserve the packet, both operator grants and the exact write arguments until the receipt verifies. On interruption, resend the same arguments after restoring any damaged pinned bytes. After a successful write, use `inspect_file` with the returned manifest, external destination and archive paths and pins.

## Response and handoff

Read structuredContent or its JSON text counterpart. No image block is returned. MCP isError with actionable text in content reports stale or invalid approval, conflicting paths or interrupted work. Correct preflight errors and obtain a new plan if inputs change. To recover durable intent after interruption, retry its exact write_arguments.

- state = planned or completed. Both have publication_review and publication_review_sha256 for current transactions, plus plan_sha256, write_arguments, manifest_path, previous_manifest_sha256, new_manifest_sha256, members, derived_files, review_packet, archive, owner_approval, verification and project_record_updates. Completed results include `receipt_path` and `receipt_sha256` for the durable completion receipt. Use `manifest_path` and `new_manifest_sha256` as the active manifest pin.
- members[] includes member_id, published_filename, release_version, sha256, size_bytes, source_candidate_path, source_candidate_revision, review_copy_path and carry_forward, with carry_forward_proof or preserved member metadata where applicable. Active member paths are relative to the release root. review_packet provides path, sha256 and selection_id. derived_files[] records the pinned sources and destinations. A sealed native overview also carries its dimensions and ordered member pins and half-open panel boxes for release validation.
- archive is null on first publication. On supersession, archive includes release_version, archive_path, archived_manifest_path, archived_manifest_sha256 and archived_files mapping each old path relative to the active route to archived_path and sha256. Existing readers can consult this exact archived pin if the active manifest changes.
- verification is null on plan. Completed writes give active_files, prior_archive (null for first publication) and retirement. project_record_updates identifies records for the caller to update separately.

## First publication example

Start with the exact proposal, including the sealed overview as a derivative.

~~~json
{"tool":"publish_approved_set","save":"first_review","arguments":{"release_root":"Release","review_manifest_path":"$approval_write.review_manifest_path","review_manifest_sha256":"$approval_write.review_manifest_sha256","release_version":"$approval_write.manifest.release_version","publication_kind":"first","derived_files":[{"review_path":"$approval_write.manifest.overview.path","sha256":"$approval_write.manifest.overview.sha256","role":"overview","published_path":"Release/overview_v1.0.png"}]}}
~~~

After the owner approves `first_review.publication_review_sha256`, supply that digest in `owner.first.publication_review_sha256` and repeat the plan with the attestation.

~~~json
{"tool":"publish_approved_set","save":"first_plan","arguments":{"release_root":"Release","review_manifest_path":"$approval_write.review_manifest_path","review_manifest_sha256":"$approval_write.review_manifest_sha256","release_version":"$approval_write.manifest.release_version","publication_kind":"first","owner_approval":"$owner.first","derived_files":[{"review_path":"$approval_write.manifest.overview.path","sha256":"$approval_write.manifest.overview.sha256","role":"overview","published_path":"Release/overview_v1.0.png"}]}}
~~~

~~~json
{"tool":"publish_approved_set","save":"first_write","arguments":"$first_plan.write_arguments"}
~~~

~~~json
{"tool":"publish_approved_set","save":"first_retry","arguments":"$first_plan.write_arguments"}
~~~

## Supersession example

Start from the new packet and original active manifest pin.

~~~json
{"tool":"publish_approved_set","save":"supersession_review","arguments":{"release_root":"Release","review_manifest_path":"$carry_write.review_manifest_path","review_manifest_sha256":"$carry_write.review_manifest_sha256","release_version":"$carry_write.manifest.release_version","publication_kind":"supersession","expected_current_manifest_sha256":"$first_write.new_manifest_sha256"}}
~~~

After the owner approves `supersession_review.publication_review_sha256`, supply that digest in `owner.supersession.publication_review_sha256` and repeat the plan with the attestation.

~~~json
{"tool":"publish_approved_set","save":"supersession_plan","arguments":{"release_root":"Release","review_manifest_path":"$carry_write.review_manifest_path","review_manifest_sha256":"$carry_write.review_manifest_sha256","release_version":"$carry_write.manifest.release_version","publication_kind":"supersession","owner_approval":"$owner.supersession","expected_current_manifest_sha256":"$first_write.new_manifest_sha256"}}
~~~

~~~json
{"tool":"publish_approved_set","save":"supersession_write","arguments":"$supersession_plan.write_arguments"}
~~~

~~~json
{"tool":"publish_approved_set","save":"supersession_retry","arguments":"$supersession_plan.write_arguments"}
~~~

## Content-addressed member IDs

A project operator can opt into encoded-content IDs in the project configuration.

```json
{
  "publication_asset_id_policy": {
    "scheme": "sha256",
    "prefix": "example-asset-"
  }
}
```

The prefix is literal, including any separator. Use 1 to 64 portable ASCII
characters starting with a letter or digit. The suffix is the full lowercase
SHA-256 of the verified encoded file. The policy applies to released members.
Derivatives retain their separate path and SHA-256 pins.

The plan derives an ID for each selected member. Different bytes get a different
ID. Identical bytes keep the same ID whether selected from a candidate or
explicitly carried from the pinned active release. A carry records its active
manifest proof. A candidate selection records the current candidate path and
revision. Successors retain logical view, member and angle fields, and set
descriptors such as the set name, character and backdrop. They rebuild size,
PNG dimensions, paths, release and approval fields from current evidence.
Unknown fields and earlier release evidence remain in the archived manifest.

If the release has an operator-granted `record_release_transition` registry, its
grant must map each new destination to the exact computed asset ID. A changed
member also needs the predecessor's exact archive destination and registry ID.
For a legacy predecessor with no declared ID, the archive grant and the
existing registry row establish that mapping. A first or changed member must
have a compatible working row or an explicit `new_rows` grant. Identical bytes
require the existing approved row at the predecessor's path. Resolve missing
grants, conflicts, and duplicate content assignments before requesting an
owner decision. For a first regional v1.2 release, the operator can opt into
exact `manifest_new_rows` destinations with predefined row metadata. The
owner intent binds the verified candidate SHA-256 values and computed IDs
for those destinations. Use the project's pinned `decision_ref` to publish.
Publication leaves the registry transition to `govern_project`.
[Exact configuration and transition](govern_project.md#first-manifest-backed-regional-release)

The owner reviews the policy, member IDs, applicable registry grants, and
existing destination and retirement evidence as part of the exact intent. A
policy or applicable grant change invalidates previous authorization. For an
unfinished durable transaction, restore the original settings and retry the
exact arguments before changing policy. Completed receipts retain their
original intent and pins. Sealed review packets can be reused to plan under the
new policy. Unmarked legacy releases remain readable, and unconfigured projects
reuse a predecessor ID only for byte-identical content when one is present.
