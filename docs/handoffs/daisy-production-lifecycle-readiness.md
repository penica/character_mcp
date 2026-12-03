# Daisy production lifecycle readiness

[Issue #80](https://github.com/penica/character_mcp/issues/80) covers the
existing Master Body release grant. Production artwork, active manifests,
documentation, and approval records are read-only during this work.

## Enable and verify

- Configure exact path and SHA-256 grants for the prior overview and the
  proposed replacement. Match the proposed hash with the sealed overview
  before using it. Do not authorize a broader pattern during this rollout.
- Enable Markdown byte export for authorized working destinations with its
  existing request opt-in. Configure exact governed document paths and
  headings, release registry asset IDs and paths, and checksum entry
  targets. Review jobs and approval authority stay independent.
- Enable read-only repository validation and exact Master Body release
  validation, with exact external overview pins. Report absent external
  roots and existing findings as they are. Store any optional test reports
  in disposable jobs.
- Preserve the prior build/configuration and network policy. Test the config
  before switching. Reopen live context, both tools, the active release,
  candidate pins and overview. Exercise production only with read-only
  calls and plans. Use disposable fixtures for every lifecycle write test.

## Disposable governance verification

Read-only Daisy metadata inspection confirmed literal spaced view labels in the
legacy Body manifest, an array-based asset registry with list-valued approval
and relationship fields, and GNU-style checksum rows for all eight active
members and the external overview.

The disposable Streamable HTTP test seals and publishes a successor from a
legacy-shaped eight-view manifest, then verifies six predecessor/successor
pairs and two carry-forwards. It exercises the exact approval registry grant,
a rejected owner decision, missing or tampered completion and decision
evidence, stale manifest and target pins, receipt readback, and restart retry.
For the inventory it verifies the archived overview bytes, removes the exact
old row, and adds a separately reviewed successor row. Existing approval text
and unrelated inventory bytes are preserved. See the [governance guide](../mcp-guides/govern_project.md#publication-backed-approval-and-checksum-retirement)
for the request and configuration contract.

## Remaining rollout

Production configuration and read-only smoke checks remain open. Consider version-derived overview grants in a follow-up design only if they
can restrict root, basename pattern, canonical next version and selected
sealed bytes, and bind retirement and replacement to the exact reviewed
intent. Exact per-version grants remain the active configuration rule.

## Production discovery checkpoint

Both `govern_project` and `validate_project` are exposed on the Daisy binding.
A controlled Markdown plan verified the current document pin and reopened
the unchanged bytes. The Master Body plan pinned eight r04 candidates from
the export record and independently calculated the configured seven-panel
overview hash. The existing overview pin verified, and the proposed
destination was unoccupied. No review or publication was committed.

Release validation verified the active members and native overview, and
reported the legacy v1.0 archive manifest without a trusted manifest pin.
The read-only repository scan identified four over-limit historical ZIPs and
exhausted its byte budget. The validator returned those as unavailable
checks. Improve bounds and the exact older archive pin before reporting
complete production verification.

## Bounded validation implementation

The read-only shape inspection confirmed that the active Body manifest links
to its predecessor with a version string and that the archived manifest has
eight angle-tagged members without schema or member ID fields. The
[validation guide](../mcp-guides/validate_project.md#operator-configuration)
documents the operator work budget and exact archive manifest grant.

Disposable Streamable HTTP checks reproduced the historical checksum case
with a 256 MiB plus four byte fixture. The default reported the input limit.
Raising the per-file hash bound verified the complete digest, and an edit to
the last byte failed against the original pin. Separate runs exhausted the
entry and cumulative byte budgets and reported incomplete scans. Direct
snapshot tests rejected file growth and replacement of a parent directory
during the read. The legacy MCP fixture passed with the exact grant, reported
an unavailable check without it, and failed on conflicting pins, changed
manifest bytes, a matching pin for the wrong archived version, a pointer
outside the archive, and a symlink.

Production verification remains pending. The operator must independently
verify the archive manifest pin and choose the work budget before repeating
the read-only repository and release scans.
## Protected documentation grants

The production coordinator identified three additional targets:
`01_Character_Masters/AGENTS.md`,
`00_Project_Management/Approval_Registry.md`, and
`99_Reconstruction/RECONSTRUCTION_PROGRESS.md`. Generic governance
writes reject these paths intentionally. The approval registry uses the
separate publication-backed approval operation, with exact target and
release grants. The two status documents use `record_publication_status` with
separate exact file and release grants. The operation verifies the active
manifest, the completed receipt and the decision for that publication. It
preserves the original document byte prefix and appends the release root,
version, manifest pin, plan hash and receipt pin. See the [protected
publication status guide](../mcp-guides/govern_project.md#protected-publication-status)
for the grants and request contract.

Disposable Streamable HTTP verification covers both exact targets, invalid
evidence and aliases, unchanged bytes on refusal, repeat requests, and receipt
recovery after a server restart. Production configuration and read-only smoke
checks remain pending under issue #80.

## Production verification

Production HTTPS exposed 29 tools on build `a35ca610183ddb6bd7136bac064ba2f234ffef08`, contract 1.0, with the `daisy / master-body` binding. The three exact protected document grants were discoverable. Generic edits and publication-backed plans without completed publication evidence were blocked. File hashes for the three protected documents, active Body manifest, checksum inventory and asset registry matched the preflight pins.

Both GitHub checks and automatic local disposable acceptance passed. The Master Body release check passed over production HTTPS with zero errors, warnings or unavailable checks. Whole-repository validation reported 3,797 errors, including 3,760 checksum findings and 37 broken-link errors, plus 185 warnings and 15 unavailable checks. Twelve unavailable checks came from asset verification limits and three came from unconfigured source, transport and live dependency checks. The response capped its detailed findings at 200. These totals need reconciliation with the repository validator before interpreting them as a Daisy repair list.

The rollout adds the `80-protected-governance.conf` systemd drop-in. Roll back by removing that drop-in, reloading systemd, restarting Character MCP, and confirming the preceding `5a04e27e5efb3a4612d383a3060ce93689109033` build and binding through HTTPS.
