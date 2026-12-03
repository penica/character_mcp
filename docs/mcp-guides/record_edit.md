# record_edit

Keep a versioned provenance record for a bound project job. Discover the tool and assigned IDs with `get_context`. The output is canonical JSON under the job root at `edit-records/<record_id>/<version padded to six digits>.json`, with contract `record_edit/v1`.

## Inputs

| Field | Contract |
| --- | --- |
| `project_id`, `job_id` | Exact binding IDs from `get_context`. |
| `record_id`, `version` | Caller-chosen portable ID of 1–64 characters. Use integer version 1 for the first snapshot and increment by one for each subsequent snapshot. |
| `previous_sha256` | Omit for version 1. For later versions, use the SHA-256 of the previous numbered record. |
| `provenance` | Complete snapshot with `phase` and `next_action`. Other fields may be supplied as evidence becomes available. The tool does not merge versions. |
| `execution` | `plan` by default. To write, send the exact returned `write_arguments` with its `expected_plan_sha256`. |

A file reference has `root` (`job` or `project`), `path` (portable path relative to that bound root) and `sha256` (64 lowercase hexadecimal characters for the file bytes). Adapt another tool's path and file digest to this shape. Use the actual byte hash, including when a tool also reports a decoded pixel digest. References may point to other local file types such as prompts and receipts. Separately, `inspect_file` reads PNG, JSON and Markdown.

| Provenance field | What to capture |
| --- | --- |
| `phase` | `drafted`, `planned`, `reviewed`, `applied`, `verified`, `exported`, or `superseded`. Use a candidate for applied, verified or exported. Verified requires passing technical evidence. Exported requires project pins. Superseded requires a `superseded_by` file reference. |
| `sources`, `references` | Ordered authorities with `role`, `ref`, `authority`, `scope` and `status`. |
| `placements` | Entries with `source`, optional native half-open `crop` as four integers, and optional `transform` evidence ref. |
| `generation` | Exact file refs `prompt`, `settings`, `executed_graph` and `receipt` if generation was used. |
| `donor_history`, `mask_history`, `coverage`, `review_evidence` | Ordered lists of evidence refs, with the original versions retained in history. |
| `candidate`, `technical` | Exact applied PNG ref and technical state `pending` (default), `passed` or `failed`. For a decision supply the same `candidate` reference and a separate `independent_verification` file reference. |
| `artistic` | State `pending` (default), `changes_requested`, `rejected` or `approved`. For a decision supply `owner_decision` with `caller_attested: true`, `owner`, verbatim `instruction`, `evidence` and `reviewed_candidate`. The latter is the exact candidate ref in this snapshot. |
| `visual_findings`, `corrections` | Ordered factual observations and corrections, as text. |
| `export_pins` | Project-root file refs verified independently from the export receipt. |
| `next_action` | Portable `action` ID and explicit `instruction` sufficient for a fresh coordinator to resume. |

For a decided artistic state, save the actual owner's instruction and pin the UTF-8 Markdown or JSON evidence containing it. For JSON, the instruction must appear in a string value. Supply the decision only after receiving that instruction about the exact reviewed candidate. Passing technical checks, completing an export, or using a protected-edit confirmation never supplies owner evidence. The tool checks the matching candidate, file pin and quoted instruction. The caller attests the decision and identity. The record carries that attestation and confers no publication authority.

Each list accepts up to 32 entries. Text fields accept up to 4,096 characters. The encoded record and owner document each have a 1 MiB cap. Other referenced files are capped at 32 MiB per file, with 128 MiB total per call across distinct refs.

## Plan, write and resume

Example draft call with the IDs used in the disposable bundle tests.

~~~json
{"project_id":"character","job_id":"test-edit","record_id":"fixture-edit","version":1,"provenance":{"phase":"drafted","next_action":{"action":"verify-candidate","instruction":"Inspect native protected pixels."}}}
~~~

1. Call `record_edit` with this object. On `status: "planned"`, review the exact `write_arguments` and `plan_sha256`. The planned `record_ref` predicts the bytes and path.
2. Call `record_edit` again using `write_arguments` verbatim. Save the `record_ref` from `status: "written"`. The server reopens the written file and verifies its hash before returning that status. Keep the arguments for retries.
3. In a fresh session call `inspect_file` using `root: record_ref.root`, `path: record_ref.path`, and `expected_sha256: record_ref.sha256`. Read `structuredContent.json.provenance.next_action` and pin further evidence as needed. The current coordinator must hand off the latest verified record ref and the binding IDs. To append, use the same record ID, the next version number, and the previous ref's SHA-256 as `previous_sha256`.
4. Pass the written `record_ref` as `export_job_results.bundle.record_ref`. After independent project readback, append a version with `phase: "exported"`, the verified project refs in `export_pins`, and the next action. The index and copied record remain pinned to the snapshot reviewed for that bundle.

A retry with the exact write arguments verifies the existing record in place, even if a historical input has since moved. A different record at the same version returns `version_conflict` with the actual SHA-256. A changed predecessor, evidence pin, or plan blocks a new write. Restore the reviewed bytes or make a fresh plan from the appropriate predecessor. If storage is interrupted, retry the same write arguments. A job lock serializes cooperating record writers.

## Ingest protected-edit receipts

Copy the `review_receipt` value from receipt-backed `protected_edit` preview to
`provenance.review_receipt`. It has exactly `path` and `sha256`, relative to the
job root. A reviewed record can carry this pin before apply. After apply, add
`provenance.apply_receipt` from the apply result and set
`provenance.candidate` to
`{"root":"job","path":<output_path>,"sha256":<output_sha256>}`.

The server verifies the v1 receipt files, the matching review ID and apply key,
the attested review pin, the proposed and output pixel digests, the exact
candidate pin, and encoded hashes at the documented receipt edges. These
include any pinned inspection ROI, requested detail crops, bounded independent
finding crops and compositor-weight PNG supplied by the review receipt. The
protected-edit attestation authorizes the reviewed apply. Supply independent
technical verification and an explicit artistic decision with their respective
evidence when recording those states. See the [receipt edge contract](../handoffs/daisy-back-r02-tooling.md#gate-3-receipts-and-gate-6-handoff).

Receipt documents are capped at 128 KiB and each referenced PNG at 40 MiB within
the call's 128 MiB source budget. If the tool returns
`invalid_protected_evidence`, restore the pinned files or use the receipt pair
and candidate returned together by the intended edit. Send the original
`write_arguments` after an interrupted write.

### Reference an exported evidence bundle

On a new version, copy the exact `bundle_ref` returned by
`export_job_results` into `provenance.bundle_refs`. Supply up to eight distinct
refs. An exported phase accepts compact refs in place of per-file
`export_pins`. Record creation checks the pinned project index and its
members. Older record versions keep their original bytes and pins.
[Bundle verification and recovery](export_job_results.md#verify-and-recover-a-portable-bundle)
