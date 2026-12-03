# govern_project

Use this tool to register working evidence and keep development records current on an operator-bound project. The tool is available only when `get_context.capabilities.governance` lists the exact grants. Each call changes one existing document. Approval records, release manifests, historical paths, and approved registry scope are protected.

## Operations

| `operation.kind` | Required fields besides `target` | Result |
| --- | --- | --- |
| `register_candidate` | `entry_id`, `candidate` pin, one-line `provenance` | Append a working candidate entry under the configured candidate area. |
| `register_qc` | `entry_id`, `candidate` pin, 1–16 distinct `evidence` pins, `outcome` of `pass`, `fail`, or `inconclusive` | Append a technical QC entry under the configured QC area. |
| `development_status` | `entry_id`, `workstream`, `state` of `planned`, `in_progress`, `blocked`, or `ready_for_review`, one-line `summary` | Append a status entry. Read the newest entry for the workstream as current. |
| `decision` | `entry_id`, `disposition` of `proposed`, `recorded`, or `deferred`, one-line `subject` and `rationale` | Append a development decision with its exact ID. |
| `update_registry` | `asset_id`, `artifact` pin, 1–8 one-line `known_limitations` | Replace only the named row's known-limitations list. The row must match the pinned working artifact, have a working status, and carry empty approval fields. |

Each file pin has `path` and lowercase `sha256`. Candidate pins are PNGs and QC pins are PNG or JSON. All pins refer to existing project files. Use unique entry IDs within each Markdown target. Text fields are rendered as literal text. Existing Markdown is preserved as the original byte prefix. Registry targets must contain a UTF-8 JSON array of asset objects. Rows are selected by `asset_id`, `relative_path` and `sha256`. The updated row is serialized again and every other row keeps its original bytes. File sizes are bounded to 8 MiB per governance document and 32 MiB per evidence file.

## Plan, review, write, and resume

1. Call with the bound `project_id`, `job_id`, and the typed `operation`. Planning reads the target and evidence and returns the previous and proposed byte hashes, the rendered append or registry field change, and `write_arguments`.
2. Review the exact change, then send the returned `write_arguments` to `govern_project`. The plan digest binds the operation, both target hashes, and the bound directories. The project directory lock serializes cooperating export, lifecycle and governance writers. A write revalidates the target and source pins, durably records its intent in the job root, installs the file atomically and reopens it to verify the result.
3. Save the returned receipt pin. Use `inspect_file` with `root: "job"`, the receipt path, and its SHA-256 as `expected_sha256`. Replay the identical write arguments after a disconnect or transient storage error. A durable completed receipt reports the original verified write even after later updates. Inspect the target separately for its current state.
4. An interrupted intent blocks other writes to that target in this binding until the reviewed write is recovered. If the file contains the pinned original bytes, recovery verifies evidence and retries installation. If it contains the exact proposed bytes and the intent matches, recovery verifies them and finishes the receipt. For other bytes, restore the pinned file under operator control before retrying. Stale plans with no pending intent can be replaced by a newly reviewed plan.

Use one writable job binding per governance target and preserve its job data through recovery. External editors must coordinate with the same project-directory lock. The project and job filesystems need advisory locking, atomic rename, and file and directory sync.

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

## Operator grants

The fixture's `binding.json` is a complete example. Including `governance` opts in to just the exact operation-to-target mappings under `targets`. Registration documents belong under the corresponding `candidate_dirs` or `qc_dirs`. Development status, decisions, and the asset registry live outside release, candidate, and QC directories. List exact working evidence files in `candidate_files` and `qc_files`. Each registry target needs a `registry_rows` map from exact asset ID to its exact allowlisted working path. Omit the entire `governance` setting to disable the tool. Governance grants are independent of export Markdown and publication permissions.
