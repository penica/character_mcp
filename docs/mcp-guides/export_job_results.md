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
- A complete write reports verified outputs with destination_sha256. Use outputs[i].destination and outputs[i].destination_sha256 to identify the installed candidate. These paths are relative to the project root. With separate roots, prepare_approval_set cannot consume these paths directly. Owner review through that tool requires the same pinned bytes accessible at a valid candidate path under its job root.
- A complete write with preview_role includes preview.role, project_path, sha256, width, height and reduced plus a native image/png block in content. Preview dimensions are display pixels and the digest is for the installed source file. Plans and failed writes produce no image block.
- A partial write can leave verified files installed. Retry the original write_arguments. Matching destination bytes are accepted. Different bytes block installation.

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

Discover this policy at `get_context.authorized_destinations.evidence_bundles`. Group names are portable IDs. Group values are distinct, non-overlapping relative directory paths. Use a portable, caller-chosen `bundle_id` scoped to that QC root. Grouped outputs supply `group` and an exact destination below `<qc_root>/<bundle_id>/<configured group path>/`. The candidate follows the normal candidate destination policy and omits `group`. If the bundled record names a candidate, the exported candidate must match its byte hash. The bundle namespace is reserved for the bundle interface. Existing exports elsewhere retain the same two gates for arbitrary Markdown.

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
