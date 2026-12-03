# r02 synthetic validation

Use a fresh disposable run and keep a transcript of the build, binding IDs,
tool schema fingerprint, run endpoint, exact call arguments, result pins and
image blocks. All workflow calls below use MCP. Project and job paths are
relative to their respective roots. In the examples, replace each `$name` with
the actual value from the named response. Replace an entire object placeholder
with the object itself. Read structured content and retain the image blocks.

Start a new run for this revision of the fixture. The manifest must include
`calls.coverage_inspection` and `oracle.initial_clipped_box`.

## Discover and prepare the preview

1. Initialize on the r02 bootstrap, list its tools, call `get_context`, then
   call `open_validation_run` with `{}`. Initialize a separate client using
   the returned `endpoint` verbatim. Call `get_context`, `tools/list`,
   `get_tool_guide` for `r02_validation`, and `get_fixture_manifest` with `{}`.
   Record the run ID, build, contract, bound IDs, actual tool list and schema
   fingerprint, scope and export policies, and fixture identity.
2. Treat the returned manifest as `fixture`. Reopen each of
   `fixture.inputs.{base,donor,conflicting}` with
   `{"root":"job","path":"$ref.path","expected_sha256":"$ref.sha256"}`
   in `inspect_file`. Record dimensions, native samples and sRGB, ICC, gAMA
   and cHRM fields. Call `discover_artifacts` with
   `{"scope":"release","path":"$fixture.release_root"}`. For each
   `fixture.untouched` row, call `inspect_fixture_file` with its `root`
   and `path` and compare the returned SHA-256 with that row's starting pin.
3. Call `normalize_image_color` with `fixture.calls.normalize`. First omit
   `source_assumption` to check the untagged rejection. For a second negative
   check, set `source` to `fixture.inputs.conflicting` and omit the assumption.
   Review the positive relabel plan and send its exact `write_arguments`.
   Inspect the verified `artifact` and check zero changed RGB and alpha samples
   and the base's sRGB declaration. Save it as `normalized_ref`.
4. Call `build_edit_mask` with `fixture.calls.initial_mask`. Use the
   returned `evidence_path` and `evidence_sha256` to make the `{path,sha256}`
   prior definition pin. Reopen the definition under that pin and save the
   original overlay.
5. Call `select_native_feature` with `fixture.calls.outgoing_selection`.
   Call it again with `fixture.calls.incoming_selection` plus
   `source: "$normalized_ref"`. Verify counts against
   `fixture.oracle.source_feature_pixels` and `donor_feature_pixels`. Review
   the mask pins, half-open boxes and zero mask values in the opening. The
   incoming result also supplies an inward matte for review.
6. Build `coverage_args` from the independent selections and the fixture's
   full-canvas ROI. Reopen `fixture.inputs.inspection_roi` and both
   `artifacts.mask` refs with the pinned job `inspect_file` call in step 2.

   <!-- example: independent_coverage protected_edit -->
   ```json
   {
     "source_feature_path": "$outgoing.artifacts.mask.path",
     "donor_feature_path": "$incoming.artifacts.mask.path",
     "coverage_inspection": {
       "roi": "$fixture.calls.coverage_inspection.roi",
       "outgoing_sha256": "$outgoing.artifacts.mask.sha256",
       "incoming_sha256": "$incoming.artifacts.mask.sha256",
       "suspected_selector": "$fixture.calls.coverage_inspection.suspected_selector"
     }
   }
   ```

   Use the preparation call in step 8 with the **initial** mask. Merge
   `coverage_args` into its `next_call.arguments` and preview without a
   review receipt. Both the legacy
   `feature_coverage.regions.incoming_outside_effective_permission.pixels`
   and `feature_coverage.independent.verified.incoming_clipping.finding.pixels`
   must equal `fixture.oracle.initial_clipped_pixels`. Save the finding's
   half-open `bbox` and compare it to `fixture.oracle.initial_clipped_box`.
   Inspect both `coverage-incoming_clipping-mask` and
   `coverage-incoming_clipping-proposed` in the preview's `artifacts` by job
   path and `expected_sha256`. Compare each artifact's `box` to the finding
   and its `pixel_sha256` to the reopened `preview.pixel_sha256`. The mask's
   four crop-local samples in row-major order must match
   `fixture.oracle.initial_clipped_mask`.
7. Call `build_edit_mask` with `fixture.calls.refine_mask` plus
   `prior_definition` from step 4. Inspect the mask delta and verify hard
   exclusions remain excluded. Retain the inward opacity and selection matte
   as evidence. The golden composite uses the native donor's baked alpha.
8. Call `prepare_donor` with the fields in `fixture.calls.prepare` plus
   the following fields. Form the permission and exclusion refs from the
   respective paths and SHA-256 fields in the refined mask result. Use only
   the two listed refs from the selection handoffs.

   ```json
   {
     "donor": "$normalized_ref",
     "permission": {"path":"$refined.mask_path","sha256":"$refined.mask_sha256"},
     "exclusions": {"path":"$refined.exclusions_path","sha256":"$refined.exclusions_sha256"},
     "source_feature": "$outgoing.handoff.source_feature.prepare_donor.source_feature",
     "donor_feature": "$incoming.handoff.donor_feature.prepare_donor.donor_feature"
   }
   ```

   Reopen the evidence and restored mask and verify the restored count against
   `fixture.oracle.restored_pixels`. Check the prepared donor and proposed
   native samples at the restored strand, neck, clothing and partial-alpha
   points in the oracle. Preserve the exact `next_call`.
9. Merge `coverage_args` into the refined `next_call.arguments` and send
   them to `protected_edit`, adding
   `save_review_receipt: true`, `include_proposed: true`, and
   `include_difference: true`. Supply `fixture.calls.review_boxes` as
   `review_boxes` and `fixture.calls.required_clear` as `required_clear`.
   Check the input pins, review ID, apply key and review receipt. Compare the preview's proposed pixel digest with the fixture
   oracle and the preparation response. Reopen the sealed review JSON and its
   proposed PNG and compare the entire native canvas to the pinned oracle
   PNG with `analyze_image_region` at tolerance zero. Use `source` set to the
   sealed proposed PNG's `{path,sha256}`, `comparison: "$fixture.oracle.ref"`
   and `box: "$fixture.oracle.box"`. Require `difference.exact_mismatch_count: 0`
   and an empty `feature_coverage.failures` list.
   Check `feature_coverage.independent.inputs` against the pinned ROI,
   incoming and outgoing masks, permission, exclusions and restoration.
   Under `geometry`, restoration covers three pixels, nonzero weight covers
   66, and full weight covers 65. Record the compositor weight pixel pin,
   mode `I;16` and denominator 65025. Require all six `verified` findings
   to have zero pixels and null boxes. Record `suspected.color_remnants`
   separately as advisory. The receipt's `coverage.features.independent`
   must match the response and its `inputs.inspection_roi` must match the
   fixture pin. See the [independent coverage contract](protected_edit.md#independent-coverage).
10. Use the sealed proposed PNG from step 9 and the historical clipping box
    from step 6 to review the same boundary after refinement. Confirm
    `tools/list` advertises `review_images.presentation` and select the
    requested `detail-1` from that call. Output names are validated against
    the requested artifacts at runtime. An endpoint without `presentation`
    can show the sealed preview crops while diagnostic acceptance remains
    pending.

    <!-- example: r02_boundary review_images -->
    ```json
    {
      "base_path": "$fixture.inputs.base.path",
      "result_path": "$proposed.path",
      "panels": [
        {"label":"Original","path":"$fixture.inputs.base.path"},
        {"label":"Aligned donor","path":"$normalized_ref.path"},
        {"label":"Proposed","path":"$proposed.path"}
      ],
      "layout": "grid",
      "native_crops": [
        {"label":"Donor boundary","path":"$normalized_ref.path","box":"$clipping_box"}
      ],
      "views": ["overlay", "amplified_difference"],
      "presentation": {
        "native_scale": true,
        "sheet_size": [256, 256],
        "overlay_opacity": 0.35,
        "difference_gain": 12,
        "magnification": 6,
        "grid": true,
        "rulers": true,
        "defect_boxes": [{"label":"Initial clipping boundary","box":"$clipping_box"}]
      },
      "image_output": "detail-1"
    }
    ```

    Compare the returned input hashes to the original, normalized and sealed
    proposed refs. Check panel order and scale 1, the native crop and paired
    defect box against `clipping_box`, and the detail scale of 6. The detail
    `panel_boxes` locate the two scaled panels within the PNG. Compare the
    returned image block's decoded base64 byte hash to
    `artifacts.details[0].sha256`. Reopen the comparison, panels, views,
    crops, detail and `evidence` JSON with pinned job `inspect_file` calls.
    Keep the diagnostic report and detail pins for optional QC export using
    the [diagnostic review guide](review_images.md#bounded-boundary-review-and-export).
    Show these images alongside the original, proposed output, difference
    and native crops from the sealed review.

## Owner decision

11. Stop before apply and request the actual owner's authorization for the
    disposable run and exact sealed review. Present the run ID, review ID,
    proposed decoded-pixel SHA-256, review receipt path and byte SHA-256,
    coverage, comparison and native details. Use only a decision explicitly
    supplied by the owner after seeing that preview. Retain the owner's verbatim
    instruction with its source. If the owner requests changes, build a new
    preview and repeat this step for its new receipt. While the decision is
    pending, leave the run at its sealed review and report that state. The
    authorization applies to the disposable edit named by that receipt.

## Continue after authorization

12. Copy the exact preview edit arguments. Set `stage: "apply"`, remove
    preview presentation fields and `save_review_receipt`, keep the exact
    `coverage_args` and `required_clear`, and add these
    fields. Keep this complete apply request for the retry.

    ```json
    {
      "stage": "apply",
      "confirmed": true,
      "review_id": "$preview.review_id",
      "review_receipt": "$preview.review_receipt",
      "apply_key": "$preview.apply_key",
      "owner_approval": {
        "scope": "reviewed_protected_edit",
        "review_sha256": "$preview.review_receipt.sha256",
        "evidence": "$actual_owner_instruction_and_reference"
      }
    }
    ```

    Reopen the candidate at `output_path` / `output_sha256` and the apply
    receipt at `apply_receipt`. Verify its candidate pin and review join.
13. Reconnect to the same run endpoint in a fresh MCP session and send the
    complete apply request unchanged. Require the same output path, byte and
    pixel pins, apply receipt and transaction identity.
14. Compare the candidate to the fixture's pinned oracle over the complete
    native box. Use `analyze_image_region` with `source: "$candidate_pin"`,
    `comparison: "$fixture.oracle.ref"`, `box: "$fixture.oracle.box"` and
    `tolerance: 0`. Require `difference.exact_mismatch_count: 0`. Reopen the
    candidate at the oracle's named sample coordinates. Run `review_images`
    with these arguments.

    ```json
    {
      "base_path": "$fixture.inputs.base.path",
      "result_path": "$apply.output_path",
      "mask_path": "$refined.mask_path",
      "exclusions_path": "$refined.exclusions_path",
      "protected_masks": {
        "neck": "$fixture.inputs.neck.path",
        "clothing": "$fixture.inputs.clothing.path"
      },
      "require_unchanged_alpha": true
    }
    ```

    Require `checks.passed: true` and zero off-permission, exclusion,
    neck/clothing and alpha violations. Reopen `artifacts.evidence_path`
    with `inspect_file` to obtain the job-root technical evidence pin. Record
    the independent decoded digest and changed count from the oracle alongside
    the reopened output pin.
15. Plan offline replay with the exact base, mask, exclusion and prepared
    donor refs from the sealed review. Use the reopened candidate as
    `expected_ref`. Require a verified plan and exact pixel match, then send
    the same request with `execution: "write"` and
    `expected_plan_sha256: "$replay_plan.plan_sha256"`. Reopen the written
    `artifacts["evidence.json"]` under the job root to obtain its byte hash.

    ```json
    {
      "check_kind": "offline_fixture",
      "recipe_id": "protected_composite_v1",
      "task_id": "r02-disposable",
      "base_ref": "$review.inputs.base",
      "mask_ref": "$review.inputs.mask",
      "exclusions_ref": "$review.inputs.exclusions",
      "patch_ref": "$review.inputs.donor",
      "expected_ref": "$candidate_pin",
      "donor_blend": "alpha"
    }
    ```

16. Plan a technical record using the reopened `review_images` report as
    independent verification after the oracle comparison has passed. Use
    `{"root":"job","path":...,"sha256":...}` for record refs. Keep the
    protected receipt refs in their original `{path,sha256}` form. Send
    `write_arguments` verbatim and keep the written `record_ref`.

    ```json
    {
      "project_id": "$context.project_id",
      "job_id": "$context.job_id",
      "record_id": "r02-disposable",
      "version": 1,
      "provenance": {
        "phase": "verified",
        "candidate": "$job_candidate_ref",
        "review_receipt": "$preview.review_receipt",
        "apply_receipt": "$apply.apply_receipt",
        "review_evidence": ["$job_oracle_ref", "$job_replay_evidence_ref"],
        "technical": {
          "state": "passed",
          "candidate": "$job_candidate_ref",
          "independent_verification": "$job_technical_evidence_ref"
        },
        "next_action": {"action":"export-qc","instruction":"Export the pinned candidate and evidence to the disposable project."}
      }
    }
    ```

17. Plan an automatic QC bundle with `export_job_results`. Use
    `fixture.candidate_destination`. Review every destination, versioned
    record and artifact pin, then send exact `write_arguments`. For an
    interrupted export retry that same object and require `complete`.

    ```json
    {
      "project_id": "$context.project_id",
      "job_id": "$context.job_id",
      "bundle": {
        "bundle_id": "r02-disposable",
        "record_ref": "$record_write.record_ref",
        "automatic": true,
        "generate_markdown": true
      },
      "outputs": [{
        "role": "candidate",
        "job_path": "$apply.output_path",
        "expected_sha256": "$apply.output_sha256",
        "destination": "$fixture.candidate_destination"
      }],
      "preview_roles": ["candidate", "protected-candidate"]
    }
    ```

18. Reopen the project candidate, bundle index and every output with
    `inspect_file` using `{"root":"project","path":"$row.destination",
    "expected_sha256":"$row.destination_sha256","preview":false}`. Match
    index members against the reopened files. Append record version 2 with
    the exact version 1 hash as `previous_sha256`, the same provenance with
    `phase: "exported"`, reopened project refs in `export_pins`, and
    `next_action: {"action":"verify-untouched","instruction":"Reopen the original fixture release and sentinel pins from a fresh client."}`.
    Review the plan and send returned `write_arguments`.
19. Use a fresh client with only the saved run endpoint and verified record
    ref. Repeat context and guide discovery. Read the latest record and
    follow its job and project candidate refs using `inspect_file`. Check
    exact paths and byte pins against the handoff.
20. Reopen every starting active manifest, release member and unrelated pin
    from step 2. Require identical hashes and verify the discovered active
    release still names the same members. Record the results against the
    acceptance matrix with build, run ID and evidence pins. Report local
    developer and deployed HTTPS results separately.
