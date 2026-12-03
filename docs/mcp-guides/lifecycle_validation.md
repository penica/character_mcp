# Fresh-client disposable lifecycle acceptance

## Copy into a fresh client

Give the client a Streamable HTTP connection to the validation bootstrap and
the assignment below. Replace the URL placeholder with the reachable operator
URL. The bootstrap and the returned run endpoint need separate MCP connections.

~~~text
Run #72 gate 6 against the disposable Character MCP bootstrap at <BOOTSTRAP_URL>.
Use only Character MCP calls. Start with get_context on the bootstrap and its
returned open_validation_run call. Initialize the returned endpoint, follow its
first_call and load the guide named by the compact context. Verify the run is
a lifecycle validation fixture before writing. Review Turnaround (eight
members, seven overview panels, v1.1 to v1.2) and Kit (three members, two
overview panels, first v1.0). Follow the guide through the exact review and
publication intent. Stop and show me both intents and their digests before
recording any attestation or making any publication or documentation writes.
Wait for my explicit fixture authorization for the exact intents. Preserve
all pins and exact continuation arguments. When authorized, complete both
fixture workflows and verify the resulting state in a fresh MCP session.
Report each outcome as PASS, FAIL, BLOCKED or NOT RUN, with pins and blockers.
~~~

## Discover, stage and present

1. On the run endpoint send the returned `get_context({"detail":"compact"})`
   and its `first_call`. Use `get_context({"detail":"full"})` and `tools/list` for full tool
   exposure, capabilities and exact grants. Call `get_fixture_manifest({})`.
   Confirm `fixture_mode == "lifecycle"`, the matching run ID, validation
   environment and the same project and job IDs in the fixture's `stage`.
   If any differ, stop. The fixture manifest gives starting values. Read
   current bytes through inspection and the lifecycle tools.
2. For each object in `sets`, send its `stage` to `stage_project_inputs`.
   Review the source pins and send the returned `write_arguments`. Require
   `status: "verified"` and `byte_exact: true`. Match staged inputs by
   `role` to member IDs. For each `review_sheet_groups` list, call
   `review_images` with that group's first and last staged `job_path` as
   `base_path` and `result_path`, `layout: "grid"`, `image_output: "panels"`
   and ordered `panels: [{"label": "<member_id>", "path": "<job_path>"}]`.
   Show the native MCP image blocks to the reviewer. Save each sheet's
   `artifacts.panels` path and hash. Turnaround has two review sheets.
3. Send `review` to `prepare_approval_set` and replay its
   `write_arguments`. Confirm `state: "completed"`, the exact member order,
   filenames, hashes and source revisions. Turnaround includes r01
   carry-forwards and r02/r03 candidates. Open the labeled packet thumbnail
   and native strip with `inspect_file` using `root: "project"`,
   `path: "<packet_path>/<manifest overview or native_overview path>"`
   and the corresponding `expected_sha256`. Compare the native strip pin and
   panel layout with `expected_native_overview`. The presentation sheets,
   labeled packet thumbnail and lossless strip each serve a distinct purpose.
4. Send `project_id`, `release_root`, `candidates_path` and
   `release_version` from `review` to `discover_project_reviews`.
   Reopen with `selection_id` and `expected_review_manifest_sha256` from
   sealing. Verify the exact manifest and save `active_manifest_sha256`
   (null for Kit). Use the same `project_id` and `release_root` in
   `plan_publication_intent`. Its `publication` object is:

   ~~~json
   {
     "review_manifest_path": "<sealed.review_manifest_path>",
     "review_manifest_sha256": "<sealed.review_manifest_sha256>",
     "release_version": "<review.release_version>",
     "publication_kind": "<dataset.publication_kind>",
     "expected_current_manifest_sha256": "<exact review discovery active_manifest_sha256, or JSON null>",
     "derived_files": [{
       "review_path": "<sealed.manifest.native_overview.path>",
       "published_path": "<dataset.expected_native_overview.path>",
       "sha256": "<sealed.manifest.native_overview.sha256>",
       "role": "native overview"
     }]
   }
   ~~~

   Replace placeholders with values, preserving JSON null where applicable.
   The prior strip is already declared with its pin in the prior manifest.
   The winding order comes from the explicit panel list. All stage source,
   release, governance and external paths are project-relative. Stage output
   and diagnostic sheets are job-relative. Published member filenames are
   release-relative and `derived_files[].review_path` is packet-relative.
5. Present both complete `publication_intent` objects and their digests with
   the review sheets, selected-member ledger, carry-forwards, exact native
   strip destinations, archive plan and retirements. Save both full intent
   call arguments plus the run endpoint and packet pins. **Stop here.**
   Sealing and preflight are technical preparation. The owner decision and
   publication are blocked pending an explicit instruction for these exact
   disposable intents. Report them as BLOCKED at this checkpoint.

## Resume after explicit fixture authorization

1. Reconnect to the saved run endpoint and rediscover the binding and review.
   Repeat both intent calls and compare the digests. If an intent changed,
   report the blocker and obtain a new review and instruction. Use the actual
   authorizer, date, exact instruction, decision and scope from the explicit
   authorization for this fixture. Use `record_project_owner_decision` with
   the same intent call arguments plus a stable `request_id`,
   `publication_intent_sha256` and an `attestation` object with
   `mode: "caller_attested"`, `owner`, `date` (ISO date), `instruction`,
   `decision` and `scope`. Publishing either strip requires an approval
   with `scope: "release_and_derivatives"`. Recover a lost decision response
   with `get_project_owner_decision` using the project, release and request
   ID, or retry the exact record call. Save the pinned `decision_ref`.
2. Call `publish_approved_set` with project ID, release root, the fields of
   `publication` at the top level and `decision_ref`. Check
   `publication_review` against the approved intent and submit the exact
   returned `write_arguments`. Save them and retry verbatim after a lost
   response or recoverable interruption, even after the active manifest
   changes. Save the committed `manifest_path` and `new_manifest_sha256`
   as a `{path, sha256}` pin. Turnaround must preserve the prior manifest,
   eight images and prior strip at the archive paths. Kit uses its own
   sequence and has no predecessor.
3. Reopen the current status Markdown and registry at their dataset paths.
   For each call to `govern_project`, supply the bound IDs and set
   `expected_before_sha256` to the current target pin. Update the
   `Publication` Markdown section with an operation containing
   `kind: "update_markdown_section"`, `target`, `heading: "Publication"`
   and `body` describing the committed version and manifest.
   For each `registry_transitions` entry, use
   `kind: "record_release_transition"`, the registry as `target`, the
   committed `manifest` pin, and the fields of that entry. A carry-forward
   reuses the existing approved row and omits `previous`. For a replacement,
   verify the supplied `previous.artifact` pin against the archive map.
   Review each governed plan, send its exact `write_arguments`, verify the
   `readback` and use its SHA-256 as the next old pin for the same document.
   Save each reviewed call and receipt. After a lost document response, retry
   that write verbatim. Publication and approval remain committed. If
   resuming partway through documentation, replay saved document calls or
   reconcile current rows and pins before planning the remaining edits.
4. Run each dataset's `validation` with `validate_project` after the writes.
   Save the returned job-relative `evidence` pin. Inspect check statuses,
   counts, findings and unavailable checks. For the expected positive path,
   both reports pass, including seven current and seven archived panel
   comparisons for Turnaround and two current panel comparisons for Kit.

## Independent readback

Open a new MCP session using the saved run URL. Give the verifier the exact
intent and review pins, decision request IDs and refs, committed manifest
pins, document readbacks and validation evidence pins. Initialize and verify
the binding before reading. Use only inspection, discovery and validation.

- Reopen each decision by request ID and compare the ref and intent digest.
  Use `inspect_file` with `root: "project"` and `expected_sha256` to read
  the active manifest. Check version, member order, candidate revisions,
  carry-forwards, decision ref and exact derivative path and hash. Reopen all
  member and derivative files.
- Reopen the archived Turnaround manifest using the active manifest's
  `supersedes` pointer and compare its hash with the original fixture pin.
  Reopen each `archived_files` entry at its `archived_path`. Check that the
  retired paths are absent using `inspect_fixture_file`. Confirm Kit has
  no archive pointer and its release version is v1.0.
- For each current and archived native strip, inspect each declared half-open
  panel box with `inspect_file` using `crop` and the strip pin. Compare
  `preview.pixel_sha256` with `image.pixel_sha256` from the exact published
  or archived member corresponding to the panel. Check order, dimensions and
  mode. Inspect the job review sheets separately at their saved pins.
- Reopen the latest status Markdown and registry by their readback pins.
  Verify the published paths and canonical carry-forward rows, replacement
  links to archived predecessors and preserved unrelated entries.
- Reopen the persisted validation report under `root: "job"` and rerun
  release validation with `persist: false`. Report technical verification,
  owner decision, publication, documentation and independent acceptance
  separately. A failure in a later step leaves earlier receipts available.
