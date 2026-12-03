# artifact_source_packet

Inventory pinned originals in the job root and preserve native observation crops. Paths are job-root-relative. A task_id is a caller-chosen 1–64 character identifier using ASCII letters, digits, dot, underscore and hyphen, starting with a letter or digit.

| Mode | Required | Optional or inapplicable |
| --- | --- | --- |
| plan (default) | task_id, originals, piece_ids, observations | vendor_evidence, schema_version = "1.0". Omit expected_plan_sha256. |
| write | Same request, execution = write, expected_plan_sha256 from plan | Same options as plan. |

originals and piece_ids must be nonempty. Each list has a 128-entry limit. Each original or vendor evidence ref requires path and file sha256, with optional role, authority (a string or string map), authority_scope and authority_status. Originals must be PNG, JPEG or WebP. piece_ids are distinct nonempty strings. Each observation requires feature_id, piece_id from the list, view, purpose, certainty (observed, inferred or unknown) and limitations (string or string list). Supply source_path matching an original and an integer box [left, top, right, bottom] in native pixels, with a top-left origin and exclusive right and bottom edges. A box must have positive area and fit within the decoded size. Only an unknown observation can omit both. EXIF orientation is recorded and crops use the original pixel orientation.

## Response and handoff

Read structuredContent or its JSON text counterpart. No MCP image block is returned.

- status is planned, written or blocked. Read blockers[] for the reason and replan after restoring pins, correcting inputs or resolving a packet conflict.
- On a successful plan, packet_path and artifacts.evidence_path are proposed. On a successful write, they identify sealed files. A write-time block can still include the proposed paths.
- inputs.originals[] contains the pinned path, metadata, size, bytes, decoded pixel_mode and pixel_sha256. inputs.vendor_evidence[] records file refs and byte counts. metrics gives original_count, observation_count, crop_count and exact_duplicate_groups. observations[i].crop_path may be null.
- artifacts.crops[] and the nullable artifacts.contact_sheet provide path, sha256, pixel_sha256, size, mode and format. The contact sheet also has derived_display and panels, each with observation_index (one-based), crop_path, panel_box and image_box in sheet pixels. Crops are PNG or TIFF for CMYK sources. Pass a written PNG crop as path and sha256 to artifact_stage_packet.slots[i].ref.

## Example

The original is 4×3 in the synthetic staging example. Save the first call's arguments as source_args for later calls, then substitute response references as in the staging guide.

~~~json
{"tool":"artifact_source_packet","save":"source_plan","arguments":{"task_id":"example-source","originals":["$stage_write.inputs.0.ref"],"piece_ids":["body"],"observations":[{"feature_id":"edge","piece_id":"body","view":"rear","source_path":"$stage_write.inputs.0.job_path","box":[1,0,4,2],"purpose":"Inspect edge","certainty":"observed","limitations":[]}]}}
~~~

~~~json
{"tool":"artifact_source_packet","save":"source_write","arguments":{"$extend":"$source_args","execution":"write","expected_plan_sha256":"$source_plan.plan_sha256"}}
~~~

~~~json
{"tool":"artifact_source_packet","save":"source_retry","arguments":{"$extend":"$source_args","execution":"write","expected_plan_sha256":"$source_plan.plan_sha256"}}
~~~

Retry the write with identical resolved arguments. In the example notation, $extend copies the named argument object and the other keys replace entries in that copy.
