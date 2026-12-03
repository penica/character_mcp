# Daisy regional production access

Use the existing [Character MCP connection](https://mcp.hp-z4.penic.net/character/mcp)
with binding `daisy / master-body`. PR #119 deployed build
`4017daaa4bcd66b8538536146f1b1af6ba25752a`, contract `1.0`.
The historical `/character-hips/mcp` route was retired after HTTPS verification.
Reconnect the existing connector if it still displays cached tools.

Call `get_context({"detail":"full"})` for current grants. For the regional
workstream, select `01_Character_Masters/Hips_Pelvis_and_Glutes` as the exact
release root and its `Candidates` and `QC` directories for export. The same
connection retains Master Body access and allows project-wide discovery of all
11 current Daisy registries. Call `discover_artifacts({"scope":"registry"})`
and follow `next_offset`. [Regional MCP workflow](regional-mcp-workflow.md)

Production verification reopened all 11 registries, preserved the existing 32
tools and nine workflow contracts, and matched three source pins in a staging
plan. Master Body and wardrobe release validation passed. The regional
validator expects an active manifest after first publication. Master Face
validation still needs the historical review ZIP pin. The rollout changed
neither artwork nor approval records.

Operators can roll back the application by restoring the previous service
override and restarting only Character MCP. Preserve the existing job store,
Daisy files and ComfyUI service. Keep the standing single-connection rule in
[AGENTS.md](../../AGENTS.md) when planning any follow-up.

## Exact source mapping examples

Map the authoritative regional composite as `hips-pelvis-glutes-v1-1` with its exact registry identity and scope. Map separately approved Body and Face references only after confirming current manifest pins. The existing `stage_project_inputs` contract takes the source alias and encoded hash. An unapproved duplicate cannot resolve as the alias or inherit its approval from a role label.

```json
{
  "project_id": "daisy",
  "job_id": "master-body",
  "execution": "plan",
  "inputs": [
    {
      "role": "regional-authority",
      "asset_id": "hips-pelvis-glutes-v1-1",
      "expected_sha256": "c0fc01759bf7f6ed6b75c245799746661e864fbdef998b5ac1077ab93acd0b22"
    },
    {
      "role": "support-body-back",
      "asset_id": "master-body-back-v1-2",
      "expected_sha256": "a35f1533623729cb98d24c8a17d085c986ba552853002a40fdb7e27539a6df43"
    }
  ]
}
```

Source config should pin the existing regional PNG and `Master Character/Master Body/Daisy_Back_v.1.2.png` under `01_Character_Masters`. Include registry identity and the exact existing approved scope as authority metadata. Verify the companion Markdown separately. Use the exact regional destination for regional writes. Body readback uses its own release root on the same connection.

## Resolution constraints

A 1536 × 1536 RGB artifact contains 2,359,296 pixels and fits protected edit's 8,000,000 decoded-pixel ceiling. Native inpaint validates RGB working dimensions at multiples of 32 and a matching binary generation mask. This is an input contract and does not qualify 1536 × 1536 native model output on the installed hardware. The existing regional crop wrapper uses a 512 × 512 working surface and restores the donor into native coordinates for protected compositing. FLUX's public text and image generation recipes limit each edge to 1024. The disposable acceptance evidence qualifies 1536 × 1536 saved artifacts and protected editing, with separate model-runtime status.
