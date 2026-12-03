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

## Gate 4 validation handoff

The opt-in tool uses `validate_project(project_id, scope, baseline=None, persist=False)`.
Repository authorization and exact release grants are independent in the operator's
`validation` settings. Release scope derives historical paths from the active
manifest and each archived manifest in the same release. The response includes
bounded findings, check counts, and unavailable checks. A pinned baseline adds
finding labels and retains the current verdict. Only the optional result packet
uses the job root for writes. [Exact settings, arguments and response](../mcp-guides/validate_project.md)

Character MCP owns the implementations. Source references are Daisy
`09_Utilities/Validation/validate_repository.py` and
`09_Utilities/Validation/validation_checks.py` for static content, checksum,
registry, original inventory and release-membership checks. The release adapter
also uses Character MCP's existing publication manifest and archive layout
parsers. It verifies native layouts from manifest panel boxes and the legacy
Daisy edge-to-edge angle order. A publication producer that emits a new native
strip should declare its member identities and half-open `box_xyxy` values
in the derivative's `panels` array. Readiness of live dependencies and
reconstruction-specific occurrence reconciliation remain outside this adapter.

Developer loopback fixtures cover exact grants, independent job/project byte
pins, archive and member drift, wrong pixels with correct file pins, malformed
manifests, unavailable roots and known unrelated failures. Deployed MCP and
independent lifecycle acceptance are pending in the later integration gates.

## Gate 2 native overview handoff

The opt-in approval packet extension seals `NATIVE_OVERVIEW.png` and portable
per-panel evidence. The body fixture seals eight members and seven native
panels, omits 315°, and keeps the separate labeled thumbnail. A smaller
three-member fixture seals two panels. Both reopen through a fresh disposable
MCP connection after the loose sources are removed.

Publication intent owns the exact destination and the sealed derivative
resolver. The [approval guide](../mcp-guides/prepare_approval_set.md#native-overview-and-publication-handoff)
documents the review identity and derivative inputs. The independent panel
comparison is implemented in `native_overview.py` using the repository's
bounded PNG decoder and versioned decoded pixel digest.

## Exported-set provenance

The gate 5 exported-set contract is available through
[`record_edit`](../mcp-guides/record_edit.md#record-an-exported-set). Disposable
Streamable HTTP fixtures exercise an eight-member corrective snapshot linked
to earlier immutable records and a smaller mixed set. The fixtures reuse the
export planner and portable bundle readback, including recovery with the job
offline. The set record captures actual exports and technical findings.
Visual review and cross-gate acceptance remain open.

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

## Gate 2 decision contract

Gate 1 exposes four tools under the existing project lifecycle grant.
Use [the owner decision guide](../mcp-guides/project_owner_decision.md) for the
MCP calls. A decision lives at
`<release_root>/_Owner_Approval/<request_id>.json`. The tool derives the path,
writes the canonical v1 record once, and reopens it before returning
`decision_ref: {request_id, sha256}`. The record includes the project and
release IDs, the caller-attested owner identity, date, exact instruction,
decision and scope, and the complete publication intent and digest. The
intent's inputs pin the sealed review manifest. Its ordered members include
the original source and byte pins.

Use an additive decision ref on the project publication route and keep inline
`owner_approval` for existing calls. Use one authorization form per request.
Gate 2 rebuilds the attestation-free intent from exact publication
arguments with the shared publication planner, then calls
`project_owner_decision.require_publication_decision(release_fd, project_id, release_root, decision_ref, publication_intent)`
while holding the project and release write locks. The helper reopens the
decision, verifies its byte pin and binding, compares the canonical intent
digest and checks that the approval scope covers the planned release and
selected derivative entries. Gate 1's public intent is identical to
`publication_review` from the existing unattested planner.

The durable intent and receipt include the decision ref and its bound review.
The active manifest and receipt retain the caller-attested instruction, scope,
identity and date from the v1 decision.

On a pre-switch retry, use the saved transaction, recompute its review digest
against current policy, and recheck the original candidate pins, sealed copies,
active manifest and transaction-specific staging and archive preconditions.
On a post-switch retry, verify the decision against the saved plan and verify
the committed outputs and archive.
The prior active manifest no longer describes the live release at that point.
A historical decision read or replay never substitutes for live preflight.
A candidate or policy change, an exact derivative change, or a stale prior
manifest blocks the old decision before the switch. Show the final native
derivative hash and destination before approval. Documentation completion
remains a separate status.

The gate 1 intent includes an archive plan and checks existing collisions and
pending journals. The subsequent publication transaction also checks its own
staging names, which depend on its final transaction digest.

## Gate 3 developer handoff

The [governance guide](../mcp-guides/govern_project.md) lists the exact config
keys, operation inputs, plan and readback pins, fixture command and recovery
steps. `governance_fixture.py --controlled <new-directory>` emits a complete
`binding.json` and `plan-calls.json`. The fixture alone supplies completed
publication-shaped inputs. Production compatibility was limited to reading the
Daisy root and Character Masters instructions, approval and versioning rules,
registry field structure, checksum format and validator expectations.

Publication provides `manifest_path` and `new_manifest_sha256` after the active
manifest switch, with an `approved_active` v1 manifest carrying owner approval scope and
published member pins. Inline approval includes its limitation list. Supersession supplies the
archived manifest and project-relative old-path-to-archive pins in
`supersedes.archived_files`. Governance verifies these independently through the
configured release root. If publication changes the manifest contract, adapt the
registry reader to that contract at integration. Governance promotes existing working rows or appends a published PNG row where
the operator explicitly grants its ID and metadata in `new_rows`. A carry-forward
or archived predecessor uses its existing canonical row.

Independent validation consumes the completed release and the document readback
pins. A governance receipt proves its own single-document write. Record
independent validation and closure separately after the exact required documents
are verified. For a documentation interruption, retry its saved
`write_arguments` and inspect the new readback before advancing. Neither the
approval nor the publication transaction needs to be repeated.

Developer governance fixtures and the local integrated Streamable HTTP chain
passed. Final fresh-client acceptance remains open.

## Geometry schema experiment

Keep the existing `select_native_feature` schema. The two prototypes preserved
the tested server behavior. Removing titles made no difference to the model
declaration. Sharing the point definition saved 121 model declaration bytes
(2.5%) and introduced another reference level for clients to resolve. The
experiment established compatibility with the tested Codex representations.
Compatibility across other clients and effects on live model calls remain
unverified.

### Measurements

Measured the checkout at `176d24d` with Python 3.14, MCP SDK 2.3.0, Pydantic
2.14.4 and Codex CLI 0.173.0. The loopback server negotiated MCP
`2025-11-25` and returned 16 tools for a disposable job root. The earlier
production inventory had a different binding and tool count.

| Bytes | Baseline | Input titles removed | Shared point definition |
| --- | ---: | ---: | ---: |
| HTTP `tools/list` SSE body | 122,721 | 121,673 | 122,574 |
| JSON-RPC payload in the SSE event | 122,695 | 121,647 | 122,548 |
| Compact tool entry, HTTP and Codex app-server | 16,415 | 15,367 | 16,268 |
| Compact input schema, HTTP and Codex app-server | 7,091 | 6,043 | 6,944 |
| Compact output schema, HTTP and Codex app-server | 9,084 | 9,084 | 9,084 |
| Compact Codex Responses function declaration | 4,824 | 4,824 | 4,703 |
| Compact Codex Responses `parameters` | 4,651 | 4,651 | 4,530 |

The HTTP body count includes SSE framing and excludes HTTP headers and transfer
framing. The other object sizes use UTF-8 compact JSON with no trailing newline.
App-server `mcpServerStatus/list` returned a tool entry structurally equal to
the HTTP entry in all three runs. Baseline input had 16 entries in `$defs` and
27 `$ref` keys, while output had 21 and 37 respectively. The titles run retained
those counts. The shared point input had 17 definitions and 30 references. The
model parameters retained each variant's input counts. Neither observed Codex
representation expanded the references.

The model-facing numbers come from the function entry inside the
`mcp__geometry` namespace in an actual Codex Responses request for
`gpt-5.4`, captured by a loopback stub that returned HTTP 400 before inference.
The entry includes the function wrapper and excludes the namespace wrapper,
other tools and the rest of the model request. The captured function used
`strict: false`. Codex removed all input titles and omitted point `maxItems`
while retaining numeric integer items, `minItems: 2` and the point description.
It also omitted discriminator metadata and rendered singleton `const` as
one-value `enum`. The app-server retained both point length bounds. Exact
validation continued to run on the server.

### Fixture and validation

Start the checkout's `create_server` with a fresh job root on loopback. For
each variant, transform only the registered `select_native_feature` input
schema in memory before starting the SDK Streamable HTTP transport. The titles
variant removes the 54 generated string-valued `title` annotations. The shared
point variant first checks that the item schemas under
`$defs.Polygon.properties.polygon.items`,
`$defs.Stroke.properties.stroke.items` and
`$defs.Seeded.properties.seeds.items` are structurally identical. Copy the
whole item schema to `$defs.Point` and replace those three occurrences with
`{"$ref":"#/$defs/Point"}`. Point type, bounds and descriptions stay together.
Each variant passes Draft 2020-12 schema checking. Both retain the registered
Python argument types and validators.

Initialize over `/mcp`, send `notifications/initialized`, and capture the
`tools/list` body with `Accept-Encoding: identity`. Use a disposable Codex
profile with the loopback MCP URL and `enabled_tools = ["select_native_feature"]`.
Measure the entry from `mcpServerStatus/list` and send the same fixtures through
direct HTTP `tools/call` and Codex app-server `mcpServer/tool/call`. For the
model-facing capture, run `codex exec -m gpt-5.4` against a custom Responses
provider bound to loopback and inspect the nested `tools` entry in its POST.

The source is an 8 × 8 white RGB PNG pinned by SHA-256. The request uses the
polygon `[[1,1],[6,1],[6,6],[1,6]]`, a hard exclusion stroke
`[[4,1],[4,6]]` of width 1, the ROI predicate, then a subtract-marks triangle
`[[1,1],[2,1],[1,2]]` and keep-seeded points `[[3,3],[5,3]]`. The integer
request and the same request with the first point written as `[1.0,1.0]`
returned identical reports and evidence pins via both paths in all variants.
The reopened binary mask matched an independent pixel set for the rectangle
minus the excluded column and the three triangle pixels. It contained 27
selected pixels with bbox `[1,1,7,7]`. The saved recipe returned integer
coordinates.

The same ten invalid requests failed on both paths in every variant.
They covered fractional, Boolean and string coordinates, short and long
pairs, a negative polygon coordinate, a float stroke width, a Boolean
seed coordinate, an unknown selector and an extra polygon field. The
published JSON Schema accepts `-1` as an integer coordinate and `1.0` as
an integral width. The runtime rejects the former in geometry bounds checks
and the latter in strict argument validation. The prototypes preserved
both validation layers and returned the same error content as the baseline.
## Compact discovery verification

The client needs the assignment and the Character MCP URL. Use a fresh
Streamable HTTP connection, initialize it, and call
`get_context({"detail":"compact"})`. Compare the binding with the assignment.
Send the returned `first_call` on that connection to load the
`character-protected-edit` guide. Use the enabled operations and path bases to
select the workflow. For exact grants or an older endpoint, call
`get_context({})`. [Discovery contract](../mcp-guides/get_context.md)

For disposable acceptance, initialize a separate Streamable HTTP connection
at the advertised `validation.connection.url` and send `validation.call`
(`open_validation_run({})`). Initialize the returned run endpoint and send
its `first_call`. If no route is configured or the bootstrap is unreachable,
ask the operator for a URL reachable from the client's network.

| Check | Outcome | Evidence |
| --- | --- | --- |
| Legacy and opt-in contracts | PASS | Client calls omitted and explicit full detail, checks the live inventory, then follows the compact guide call. Unbound and invalid-detail calls exercise unavailable routing and input validation. |
| Legacy response compatibility | PASS | Compared the same synthetic binding against the prior revision. The structured response matched field for field except for the schema fingerprint, which includes the updated discovery schema. |
| Separate validation bootstrap and run | PASS | A fresh client follows the returned route and opens and initializes a second disposable run with a distinct binding. |
| Raw compact response size | PASS | Loopback Streamable HTTP with a default synthetic validation run, 25 callable tools and a configured ComfyUI probe. The uncompressed HTTP body was 44,515 bytes for `{}` and 5,477 bytes for `{"detail":"compact"}`, 87.7% smaller. Sizes include the JSON-RPC envelope and MCP text and structured content. The probe was advertised only. |
| Full lifecycle acceptance and deployed verification | NOT RUN | Gate 6 end-to-end acceptance remains pending. |

## Local core integration

The source core integration was based on `f39f509`. The table
lists Git content conflicts encountered while applying each source commit.

| Source | Git content conflicts |
| --- | --- |
| `0e9786b` | Lifecycle handoff |
| `7e62c13` | Changelog and lifecycle handoff |
| `cd6cdd1` | Changelog and task tracking |
| `bf0a37f` | Lifecycle handoff |
| `3d2fea3` | Changelog, task tracking, discovery implementation and lifecycle handoff |
| `9e878d9` | Changelog, task tracking, approval tool description and lifecycle handoff |
| `88879f7` | Changelog, task tracking and lifecycle handoff |

Both context modes use one path-base map that retains owner-tool routing.
A disposable TCP regression checks the combined inventory, both context modes,
the native overview and exported-set schema entries, and all relevant guide
selectors. It calls review discovery, controlled Markdown planning and release
validation on the same binding. The approval guide shows the native derivative
input as a fragment outside the executable call blocks, so the existing guide
replay still exercises first publication and supersession.

Ruff and Git whitespace checks passed. The full suite ran 262 tests with 261
passing and one pinned Skills SDK skip. The standalone loopback smoke test
listed the two default discovery tools.

## Gate 2 write verification

Native packet assembly and its original verification fixtures come from
`9e878d9`. The publication resolver reconstructs the packet identity with the
native panel order, checks the sealed inventory and verifies the strip against
each reopened review copy before resolving its exact bytes. Publication uses
one journal, one authorization input and the existing manifest switch.

The disposable Streamable HTTP test covers first release and supersession with
a carry-forward, external native strips, original manifest and archive hashes,
retirement, missing authorization scope, mismatched decision pins and plans,
and candidate, derivative and policy drift. It restarts after interruption
before the switch and after the switch, then drops the response after writing
the receipt and checks that a fresh retry returns the committed result.
Ruff and both Git whitespace checks passed. The Python 3.14 suite ran 244
tests with one optional Skills SDK skip. The three focused MCP checks also
passed on Python 3.11. Default tool discovery returned `get_context` and
`get_tool_guide` on a fresh loopback port. Deployed verification and
independent full-lifecycle acceptance remain in gate 6.

## Local publication and documentation integration

On the review branch based on `0f346f1`, source commits `bd273f6` and
`5573d5a` combine the core and decision-backed writes. The TCP regression
follows the exact returned review pin, publication intent digest, decision pin,
write arguments and completed manifest pin for both first release and
supersession. The same disposable binding exercises a changed member and a
carry-forward, scoped registry and status edits, document write replay, and
pinned document and validation report readback. Release validation reopens
the current and archived strips and checks both panels against the published
members in each version.

Native strip coordinates and member pins come from the verified review packet.
Governance accepts the pinned release approval's scope and preserves the
inline approval contract for older callers. Gate 5 visual review and gate 6
fresh-client acceptance and completion reporting remain open.

## Gate 6 disposable fixture handoff

The opt-in `validation_server.py --fixture-mode lifecycle` provisions an
eight-member supersession and a separate three-member first release.
The fresh-client guide loads from compact discovery and leads through the
exact review and authorization checkpoint. The developer harness covers
fresh sessions on both sides of that checkpoint with labeled synthetic
consent and verifies current and archived native panels by exact crop
digests. Deployed and separately operated acceptance remain pending.
[Operator setup and verification matrix](lifecycle-validation-acceptance.md)
