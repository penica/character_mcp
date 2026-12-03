# Publication identity repair

[Issue #89](https://github.com/penica/character_mcp/issues/89) · [Implementation PR #90](https://github.com/penica/character_mcp/pull/90).

## Cause and correction

`publish_approved_set._new_manifest` explicitly inherited the predecessor's `asset_id` as logical metadata even when the sealed successor SHA-256 differed. Its equal-byte branch also carried arbitrary predecessor fields. The shared construction affected both planners, the review digest, and the writer's manifest. Successors now retain supported logical descriptors and are rebuilt from sealed byte pins, measured PNG dimensions, and current release and approval evidence. Other predecessor metadata remains in the archived manifest.

The opt-in `publication_asset_id_policy` resolves the encoded SHA-256 to an ID with a configured prefix. Applicable exact registry grants and predecessor identities are part of the approval intent. Publication, governance, and release validation share the policy. Missing or conflicting policy and mappings block authorization. A new review intent requires its own owner decision. Historical receipts and sealed selections remain readable.

## Acceptance

- Reproduced eight incorrect predecessor IDs over HTTPS on `a35ca610183ddb6bd7136bac064ba2f234ffef08` with both public planners.
- GitHub CI and disposable Streamable HTTP lifecycle acceptance passed for the implementation PR. The coordinator reran three disposable cases, including eight-member supersession with an external seven-panel overview, first publication, carry-forward and identical re-selection, registry and documentation transitions, and stale approval and restart checks.
- Deployed exact merged commit `d79f0ab1974c3138d16df937dd399e03df316eec`, contract 1.0. The existing Daisy binding, runtime, and explicit release grants were retained. Configuration adds the content-addressed asset ID policy.
- Both production planners agreed on the corrected eight asset IDs and corrected intent, verified against the candidate hashes and registry grants. The seven-panel overview pin and archive and destination plans matched. The sealed review and active v1.1 manifest retained their original hashes. The release validator passed with zero findings. No artwork, approval, manifest, or registry was written.
- The deployment added `90-publication-identity.conf`. Rollback removes that drop-in, reloads systemd, restarts Character MCP, and verifies `a35ca610183ddb6bd7136bac064ba2f234ffef08` over HTTPS. The previous installation remains available.

The coordinator can start with `get_context`, reopen the existing sealed selection, and compare `plan_publication_intent` with `publish_approved_set` in plan mode before obtaining a decision for the corrected intent. Repository-wide validation remains a separate issue.
