# Transfer pinned Character artifacts to Blender

The default execution is read-only planning. Repeat the exact inputs with `execution: "write"` and `expected_manifest_sha256` from the plan to make the sealed packet available to Blender. See the [complete call sequence](../handoffs/blender-character-exchange.md#independent-coordinator-procedure).

This tool is available with the
[scoped Blender binding](import_blender_transfer.md). It sends to the
operator-configured Blender workspace. Provide the exact Character project
and job IDs, a fresh lowercase UUID and ordered sources. Every source
requires a SHA-256 pin.

For approved sources, add the registry file to the project configuration's
`registry_paths`, then add exact asset IDs mapped to that registry in the
exchange configuration. Development exports are explicitly unapproved.
The configuration grants each exact job-relative or project-relative path
and SHA-256. For example, add these fields to the exchange configuration.

```json
{
  "approved_assets": {"body-front": "registry.json"},
  "development_job_inputs": {"prototype/rear.png": "<prototype PNG SHA-256>"},
  "development_project_inputs": {}
}
```

The registry row must identify an exact active approved project path with
the same hash and a recorded approval scope and evidence. The outbound
manifest preserves the entire registry row and pins its registry snapshot.
Blender consumers should apply the original scope, applications, and
limitations. These fields carry the existing project's authority.

```json
{
  "project_id": "sample-project",
  "job_id": "rear-check",
  "transfer_id": "31f46f76-2c5f-441d-b2f6-6aead318c924",
  "artifacts": [
    {
      "root": "project",
      "path": "release/front.png",
      "sha256": "<exact encoded front PNG SHA-256>",
      "asset_id": "body-front",
      "name": "front.png",
      "role": "reference"
    },
    {
      "root": "job",
      "path": "prototype/rear.png",
      "sha256": "<prototype PNG SHA-256>",
      "name": "rear-prototype.png",
      "role": "development"
    }
  ]
}
```

Send the returned `transfer_id` and `manifest_sha256` to Blender's import
tool. The packets carry exact encoded bytes with no crop, resize, or conversion.
For an interrupted call, retry with the same UUID while the source files and
registry snapshot are unchanged. Identical retries return the same pins.
Use a fresh UUID for a changed transfer. The service rechecks approval and
exact development grants on each export. This operation writes to the
Character outbox and reads the project and job roots.
