# Character MCP execution order

| Lane | Ready now | Gate before further work |
|---|---|---|
| #89 publication identity | Isolated P0 implementation and disposable acceptance | Correct both planners, committed bytes, governance and release validation before deployment. Keep other changes out of the hotfix build. |
| #80 repository validation parity | Compare canonical and MCP findings and add disposable coverage for ZIP limits, link classification and dependency reporting | Integrate after #89 if release-validation paths overlap. Compare production read-only after hotfix. Daisy repairs and external root grants remain separate. |
| #85 discovery and recovery | P1 shared schema references and rendered client comparisons | P2 guide consolidation, then P3 compact default. P5 paired end-to-end traces require the integrated discovery changes and corrected lifecycle. Decide P4 only after P5. |
| #87 generation | Finish graph readiness and qualify the existing protected regional route | Serialize local GPU qualification. Stabilize the regional contract before native-mask integration. FLUX.2 text-to-image adapter development can proceed once graph inputs and environment readiness are pinned. Later features depend on those contracts. |

The initial wave has four workers including the existing publication worker. Each owns a distinct worktree and hands off a local commit and evidence. The coordinator reviews each result and serializes merges affecting shared discovery and validation code. Implementation and disposable fixture work can overlap. Production deployment, live release plans and ComfyUI jobs each use a coordinated queue. The maximum is 20 simultaneous workers, with up to four right-side panes in the routine tab and a named tiled tab for larger parallel batches.

Source plans are [discovery and recovery in TASKS.md](../../TASKS.md), [generation expansion](local-generation-expansion.md), and [Daisy production readiness](daisy-production-lifecycle-readiness.md). Issues #80, #85, #87 and #89 retain independent acceptance and closure.
