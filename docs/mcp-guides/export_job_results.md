# export_job_results

Install pinned files from the job root at authorized project-root-relative destinations. Use the case-sensitive project_id and job_id assigned by the operator.

| Mode | Required | Optional or inapplicable |
| --- | --- | --- |
| plan (default) | project_id, job_id, outputs | preview_role, allow_markdown (false). Each output may omit expected_sha256 to discover the source pin. Omit expected_plan_sha256. |
| write | execution = write, project_id, job_id, outputs with every expected_sha256, expected_plan_sha256 | Same preview and Markdown options as reviewed. Copy write_arguments verbatim. |

Supply 1–128 output rows with job_path, portable unique role and destination. The candidate role requires a PNG in a configured candidate directory. Other roles accept PNG or JSON in a configured QC directory, and UTF-8 Markdown if both operator and caller enable it. Use matching file extensions at both ends. Protected manifest, approval and archive paths are excluded. preview_role must exactly match a PNG output role.

## Response and handoff

Read structuredContent and the JSON text counterpart in content. status is planned, complete, blocked, conflict or partial. Check blockers[].code and .message. Binding errors require the assigned IDs, stale sources require restored bytes or review of a fresh plan, and destination conflicts require a different destination or restored matching bytes.

- A reviewed plan provides project_id, job_id, plan_sha256 and write_arguments. It does not install outputs. outputs[i] carries the requested fields, state, and when available actual_sha256, expected_sha256 and bytes. State can be unexamined, missing, verified, conflict, unverified or present_unverified.
- A complete write reports verified outputs with `destination_sha256`. Use the verified candidate row for the project review handoff below.
- A complete write with preview_role includes preview.role, project_path, sha256, width, height and reduced plus a native image/png block in content. Preview dimensions are display pixels and the digest is for the installed source file. Plans and failed writes produce no image block.
- A partial write can leave verified files installed. Retry the original write_arguments. Matching destination bytes are accepted. Different bytes block installation.

## Hand off a verified candidate to approval review

On the same endpoint, check that `get_context({}).path_bases["prepare_approval_set.with_project_id"]` is `"project_root"`. In full context, check the exact release root in `policies.lifecycle.authorized_release_roots` and the matching working folder in `authorized_destinations.candidate_dirs`. The candidate destination must be inside that folder. After a `complete` export, select the verified candidate row and copy these values into the `prepare_approval_set` plan.

| Approval plan field | Value |
| --- | --- |
| `project_id` | Export receipt `project_id`, matching the bound project ID |
| `release_root` | Exact authorized project-relative release root |
| `candidates_path` | Exact authorized project-relative candidate directory |
| `selection[i].source_path` | Verified candidate row's `destination` |
| `selection[i].sha256` | Same row's `destination_sha256` |

Supply the intended `release_version`, ordered `expected_member_ids`, and each selection row's `member_id`, `source_revision` and `published_filename` from the release selection and filename policy. Include the pinned current manifest and carry-forward fields when applicable. The tool reviews the exported bytes in place, even when the job and project roots are separate. Review the plan before sending its exact `write_arguments` to seal the packet.

In standalone mode, omit `project_id` and use the default lifecycle root shown by `path_bases.prepare_approval_set`. Supply `release_root`, `candidates_path` and `selection[i].source_path` relative to that root, with the hash of the candidate bytes available there. For a job-root review with separate roots, first make the pinned bytes available under its valid candidate path. [Approval arguments and review receipt](prepare_approval_set.md)

## Example

Export the verified synthetic offline replay PNG as a revision-qualified candidate, with its stored evidence JSON as a QC report. The plan discovers the report pin.

~~~json
{"tool":"export_job_results","save":"export_plan","arguments":{"project_id":"character","job_id":"test-edit","preview_role":"candidate","outputs":[{"job_path":"$replay_write.artifacts[replay.png]","role":"candidate","destination":"Release/Candidates/rear_v.1.1-r01.png","expected_sha256":"$replay_write.metrics.file_sha256"},{"job_path":"$replay_write.artifacts[evidence.json]","role":"report","destination":"QC/replay.json"}]}}
~~~

~~~json
{"tool":"export_job_results","save":"export_write","arguments":"$export_plan.write_arguments"}
~~~

~~~json
{"tool":"export_job_results","save":"export_retry","arguments":"$export_plan.write_arguments"}
~~~

If `Release` and `Release/Candidates` are granted for project lifecycle review,
use the completed export above to plan a one-member review. The first output is
the candidate in this example. Substitute the receipt fields before sending the
call.

```json
{
  "project_id": "$export_write.project_id",
  "release_root": "Release",
  "candidates_path": "Release/Candidates",
  "release_version": "v1.1",
  "expected_member_ids": ["rear"],
  "selection": [
    {
      "member_id": "rear",
      "source_path": "$export_write.outputs.0.destination",
      "sha256": "$export_write.outputs.0.destination_sha256",
      "source_revision": "r01",
      "published_filename": "rear_v.1.1.png"
    }
  ]
}
```

## Indexed evidence bundles

The operator may configure a dedicated directory below QC, groups and generated Markdown independently of the legacy `allow_markdown` setting.

~~~
{
  "evidence_bundles": {
    "qc_root": "QC/Bundles",
    "groups": {"review": "Review", "trace": "Traces"},
    "generated_markdown": true
  }
}
~~~

Discover this policy in `authorized_destinations.evidence_bundles` from `get_context({"detail":"full"})`. Group names are portable IDs. Group values are distinct, non-overlapping relative directory paths. Use a portable, caller-chosen `bundle_id` scoped to that QC root. Grouped outputs supply `group` and an exact destination below `<qc_root>/<bundle_id>/<configured group path>/`. The candidate follows the normal candidate destination policy and omits `group`. If the bundled record names a candidate, the exported candidate must match its byte hash. The bundle namespace is reserved for the bundle interface. Existing exports elsewhere retain the same two gates for arbitrary Markdown.

Example plan arguments. Substitute the written `record_edit.record_ref` for the whole placeholder value and use actual fixture filenames. Omitted source pins are discovered by the plan.

~~~
{
  "project_id": "character",
  "job_id": "test-edit",
  "bundle": {
    "bundle_id": "take-one",
    "record_ref": "$record_write.record_ref",
    "generate_markdown": true
  },
  "outputs": [
    {"role":"candidate","job_path":"candidate.png","destination":"Release/Candidates/result.png"},
    {"role":"comparison","job_path":"comparison.png","destination":"QC/Bundles/take-one/Review/comparison.png","group":"review"},
    {"role":"verification","job_path":"verify.json","destination":"QC/Bundles/take-one/Traces/verify.json","group":"trace"}
  ],
  "preview_roles": ["comparison", "candidate"]
}
~~~

- `bundle.record_ref` is optional for evidence-only bundles. For a record-only bundle provide `outputs: []`. The server copies a pinned record to `record.json`. This is the entire canonical record, including its original root bases.
- `bundle.generate_markdown` defaults to false. With a pinned record and operator permission, the server renders a fixed summary to `record.md` in the same QC bundle. The summary uses controlled fields and points to the pinned JSON for free-form evidence. Caller-supplied Markdown is excluded from bundles.
- `index.json` has contract `export_job_results/bundle/v1`, the binding IDs, bundle ID, optional source record ref and a `members` array. Each member gives the role, group or null, project-relative path, byte hash and size. Generated output roles are `bundle-index`, `edit-record`, and `edit-summary`. Generated rows carry destination and hash fields and have no `job_path`. The index does not list itself.
- Select 1–4 distinct PNG roles using `preview_roles`, or use the legacy `preview_role`. On complete writes, `previews` and native PNG blocks follow the requested order. Each preview is bounded to 512 pixels on the longest side and keeps the full file's project path and hash in its metadata. Image blocks follow the JSON text block.
- Bundle members fit independent inspection limits (PNG up to 16 MiB and 4,194,304 decoded pixels, JSON up to 1 MiB). The 128 MiB source budget includes the job record. Generated files are additional to the 128 caller-supplied rows.

Review the plan's destinations and pins, then call `export_job_results` using `write_arguments` verbatim. Installation starts only after preflight. The index is installed first to reserve the bundle ID across retries. An index alone records the expected members. Completion requires a `complete` receipt or independent readback of every expected member.

In a fresh session, send each verified output row to `inspect_file` as `{"root":"project","path":"<destination>","expected_sha256":"<destination_sha256>","preview":false}`. Read the index from `structuredContent.json`, compare each member's pin with the corresponding readback, and read the generated summary from `structuredContent.markdown`. Record these independently verified project pins in a new `record_edit` version. Keep the original write arguments and source bytes until recovery is complete. For a partial write or project lock contention, retry those arguments. A competing plan with different indexed members requires a new bundle ID. Restore matching bytes or choose new destinations if readback reports a conflict.

The disposable fixture suite provisions PNGs, a record, and the operator binding, then uses the public Streamable HTTP tool entry points and independent inspection. Run it from the repository root with `.venv/bin/python -m unittest discover -s tests -p test_edit_record_bundles.py -v`.

### Collect a bundle from a pinned record

An operator can enable `evidence_bundles.automatic` and configure the six groups
below. The caller selects `bundle.automatic: true`, provides a written
`record_ref`, and can use `outputs: []`. Substitute the exact record ref and
binding IDs in this plan request.

~~~
{
  "project_id": "character",
  "job_id": "test-edit",
  "outputs": [],
  "bundle": {
    "bundle_id": "back-r02",
    "record_ref": {
      "root": "job",
      "path": "edit-records/fixture-edit/000002.json",
      "sha256": "<record SHA-256>"
    },
    "automatic": true,
    "generate_markdown": true
  },
  "preview_roles": ["comparison", "protected-candidate"]
}
~~~

| Group | Automatic members |
| --- | --- |
| `sources` | Job source, reference, placement and transform pins, plus the receipt's base. |
| `masks` | Mask history and receipt mask, exclusion, opacity, feature, restoration, `inspection_roi` and `compositor_weight` pins. |
| `donor` | Donor history, generation fields and the receipt's aligned donor. |
| `protected` | Review and apply receipts, preview images including requested detail crops and bounded independent finding crop pairs, and a QC copy of the exact candidate under role `protected-candidate`. |
| `verification` | Coverage, review evidence and independent verification. Add a pinned replay result to `review_evidence`. |
| `records` | Pinned predecessors in descending version order. The selected record is copied to `record.json`. |

Automatic collection follows exact predecessor pins and the typed fields of
canonical records and v1 protected-edit receipts. It copies job PNG and JSON
members, verifies project refs and other source file types in place, and treats
free text and unrelated document fields as terminal. Owner decision evidence is
verified in place. The bundle includes the protected edit's original attestation
in the receipt and records artistic state as it appears in the selected record.
The candidate QC copy uses QC authorization. An explicit candidate export still
requires its own authorized candidate destination.

Member names use the typed role or field and list position. Distinct roles
remain visible when they refer to identical bytes. Changed evidence from earlier
versions uses a `v<version>-` role prefix. The plan returns all member pins and
destinations. It creates no job or project files. Use the returned write arguments
verbatim to re-verify the graph and export. The index reserves the bundle ID at
the start of the write. A completed retry verifies existing files in place.
If an older plan predates collection of the independent coverage edges, plan
again to review the expanded membership. Use a fresh bundle ID if the earlier
index already reserved the original ID.

Collection is capped at 32 record versions, 128 distinct source paths, 128 source
MiB, and the normal bundle limit of 128 output rows with the existing PNG and
JSON inspection limits. A stale or missing input, invalid record edge, disabled
policy, or unauthorized path can block the plan. Restore the exact input or use
a new record and reviewed plan. A conflicting member or index requires restoring
the expected bytes or choosing a new destination or bundle ID.

#### Proposed Daisy QC grouping

This fragment is an operator proposal for a Daisy binding that authorizes
`QC` in `qc_dirs`. The operator would merge it into the binding after review.

~~~
{
  "evidence_bundles": {
    "qc_root": "QC/Character_MCP_Evidence",
    "automatic": true,
    "groups": {
      "sources": "Sources",
      "masks": "Masks",
      "donor": "Donor",
      "protected": "Protected_Edit",
      "verification": "Verification",
      "records": "Records"
    },
    "generated_markdown": true
  }
}
~~~

Run the disposable MCP tests with
`.venv/bin/python -m unittest discover -s tests -p test_receipt_evidence_bundles.py -v`.

### Verify and recover a portable bundle

Set `bundle.portable` to `true` when planning a new bundle. Use a fresh
bundle ID. The v2 index pins the same project members as v1 and maps each exact
source root, path and SHA-256 to its project-relative destinations. When the
bundle includes a record, mapping follows typed provenance, protected-edit
receipts and predecessor versions. An existing project dependency maps to its
exact path. A job dependency without an exported copy appears in
`unmapped_dependencies`. Automatic collection continues to exclude internal
seal and intent files. Generated Markdown still requires
`evidence_bundles.generated_markdown: true` in the operator config and
`bundle.generate_markdown: true` in the request.

Save the export plan's `bundle_ref` for recovery after an interrupted write, or
store the completed export receipt's ref in
`record_edit.provenance.bundle_refs` on a new immutable record version. A
compact reference can satisfy the exported phase in place of individual
`export_pins`. Writing a new version checks the referenced bundle. Identical
retries of a saved version preserve its original record bytes.

Call `export_job_results` with the binding IDs and the returned reference.

```json
{
  "project_id": "sample-project",
  "job_id": "rear-check",
  "bundle_ref": {
    "bundle_id": "rear-evidence",
    "index": {
      "root": "project",
      "path": "QC/Bundles/rear-evidence/index.json",
      "sha256": "<exact SHA-256 from the export receipt>"
    }
  }
}
```

The call reads only project files and also works when the bound job directory
has become unavailable. Server startup still requires a valid job binding.
The call checks the pinned index first, then hashes members
and mapped project dependencies in bulk. It returns per-path results, dependency
mappings, and the canonical copied record with its next action when present.
Readback limits are 1 MiB for the index and copied record, 32 MiB for other
files and 128 MiB total. Historical v1 indexes support member and record
readback with the same call. Exact dependency mappings require v2.

`complete` means the indexed files and mapped project dependencies verified.
`partial` identifies absent or unreadable members. `conflict` identifies bytes
or lengths that differ from the index. An absent, unreadable or invalid index
blocks member checks. Reconcile against the paths and hashes in `outputs`.
Restore exact pinned bytes from an authorized copy, or retry the original
export write arguments while its job is accessible. Use a new bundle ID for
changed evidence. Verification is read-only and can be repeated after recovery.
