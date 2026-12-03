# Regional production binding

The owner authorized this separate binding after fixture acceptance. PR #117 deployed as `171cdf737ac06330604c9772440456b94422f4b4`, contract `1.0`, with 31 tools. The independent coordinator can now connect. The legacy regional reference remains in place and the first manifest-backed publication still requires its own owner decision.

## Isolated deployment

| Item | Effective value |
| --- | --- |
| Project and job | `daisy / hips-pelvis-glutes` |
| Connection | `https://mcp.hp-z4.penic.net/character-hips/mcp` |
| Service and upstream | `character-mcp-hips.service`, `127.0.0.1:8771/mcp` |
| Job store | Separate operator-owned Character MCP job directory for hips-pelvis-glutes |
| Project root | Existing Daisy repository |
| Candidate and QC grants | Exact `01_Character_Masters/Hips_Pelvis_and_Glutes/Candidates` and `01_Character_Masters/Hips_Pelvis_and_Glutes/QC` |
| Revision and validation grants | Exact `01_Character_Masters/Hips_Pelvis_and_Glutes` on this binding only |
| Publication | Dotted filename convention, encoded SHA-256 identity using `DAISY-SHA256-`, and exact reviewed-release governance grants |
| Existing Master Body route | Continues on its existing service and binding |

Reserve port 8771 again at install time. Use the existing trusted network and access policy and proxy an exact additional path. Bind the regional service to loopback. Keep the same installed Python and existing ComfyUI service. Use the already supported Qwen reference and native inpaint flags for protected regional editing. The operator creates the disjoint job store and scoped project configuration outside project/job roots. No real candidate or manifest is created by the rollout. Rollback removes the new route and stops the new service without changing the existing service or deleting the job store or evidence.

A fresh coordinator adds a separate Character MCP connector using the regional endpoint and calls `get_context({})`, then `get_context({"detail":"full"})`. Confirm `daisy / hips-pelvis-glutes` and the only writable release root before proceeding. Reconnect if the client caches the previous binding.

## Exact source mapping examples

Map the authoritative regional composite as `hips-pelvis-glutes-v1-1` with its exact registry identity and scope. Map separately approved Body and Face references only after confirming current manifest pins. The existing `stage_project_inputs` contract takes the source alias and encoded hash. An unapproved duplicate cannot resolve as the alias or inherit its approval from a role label.

```json
{
  "project_id": "daisy",
  "job_id": "hips-pelvis-glutes",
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

Source config should pin the existing regional PNG and `Master Character/Master Body/Daisy_Back_v.1.2.png` under `01_Character_Masters`. Include registry identity and the exact existing approved scope as authority metadata. Verify the companion Markdown separately. Keep the target writer restricted to regional destination roots. Body readback stays on the Body validation binding.

## Resolution constraints

A 1536 × 1536 RGB artifact contains 2,359,296 pixels and fits protected edit's 8,000,000 decoded-pixel ceiling. Native inpaint validates RGB working dimensions at multiples of 32 and a matching binary generation mask. This is an input contract and does not qualify 1536 × 1536 native model output on the installed hardware. The existing regional crop wrapper uses a 512 × 512 working surface and restores the donor into native coordinates for protected compositing. FLUX's public text and image generation recipes limit each edge to 1024. The disposable acceptance evidence qualifies 1536 × 1536 saved artifacts and protected editing, with separate model-runtime status.

## Rollout verification

Read-only production HTTPS returned `daisy / hips-pelvis-glutes` and resolved
the regional composite, Master Body Back and Master Face Back pins in a
staging plan. The legacy companion Markdown matched its pinned hash. Release
validation reached the authorized regional root and reported the missing
active manifest expected before first publication. The existing Master Body
HTTPS connection stayed on its earlier build and passed release validation
with zero findings. The regional PNG, companion and Body manifest matched
their pre-rollout hashes.

Registered job creation and candidate development remain for the coordinator.
The fully mutating acceptance run used an isolated disposable project. Its
generation tests used a synthetic backend. Neither an artistic owner
decision nor real regional model inference was exercised during rollout.
