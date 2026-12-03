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

## Remaining implementation

The approval registry is protected from arbitrary document editing. Add a
narrow, append-only operation that derives its record from an exact active
publication manifest and its sealed owner decision. Preserve existing
entries. The operation must require an allowlisted target and release, the
prior document hash, plan pin and verified append receipt. A caller cannot
supply an approval statement or grant artwork authority through this tool.
Test rejection, changed manifests, retries and restart.

Check that the legacy Body manifest's view IDs and checksum inventory shape
can complete the successor registry updates. When removing a superseded
checksum entry, require that a committed publication proves the archived
bytes and that the caller has the exact inventory grants. Preserve unrelated
rows. Use a legacy-shaped synthetic release to verify the complete sequence.

Consider version-derived overview grants in a follow-up design only if they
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
