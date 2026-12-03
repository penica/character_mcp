# Back 180° r02 validation matrix

Track the acceptance sequence from [issue #45](https://github.com/penica/character_mcp/issues/45). Each deployed result must come from the disposable HTTPS binding. Record its build, run ID and pinned evidence. A developer-harness result covers only the fixture and behavior it exercises. Production artwork and release operations are outside this run.

| Step | Evidence to record | Developer harness | Deployed HTTPS |
|---|---|---|---|
| 1. Discover | Context build, project/job IDs, policy values, guide and actual schema fingerprint | PASS for r02 bootstrap/run discovery and packaged guide plus production-style fingerprint | NOT RUN |
| 2. Inspect | Input byte pins, dimensions, and raw sRGB/ICC/gAMA/cHRM declarations | PASS for r02 color compatibility checks and disposable PNG metadata | NOT RUN |
| 3. Normalize | Explicit interpretation, normalized PNG pin, alpha and sample checks | PASS for r02 relabel and donor handoff plus isolated ICC conversion | NOT RUN |
| 4. Author permission | Native permission mask and immutable definition | PASS for r02 initial permission | NOT RUN |
| 5. Derive selections | Independent ROI, outgoing and incoming counts, masks and matte pins | PASS for r02 native selections and expected counts | NOT RUN |
| 6. Detect omission | Verified out-of-permission feature and separate heuristic diagnostics | PASS for three independently measured clipped pixels, pinned native crops and advisory report | NOT RUN |
| 7. Refine | Updated definition, inward transition and unchanged hard exclusions | PASS for r02 pinned permission refinement and matte | NOT RUN |
| 8. Restore exterior | Donor preparation receipt, restoration mask and exact background samples | PASS for three restored exterior samples and the r02 oracle | NOT RUN |
| 9. Preview exact composite | Review ID, review receipt, exact decoded-pixel digest and strict conditions | PASS for six clear independent findings, sealed coverage receipt, strict conditions and full-canvas oracle | NOT RUN |
| 10. View comparisons | Native comparison image blocks, crop offsets and saved pins | PASS in a disposable combined-build harness using gate 9 `ed4ee02` | NOT RUN |
| 11. Approve disposable preview | Owner confirmation referencing the actual sealed preview and scope | NOT RUN for the independent review | NOT RUN |
| 12. Apply | Apply receipt and independently reopened candidate pin | PASS for isolated receipt fixtures | NOT RUN |
| 13. Retry apply | Same transaction identity, candidate and receipt after reconnect | PASS for lost-response and interruption harness | NOT RUN |
| 14. Verify pixels | Known changes, no off-permission or exclusion changes, and unchanged alpha | PASS for r02 proposed pixels, protected samples and unchanged alpha. Applied candidate pending | NOT RUN |
| 15. Replay | Supported alpha-replay recipe, independent decoded-pixel identity | NOT RUN on the integrated head fixture | NOT RUN |
| 16. Record edit | Versioned record with verified review/apply receipt references | PASS for pinned receipt ingestion and mismatch rejection | NOT RUN |
| 17. Export QC bundle | Read-only plan and verified write, evidence index, grouped artifact pins | PASS for isolated provenance bundles, stale pins, preflight conflicts and interrupted export recovery | NOT RUN |
| 18. Reopen exports | Candidate and key QC pins match under the project root | NOT RUN | NOT RUN |
| 19. Resume fresh client | Reconnect using run endpoint and verify record and candidate paths | NOT RUN | NOT RUN |
| 20. Verify untouched assets | Starting and final active manifests, release members and unrelated file pins match | PASS for r02 baseline pins through preview. Final post-export readback pending | NOT RUN |

The original production endpoint returned build `e0a5394cdc6856e6f0bcf45c57465eb2d633c779`, contract `1.0`, environment `production` and 19 tools during the read-only hostname check. The previous validation bootstrap returned build `d4e37e712079a9da50f6cc5536ccc52f128aac59` and two bootstrap tools. These observations establish the baseline for preserving both services when adding the r02 fixture.

## Interim test runs

The integrated coverage build `05b622c` ran 205 tests on each of the released and Skills-pinned SDKs. Both reported 204 passes and one SDK-specific skip. A separate developer run of `test_validation_server.py` on the fixture branch passed all four tests, including the alternate route, isolated run creation, and exact preview digest against the independent oracle. The fixture run stopped before owner approval. Its scheme and prefix were tested in the developer harness, so this provides no deployed HTTPS verdict.

The gate 11 closeout harness verified the r02 fixture through sealed preview
with gate 5 coverage enabled. The harness independently reopened the initial
clipping crops, compared their decoded pixel pins and the four mask samples,
and matched the refined proposed image to the full-canvas oracle. A disposable
copy with gate 9 `ed4ee02` executed the runbook's boundary example through
Streamable HTTP. It verified input pins, panel order, native crop and boundary
geometry, 6× panel dimensions, exact inline image bytes, and pinned PNG and
report readback. The numbered output selector is validated at runtime against
the requested artifacts. The Codex model-facing rendering of that selector
has not been verified. Both checks stopped before the owner decision.
