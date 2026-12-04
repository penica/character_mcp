# govern_project

Use this tool to register working evidence or maintain one exact project document. Inspect `capabilities.governance.allowlists` from `get_context({"detail":"full"})` for the bound grants. Publication-backed operations record verified release facts under their exact grants. Release manifests and archived artifacts supply pinned evidence. An atomic governance write covers one document.


## Operations

| `operation.kind` | Required fields besides `target` | Result |
| --- | --- | --- |
| `register_candidate` | `entry_id`, `candidate` pin, one-line `provenance` | Append a working candidate entry under the configured candidate area. |
| `register_qc` | `entry_id`, `candidate` pin, 1–16 distinct `evidence` pins, `outcome` of `pass`, `fail`, or `inconclusive` | Append a technical QC entry under the configured QC area. |
| `development_status` | `entry_id`, `workstream`, `state` of `planned`, `in_progress`, `blocked`, or `ready_for_review`, one-line `summary` | Append a status entry. Read the newest entry for the workstream as current. |
| `decision` | `entry_id`, `disposition` of `proposed`, `recorded`, or `deferred`, one-line `subject` and `rationale` | Append a development decision with its exact ID. |
| `update_registry` | `asset_id`, `artifact` pin, 1–8 one-line `known_limitations` | Replace only the named row's known-limitations list. The row must match the pinned working artifact, have a working status, and carry empty approval fields. |
| `create_markdown` | `content` (UTF-8 Markdown, 1–8,192 characters) | Create an absent `.md` file in an existing directory. |
| `update_markdown_section` | `heading` (exact ATX title), `body` (1–8,192 characters of literal text) | Replace one leaf section's body, keeping its heading and all other sections byte-exact. |
| `record_release_transition` | Active `manifest` pin, `member: {"asset_id": "...", "artifact": { ... }}`, optional `previous` of the same shape | Patch the current registry row from the published release. With a distinct predecessor, update its archived path and link the two rows in both directions. |
| `append_historical_mapping` | `source_path`, `source_sha256`, `archived_path` | Append a source-path-and-hash mapping to a JSON array after verifying the archived bytes. The old source path can be absent or reused. |
| `record_publication_approval` | Active `manifest` pin and `publication_plan_sha256` from the completed publication | Append the verified owner decision and release pins to the configured approval registry. |
| `record_publication_status` | Active `manifest` pin, `publication_plan_sha256`, and completed publication `receipt` pin | Append verified release facts to an exactly granted protected status document. |
| `remove_retired_checksum` | Active `manifest` pin, `publication_plan_sha256`, and `artifact` with the exact retired path and old SHA-256 | Remove the single retired inventory line after verifying archived bytes. |
| `update_checksum` | `artifact` pin, `previous_sha256` (old entry hash, or null for a new entry) | Replace the exact checksum token or append one GNU-style inventory entry. Preserve the separator, filename, line ending and other bytes. |

Each file pin has `path` and lowercase `sha256`. Candidate pins are PNGs and QC pins are PNG or JSON. A retired checksum pin identifies the old inventory path and archived bytes. Use unique entry IDs within each Markdown target. Text fields are rendered as literal text. Existing Markdown is preserved as the original byte prefix. The legacy `update_registry` operation selects a working row by exact `asset_id`, `relative_path` and `sha256`. It reserializes that row and preserves every other row's original bytes. File sizes are bounded to 8 MiB per governance document and 32 MiB per evidence file.

## Plan, review, write, and resume

1. Call with the bound `project_id`, `job_id`, and the typed `operation`. Pass `expected_before_sha256` for the controlled operations and for a pinned decision append. Use null to assert absence when creating Markdown. Legacy calls may omit the field. Planning returns `change`, `before_sha256`, `after_sha256`, `plan_sha256` and `write_arguments`.
2. Review the exact change, then send the returned `write_arguments` to `govern_project`. For scoped Markdown, add the original operation as described below. The plan digest binds the operation, both target hashes, and the bound directories. The project directory lock serializes cooperating export, lifecycle and governance writers. A write revalidates the target and source pins, durably records its intent in the job root, installs the file atomically and reopens it to verify the result.
3. Save the returned `receipt` job pin and the controlled operation's `readback` project pin. For checksums, `inspect_file` supports UTF-8 text at the exact granted inventory target. The returned readback attests the write's committed bytes. Use `inspect_file` with `root: "job"`, the receipt path, and its SHA-256 as `expected_sha256`. Replay the identical write arguments after a disconnect or transient storage error. A durable completed receipt reports the original verified write even after later updates. Inspect the target separately for its current state.
4. An interrupted intent blocks other writes to that target in this binding until the reviewed write is recovered. If the file contains the pinned original bytes, recovery verifies evidence and retries installation. If it contains the exact proposed bytes and the intent matches, recovery verifies them and finishes the receipt. For other bytes, restore the pinned file under operator control before retrying. Stale plans with no pending intent can be replaced by a newly reviewed plan.

Use one writable job binding per governance target and preserve its job data through recovery. External editors must coordinate with the same project-directory lock. The project and job filesystems need advisory locking, atomic rename, and file and directory sync.

## Acknowledge the guide on guarded writes

When the full context lists `govern_project` in `guide_acknowledgment`,
submit the reviewed `write_arguments` and follow any
`GUIDE_ACKNOWLEDGMENT_REQUIRED` blocker's `next_call`. Read the guide, then
replay those arguments with the returned `structuredContent.guide_ack` at the
top level. The acknowledgment applies to that exact operation and plan.
Use a fresh blocker after expiry or restart to resume an unfinished write.
An authorized exact retry of a completed write returns its saved receipt.
See [operator configuration and recovery](publish_approved_set.md#acknowledge-the-guide-on-guarded-writes).
## Scoped working Markdown

Configure `markdown_workstreams` as a list of classes. Each class grants the
cross product of its exact `roots` and `basenames`, as direct children only.
Use `markdown_exact` for independent paths such as templates. Grant an existing
`AGENTS.md` only through `markdown_instructions`, with the operator's approved
SHA-256 of the entire prior file and the exact result. Refresh this pair through
operator configuration for every new instruction revision.

```json
{
  "markdown_workstreams": [
    {
      "roots": ["Workstreams/Turnaround", "Workstreams/Wardrobe"],
      "basenames": ["DEVELOPMENT_PLAN.md", "REVIEW.md", "WORKING_NOTES.md"]
    }
  ],
  "markdown_exact": ["Project Management/DEVELOPMENT_PLAN_TEMPLATE.md"]
}
```

For example, to authorize changing a fixture instruction file containing the
single line `Review the seam.` plus LF to `Review the seam and lighting.` plus LF,
grant this exact pair and use `replace_markdown_text` with anchor `seam` and
replacement `seam and lighting`.

```json
{
  "markdown_instructions": {
    "Workstreams/Turnaround/AGENTS.md": {
      "before_sha256": "e0bb0c0ba4a92267f9485f04a6e77a6cf554bc301107f1e0be5ebd1edca74208",
      "after_sha256": "f5948fbb5ae9d858dec3703bef7119a5b0d0c66667fe6ada7dc9ba750c70a0bf"
    }
  }
}
```

Open the full UTF-8 document with `inspect_file` and take its returned SHA-256.
For a replacement, select an exact string unique across the full document,
including line endings. Include surrounding text if the relevant line repeats.
This example replaces a parent heading, a nested heading and their content.
An empty replacement deletes the matched text.

```json
{"project_id":"example","job_id":"back-r03","expected_before_sha256":"<inspect_file.sha256>","operation":{"kind":"replace_markdown_text","target":"Workstreams/Turnaround/DEVELOPMENT_PLAN.md","anchor":"## Review\r\n### QC\r\n- [ ] Review [source](notes.md)\r\n","replacement":"## Review\r\n### QC\r\n- [x] Review [source](notes.md)\r\n"}}
```

Use a unique anchor before the insertion point for an append. Include any
desired separator or line ending explicitly.

```json
{"project_id":"example","job_id":"back-r03","expected_before_sha256":"<inspect_file.sha256>","operation":{"kind":"append_markdown_text","target":"Workstreams/Turnaround/DEVELOPMENT_PLAN.md","anchor":"Resume point: compare lighting.\r\n","content":"Blocker: waiting for reference.\r\n"}}
```

Create in an existing directory with a null prior hash and the SHA-256 of the
exact UTF-8 content.

```json
{"project_id":"example","job_id":"back-r03","expected_before_sha256":null,"operation":{"kind":"create_scoped_markdown","target":"Project Management/DEVELOPMENT_PLAN_TEMPLATE.md","content":"# Plan\n","content_sha256":"c3964bb3b70a957ec9b233c7dd3653f6ba17701ab00facf88ae1393dc6155577"}}
```

Scoped plans return the changed byte range, inserted byte count, removed and
inserted byte digests, and the full before and after hashes. With
`resubmit_operation: true`, add the original, exact `operation` to the returned
`write_arguments`. Save this combined request for interruption recovery.
The response and receipt store an operation digest and omit the Markdown.
`readback` pins the installed bytes for a full inspection. Each text field
accepts up to 65,536 Unicode characters. The complete document can be at most
1 MiB, the existing full Markdown inspection limit.

Keep owner decisions and publication facts in their existing typed workflows.
Scoped edits preserve the tail beginning at the first recognizable immutable
record, including preceding separators. Place working notes before these
records. The prefix of a document with immutable entries supports plain
Markdown and balanced fences, with raw HTML blocked. Exact grants still exclude
approval logs, historical areas, sealed evidence, and artwork companions.
Use a distinct working companion name such as `WORKING_NOTES.md`.

To verify a checksum, call `verify_checksum` with the exact configured inventory,
the current inventory hash as `expected_before_sha256`, and the exact authorized
`artifact` pin. The tool verifies both the existing inventory entry and the
evidence bytes. It returns verification without a write plan. Use
`update_checksum` to review an authorized change to an inventory entry.

```json
{"project_id":"example","job_id":"back-r03","expected_before_sha256":"<inventory SHA-256>","operation":{"kind":"verify_checksum","target":"SHA256SUMS.txt","artifact":{"path":"Workstreams/Turnaround/DEVELOPMENT_PLAN.md","sha256":"<document SHA-256>"}}}
```

## Controlled release records

The release grant names an exact `revision_roots` entry. Use the completed publication's project-relative `manifest_path` and `new_manifest_sha256` as `operation.manifest`. The manifest must be a version 1 `approved_active` document with its release root, approved scope, and member filename and digest. Inline approval includes its limitations list. Decision-backed publication carries the pinned release decision and its exact attestation. Governance verifies the active manifest and member bytes. For supersession, it also verifies the previous manifest and archived member bytes, then joins current and previous members by stable member identity. Use the archive member pin with the predecessor's registry asset ID in `previous`. For a first release or a same-content carry-forward, omit `previous`. Carry-forward updates the same canonical row and retains its earlier approval evidence and relationships.

The JSON registry needs existing canonical rows with `asset_id`, `filename`, `relative_path`, `sha256`, `version`, `approval_status`, `approved_scope`, `approval_evidence`, `approved_applications`, `supersedes` and `superseded_by`. An existing successor starts with a working status and empty approval and relationship fields. To append a previously unregistered published PNG, grant its exact asset ID and destination in `rows` and explicitly add it to `new_rows` with its category and exact companion documents. Governance reads the size and dimensions from the pinned PNG and derives the release fields from the manifest. The predecessor starts approved. The operation changes individual JSON value tokens, keeping unrelated fields and records byte-exact. The evidence entry pins the manifest at this release version. If that path later moves to the archive, use the publication's archive mapping and archived manifest pin to resolve the earlier evidence.

For a section update, use a unique literal ATX heading outside fenced code blocks. Give it a body containing literal text. The tool rejects child sections, ambiguous spellings, unclosed fences, and unsupported structures such as Setext headings or raw HTML. When changing a decision, append an entry with a fresh ID so the earlier record stays intact.

Keep separate evidence for technical completion, artistic approval, publication, documentation, validation and closure. The owner decision and publication transaction are prerequisites in their own tools. If documentation fails after publication, keep the completed publication and saved governance arguments. Recover the interrupted document first, or inspect stale inputs and plan that document again. Continue with new plans for subsequent targets after verifying the readback.

## Publication-backed approval and checksum retirement

Take `manifest.path`, `manifest.sha256`, and `publication_plan_sha256` from the
completed publication's `manifest_path`, `new_manifest_sha256`, and `plan_sha256`.
These operations reopen the active manifest, durable publication intent, and
completion receipt. Pass the current target digest as `expected_before_sha256`
and review the exact delta before using the returned write arguments.

`record_publication_approval` requires a decision-backed publication. It reopens
the decision referenced by the manifest, verifies its full pin and approved
publication intent, and appends the stored caller-attested owner evidence as
literal text. The prior Markdown remains an exact byte prefix. The operation
takes no approval prose or scope and cannot approve a candidate. The same
manifest can be recorded once per registry. Reuse the original write arguments
to retrieve its receipt after a restart.

### Protected publication status

`record_publication_status` supports the exact project-relative paths
`01_Character_Masters/AGENTS.md` and
`99_Reconstruction/RECONSTRUCTION_PROGRESS.md`. Grant each selected target
under `targets.record_publication_status` and list its exact configured
`revision_roots` in `publication_status_releases`. For example, these
`governance` settings grant both documents access to the synthetic
`Releases/Turnaround` root.

```json
{
  "targets": {
    "record_publication_status": [
      "01_Character_Masters/AGENTS.md",
      "99_Reconstruction/RECONSTRUCTION_PROGRESS.md"
    ]
  },
  "publication_status_releases": {
    "01_Character_Masters/AGENTS.md": ["Releases/Turnaround"],
    "99_Reconstruction/RECONSTRUCTION_PROGRESS.md": ["Releases/Turnaround"]
  }
}
```

Set `operation.receipt` to the completed publication's `receipt_path` and
`receipt_sha256` as `path` and `sha256`. Set `expected_before_sha256` to the
current target hash. The operation verifies the recorded owner decision for the
exact publication and appends the release root, canonical version, manifest
pin, plan hash, and publication receipt pin. The operation has no free-text
fields. Every byte of the original document remains at the start of the saved
file. Each target accepts
one status block per active manifest. Replay the original reviewed write
arguments to recover its receipt after interruption or restart. Generic
governance and export reject these protected targets.

### Retired checksums

`remove_retired_checksum` requires the path and old hash in both the completed
publication's archive mapping and the inventory. It reopens the archive index,
prior manifest and archived file at their recorded digests. The old path must
be retired and absent. The operation removes only the selected line, including
its original line ending. If the inventory should list the new or archived
path, grant that exact entry and use a separate reviewed `update_checksum` plan
with the refreshed inventory hash.

When replacing a legacy release, seal the exact prior view IDs, including
spaces in labels such as `front right` and `rear left`. The registry transition
joins the successor's `member_id` to the prior manifest's `member_id`, `view`,
or `member` in that order. Registry asset IDs are separate identifiers.

## Disposable project fixture

From the repository root, generate a fresh fixture with an existing candidate and QC report, a development status document, prior decision history, and a registry that includes a separate approved row.

```bash
fixture_parent=$(mktemp -d)
.venv/bin/python governance_fixture.py "$fixture_parent/fixture"
.venv/bin/python server.py --port 8876 \
  --edit-root "$fixture_parent/fixture/job" \
  --project-config "$fixture_parent/fixture/binding.json"
```

Connect a Streamable HTTP client at `http://127.0.0.1:8876/mcp`. Use `get_context` to confirm that `govern_project` is available. Send each object in `plan-calls.json` as arguments to `govern_project`. For example, the decision fixture plans with:

```json
{
  "project_id": "example",
  "job_id": "back-r03",
  "operation": {
    "kind": "decision",
    "target": "00_Project_Management/Decision_Log.md",
    "entry_id": "D-02",
    "disposition": "recorded",
    "subject": "Retain rear candidate",
    "rationale": "Retain the checked candidate for review."
  }
}
```

Before sending each write, check the change and previous hash. After writing, inspect the receipt, then resend the same arguments in a new session. Check the original decision text, approval registry, active release manifest, archive document, and unrelated file against their original bytes. For a conflict test, take a fresh plan, alter its target outside MCP in the disposable fixture, and confirm the old write is blocked.

Add `--controlled` to the fixture command for a disposable completed-release-shaped project. Its six calls cover Markdown creation, section updates, decisions, supersession, historical mapping and checksums. The fixture emulates publication output. No live publication service is required. Each call reads a separate target in this fixture and already carries its old target pin.

## Operator grants

The fixture's `binding.json` is a complete example. Including `governance` opts in to just the exact operation-to-target mappings under `targets`. Registration documents belong under the corresponding `candidate_dirs` or `qc_dirs`. Development status, decisions, and the asset registry live outside release, candidate, and QC directories. List exact working evidence files in `candidate_files` and `qc_files`. Each registry target needs a `registry_rows` map from exact asset ID to its exact allowlisted working path. Omit the entire `governance` setting to disable the tool. Governance grants are independent of export Markdown and publication permissions.

The controlled fixture emits the exact configuration and pins. Each of these maps is keyed by exact project-relative target.

| Policy key | Value for that target |
| --- | --- |
| `targets` | At the policy level, map operation kind to a list of exact targets. The same Markdown file can grant creation, section updates and decision appends. A registry can grant working limitations and release transitions independently. |
| `markdown_sections` | Nonempty list of exact ATX heading labels for `update_markdown_section`. |
| `release_registries` | Object with `release_root` and exact destination grants. `rows` maps permitted asset IDs to exact active or archived paths. Optional `new_rows` maps an insertable static ID to its category and companion documents. Optional `manifest_new_rows` grants exact member destinations for the first publication at the configured `manifest_release_version`. |
| `historical_mappings` | Nonempty list of distinct `{"source_path": "...", "archived_path": "..."}` objects. |
| `checksum_entries` | Nonempty list of exact project-relative inventory entry paths for `update_checksum` or `remove_retired_checksum`. Both may share one inventory. |
| `approval_registries` | Nonempty list of exact configured revision roots for a `record_publication_approval` target. The target must be an existing `Approval_Registry.md` at an exact granted path outside release and evidence roots. The basename exception applies only to this operation. |
| `publication_status_releases` | Nonempty list of exact configured revision roots for each `record_publication_status` target. |
| `checksum_retirement_releases` | Nonempty list of exact configured revision roots for a `remove_retired_checksum` inventory target. Also grant each old entry path in `checksum_entries`. |

Use the bound project's instructions to select applicable records before creating grants. Daisy's root and Character Masters instructions, approval process and versioning rules identify the per-release `SET_MANIFEST.json`, `MASTER_ASSET_REGISTRY.json`, `REFERENCE_HIERARCHY.md` and `00_Project_Management/Approval_Registry.md` as authority sources. Use `PROJECT_STATUS.md`, `CHANGELOG.md`, `00_Project_Management/Decision_Log.md` and applicable development or reconstruction status documents to record progress. Grant only the exact affected headings and registry rows. The checksum inventory is `SHA256SUMS.txt`. Existing publication and candidate archive indexes remain the immutable mapping evidence. Use a separately granted live mapping document for lookups that need an additional pinned mapping.

For a content-addressed publication, use the asset ID in the pinned active
manifest and its exact registry destination grant. For changed bytes, supply
the predecessor's granted ID and archived artifact pin. For identical encoded
bytes, update the existing row and omit `previous`. This applies to both an
explicit carry-forward and a new candidate selection of the same bytes.

### First manifest-backed regional release

The operator can grant exact v1.2 PNG destinations before the future encoded
SHA-256 values are available. This example shows the relevant project binding
fields for two synthetic members. List every destination intended for the
release and use existing, exact case-sensitive Markdown companion paths.

```json
{
  "allow_project_lifecycle": true,
  "revision_roots": ["Releases/Regional"],
  "candidate_dirs": ["Releases/Regional/Candidates"],
  "publication_version_token": "dotted",
  "publication_asset_id_policy": {"scheme": "sha256", "prefix": "REGIONAL-SHA256-"},
  "governance": {
    "targets": {"record_release_transition": ["Docs/Asset_Registry.json"]},
    "release_registries": {
      "Docs/Asset_Registry.json": {
        "release_root": "Releases/Regional",
        "manifest_release_version": "v1.2",
        "manifest_new_rows": {
          "Releases/Regional/Rear_v.1.2.png": {
            "category": "regional_master",
            "companion_documentation": ["Docs/Regional_Status.md"]
          },
          "Releases/Regional/Side_v.1.2.png": {
            "category": "regional_master",
            "companion_documentation": ["Docs/Regional_Status.md"]
          }
        }
      }
    }
  }
}
```

Seal the selected regional working candidates, call `plan_publication_intent`
for `publication_kind: "first"` and `release_version: "v1.2"`, and record the
owner decision against that exact intent. Publish using its `decision_ref`.
The registry must have free destination paths, encoded SHA-256 values and
computed asset IDs. A conflicting existing row or path alias blocks publication.

After publication completes, plan `record_release_transition` with
`expected_before_sha256` for the registry, `manifest` pinned by the result's
`manifest_path` and `new_manifest_sha256`, and `publication_plan_sha256` set to
the result's `plan_sha256`. Pass the exact member artifact path, SHA-256 and
asset ID, and omit `previous`. Governance reopens the active manifest, completed
receipt, owner decision and PNG bytes before appending. Use the returned write
arguments to apply or retry, and refresh the expected registry SHA-256 for each
subsequent append.

Static `rows` can coexist at other destinations. A static path or asset ID
that also matches a manifest-backed grant is a conflict. Later releases and
archive mappings require the existing static grants. A registry grant
authorizes only the described row and assigns no authority to source files.

### Several release roots sharing one registry

A `release_registries` target accepts the existing single grant or an array
of grants. Use an array when one registry stores members from distinct
authorized release roots. Each grant specifies its exact `release_root`.
Publication and validation use the grant for the requested release.
`record_release_transition` selects its grant from the pinned active
`SET_MANIFEST.json` path and checks the requested member against that
grant's exact destinations. Use one grant per root.
