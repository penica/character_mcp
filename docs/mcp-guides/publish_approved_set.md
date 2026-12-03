# publish_approved_set

Publish an owner-reviewed set under the endpoint's default lifecycle root as reported by `get_context.path_bases.publish_approved_set`. Publication switches SET_MANIFEST.json as its commit point. Obtain the actual owner decision covering the exact review manifest digest, release version, scope and intended use before planning publication.

| publication_kind | Required besides release_root, review_manifest_path, review_manifest_sha256, release_version and owner_approval | Optional or inapplicable |
| --- | --- | --- |
| first | No active manifest at the release root | Omit expected_current_manifest_sha256 and prior_derived_pins. |
| supersession | expected_current_manifest_sha256 from the current active manifest | prior_derived_pins when a legacy derivative lacks a file hash. |

For either kind, execution defaults to plan. Omit expected_plan_sha256 in plan. Use the exact returned write_arguments for write and retry. release_version is canonical vX.Y. review_manifest_path and review_manifest_sha256 come from the completed prepare_approval_set response for that release.

owner_approval requires mode = caller_attested, review_manifest_sha256, release_version, date (ISO YYYY-MM-DD), scope, intended_use, limitations (string list), and evidence_reference. The digest and version must match the request. Record the owner's actual instruction and evidence reference. The server records the caller's attestation. It has no means to authenticate the owner decision.

Optional derived_files rows require published_path, sha256, role and exactly one of review_path (relative to the sealed review packet) or project_path (relative to the endpoint's default lifecycle root when using that route). published_path and prior_derived_pins[].path use the active route's path base. Each prior pin row also requires sha256.

On an operator-enabled project endpoint, pass the exact `project_id` used to seal the packet. Discover the route under `get_context.path_bases["publish_approved_set.with_project_id"]`. The project route accepts sealed `review_path` derivatives only. By default, active destinations and prior files must be inside the selected `revision_roots` directory and outside other configured release, candidate and QC directories.

## External overview on a configured project

For a disposable validation run, the normal bootstrap provisions the release
and both grants. Follow the [independent T17 external-overview calls](pilot-phase-4-acceptance.md#external-overview-variant)
using the fixture manifest and a separate owner decision.

Use separate project and job directories and keep the operator-owned JSON outside both. Extend the binding with the exact selected release and each external file path and pin. The example uses project-relative paths and placeholder digests. Replace both digests with 64 lowercase hexadecimal characters before starting the server. Obtain the old digest by verifying the existing file against the active manifest. Use the sealed review overview digest for the new destination.

```json
{
  "project_id": "sample-project",
  "job_id": "overview-review",
  "project_root": "/path/to/disposable/project",
  "candidate_dirs": ["Release/Candidates"],
  "qc_dirs": [],
  "revision_roots": ["Release"],
  "allow_project_lifecycle": true,
  "external_release_derivatives": {
    "Release": {
      "Turnarounds/overview-v1.0.png": "<old overview SHA-256>",
      "Turnarounds/overview-v1.1.png": "<sealed review overview SHA-256>"
    }
  }
}
```

Start or restart the endpoint after editing the config. The grants apply only to the named release and exact case-sensitive paths and hashes. External files must be outside all configured release, candidate and QC directories. Assign each external path to one release. Keep release and derivative directories under exclusive operator control during publication. The server serializes its project writes and reopens paths without following symlinks.

```bash
.venv/bin/python server.py --port 18876 --edit-root /path/to/disposable/job --project-config /path/to/operator/project.json
```

Connect via Streamable HTTP at `http://127.0.0.1:18876/mcp`. Use the [configured project review calls](../../skills/character-protected-edit/references/asset-lifecycle.md#review-and-publish-a-configured-project) to seal a review for `v1.1` with an overview and the original active manifest SHA-256. You can seal it before adding the new destination grant, then restart and use the same packet. Save the completed review as `seal`. Use `inspect_file` to verify the current overview in place.

```json
{"tool":"inspect_file","arguments":{"root":"project","path":"Turnarounds/overview-v1.0.png","expected_sha256":"<old overview SHA-256>"}}
```

Obtain the owner's decision for the sealed packet and record it as `owner.supersession`. Substitute the indicated saved values, and use the pin of the original active manifest as `prior.sha256`.

```json
{"tool":"publish_approved_set","save":"external_plan","arguments":{"project_id":"sample-project","release_root":"Release","release_version":"v1.1","publication_kind":"supersession","review_manifest_path":"$seal.review_manifest_path","review_manifest_sha256":"$seal.review_manifest_sha256","expected_current_manifest_sha256":"$prior.sha256","owner_approval":"$owner.supersession","derived_files":[{"review_path":"$seal.manifest.overview.path","sha256":"$seal.manifest.overview.sha256","role":"overview","published_path":"Turnarounds/overview-v1.1.png"}]}}
```

If the legacy entry lacks a digest, include `"prior_derived_pins": [{"path":"Turnarounds/overview-v1.0.png","sha256":"<old overview SHA-256>"}]` in the plan arguments. This pin must also match the operator grant. Omit the row when the manifest already contains its SHA-256.

Verify that the plan lists the prior overview in `archive.archived_files` and the replacement in `derived_files`. A declared prior derivative must be authorized and byte-verified even if the owner elects to publish a successor without a replacement. The new destination must be vacant unless it is the exact same active path and pin being carried forward. The archive keeps the original manifest byte for byte and records the external overview under its `_project_relative` subtree. Use the returned archive path for readback.

```json
{"tool":"publish_approved_set","save":"external_write","arguments":"$external_plan.write_arguments"}
```

The transaction verifies the archive before replacing the active manifest and verifies the archive and new active files again before retiring old paths. Preserve the packet, both operator grants and the exact write arguments until the receipt verifies. On interruption, resend the same arguments after restoring any damaged pinned bytes. After a successful write, use `inspect_file` with the returned manifest, external destination and archive paths and pins.

## Response and handoff

Read structuredContent or its JSON text counterpart. No image block is returned. MCP isError with actionable text in content reports stale or invalid approval, conflicting paths or interrupted work. Correct preflight errors and obtain a new plan if inputs change. To recover durable intent after interruption, retry its exact write_arguments.

- state = planned or completed. Both have plan_sha256 and write_arguments, manifest_path, previous_manifest_sha256 (nullable), new_manifest_sha256, members, derived_files, review_packet, archive, owner_approval, verification and project_record_updates. Only completed includes receipt_path. On a completed write, use manifest_path and new_manifest_sha256 as the current active manifest pin.
- members[] includes member_id, published_filename, release_version, sha256, size_bytes, source_candidate_path, source_candidate_revision, review_copy_path and carry_forward, with carry_forward_proof or preserved member metadata where applicable. Active member paths are relative to the release root. review_packet provides path, sha256 and selection_id. derived_files[] records the pinned sources and destinations.
- archive is null on first publication. On supersession, archive includes release_version, archive_path, archived_manifest_path, archived_manifest_sha256 and archived_files mapping each old path relative to the active route to archived_path and sha256. Existing readers can consult this exact archived pin if the active manifest changes.
- verification is null on plan. Completed writes give active_files, prior_archive (null for first publication) and retirement. project_record_updates identifies records for the caller to update separately.

## First publication example

After showing approval_write's sealed packet and obtaining actual approval, bind owner.first to the attestation with the fields above. This example includes the sealed overview as a derivative.

~~~json
{"tool":"publish_approved_set","save":"first_plan","arguments":{"release_root":"Release","review_manifest_path":"$approval_write.review_manifest_path","review_manifest_sha256":"$approval_write.review_manifest_sha256","release_version":"$approval_write.manifest.release_version","publication_kind":"first","owner_approval":"$owner.first","derived_files":[{"review_path":"$approval_write.manifest.overview.path","sha256":"$approval_write.manifest.overview.sha256","role":"overview","published_path":"Release/overview_v1.0.png"}]}}
~~~

~~~json
{"tool":"publish_approved_set","save":"first_write","arguments":"$first_plan.write_arguments"}
~~~

~~~json
{"tool":"publish_approved_set","save":"first_retry","arguments":"$first_plan.write_arguments"}
~~~

## Supersession example

After showing carry_write's new packet, bind owner.supersession to a fresh actual attestation covering its digest, version and scope.

~~~json
{"tool":"publish_approved_set","save":"supersession_plan","arguments":{"release_root":"Release","review_manifest_path":"$carry_write.review_manifest_path","review_manifest_sha256":"$carry_write.review_manifest_sha256","release_version":"$carry_write.manifest.release_version","publication_kind":"supersession","owner_approval":"$owner.supersession","expected_current_manifest_sha256":"$first_write.new_manifest_sha256"}}
~~~

~~~json
{"tool":"publish_approved_set","save":"supersession_write","arguments":"$supersession_plan.write_arguments"}
~~~

~~~json
{"tool":"publish_approved_set","save":"supersession_retry","arguments":"$supersession_plan.write_arguments"}
~~~
