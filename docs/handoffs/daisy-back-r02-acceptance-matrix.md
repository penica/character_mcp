# Back 180° r02 validation matrix

Track the acceptance sequence from [issue #45](https://github.com/penica/character_mcp/issues/45). Each deployed result must come from the disposable HTTPS binding. Record its build, run ID and pinned evidence. A developer-harness result covers only the fixture and behavior it exercises. Production artwork and release operations are outside this run.

| Step | Evidence to record | Developer harness | Deployed HTTPS |
|---|---|---|---|
| 1. Discover | Context build, project/job IDs, policy values, guide and actual schema fingerprint | PASS for r02 bootstrap/run discovery and packaged guide plus production-style fingerprint | PASS. Secure bootstrap, fresh run, exact build, 23 tools and runbook readback. |
| 2. Inspect | Input byte pins, dimensions, and raw sRGB/ICC/gAMA/cHRM declarations | PASS for r02 color compatibility checks and disposable PNG metadata | PASS. Pinned RGB/RGBA inputs and mismatched sRGB/gAMA declarations reopened. |
| 3. Normalize | Explicit interpretation, normalized PNG pin, alpha and sample checks | PASS for r02 relabel and donor handoff plus isolated ICC conversion | PASS. Structured mismatch and verified sample-preserving sRGB relabel. |
| 4. Author permission | Native permission mask and immutable definition | PASS for r02 initial permission | PASS. Initial permission trace and definition created over MCP. |
| 5. Derive selections | Independent ROI, outgoing and incoming counts, masks and matte pins | PASS for r02 native selections and expected counts | PASS. Independent outgoing and incoming counts matched the fixture. |
| 6. Detect omission | Verified out-of-permission feature and separate heuristic diagnostics | PASS for three independently measured clipped pixels, pinned native crops and advisory report | PASS. Three clipped strand pixels and native diagnostic artifacts reopened by hash. |
| 7. Refine | Updated definition, inward transition and unchanged hard exclusions | PASS for r02 pinned permission refinement and matte | PASS. Refined mask used the exact prior definition pin and cleared the clipping. |
| 8. Restore exterior | Donor preparation receipt, restoration mask and exact background samples | PASS for three restored exterior samples and the r02 oracle | PASS. Three restored pixels and full-canvas oracle match. |
| 9. Preview exact composite | Review ID, review receipt, exact decoded-pixel digest and strict conditions | PASS for six clear independent findings, sealed coverage receipt, strict conditions and full-canvas oracle | PASS. Sealed review reopened with 66 changed RGB pixels and no protected or alpha changes. |
| 10. View comparisons | Native comparison image blocks, crop offsets and saved pins | PASS in a disposable combined-build harness using gate 9 `ed4ee02` | PASS. Magnified detail and four pinned review PNGs returned as image blocks. |
| 11. Approve disposable preview | Owner confirmation referencing the actual sealed preview and scope | NOT RUN for the independent review | PASS. Owner approved the exact sealed disposable review after independent inspection. |
| 12. Apply | Apply receipt and independently reopened candidate pin | PASS for isolated receipt fixtures | PASS. Verified apply receipt joins the review and pins the saved candidate. |
| 13. Retry apply | Same transaction identity, candidate and receipt after reconnect | PASS for lost-response and interruption harness | PASS. A fresh client repeated the exact apply and got the identical transaction, receipt and candidate. |
| 14. Verify pixels | Known changes, no off-permission or exclusion changes, and unchanged alpha | PASS for r02 proposed pixels, protected samples and unchanged alpha. Applied candidate pending | PASS. Exact RGBA oracle match, 66 RGB changes, zero outside permission, exclusions, neck, clothing or alpha. |
| 15. Replay | Supported alpha-replay recipe, independent decoded-pixel identity | NOT RUN on the integrated head fixture | PASS. Protected alpha replay matched decoded pixels and encoded bytes. |
| 16. Record edit | Versioned record with verified review/apply receipt references | PASS for pinned receipt ingestion and mismatch rejection | PASS. Wrote the pinned technical record with both protected receipts and independent evidence. |
| 17. Export QC bundle | Read-only plan and verified write, evidence index, grouped artifact pins | PASS for isolated provenance bundles, stale pins, preflight conflicts and interrupted export recovery | PASS. Reviewed plan, exported 29 files, and verified identical retry. |
| 18. Reopen exports | Candidate and key QC pins match under the project root | NOT RUN | PASS. Reopened all 29 byte pins, reconciled 28 index members, and appended linked record v2. |
| 19. Resume fresh client | Reconnect using run endpoint and verify record and candidate paths | NOT RUN | PASS. Fresh session reopened record v2 and verified both job and project candidate references. |
| 20. Verify untouched assets | Starting and final active manifests, release members and unrelated file pins match | PASS for r02 baseline pins through preview. Final post-export readback pending | PASS. Active release discovery stayed identical and all nine starting file pins matched. |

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

## Deployed pre-approval checkpoint

Disposable build `3a6a2ededa6a016dca1d6c4ea57705f6c7694639` is live on a separate private HTTPS route. Its source tree matched the integration checkout. The previous validation bootstrap and an existing persisted run still reopen, and production remains on `e0a5394` with 19 tools.

The sealed preview independently matched digest `daa1d7a93225d9af6b47c826ba346ecfe4217da92320077ebc306647844dd238`. The two integrated technical suites each ran 209 tests with one SDK-specific skip. The subsequent combined fixture entry-point test also passed all four cases. The owner was given the protected run endpoint and exact review receipt separately. Keep the run stopped before apply until that decision is recorded.

## Deployed owner-approved checkpoint

The pinned disposable review was applied after explicit owner approval. Using the same HTTPS run, independent clients reopened the sealed result, replay, QC index, both record versions and the project candidate under their byte pins. The run remains available for follow-up. The private run URL and pins were supplied separately. Production and the previous validation service were rechecked through HTTPS and remained on their original builds. Production rollout remains subject to separate authorization.

## GitHub consolidation

[PR #47](https://github.com/penica/character_mcp/pull/47) brings the deployed history and rollout documentation into `main`. The branch contains the heads of PRs #5, #6, #9, #11, #14, #15, #19, #22, #23, and #26. Reconcile those PRs after the required check and merge. Compare the remaining sibling PRs against the integrated changes before closing them. In particular, PR #51 contains a different diagnostic path for ICC profiles accompanied by gAMA or cHRM fallback declarations. Its coverage needs separate review.
