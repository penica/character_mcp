# Stage a structural manifest from a Blender import

Run [import_blender_transfer](import_blender_transfer.md) first. Select an
artifact whose transport role is `structural_manifest`. Its contents use
`character://schemas/structural_exchange/v1`. Every structural member
`ref.path` is the exact logical artifact basename in the same transfer.
The member's SHA-256 must match the transport descriptor. For multiple
views, use distinct manifest names and member basenames within each packet.

```json
{
  "project_id": "sample-project",
  "job_id": "rear-check",
  "transfer_id": "49e04ca6-74e3-48d0-a6fd-f4b53f12ac06",
  "manifest_sha256": "<verified import manifest_sha256>",
  "structural_manifest": "rear-structure.json",
  "operation": "validate"
}
```

Review the returned source, camera, orientation and conditioning evidence.
Repeat with `operation: "stage"` and set `expected_plan_sha256` to the
returned plan hash. On `verified`, use `members.<role>.source_ref` for the
lossless source and `members.<role>.conditioning_ref` for the conditioning PNG
when one is emitted. Both refs are relative to the Character job root. Use
`transfer_receipt` and `receipt` to retain the transport and structural
provenance. A file placed directly in the job root carries no import authority.

The [standalone structural guide](stage_structural_exchange.md) explains the
shared validator, sample interpretations and conversions.
