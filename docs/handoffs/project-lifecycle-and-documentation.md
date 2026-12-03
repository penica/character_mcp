# Project lifecycle and documentation handover

[Issue #72](https://github.com/penica/character_mcp/issues/72) tracks the full
MCP-only asset lifecycle. The target is a fresh coordinator that can discover,
review, obtain one owner decision, publish, document and independently verify a
complete exact set. Implement against disposable projects. The pending Daisy
Master Body candidates, their evidence and the active release are outside the
write scope.

## Current capability assessment

Read-only production discovery verified build
`3a6a2ededa6a016dca1d6c4ea57705f6c7694639`, contract `1.0`, 22 tools and the
`daisy / master-body` binding. The configured Master Body release root allows
project candidate preparation. Project approval and publication are disabled,
external derivative grants are empty, and Markdown export and automatic bundles
are disabled. Project publication uses the dotted filename policy when enabled.
The newer checkout contains additional scoped governance and recovery features
that have yet to be verified on production.

| Area | Reuse | Gap |
| --- | --- | --- |
| Review and publication | `approval_set.py`, `publish_approved_set.py`, project path grants and version rules | Durable owner decision before publish, selection and transaction discovery, approval bound to the exact complete publication plan and separate documentation status |
| External derivative | Explicit old/new path grants, prior pins and archive checks | Assemble native panels from sealed member pins and independently compare every reopened panel. The existing labeled thumbnail overview serves review. |
| Documentation | `inspect_file`, policy-gated exports and `project_governance.py` journaled plan/write | Exact governed Markdown sections and schema-aware release transitions for registries and checksum inventories |
| Validation | Daisy validator and checks, release and image verification helpers | Repository-owned read-only adapter, scoped findings and persistent bounded evidence |
| Visual and provenance | Native inspections, comparison tools, sealed review packets, `record_edit` and portable bundles | Configurable review sheets and accurate multi-member exported state linked to prior immutable evidence |
| Discovery | `get_context`, `discover_artifacts`, `get_tool_guide` and resume patterns | Effective gates, specific blockers, exact next calls, and fresh-session lifecycle recovery |

## Implementation gates

1. **P0. Release intent and immutable decision.** Extend the existing project-root approval flow to retain selection, latest manifest pin, ordered selected members, technical evidence, limits and exact planned publication destinations. Provide list/get and persistent decision operations under the configured release root (or an explicitly granted per-release evidence area). Reuse canonical JSON pins, safe relative I/O, exclusive creation and readback. A caller-attested owner decision records exact instruction, identity, date, scope, decision and request ID and binds to the review and publication-plan digests. Plan first; approval that only accepts art does not authorize publication. Identical retries return the same decision. Pin original candidate paths at first publication plan and under the write lock for registered project selections. Changed candidate inputs, active manifest, destinations, archive scope or derivative pins block stale authorization. Keep historical and existing job-only contracts usable.
2. **P0. Publication and external overview.** Consume the pinned decision and commit the exact reviewed plan via the existing manifest-switch transaction. Preserve original manifest bytes, members and release-owned evidence and derivatives under the previous version archive. Supply first-release and supersession examples. Assemble an optional lossless native strip separately from review sheets, using an explicit ordered subset and configured destination. Require equal canvas/mode/profile unless a separately documented mode covers the difference. Reopen, crop each panel and compare decoded pixels. Publish the exact strip bytes and independently verify every root and archived file. Body compatibility uses eight standalones and seven overview panels, omitting 315°. Generic fixtures must vary member count. Preserve historical asset names. New filenames use the configured token, with independent version sequences per set.
3. **P0. Documentation and registries.** Extend governed operations with exact path and section/record grants. Use expected old SHA-256, canonical scoped patch, reviewed digest, atomic write and a pinned retry receipt. Support create/append/update of allowed Markdown, schema-aware registry release relationships and historical mappings, and targeted checksum updates. Preserve unrelated fields and history. Identify applicable authority and status documents from configured release rules and the Daisy project instructions. Technical completion, artistic approval, publication, documentation, validation and closure have distinct statuses. A documentation error after publication leaves a precise recoverable next step.
4. **P0. Read-only validation.** Implement `validate_project` with typed release and repository modes. Adapt the relevant checks in `09_Utilities/Validation/validate_repository.py`, `validation_checks.py` and their repository-owned dependencies for use from Character MCP. Use configured source and transport roots. Do not execute project-provided scripts. Return check IDs, affected portable paths, counts, severity, unavailable checks and bounded results. Compare optional pinned baselines without suppressing known issues. Reopen active manifests, published and archived members and derivative panels via independent verification. Store optional pinned evidence only under the disposable job. Verify positive, corrupted, unavailable and unrelated-baseline cases.
5. **P1. Review and set provenance.** Reuse native inspection and comparison output for deterministic ordered labeled grids, crops, reduced views and native MCP image blocks. Keep display assets distinct from native derivatives. Represent actual multi-member exports with stable member identities, exact source/candidate/export pins, individual and aggregate verdicts, a prior-record reference, decisions and outstanding work. Preserve immutable single-image records. Link the production-style eight-member corrective record only in fixtures.
6. **P1. Discovery and acceptance.** Update context, guides and the canonical skill with exposed/enabled/authorized/blocked states and exact next calls, differentiated path bases and idempotent examples. Publish a disposable fresh-client runbook with only the assignment and bootstrap. Test eight mixed revisions including carry-forwards and a separate smaller layout. Include missing/duplicate members, mismatched decision and scope, post-selection/post-approval byte drift, stale active manifest, destination/archive conflicts, unsupported version, unavailable validation and known findings. Inject interruptions during decision, publication and documents, including a lost response after each commit point and restart/concurrency. Verify documentation can resume after publication without duplicate approval or release. Record every outcome as PASS, FAIL, BLOCKED or NOT RUN, distinguishing harness, deployed MCP and independent acceptance.

Start gate 1 with a single coder. Gates 3 and 4 can proceed independently once
their contracts are recorded and the maintainer selects concurrency. Gate 2
consumes gate 1's decision contract. Gates 5–6 compose the public interfaces
after integration. Close issue #72 only after disposable MCP acceptance and
published handoff. This does not close the separate r03 review in issue #53.

## Production compatibility boundary

Use the owner-selected candidates and exact export pins from the private
Cycle02 review records only for later authorized, read-only compatibility
checks. The final Right view follows the export receipt. Preserve the active
Body v1.1 release, the Face v1.2 authority, candidate seeds, every r04 candidate
and historical evidence. Production enabling would need a separate approved
deployment, per-release lifecycle and external derivative grants and exact
documentation and validator configuration. No production config changes are
authorized here.

The delivery report will capture the initial policy and implementation gaps,
reused modules, exact changed files, tools and guides, fixtures and tests,
production-style isolation, compatibility, remaining limits, and a fresh-client
procedure. Record deployed build/contract and distinguish developer tests,
deployed smoke tests and independent acceptance.

## Independent fresh-client usability findings

The deployed 22-tool `tools/list` definitions measured 118,604 compact JSON
bytes and `get_context` measured 15,423 bytes. The two guide maps together
accounted for 6,985 bytes. The raw input schemas already use local
`$ref` entries: 29 in `record_edit`, 27 in `select_native_feature` and 15
in `build_edit_mask`. The geometry duplication and proposed savings need to
be measured separately in the actual rendered client declarations.

- In gates 1–3, return a common additive continuation block on new lifecycle
  writes. Standardize operation identity, operation state, durable receipt
  and exact retry/recovery call while preserving each tool's existing
  status fields. Prove a fresh client can replay the returned call.
- In gate 6, add an opt-in compact context with binding, relevant path bases,
  enabled operations, one guide entry point, and the next call. Preserve
  existing `get_context({})` fields and defaults. Put full explanations in
  the MCP guides, with brief predecessor/next-step cues in descriptions
  where chaining is necessary.
- Label `solid_color` as a connectivity probe. Explicitly identify validation
  bootstrap as a separate connection. The production context advertised the
  bootstrap and a read-only HTTPS call verified its two tools,
  `get_context` and `open_validation_run`. Availability from a different
  client's network must be checked on that client.
- Follow up with a measured schema experiment for one geometry tool before
  broad schema changes. Compare compact wire bytes and target-client
  declarations and calls. Preserve supported numeric coordinates, semantic
  constraints, tool names, and skill names.
