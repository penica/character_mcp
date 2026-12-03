# resume_protected_workflow

Start a fresh session with `get_context({})`. Use the reported `project_id`
and `job_id` and confirm that the endpoint lists `resume_protected_workflow`.
Pass the exact `record_ref` returned by `record_edit`, or the sealed
`review_receipt` returned by `protected_edit`. The tool reads evidence
and returns `completed`, `outstanding`, `blockers`, `limitations`,
verified `evidence` pins and `owner_decisions`. When available,
`next_call.name` and `next_call.arguments` can be used directly. Execute that
call explicitly. Asking for status creates no artifacts and performs no edits.

- With a recoverable preview ID, pass `preview_request_id`. On builds with
  gate 1 the response points to the exact metadata-only recovery call.
  Use its returned receipt pin to resume. For a missing or pending preview,
  keep and retry the original preview request with its original inputs.
- `awaiting_owner_review` points to pinned inspection of the proposed PNG.
  Use the review artifacts or native crops if the image exceeds inspection
  limits. `rejected` and `changes_requested` report the recorded decision
  and require resolution before continuing the selected workflow.
- `ready_to_apply` requires the caller's actual `owner_approval` for the
  exact sealed review SHA-256. It has the same fields as the protected edit
  approval. An artistic approval in an edit record never supplies this
  attestation. `apply_interrupted` recovers the exact attestation and
  arguments from a sealed apply intent. If no intent was saved, retain
  the original owner attestation for retry.
- `applied` verifies the sealed apply receipt and candidate. With usable
  inputs and no recorded passing technical check, the next call plans
  independent replay. Keep the replay evidence and record it on a successor
  version. A missing or changed input blocks replay even when committed apply
  evidence still verifies. Restore the exact pinned bytes and recheck.
- After recording passing technical evidence, supply `export_bundle_id` to
  get a read-only automatic export plan call if the operator enabled it.
  Otherwise review an explicit destination plan with `export_job_results`.
  Preserve the returned bundle index pin and export arguments.
- For project-only recovery, supply only `bundle_ref` with the binding IDs.
  The result reopens the indexed members and copied record and returns
  source-to-project dependency mappings. When the receipt and candidate
  copies are mapped and match, the response also returns the portable
  candidate, apply receipt and recorded apply attestation. Unmapped job
  dependencies remain outstanding for workflows that need them.

A pinned version is a snapshot. If an adjacent successor is present, follow
the returned call to its verified pin before acting.
The recorded next-action prose is returned for context and never executed.
The tool does not infer a review decision from a receipt, technical result
or development decision. Where the endpoint advertises `govern_project`,
request its read-only plan for an explicitly selected operation. The operator
grant and reviewed plan govern that action. Preserve its exact reviewed write
arguments for retry, then reopen the receipt with `inspect_file`. Release
writes have separate authorization.
