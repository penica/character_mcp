# stage_project_inputs

Seal exact project image bytes in the bound job. The operator assigns the case-sensitive project_id and job_id. This tool requires a project binding.

| Mode | Required | Optional or inapplicable |
| --- | --- | --- |
| plan (default) | project_id, job_id, inputs | Omit expected_plan_sha256 for a fresh plan. |
| write | Same fields, execution = write, expected_plan_sha256 | Copy the plan's write_arguments verbatim. |

Supply 1–128 input rows in the intended order. Each row requires a unique portable role, a lowercase SHA-256 expected_sha256, and exactly one of project_path or asset_id. Use a project-root-relative path or an exact operator-mapped asset ID with its configured pin. Images must be single-frame PNG, JPEG or WebP. Samples stay in their original encoded files. Image size is [width, height] in native pixels.

## Response and handoff

Read structuredContent, with JSON text available in content. There is no image block. Check status before using paths.

- planned provides project_id, job_id, plan_sha256, packet_path, ordered inputs, empty blockers and write_arguments. Paths describe the proposed packet.
- verified also provides byte_exact = true and evidence.path and evidence.sha256. Each inputs[i] reports role, project_path, optional asset_id and authority fields, sha256, bytes, format, mode, size, has_alpha, nullable icc_profile, and job_path. Pass inputs[i].ref directly to artifact_source_packet.originals[i]. For a stage slot, use inputs[i].ref.path and inputs[i].ref.sha256 inside the slot's ref.
- blocked includes blockers[0].code and blockers[0].message. Resolve binding errors with the assigned IDs, path or pin errors with the original project record, and digest mismatches with a fresh reviewed plan.

## Example

In these calls and the other guides, a whole JSON string starting with $ refers to a named input or a path into a previous call's structuredContent. Use dots for fields and zero-based array indices, and square brackets for keys containing dots. Substitute the native JSON value before calling MCP. The tool, save and arguments keys belong to the example wrapper. Only arguments is sent as the tool inputs. fixture.source_sha256 is independently computed over the bytes of a synthetic project file Source.png. On this example server the assigned IDs are character and test-edit.

~~~json
{"tool":"stage_project_inputs","save":"stage_plan","arguments":{"project_id":"character","job_id":"test-edit","inputs":[{"role":"original","project_path":"Source.png","expected_sha256":"$fixture.source_sha256"}]}}
~~~

stage_write is the verified handoff. The next call retries the exact same request.

~~~json
{"tool":"stage_project_inputs","save":"stage_write","arguments":"$stage_plan.write_arguments"}
~~~

~~~json
{"tool":"stage_project_inputs","save":"stage_retry","arguments":"$stage_plan.write_arguments"}
~~~
