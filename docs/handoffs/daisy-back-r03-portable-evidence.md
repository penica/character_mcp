# Proposed Daisy Back portable evidence configuration

This proposal is for operator review under [issue #53](https://github.com/penica/character_mcp/issues/53).
Validate the exact path spelling and permissions on a disposable copy before
considering a production change.

Merge the following optional evidence policy into the existing binding only
after deployment approval. The existing `qc_dirs` must include `QC` or the
exact authorized QC parent of the proposed bundle root. Confirm the parent
against the operator configuration before rollout.

```json
{
  "evidence_bundles": {
    "qc_root": "QC/Character_MCP_Evidence",
    "groups": {
      "sources": "Sources",
      "masks": "Masks",
      "donor": "Donor",
      "protected": "Protected",
      "verification": "Verification",
      "records": "Records"
    },
    "automatic": true,
    "generated_markdown": false
  }
}
```

Use a new bundle ID for each immutable snapshot and set `portable: true` in
its request. Keep generated Markdown disabled unless the operator authorizes
it separately. Use the existing candidate allowlist for candidate PNGs and
retain established release controls. Existing Daisy Back r03 evidence stays at
its historical paths and pins.
[Portable export and readback calls](../mcp-guides/export_job_results.md#verify-and-recover-a-portable-bundle)
