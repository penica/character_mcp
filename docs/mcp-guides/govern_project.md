# govern_project

Use this tool to register working evidence or maintain one exact project document. Inspect `get_context.capabilities.governance.allowlists` for the bound grants. Approval records, release manifests and archived artifacts remain read-only through this tool. A release registry transition records facts verified against a completed publication. An atomic governance write covers one document.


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
| `update_checksum` | `artifact` pin, `previous_sha256` (old entry hash, or null for a new entry) | Replace the exact checksum token or append one GNU-style inventory entry. Preserve the separator, filename, line ending and other bytes. |

Each file pin has `path` and lowercase `sha256`. Candidate pins are PNGs and QC pins are PNG or JSON. All pins refer to existing project files. Use unique entry IDs within each Markdown target. Text fields are rendered as literal text. Existing Markdown is preserved as the original byte prefix. The legacy `update_registry` operation selects a working row by exact `asset_id`, `relative_path` and `sha256`. It reserializes that row and preserves every other row's original bytes. File sizes are bounded to 8 MiB per governance document and 32 MiB per evidence file.

## Plan, review, write, and resume

1. Call with the bound `project_id`, `job_id`, and the typed `operation`. Pass `expected_before_sha256` for the five controlled operations and for a pinned decision append. Use null to assert absence when creating Markdown. Legacy calls may omit the field. Planning returns the exact `change`, `before_sha256`, `after_sha256`, `plan_sha256` and `write_arguments`.
2. Review the exact change, then send the returned `write_arguments` to `govern_project`. The plan digest binds the operation, both target hashes, and the bound directories. The project directory lock serializes cooperating export, lifecycle and governance writers. A write revalidates the target and source pins, durably records its intent in the job root, installs the file atomically and reopens it to verify the result.
3. Save the returned `receipt` job pin and the controlled operation's `readback` project pin. For checksums, `inspect_file` supports UTF-8 text at the exact granted inventory target. The returned readback attests the write's committed bytes. Use `inspect_file` with `root: "job"`, the receipt path, and its SHA-256 as `expected_sha256`. Replay the identical write arguments after a disconnect or transient storage error. A durable completed receipt reports the original verified write even after later updates. Inspect the target separately for its current state.
4. An interrupted intent blocks other writes to that target in this binding until the reviewed write is recovered. If the file contains the pinned original bytes, recovery verifies evidence and retries installation. If it contains the exact proposed bytes and the intent matches, recovery verifies them and finishes the receipt. For other bytes, restore the pinned file under operator control before retrying. Stale plans with no pending intent can be replaced by a newly reviewed plan.

Use one writable job binding per governance target and preserve its job data through recovery. External editors must coordinate with the same project-directory lock. The project and job filesystems need advisory locking, atomic rename, and file and directory sync.

## Controlled release records

The release grant names an exact `revision_roots` entry. Use the completed publication's project-relative `manifest_path` and `new_manifest_sha256` as `operation.manifest`. The manifest must be a version 1 `approved_active` document with its release root, approved scope, and member filename and digest. Inline approval includes its limitations list. Decision-backed publication carries the pinned release decision and its exact attestation. Governance verifies the active manifest and member bytes. For supersession, it also verifies the previous manifest and archived member bytes, then joins current and previous members by stable member identity. Use the archive member pin with the predecessor's registry asset ID in `previous`. For a first release or a same-content carry-forward, omit `previous`. Carry-forward updates the same canonical row and retains its earlier approval evidence and relationships.

The JSON registry needs existing canonical rows with `asset_id`, `filename`, `relative_path`, `sha256`, `version`, `approval_status`, `approved_scope`, `approval_evidence`, `approved_applications`, `supersedes` and `superseded_by`. An existing successor starts with a working status and empty approval and relationship fields. To append a previously unregistered published PNG, grant its exact asset ID and destination in `rows` and explicitly add it to `new_rows` with its category and exact companion documents. Governance reads the size and dimensions from the pinned PNG and derives the release fields from the manifest. The predecessor starts approved. The operation changes individual JSON value tokens, keeping unrelated fields and records byte-exact. The evidence entry pins the manifest at this release version. If that path later moves to the archive, use the publication's archive mapping and archived manifest pin to resolve the earlier evidence.

For a section update, use a unique literal ATX heading outside fenced code blocks. Give it a body containing literal text. The tool rejects child sections, ambiguous spellings, unclosed fences, and unsupported structures such as Setext headings or raw HTML. When changing a decision, append an entry with a fresh ID so the earlier record stays intact.

Keep separate evidence for technical completion, artistic approval, publication, documentation, validation and closure. The owner decision and publication transaction are prerequisites in their own tools. If documentation fails after publication, keep the completed publication and saved governance arguments. Recover the interrupted document first, or inspect stale inputs and plan that document again. Continue with new plans for subsequent targets after verifying the readback.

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
| `release_registries` | Object with `release_root` and `rows`. Map each permitted asset ID to its exact active or archived artifact paths under that release root. Optional `new_rows` maps an explicitly insertable ID to `{"category": "character_master", "companion_documentation": ["PROJECT_STATUS.md"]}` or the project's equivalent metadata. |
| `historical_mappings` | Nonempty list of distinct `{"source_path": "...", "archived_path": "..."}` objects. |
| `checksum_entries` | Nonempty list of exact project-relative inventory entry paths for a granted `.txt` target. |

Use the bound project's instructions to select applicable records before creating grants. Daisy's root and Character Masters instructions, approval process and versioning rules identify the per-release `SET_MANIFEST.json`, `MASTER_ASSET_REGISTRY.json`, `REFERENCE_HIERARCHY.md` and `00_Project_Management/Approval_Registry.md` as authority sources. Use `PROJECT_STATUS.md`, `CHANGELOG.md`, `00_Project_Management/Decision_Log.md` and applicable development or reconstruction status documents to record progress. Grant only the exact affected headings and registry rows. The checksum inventory is `SHA256SUMS.txt`. Existing publication and candidate archive indexes remain the immutable mapping evidence. Use a separately granted live mapping document for lookups that need an additional pinned mapping.
