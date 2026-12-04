# Blender artifact exchange overlay

The opt-in overlay moves ordered, native-resolution files between one Blender workspace and one Character project/job. Blender can export a granted completed render through the existing local broker, or forward a pinned packet generated inside Blender from workspace outputs. The reverse operation stages the Character packet in the workspace inbox. Each operation preserves source bytes, ordering, and metadata. Reverse import does not open a scene, load an image, execute a payload, or change the approval recorded by Character.

## Install on an isolated workspace

Use a reviewed Character MCP revision that contains both this directory and the top-level `exchange_transport.py`. Use Blender's existing MCP Python environment with FastMCP and Uvicorn. The workspace producer uses Blender's bundled Python and the shared standard-library transport. The overlay needs a local Linux filesystem that supports `renameat2(RENAME_NOREPLACE)` and procfs.

From the repository root, copy these files into a new revision-specific directory controlled by the operator. Run the following in a disposable workspace for qualification.

```bash
demo="$(mktemp -d /tmp/blender-exchange.XXXXXX)"
mkdir -m 0700 "$demo/overlay" "$demo/sockets" "$demo/outputs" \
  "$demo/exports" "$demo/inbox" "$demo/blender-out" "$demo/character-out"
install -m 0644 exchange_transport.py integrations/blender_exchange/{adapter.py,serve.py,workspace_export.py,workspace_sources.py,README.md} "$demo/overlay/"
cat > "$demo/config.json" <<EOF
{
  "workspace_id": "synthetic-blender",
  "character_project_id": "synthetic-character",
  "character_job_id": "job-01",
  "source_build": "synthetic-overlay",
  "workspace_exports": "$demo/exports",
  "workspace_inbox": "$demo/inbox",
  "blender_outbox": "$demo/blender-out",
  "character_outbox": "$demo/character-out",
  "allow_import": false
}
EOF
chmod 0600 "$demo/config.json"
/opt/blender-lab-mcp/venv/bin/python -B "$demo/overlay/serve.py" \
  --config "$demo/config.json" --socket "$demo/sockets/exchange.sock"
```

Connect an MCP client using Streamable HTTP at `http://localhost/mcp` over that Unix socket. The socket directory must be controlled by the operator. In a split-user installation, give only the authorized client access to the socket through directory traversal permissions and the socket group. The optional `register(mcp, config)` entry point also supports explicit registration in a dedicated trusted MCP process. Passing `None` registers nothing. The overlay launcher uses the native adapter's Python environment and local broker interface, and runs on its own socket with no Blender bridge dependency.

For two separate service accounts, provision four disjoint, existing absolute directories with no symlink components. Give Blender write access to its workspace export root, inbox, and outbound mailbox. Give Character read and traversal access to Blender's outbound mailbox, using a directed setgid group or default ACL that grants read access to published packet files and traversal to directories. Give Character write access to its own outbound mailbox and give Blender read and traversal access there. Keep each peer's outbound mailbox read-only to the receiving account. Give the inbox only to the scoped Blender workspace. Keep owner-approved configuration and installed code outside all four writable directories. Run the exchange under a service identity eligible to call the broker if using the broker source. Keep code execution by untrusted callers outside the exchange identity and mailbox permissions.

To enable reverse import, set `"allow_import": true`. The Blender workspace accepts a pinned packet for its exact `workspace_id`, issued by Character with `source_workspace` equal to `<project_id>/<job_id>` and matching `project_id` and `job_id` metadata. Grant new render jobs by adding the local Unix socket path in `broker_socket` and adding exact entries in `render_jobs`, a mapping of completed broker job UUIDs to their authorized scene input SHA-256 values. The configured Blender workspace and Character project/job apply to every tool action. Restart after changing the operator config. Paths and peer identities come from that config.

## Existing Blender endpoint

For the production adapter, generate a reviewed copy of its runtime using
`prepare_runtime.py RUNTIME EXPECTED_SHA256 OUTPUT`. Install that copy through
the existing Blender service procedure together with `adapter.py`,
`workspace_sources.py`, `exchange_transport.py` and this guide in its
operator-owned runtime directory. Set `BLENDER_MCP_EXCHANGE_CONFIG` to the
separately reviewed policy path. The current launcher passes the environment
to the runtime and registration extends the existing authenticated endpoint.
This procedure requires production authorization. The standalone Unix socket
above is suitable for disposable qualification.

For workspace catalogs, run `{"action":"list_sources","offset":0,"limit":16}`,
then `{"action":"inspect_source","workspace_source_id":"<source_id>"}`. Use
`source:"catalog"` at plan and commit with `workspace_source_id` and the
returned catalog pin as `source_manifest_sha256`. Optional `artifact_names`
selects exact ordered catalog entries. [End-to-end MCP calls](../../docs/handoffs/blender-character-exchange.md#independent-coordinator-procedure)

## Exact MCP calls

All examples call `blender_artifact_exchange`. Replace angle-bracket strings with returned values and use a fresh canonical lowercase UUID for each export. A transfer ID is immutable within its mailbox.

### Discover and export completed broker artifacts

```json
{"action":"discover"}
```

```json
{"action":"plan","transfer_id":"4fc451df-cc85-4fc6-9f45-df45e0758b72","source":"broker","broker_job_id":"cb5c2425-0c03-4a27-9e96-76691e337b18","frames":["frame-0001.png"]}
```

Use a job UUID listed in discovery. For an eight-frame pass use `["frame-0001.png","frame-0002.png","frame-0003.png","frame-0004.png","frame-0005.png","frame-0006.png","frame-0007.png","frame-0008.png"]`. Omit `frames` to use the broker's published order. Pass optional `metadata` at plan and commit for caller-provided handoff details such as named views or a parent transfer UUID. The broker supplies confirmed render plan, completed artifact pins, frame numbers, and output dimensions. Camera and semantic view details only travel if supplied by the producer. This tool performs no render admission.

```json
{"action":"commit","transfer_id":"4fc451df-cc85-4fc6-9f45-df45e0758b72","source":"broker","broker_job_id":"cb5c2425-0c03-4a27-9e96-76691e337b18","frames":["frame-0001.png"],"manifest_sha256":"<planned manifest_sha256>"}
```

```json
{"action":"status","transfer_id":"4fc451df-cc85-4fc6-9f45-df45e0758b72","manifest_sha256":"<planned manifest_sha256>"}
```

Before commit, status returns `not_committed`. After a lost commit response, status with the same pin reopens the sealed bytes. Repeat the same commit arguments if the packet is missing. A different manifest under an existing UUID is a conflict. Character imports using the committed UUID and manifest pin. Keep canonical manifest plus payloads within 64 MiB per packet. Split larger groups across IDs with explicit parent and ordering metadata.

### Export a Blender-generated workspace packet

Save the original outputs into the operator-controlled workspace output directory. In trusted Blender code, call `workspace_export.generate(config, output_root, transfer_id, artifacts, metadata)` after all outputs are closed. For an existing synthetic `front.png` in the disposable workspace, the CLI form is:

```bash
cat > "$demo/descriptor.json" <<'EOF'
{
  "transfer_id": "90e0f6da-17ce-4036-892b-40cb6491487e",
  "artifacts": [
    {"name": "front.png", "role": "beauty", "metadata": {"view": "front"}}
  ],
  "metadata": {"view_order": ["front"], "framing": {"width": 16, "height": 16}}
}
EOF
/opt/blender-lab-mcp/blender/blender --background --factory-startup --disable-autoexec \
  --python-exit-code 1 --python "$demo/overlay/workspace_export.py" -- \
  --config "$demo/config.json" --output-root "$demo/outputs" --descriptor "$demo/descriptor.json"
```

The `BLENDER_EXCHANGE_RECEIPT` output carries the exact sealed source pin. For structural consumption, include the renderer-neutral structural JSON as an artifact with role `structural_manifest`. Its `members` references must use exact logical basenames and pins for other files in the same packet. The producer preserves the original structural data and Blender version, and Character checks structural semantics during staging. See the [Character structural schema](../../docs/schemas/structural_exchange.v1.schema.json).

```json
{"action":"plan","source":"workspace","transfer_id":"90e0f6da-17ce-4036-892b-40cb6491487e","source_manifest_sha256":"<BLENDER_EXCHANGE_RECEIPT manifest_sha256>"}
```

```json
{"action":"commit","source":"workspace","transfer_id":"90e0f6da-17ce-4036-892b-40cb6491487e","source_manifest_sha256":"<BLENDER_EXCHANGE_RECEIPT manifest_sha256>","manifest_sha256":"<planned manifest_sha256>"}
```

### Stage a reverse transfer

After an authorized Character export to `synthetic-blender`, use the Character receipt's UUID and manifest hash. The adapter verifies the source service, exact project/job and destination workspace before sealing and reopening the inbox packet.

```json
{"action":"import","transfer_id":"<Character receipt transfer_id>","manifest_sha256":"<Character receipt manifest_sha256>"}
```

Use the returned `workspace_refs` paths relative to `workspace_inbox`. The authority evidence travels unmodified in the original manifest. A repeated import reopens the existing packet with the same pin and can recover after the Character mailbox source is gone. Plan and status do not write packets.

## Verify and roll back

From the integrated checkout run:

```bash
/opt/blender-lab-mcp/venv/bin/python -m unittest integrations.blender_exchange.test_adapter -v
/opt/blender-lab-mcp/venv/bin/python -B -m integrations.blender_exchange.qualify \
  --blender /opt/blender-lab-mcp/blender/blender --render-runtime /opt/blender-mcp-render
```

The qualification creates its own temporary Blender workspace, generates eight synthetic PNGs and a fixture scene, uses the installed broker code with disposable state, and exercises MCP over a fresh Unix socket. It seeds completed broker records and does not request the GPU render service. It verifies one- and eight-frame exports, workspace export, reverse staging, digest preservation, and recovery after restart.

To roll back, stop the overlay process and remove the client's overlay MCP binding. If a local wrapper opted into `register`, restore its previous launch command. Retain the mailbox and workspace inbox directories until the operator has reconciled in-flight receipts. Remove the inactive installed overlay files after rollback. The original Blender runtime and broker package remain separately installed.
