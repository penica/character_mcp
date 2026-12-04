# Import a pinned Blender transfer

Call with `execution: "plan"` first. Review the returned `plan_sha256`, then repeat with `execution: "commit"` and `expected_plan_sha256`. Use `execution: "status"` to reopen a committed receipt without publication. See the [complete call sequence](../handoffs/blender-character-exchange.md#independent-coordinator-procedure).

The operator enables this tool for one project and job with
`--blender-transfer-config`. Use the bound IDs and the transfer UUID and
manifest SHA-256 from the Blender export receipt.

```json
{
  "project_id": "sample-project",
  "job_id": "rear-check",
  "transfer_id": "49e04ca6-74e3-48d0-a6fd-f4b53f12ac06",
  "manifest_sha256": "<Blender export receipt manifest_sha256>"
}
```

On `verified`, use `artifacts[].ref` directly in Character tools that take
job-relative file refs, or pass its path and hash to `inspect_file` with
`root: "job"`. Files retain their exact encoded bytes and size. Artifact
order, roles, per-artifact descriptors and packet metadata are carried
through. Read `character://schemas/artifact_transfer/v1` for the transport
format. The `receipt` pins the job-local copy of the transport manifest.
Pass the original transfer ID and manifest hash to
[stage_transferred_structure](stage_transferred_structure.md) if the packet
includes a structural manifest.

Retry the same arguments after interruption. Keep the peer packet until
Character returns `verified`. After acknowledgment, the same arguments
verify the retained job copy and its private receipt. A UUID already used
for this binding cannot be reused with a different manifest. Ask the operator
to restore the pinned job files if local verification fails. Split payloads
that exceed the 64 MiB limit into separately pinned transfers and retain their
relationships in the packet metadata.

## Disposable operator example

Create an isolated workspace with an existing project root, job root and
operator-controlled directory for the two configuration files. For the project
configuration, save the following as `project.json` for forward-only evaluation.

```json
{
  "project_id": "sample-project",
  "job_id": "rear-check",
  "project_root": "/tmp/exchange-disposable/project",
  "candidate_dirs": [],
  "qc_dirs": [],
  "revision_roots": [],
  "registry_paths": []
}
```

Example `exchange.json` for pre-created sibling directories under a disposable
test root. Substitute your actual absolute paths.

```json
{
  "project_id": "sample-project",
  "job_id": "rear-check",
  "blender_workspace": "fixture-blender",
  "blender_outbox": "/tmp/exchange-disposable/blender-out",
  "character_outbox": "/tmp/exchange-disposable/character-out",
  "receipt_root": "/tmp/exchange-disposable/character-receipts"
}
```

```bash
.venv/bin/python server.py --port 8876 --enable-geometry-review \
  --edit-root /tmp/exchange-disposable/job \
  --project-config /tmp/exchange-disposable/config/project.json \
  --blender-transfer-config /tmp/exchange-disposable/config/exchange.json
```

Point the MCP client to `http://127.0.0.1:8876/mcp`. On the independently
installed [Blender peer](https://github.com/penica/blender-mcp), configure the
same mailbox paths, workspace ID, and destination project and job IDs.
Character uses the two local mailboxes and its private receipt storage.

Use separate OS identities for the peers. Each peer can write its own outbox
and read the other's complete packets, including payload files, through
operator-managed permissions. Only Character needs access to its receipt root.
Keep mailbox directories, receipt storage, the project root and the job root
disjoint. Keep configuration and receipt storage inaccessible to tools that
write job and project files. Call `get_context` to confirm availability and
the project/job IDs. Restart without `--blender-transfer-config` to remove
the binding tools. Retain the job packets, private receipts, and mailboxes
through any retries or rollback evaluation. The exchange opt-in adds
`import_blender_transfer`, `stage_transferred_structure`,
`link_blender_transfers`, and `export_character_transfer`. The full reference
project profile has 39 tools with exchange enabled (35 disabled). The minimal
binding above has fewer tools because its lifecycle and generation features
are disabled. Verify the four added tools with `tools/list` and read the
canonical envelope with `resources/read` at
`character://schemas/artifact_transfer/v1`.

The standalone [inventory regression](../../tests/test_blender_transfer.py)
constructs the full profile using the disposable lifecycle project fixture, a
loopback ComfyUI URL, and the geometry and generation switches. It asserts the
35-to-39 change without sending generation requests or connecting to Blender.

For a reverse registry export, list the disposable registry file in the
project binding's `registry_paths` and map the exact Asset ID to that path in
the exchange policy's `approved_assets`. Use the source pin and scope stored
in the registry. The [paired acceptance procedure](../handoffs/blender-character-exchange.md#independent-coordinator-procedure)
uses a synthetic regional approval.
