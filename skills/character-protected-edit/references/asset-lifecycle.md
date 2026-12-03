# Prepare, review, and publish asset releases

All three tools require a server started with `--edit-root`. Use forward-slash paths relative to that root for standalone calls. Configured-project candidate preparation uses project-relative paths. All three tools default to read-only `execution: "plan"`. Review the planned inputs and outputs, then call the same tool with the entire returned `write_arguments` object. Save that object before writing so you can retry after a disconnect.

## Prepare the next working batch

Call `prepare_candidates` with these arguments for the synthetic fixture below.

```json
{
  "release_root": "Release"
}
```

The tool reads `SET_MANIFEST.json` and verifies the hashes of the published members before planning next-minor seeds. `candidates_path` defaults to the release's `Candidates` directory. A fresh plan uses the current Europe/Ljubljana minute and returns it as `archive_timestamp`. For filenames the tool cannot bump automatically, pass `mappings` as an object mapping published basenames to new seed basenames with the next canonical `v.X.Y` token.

By default, archive selection uses eligible extensions inferred from published members. Supply one of `archive_extensions`, `archive_names`, or `no_archive: true` to override selection. Matching JSON and XMP sidecars are included by default. Use `sidecar_extensions` or `no_sidecars: true` to change this behavior. Matching AppleDouble entries travel with their selected assets.

- `status: "planned"` returns `release_version`, `candidate_version`, `candidate_filename_version`, normalized `release_root` and `candidates_path`, `release_manifest_path` and `release_manifest_sha256`, and `archive_path` and `archive_index_path`. Each `files` row includes `source_path`, `archived_path`, `source_sha256`, and `bytes`. Each `seeds` row includes `source_path`, `seed_path`, `sha256`, and `bytes`. Check `archive_count` and `seed_count` against the requested batch.
- Call `prepare_candidates` with the returned `write_arguments` after review. It includes `execution: "write"`, `action: "prepare"`, the normalized inputs, the exact `archive_timestamp`, and `expected_plan_sha256` copied from `plan_sha256`.
- After a write error or lost response, repeat the same reviewed write. If the response is `status: "resume_required"`, call `prepare_candidates` with its returned `write_arguments`. Those arguments use `execution: "write"` and `action: "resume"` with the original timestamp, digest, and normalized inputs. Retry those resume arguments if the resume response is lost. For a stale plan before a batch starts, run and review a fresh plan.
- `status: "completed"` returns `archive_index_sha256`, `verified_archive_count`, `verified_seed_count`, `verified_source_count`, `verified_manifest`, `verification`, and `drift_paths` alongside the batch identity and artifact paths. `verification: "verified"` means the archive, seeds, and approved inputs matched. A completed retry can return `completed_with_drift` when files have since changed. Report the listed paths and preserve later edits.

## Prepare a configured project batch

The operator creates a dedicated edit root for the job, disjoint from the project root, and stores the project config outside the edit root. The operator assigns the IDs, chooses the authorized paths, and grants the job endpoint only to callers authorized to prepare revisions in those directories. The project ID selects the binding. Endpoint access policy assigns caller roles.

For a disposable fixture, use this project config with an existing absolute project root and start the server with `--edit-root /path/to/isolated-job --project-config /path/to/project-job.json`.

```json
{
  "project_id": "sample-project",
  "job_id": "revision",
  "project_root": "/path/to/project",
  "revision_roots": ["Prop Sets/Travel Kit"],
  "candidate_dirs": ["Working Sets/Travel Kit"],
  "qc_dirs": []
}
```

In this fixture the active `Prop Sets/Travel Kit/SET_MANIFEST.json` pins v1.1 members `Case v1.1.glb`, `Strap v.1.1.obj`, and `Latch master.glb`. The working directory contains `Old Case.glb` and its sidecar `Old Case.glb.json`. Call `prepare_candidates` with this plan:

```json
{
  "project_id": "sample-project",
  "release_root": "Prop Sets/Travel Kit",
  "candidates_root": "Working Sets/Travel Kit",
  "mappings": {"Latch master.glb": "Latch v.1.2.glb"},
  "archive_names": ["Old Case.glb"]
}
```

Inspect the `planned` response, including the archive and seed hashes and project-relative paths such as `Working Sets/Travel Kit/Case v.1.2.glb`. Save the MCP tool result as `plan-result.json`. This command produces the exact JSON arguments for the write call after review:

```bash
jq -e '.structuredContent.write_arguments' plan-result.json > write-arguments.json
```

Call `prepare_candidates` with the contents of `write-arguments.json` as its arguments. The object contains `project_id`, the normalized `candidates_path`, `execution: "write"`, `action: "prepare"`, and the reviewed `archive_timestamp` and `expected_plan_sha256`. Use either `candidates_root` or `candidates_path` on input. To omit both, explicitly list `Prop Sets/Travel Kit/Candidates` in `candidate_dirs`. The release and effective candidate paths must match their configured entries exactly.

Expect `status: "completed"` and `verification: "verified"`, with the same project ID and timestamp, project-relative paths, and verified archive, seed, manifest, and source evidence. On interruption, repeat the saved write arguments. If the tool returns `resume_required`, send that response's entire `write_arguments`, which retains the project ID and reviewed timestamp. Project writes share export's project-directory lock and also hold the preparation lock in the candidate directory.

## Seal the exact selection

Use the owner's exact ordered selection and revisions. Supply `expected_member_ids` with exactly the selected IDs. Pin every source by hashing the file bytes. Regular candidates come from the working directory outside archive and review areas. For each carry-forward, use `carry_forward: true`, the exact published source path and hash from the active release, and the top-level `expected_current_manifest_sha256` pin.

Call `prepare_approval_set` with these arguments after preparing the fixture candidate.

```json
{
  "release_root": "Release",
  "release_version": "v1.2",
  "expected_member_ids": ["mesh"],
  "selection": [
    {
      "member_id": "mesh",
      "source_path": "Release/Candidates/mesh_v.1.2.glb",
      "source_revision": "seed",
      "sha256": "90795d05e46eba2964d79dfc24c8fea1647c95cac74c05548b71f5b5d9ede30e",
      "published_filename": "mesh-final_v.1.2.glb"
    }
  ]
}
```

`candidates_path` defaults to the release's `Candidates` directory. Each intended published basename must include one canonical version token, such as `v.1.2` for `release_version: "v1.2"`. Review-copy basenames must be unique within the packet’s `members/` directory, and intended published basenames must be unique within the publication directory. Each directory checks case and Unicode normalization independently, so the same basename can appear in both. For selected PNGs, optionally supply an ordered `overview` array of `{"member_id": "front", "label": "Front"}` objects. An overview can cover a subset of the selected members.

- The plan returns `state: "planned"`, `selection_id`, `plan_sha256`, `packet_path`, `review_manifest_path`, `review_manifest_sha256`, the predicted `manifest`, and `write_arguments`. The selection ID hashes the canonical normalized selection specification, including ordering and overview. A changed specification produces a new packet ID.
- Call `prepare_approval_set` with the returned `write_arguments`. It includes the normalized selection and `execution: "write"` with `expected_plan_sha256`. A successful write returns `state: "completed"` with the same packet identity. Repeat that exact write after a lost response. A first write rechecks all pinned sources, including the active manifest when pinned. A completed retry uses the saved digest and normalized selection to verify the sealed manifest and packet contents, even if the candidates were archived or the active manifest has since changed. For changed inputs, review a fresh plan with the intended pins. If the packet itself fails verification, report the conflict and preserve the packet for inspection.
- Give the owner the packet path and manifest hash so their decision can name the exact packet. The completed packet is pending owner review.

### REVIEW_MANIFEST.json version 1

The packet lives at `<working>/_For_Approval/vX.Y/<selection_id>/`. The tool response uses job-root-relative paths, while paths for the packet's member copies and overview are relative to the packet.

| Field | Value |
| --- | --- |
| `schema_version`, `state` | Integer `1` and string `pending_owner_review`. |
| `selection_id`, `release_version` | Packet identity and intended release version. |
| `release_root`, `candidates_path`, `expected_member_ids` | Normalized roots and sorted expected IDs. |
| `expected_current_manifest_sha256` | Active manifest pin or JSON null. |
| `members` | Ordered selection. Each member has `member_id`, `source_path`, `source_revision`, `sha256`, `size_bytes`, `review_copy_path`, `published_filename`, and `carry_forward`. The copy preserves the source basename under `members/`. |
| `members[].carry_forward_proof` | Present for carry-forwards, with `manifest_path`, `manifest_sha256`, `published_filename`, and `sha256`. The manifest path is job-root-relative. |
| `overview` | Present when requested. Contains ordered `panels` with IDs and labels, plus the PNG's `path`, `width`, `height`, and `sha256`. |

`review_manifest_sha256` pins the encoded manifest bytes. Version 1 uses canonical UTF-8 JSON with sorted object keys, compact separators, and preserved array order. Keep the returned manifest hash alongside `selection_id` and the manifest path.

## Verify with a disposable fixture

From the checkout, create a fixture and start the local server. The placeholder mesh contains literal bytes for testing the non-image path.

```bash
lifecycle_fixture="$(mktemp -d)"
.venv/bin/python - "$lifecycle_fixture" <<'PY'
from hashlib import sha256
import json
from pathlib import Path
import sys

release = Path(sys.argv[1]) / "Release"
work = release / "Candidates"
work.mkdir(parents=True)
data = b"approved mesh\n"
name = "mesh_v.1.1.glb"
(release / name).write_bytes(data)
(work / "old.glb").write_bytes(b"previous candidate\n")
(release / "SET_MANIFEST.json").write_text(json.dumps({
    "release_version": "v1.1",
    "status": "approved_active",
    "members": [{"member_id": "mesh", "published_filename": name,
                 "sha256": sha256(data).hexdigest()}],
}), encoding="utf-8")
PY
.venv/bin/python server.py --port 8876 --edit-root "$lifecycle_fixture"
```

In a Streamable HTTP client, initialize at `http://127.0.0.1:8876/mcp`, check `tools/list` for all three lifecycle tools, and send the two plan calls above, each followed by its returned write arguments. Repeat both writes after reconnecting, then continue with the publication example.

- The candidate receipt reports `verified_archive_count: 1` and `verified_seed_count: 1`. Its `archive_index_path` is `Release/Candidates/Archive/<archive_timestamp>/ARCHIVE_INDEX.json`.
- The review receipt has `selection_id` equal to `f54c9eb56ea0240c301ed9241ccffecb86db145259488c1ea8f6a62217d421af` and `review_manifest_sha256` equal to `8778e2944d3f09f5061498cdd6a6af2bd3a10c4e7b4605839dee84acfe5f1942`. Open the version 1 manifest and verify `members/mesh_v.1.2.glb` against the SHA-256 from the selection.

From the checkout, `.venv/bin/python -m unittest discover -s tests -p test_streamable_http.py -v` also covers discovery without an edit root, an interrupted candidate write, a PNG review packet with an overview, and first publication and supersession with reconnect retries.

## Publish the approved set

Give the owner the sealed packet and obtain an explicit publication decision for its exact digest and release version. Record the decision under `owner_approval` with `mode: "caller_attested"`, the reviewed digest and release version, decision date (`YYYY-MM-DD`), scope, intended use, limitations, and a reference to the owner's instruction. The tool records the caller's account and checks that its digest and version match. The caller verifies who gave the instruction and what it authorizes.

Use `publication_kind: "first"` when `SET_MANIFEST.json` is absent and omit `expected_current_manifest_sha256` or pass null. For `"supersession"`, provide the SHA-256 of the current manifest's exact bytes and a newer release version. Use the same prior pin for review packets with carry-forwards. Provide the review manifest path and digest returned by the completed `prepare_approval_set` call.

An overview or package is published only when explicitly listed in `derived_files`. Each entry supplies exactly one source field. Use `review_path` for a file already sealed in the review packet, such as `"OVERVIEW.png"`. Use `project_path` for a separately produced file relative to the edit root, such as `"packages/approved-set.zip"`. Keep separately produced packages outside the sealed packet. Both source forms require a `published_path` relative to the edit root, the exact source `sha256`, and a `role`. The published path may be outside the release folder within the edit root. For a legacy derivative declared in the active manifest without a digest, supply its job-root-relative `path` and independently verified `sha256` in `prior_derived_pins`.

Publication reserves `.publication` and every component beginning with `.publication-` after case and Unicode normalization. This applies at every depth, including to paths declared in the prior release for retirement.

### Supersession plan and write

For the disposable fixture above, use this plan after sealing the mesh packet. The attestation represents a simulated owner decision for this fixture.

```json
{
  "release_root": "Release",
  "review_manifest_path": "Release/Candidates/_For_Approval/v1.2/f54c9eb56ea0240c301ed9241ccffecb86db145259488c1ea8f6a62217d421af/REVIEW_MANIFEST.json",
  "review_manifest_sha256": "8778e2944d3f09f5061498cdd6a6af2bd3a10c4e7b4605839dee84acfe5f1942",
  "release_version": "v1.2",
  "publication_kind": "supersession",
  "expected_current_manifest_sha256": "7a45e99b1029c23b57411b6bc7d248414a757d83ca4bd6a72353395618b7acff",
  "owner_approval": {
    "mode": "caller_attested",
    "review_manifest_sha256": "8778e2944d3f09f5061498cdd6a6af2bd3a10c4e7b4605839dee84acfe5f1942",
    "release_version": "v1.2",
    "date": "2026-12-03",
    "scope": "Selected mesh only",
    "intended_use": "Disposable lifecycle fixture",
    "limitations": [
      "Fixture only"
    ],
    "evidence_reference": "synthetic-owner-decision/v1.2"
  },
  "execution": "plan"
}
```

Check `state: "planned"`, the prior and predicted new manifest hashes, publication and archive paths, member and derivative pins, and the approval record. Save and send the entire returned `write_arguments` to `publish_approved_set`. The fixture produces the following write arguments.

```json
{
  "release_root": "Release",
  "review_manifest_path": "Release/Candidates/_For_Approval/v1.2/f54c9eb56ea0240c301ed9241ccffecb86db145259488c1ea8f6a62217d421af/REVIEW_MANIFEST.json",
  "review_manifest_sha256": "8778e2944d3f09f5061498cdd6a6af2bd3a10c4e7b4605839dee84acfe5f1942",
  "release_version": "v1.2",
  "publication_kind": "supersession",
  "owner_approval": {
    "mode": "caller_attested",
    "review_manifest_sha256": "8778e2944d3f09f5061498cdd6a6af2bd3a10c4e7b4605839dee84acfe5f1942",
    "release_version": "v1.2",
    "date": "2026-12-03",
    "scope": "Selected mesh only",
    "intended_use": "Disposable lifecycle fixture",
    "limitations": [
      "Fixture only"
    ],
    "evidence_reference": "synthetic-owner-decision/v1.2"
  },
  "expected_current_manifest_sha256": "7a45e99b1029c23b57411b6bc7d248414a757d83ca4bd6a72353395618b7acff",
  "derived_files": [],
  "prior_derived_pins": [],
  "execution": "write",
  "expected_plan_sha256": "4fed05b7cf754952faa90f7d82820483ac6b470431751514a2569cb8d5433fb3"
}
```

On `state: "completed"`, hash the active file at `manifest_path` and compare it with `new_manifest_sha256`. Check the member and derivative hashes and, on supersession, the archive mapping and archived manifest pin. Keep `receipt_path` and the manifest and packet pins with the handoff. The response lists project records for the operator to update.

### Recover an interrupted publication

If the fixture write disconnects after the manifest switch and before retirement, the active manifest already identifies v1.2 and `Release/mesh_v.1.1.glb` may still exist. Reconnect and call `publish_approved_set` with the identical write JSON above, including the original **v1.1** manifest pin and `expected_plan_sha256`. The retry uses durable intent, verifies the active v1.2 release and v1.1 archive, finishes retirement, and returns the completed receipt. Use the same retry if the disconnect occurred before the switch or after the receipt was written. Preserve the journal and staged or archived files during recovery. If a different manifest has become active, reconcile the conflict with the operator before any new publication.

### Reader consistency and filesystem requirements

Publication archives and verifies the prior manifest and files, installs and verifies the new files, then atomically switches `SET_MANIFEST.json` as the commit point. It retires eligible old paths only after verifying the new manifest and archive. Use distinct paths for changed bytes. A path retained across a switch must contain the same pinned bytes.

Readers should capture one manifest and verify every file against it. A reader paused on v1.1 can finish with already-open handles and verify the bytes, or use the archived v1.1 manifest and `archive.archived_files` mapping to verify the exact old files. If a file disappears or fails a hash check and the pinned archive cannot be resolved, discard the partial read and restart the entire read from a fresh active manifest.

Use a local filesystem with working advisory `flock`, exclusive creation, no-replace rename, atomic same-directory replacement, and file and directory `fsync`. Keep the job tree on a single filesystem and use a disposable root when qualifying storage. The durability assumptions require validation before use on network shares or mounts with different semantics. Keep other writers from modifying the release tree during publication, since advisory locks coordinate only cooperating processes.

## Review and publish a configured project

Add `"allow_project_lifecycle": true` to the operator-owned project config and grant endpoint access to callers authorized to review and publish. Use the bound `project_id` on both calls. The project route uses exact `revision_roots` and `candidate_dirs` entries. To use the default working path, explicitly list `<release>/Candidates`. Discover both route bases in `get_context.path_bases`.

For a disposable fixture, use `project_id: "sample-project"`, `revision_roots: ["Release"]` and `candidate_dirs: ["Release/Candidates"]`. Export a synthetic PNG as `Release/Candidates/rear-r01.png`. Save the verified export result and independently reopen its `outputs[0].destination` with `inspect_file`, using `root: "project"` and the returned `destination_sha256`.

Use the first-publication fixture below with an empty release. Replace the illustrative `$export.outputs.0.destination_sha256` string with the verified SHA-256. For supersession, supply the existing `SET_MANIFEST.json` byte pin and add any exact carry-forwards as described above.

```json
{
  "project_id": "sample-project",
  "release_root": "Release",
  "release_version": "v1.0",
  "expected_member_ids": ["rear"],
  "selection": [
    {
      "member_id": "rear",
      "source_path": "Release/Candidates/rear-r01.png",
      "source_revision": "r01",
      "sha256": "$export.outputs.0.destination_sha256",
      "published_filename": "rear_v.1.0.png"
    }
  ],
  "overview": [{"member_id": "rear", "label": "Rear"}]
}
```

Send the entire `prepare_approval_set.write_arguments` back to that tool and save the completed result as `Seal`. Reopen `Seal.review_manifest_path` and the PNG at `Seal.packet_path` plus `Seal.manifest.overview.path` with `inspect_file` on the project root and their returned pins. Show the owner the sealed selection.

After the owner explicitly approves the exact review manifest, use these `publish_approved_set` arguments with the actual values substituted. Supply an attestation containing the digest and version and the owner's actual date, scope, intended use, limitations and evidence reference.

```json
{
  "project_id": "sample-project",
  "release_root": "Release",
  "release_version": "v1.0",
  "review_manifest_path": "$Seal.review_manifest_path",
  "review_manifest_sha256": "$Seal.review_manifest_sha256",
  "publication_kind": "first",
  "owner_approval": "$owner.attestation"
}
```

For supersession, use `publication_kind: "supersession"` and the original `expected_current_manifest_sha256`. Project publication accepts derivatives from a sealed `review_path`. An operator can grant exact external derivative paths and SHA-256 pins for the selected release. An out-of-scope legacy derivative blocks the plan. Follow the [external overview setup and calls](../../../docs/mcp-guides/publish_approved_set.md#external-overview-on-a-configured-project).

Send the complete publication `write_arguments` and keep that object for retry. Project writes share the export lock, and the active manifest switch commits publication. After completion, independently reopen the active manifest, members, and any `archive.archived_manifest_path` and `archive.archived_files` entries on the project root using their receipt pins.
