# artifact_stage_packet

Seal ordered byte-exact images and UTF-8 prompt bytes with a rewritten API graph. The packet is inert. It does not submit a job, produce a generation receipt, or inherently provide submit input to comfy_generate. Use the generation tool's own public workflow contract for submission.

| Mode | Required | Optional or inapplicable |
| --- | --- | --- |
| plan (default) | task_id, slots, expected_roles, prompt_ref, workflow_ref, prompt_binding | schema_version = "1.0", mask_polarity, transforms, runtime_pins. Omit expected_plan_sha256. |
| write | Same request, execution = write, expected_plan_sha256 from plan | Same options as plan. |

Refs have job-root-relative path and file sha256. task_id is a caller-chosen portable identifier of 1–64 characters. Each slot requires slot (integer, contiguous from 1), role, ref, expected_format (PNG, JPEG or WEBP), node_id and input_key. expected_roles is the exact role sequence. prompt_binding has node_id and input_key. Each binding must point to a distinct existing string input in the pinned API graph. A slot binding is rewritten to a packet-relative path. The prompt binding is rewritten to decoded UTF-8 text.

Optional mask_polarity is positive_permission or inverse_engine_alpha. transforms records existing operations without applying them. Each record requires a unique existing slot and can include a native nonempty half-open integer crop [left, top, right, bottom], positive finite scale [x, y], and nonnegative integer pad [left, top, right, bottom]. runtime_pins maps portable public names to version strings or digests.

## Response and handoff

Read structuredContent or its JSON text counterpart. There are no image blocks. On invalid order, bindings, pins or digest, MCP returns isError with actionable text in content.

- status = planned includes task_id, schema_version, tool, tool_version, recipe_id, plan_sha256, normalized inputs, artifacts, metrics.slot_count, metrics.slot_bytes, warnings and blockers. artifacts.slots[], artifacts.prompt and artifacts.workflow use packet-relative paths. Slot metadata includes format, mode, size [width, height], pixel_mode and separate pixel_sha256.
- status = verified adds packet_path and receipts[]. Select a receipt by path suffix, such as /slots/1/001.png for the first staged input in this example. Each receipt has job-relative path, sha256 and byte_exact. Slot receipts additionally report decoded pixel metadata. A verified receipt can be used as a path and file sha256 ref for consumers of the sealed file. It proves read-back of a staged file.

## Example

fixture.prompt_ref pins prompt.txt. fixture.workflow_ref pins graph.json, an object with node "1", class_type "LoadImage", and an inputs.image string, plus node "2", class_type "CLIPTextEncode", and an inputs.text string. Save the plan arguments as packet_args.

~~~json
{"tool":"artifact_stage_packet","save":"packet_plan","arguments":{"task_id":"example-stage","slots":[{"slot":1,"role":"reference","ref":{"path":"$source_write.artifacts.crops.0.path","sha256":"$source_write.artifacts.crops.0.sha256"},"expected_format":"PNG","node_id":"1","input_key":"image"}],"expected_roles":["reference"],"prompt_ref":"$fixture.prompt_ref","workflow_ref":"$fixture.workflow_ref","prompt_binding":{"node_id":"2","input_key":"text"}}}
~~~

~~~json
{"tool":"artifact_stage_packet","save":"packet_write","arguments":{"$extend":"$packet_args","execution":"write","expected_plan_sha256":"$packet_plan.plan_sha256"}}
~~~

~~~json
{"tool":"artifact_stage_packet","save":"packet_retry","arguments":{"$extend":"$packet_args","execution":"write","expected_plan_sha256":"$packet_plan.plan_sha256"}}
~~~

Retry the identical resolved write to verify the same packet.
