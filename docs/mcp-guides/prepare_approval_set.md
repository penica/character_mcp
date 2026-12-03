# prepare_approval_set

Seal an immutable selection for owner review. Paths use the endpoint's default lifecycle root as reported by `get_context.path_bases.prepare_approval_set`. On an operator-enabled project endpoint, pass its exact `project_id` to use project-relative paths and review exported bytes in place. The release must match `revision_roots` and the effective working path must match `candidate_dirs`. Discover the route under `get_context.path_bases["prepare_approval_set.with_project_id"]`.

| Mode | Required | Optional or inapplicable |
| --- | --- | --- |
| plan (default) | release_root, release_version, expected_member_ids, selection | candidates_path defaults to the release's Candidates directory. overview is optional. Omit expected_plan_sha256. |
| write | Same request, execution = write, expected_plan_sha256 | Copy the plan's write_arguments. |
| carry-forward (either execution mode) | expected_current_manifest_sha256 and a row with carry_forward = true and the exact active member path, ID and file pin | For a selection without carry-forward the manifest pin is optional. |

Use canonical vX.Y for release_version. On the default route, release_root can be "." for the endpoint root. Supply 1–256 ordered selection items with member_id, source_path, source_revision, sha256, published_filename and optional carry_forward (false). The case/Unicode-normalized IDs must be unique and the expected IDs must exactly match the selection. Use loose candidate files under the working area or the exact active member sources for carry-forwards. Published basenames must contain one version token such as v.1.1 for release v1.1. Configured project calls follow the operator's [filename policy](publish_approved_set.md#configure-filename-version-tokens). Review-copy and published basenames must each be unique in their own directory. overview contains at most 32 ordered distinct selected member_id and label pairs for an optional derived PNG.

## Response and handoff

Read structuredContent or its JSON text counterpart. No native image block is returned. MCP isError with content text reports invalid inputs, stale pins or storage conflicts. Correct the reported condition, then plan again or retry an interrupted write with identical arguments.

- state = planned or completed. Both include selection_id, plan_sha256, packet_path, review_manifest_path, review_manifest_sha256, manifest and write_arguments. Planned files are proposals. A completed write verified the immutable packet.
- manifest.state remains pending_owner_review. manifest includes schema_version, selection_id, release_root, candidates_path, release_version, expected_member_ids, expected_current_manifest_sha256 and ordered members. Each row has the normalized selection fields, size_bytes, packet-relative review_copy_path and carry_forward_proof when applicable.
- When present, manifest.overview contains panels, path, sha256, width and height in display pixels. Open the file at packet_path plus manifest.overview.path and verify manifest.overview.sha256 before showing it to the owner.
- Use the completed review_manifest_path, review_manifest_sha256 and manifest.release_version to get a read-only publication review on the same path base before requesting approval. For a project packet, include its `manifest.project_id` in the publication call.

## Native overview and publication handoff

Optionally add `"native_overview_member_ids": ["right", "front"]` to a plan.
Supply 1–32 distinct selected IDs in the exact left-to-right order. The
existing `overview` argument still produces the labeled thumbnail, and one
packet can hold both PNGs. The ordered native subset is part of the selection
identity and its artifact and evidence are pinned by the review manifest.

Native panels use exact selected PNG bytes. Use matching canvas dimensions,
8-bit RGB or RGBA mode, and identical color declarations. The strip preserves
ICC bytes, sRGB intent, gamma and chromaticity when present. Animated PNGs,
color-key transparency, indexed or grayscale modes, and cICP are unsupported.
Sources are limited to 16 MiB and 4,194,304 decoded pixels each. The strip is
limited to 32 MiB, 32,768 pixels wide and 16,777,216 decoded pixels. The
combined member and derivative files must fit the 256 MiB packet budget.

On write, the server reopens the pending strip and pinned review copies before
sealing. It checks each crop against the corresponding source in native mode,
including RGB under zero alpha. Completed write retries recheck the sealed
copies and strip. Read `manifest.native_overview` for the packet-relative PNG
path, file SHA-256, byte count, canvas, mode, color declarations and ordered
panel evidence. Each panel specifies its member ID, packet-relative copy path,
source byte pin, half-open `[left, top, right, bottom]` box, decoded pixel
digest and zero changed pixels. On configured project endpoints, use
`inspect_file` with `root="project"`, `mode="hash"` and the manifest pin to
check the encoded file. Independent verification can reopen the PNG and each
pinned review copy and compare the indicated crops byte for byte after decoding.

Pass the completed review manifest path and pin to publication intent. The
corresponding `derived_files` row uses the existing review source, pin and destination fields.

    {
      "review_path": "NATIVE_OVERVIEW.png",
      "sha256": "$approval_write.manifest.native_overview.sha256",
      "published_path": "$configured_destination",
      "role": "native overview"
    }


Publication intent verifies the sealed native strip and panel evidence, and
binds the exact derivative hash and destination before approval. The project
caller supplies the derivative's `role` and the operator grants the exact path
and SHA-256 for any external destination. To publish the strip, use a decision
with `release_and_derivatives` scope. See the [decision-backed publication guide](publish_approved_set.md#publish-with-a-pinned-project-decision).

## Example

Place a synthetic PNG at Release/Candidates/rear-r01.png in the job root and compute fixture.review_source_sha256 independently over its bytes. This first release has no active manifest.

~~~json
{"tool":"prepare_approval_set","save":"approval_plan","arguments":{"release_root":"Release","release_version":"v1.0","expected_member_ids":["rear"],"selection":[{"member_id":"rear","source_path":"Release/Candidates/rear-r01.png","source_revision":"r01","sha256":"$fixture.review_source_sha256","published_filename":"rear_v.1.0.png"}],"overview":[{"member_id":"rear","label":"Rear"}]}}
~~~

~~~json
{"tool":"prepare_approval_set","save":"approval_write","arguments":"$approval_plan.write_arguments"}
~~~

~~~json
{"tool":"prepare_approval_set","save":"approval_retry","arguments":"$approval_plan.write_arguments"}
~~~

For supersession, this example prepares v1.1 with a carry-forward. first_write comes from the successful first publication example. Use the active member's approved path and exact pin.

~~~json
{"tool":"prepare_approval_set","save":"carry_plan","arguments":{"release_root":"Release","release_version":"v1.1","expected_current_manifest_sha256":"$first_write.new_manifest_sha256","expected_member_ids":["rear"],"selection":[{"member_id":"rear","source_path":"Release/rear_v.1.0.png","source_revision":"v1.0","sha256":"$first_write.members.0.sha256","published_filename":"rear_v.1.1.png","carry_forward":true}]}}
~~~

~~~json
{"tool":"prepare_approval_set","save":"carry_write","arguments":"$carry_plan.write_arguments"}
~~~

~~~json
{"tool":"prepare_approval_set","save":"carry_retry","arguments":"$carry_plan.write_arguments"}
~~~

Retry with the same carry_plan.write_arguments.
