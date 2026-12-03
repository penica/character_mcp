# Travel Kit release candidate verification

The local Streamable HTTP test uses one synthetic Travel Kit candidate from donor
preparation through publication. It opens a disposable validation run using
`get_context` and `open_validation_run`, follows the returned run endpoint, then
uses `get_context` and `get_fixture_manifest` to capture the binding and fixture
pins. Always initialize the MCP session and inspect `tools/list` before using a
new endpoint.

Run the fixture with an existing dependency environment:

```bash
.venv/bin/python -m unittest discover -s tests -p test_streamable_http.py -k travel_kit -v
```

| Public tool | Request and readback |
| --- | --- |
| `inspect_file` | Read job or project paths with `root`, `path`, and `expected_sha256`. Compare native samples and the versioned decoded digest with the fixture oracle. `inspect_fixture_file` still reports the legacy raw decoded SHA-256. |
| `prepare_donor` | Pass the pinned pilot `base`, `raw_donor` as `donor`, `permission`, `source_feature`, `donor_feature`, `deliberate_preservation` as `preservation`, and `exclusion` as `exclusions`. Use the fixture `opacity` as `matte`, `restoration: "solid_color"`, `solid_color: "#14283c"`, and `restoration_region` as `external_restoration`. The initial mask leaves one old-only pixel unresolved. Repeat with `refined_permission` and `strict: true` to resolve it. |
| `protected_edit` | Use `prepare_donor.next_call.arguments` with `stage: "preview"`. Optionally add `include_difference: true` and `review_boxes: [[0,0,6,3]]`. Match `input_sha256` and `proposed_pixel_sha256` to the preparation response. Send the reviewed arguments with `stage: "apply"`, `confirmed: true`, and the exact `review_id` after the approval gate. Use the prepared donor's alpha directly. |
| `artifact_verify_replay` | Use `check_kind: "offline_fixture"`, `recipe_id: "protected_composite_v1"`, `execution: "plan"`, and `donor_blend: "alpha"`. Pass the job base, prepared donor, permission, exclusions, and applied pins as `base_ref`, `patch_ref`, `mask_ref`, `exclusions_ref`, and `expected_ref`. Require both file and decoded-pixel equality. |
| `record_edit` | Use `execution: "plan"` and submit the returned `write_arguments`, which set `execution: "write"`. Pin the restored candidate, donor evidence and comparison in the first version. Pin the export results in the next version, with the first version's digest as `previous_sha256`. |
| `export_job_results` | Plan, then submit `write_arguments`. Export the restored pin to `Working/Travel Kit/case_v.1.2-r02.png`. Include the exact candidate and comparison pins with the record in the evidence bundle. Reopen the returned project-relative paths and match their hashes to the receipt and index. Retry the identical write. |
| `prepare_approval_set` | On the operator-enabled disposable project binding, plan and write a review for `Props/Travel Kit`, version `v1.2`, candidates at `Working/Travel Kit`. Use the verified project export pin for case and carry forward the pinned strap and latch. Reopen the review manifest and verify the prior active manifest pin. |
| `publish_approved_set` | Plan a `publication_kind: "supersession"` using the previous active manifest and sealed review manifest. Obtain explicit owner approval for the exact publication review digest and plan again with the attestation. Submit the returned `write_arguments`, retry them, and pin the active manifest, published case PNG and archived prior manifest. |

The automated lifecycle check reconnects over loopback using an operator
configuration that explicitly enables lifecycle for the same disposable job
and project. Its caller attestation is synthetic. Use separate, fresh unapproved
fixtures for production approval gates and rejected publication attempts. Keep
the synthetic attestation confined to its test fixture. External overview
grants, stale pins, interrupted writes and recovery retain their independent
MCP coverage. See the [external overview guide](publish_approved_set.md#external-overview-on-a-configured-project).

The initial oracle expects four changed RGB pixels and the restored oracle
expects five. Both expect zero outside-permission, exclusion and alpha
changes. The restored candidate's encoded SHA-256 follows the same bytes from
apply through replay, record, export, review and publication. The local
verification provides synthetic evidence. Deployed MCP and the owner artwork
trial remain pending under [issue #33](https://github.com/penica/character_mcp/issues/33).
