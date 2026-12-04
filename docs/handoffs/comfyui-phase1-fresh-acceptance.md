# Phase 1 fresh-client acceptance

[Issue #129](https://github.com/penica/character_mcp/issues/129) · Integrated server build `fad605ef24fe3fe90fb9b38b6e76456994b8ab23`

Three independently initialized MCP SDK 2.3.0 sessions under Python 3.14.4 exercised two disposable loopback profiles over Streamable HTTP. Both profiles advertised generation, durable batches, native-view comparison and review cards. The standalone profile exposed 22 tools and the structural exchange schema resource before and after restart. The project-bound profile exposed 27 tools and the readiness guide for the synthetic `phase129-fixture / readiness` binding. The CLI reports its default `production` environment label in both profiles. Both listeners and the fake backend ran on ephemeral loopback ports with new job roots.

| Check | Observation |
| --- | --- |
| Structural exchange | The SDK read the v1 resource and discovered the staging guide. Validation produced no packet on disk. Staging with the returned plan digest produced a verified receipt, a byte-exact beauty PNG and a top-left grayscale depth PNG with expected corner values 128, 255, 0 and 1. |
| Durable handoff | Three `structure_control` members used the same depth pin directly from the staged packet. The fake backend received the exact staged bytes for all three uploads. The batch advanced to member two after the client disconnected. After restarting the Character MCP process, the scheduler polled the original second prompt ID and submitted member three without any MCP session open. |
| Persisted batch | A fresh SDK session found the batch settled with three completed members, one attempt per member and three unique prompt IDs. Export reproduced the member list. The original and exported job records and output PNGs matched their returned pins. |
| QC and card | QC and card calls used the staged beauty bytes as the reference and the three retained outputs in seed order. The fake outputs each changed a different 16×16 patch. With explicit red-tile silhouette masks, QC measured IoU 0.984375 for each pair. The card measured exactly 256 changed RGBA pixels per pair. All returned QC and card artifacts and evidence files were reopened and hashed. |
| Retained runtime readiness | The discovered guide reported nine historical recipe verifications and distinguished local enablement from recorded configuration. The returned `inspect_file` call reopened the report with SHA-256 `d32a8bd66f41bcfb88b08067c5fc79f6fe00c76f7e26c9d436b2b00b7d9351a0`. The bound run submitted no prompts or input uploads. Active backend installation and test state remain unknown, and production qualification remains unassessed. |

The fake backend served deterministic image variations and exercised the transport, persistence and handoff contracts. The historical readiness report supplies the recorded real-runtime observations. The [runtime qualification report](comfyui-phase1-runtime.md) describes those observations and the hardware used.

## Reproduce

From the repository root, use the existing Python environment with `requirements.txt` installed. Run the harness with the retained report and a new output directory.

```bash
PYTHONPATH=.:tests python scripts/run-phase129-acceptance.py \
  /tmp/phase129-runtime/readiness.json /tmp/phase129-acceptance-replay
```

The harness seeds both job roots and starts and stops the servers. The output directory retains the job artifacts and contains `requests.json`, `evidence.json` and `readiness-guide.md`. The committed [exact requests](comfyui-phase1-acceptance/requests.json) record the MCP method and params in call order, grouped by SDK session label. The [observed status and pins](comfyui-phase1-acceptance/evidence.json) record tool discovery, request outcomes and SHA-256 values for the observed run. When replaying independently, copy the saved request arguments using the paths and pins from your run. The batch plan binds its backend URL, and the backend port is allocated afresh.
