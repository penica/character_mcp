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
