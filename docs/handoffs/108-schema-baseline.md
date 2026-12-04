# Character MCP schema baseline and builder audit

[Issue #108](https://github.com/penica/character_mcp/issues/108) · [Client contract plan](guide-acknowledgment-plan.md)

The baseline is merged main at `1f41516db185d04f9f8aca56f8b3c599be86f5a7`, contract 1.0, on a bound synthetic lifecycle project with generation recipe flags enabled and a synthetic model pin. The backend port was reserved without a generation service. Python 3.14.4, MCP SDK 2.3.0, Pydantic 2.14.4 and Codex CLI 0.173.0 negotiated MCP `2025-11-25` over loopback Streamable HTTP. This inventory includes production-compatible tools on disposable paths and omits validation control tools, optional Skills transport and private deployment configuration.

## Measurements

| Measurement | Canonical UTF-8 bytes |
| --- | ---: |
| `tools/list` result | 211,737 |
| Sum of all 32 input and 32 output schemas | 196,416 |
| Compact context structured payload / complete result | 8,463 / 20,871 |
| Full context structured payload / complete result | 30,793 / 81,063 |
| Codex namespace function array | 58,308 |

The catalogue fingerprint is `eedbec81770658ade50e17121f832d34219db5b574042a8a84b05f9cfca2617c`. Counts use sorted, whitespace-free JSON from the decoded MCP results. They exclude HTTP and SSE framing and measure bytes rather than tokens. Complete context counts include the text fallback. The Codex array includes descriptions and rendered input parameters. Codex does not send MCP output schemas in these declarations.

| Tool | Raw input | Raw output | Codex function |
| --- | ---: | ---: | ---: |
| `get_context` | 153 | 10,517 | 334 |
| `get_tool_guide` | 141 | 388 | 240 |
| `inspect_file` | 946 | 4,385 | 1,418 |
| `align_reference` | 1,976 | 1,952 | 1,975 |
| `select_native_feature` | 6,230 | 8,223 | 4,541 |
| `build_edit_mask` | 7,909 | 2,070 | 1,434 |
| `record_edit` | 8,311 | 809 | 870 |
| `publish_approved_set` | 3,418 | 2,097 | 3,287 |
| `govern_project` | 9,921 | 1,028 | 525 |

Run from the checkout with installed development dependencies.

```bash
python -m unittest discover -s tests -p test_schema_baseline.py -v
python -m scripts.p5.schema_baseline --codex --version "$(git rev-parse HEAD)" > schema-report.json
```

The report includes every per-tool measurement and the rendered function declarations. Without `--codex` the report makes direct MCP calls only. The optional Codex capture uses a local Responses endpoint, injects a single inspection call, compares its returned structured result with direct MCP and stops the next provider request. The successful result includes RGB `[255,0,0]` at `[1,2]` and crop `[0,0,3,4]`. This exercises the actual CLI declaration and tool execution paths with a scripted provider before inference.

For intentional additions, capture the base and candidate with the same dependencies and options. Compare the inventory fingerprint and each changed input/output byte count and hash. Record the reason and before/after counts in the change review, update `tests/fixtures/schema-baseline.json` with the report's `baseline` object, and keep the semantic checks passing. If an SDK upgrade changes representation, review its before/after output the same way. The exact pins flag contractions, expansions and same-size edits. They impose no fixed size limit on a reviewed change.

On the integrated candidate, add `--expect-guide-ack` to require both optional write fields and the guide challenge in the raw and rendered contracts. If #110 exposes summaries through `get_context`, pass its documented argument object to `--summary-arguments` to add summary result bytes and payload to the same report. Pin schema deltas only after comparing the actual candidate. These options check the refreshed surface and leave stale connector recovery and guarded write verification to the disposable acceptance steps below.

## Disposable #107 and #110 integration

Replayed #110 at `e04b27518921945eea1cae5afd4071cf64b08723` then #107 at
`86f2aca30fa245eafa37b60ecf9dba86116e62c2` over the baseline in a disposable copy.
The catalogue retained all 32 names. The combined fingerprint was
`28b9864de251b0a221c9216eab7608c6367f03602bdf8961aec5dde17308d734`.

| Changed tool | Input bytes, before → after | Output bytes, before → after | Codex bytes, before → after |
| --- | ---: | ---: | ---: |
| `get_context` | 153 → 271 | 10,517 → 11,976 | 334 → 505 |
| `get_tool_guide` | 141 → 357 | 388 → 438 | 240 → 402 |
| `publish_approved_set` | 3,418 → 3,604 | 2,097 → 2,246 | 3,287 → 3,519 |
| `govern_project` | 9,921 → 10,107 | 1,028 → 1,296 | 525 → 685 |

The raw schema total grew 2,632 bytes to 199,048, and Codex declarations grew
725 bytes to 59,033. With matched build labels, the complete compact result
stayed at 20,809 bytes and full context grew from 81,001 to 81,060 bytes. The
publication summary measured 1,318 structured bytes and 3,669 complete result
bytes. It advertised optional string `guide_ack`, the `plan` and `write` choices,
and the exact publication guide call. The scripted Codex call returned the
same summary as direct SDK discovery.

Use the original capture as `baseline-report.json`, with the same version
label for both runs. Against the combined candidate, run:

```bash
python -m scripts.p5.schema_baseline --codex --version candidate \
  --expect-guide-ack --previous-codex-report baseline-report.json \
  --summary-arguments '{"detail":"summary","tool_name":"publish_approved_set"}' > candidate-report.json
```

The previous-report probe uses actual captured declarations with a strict
unknown-field client rule. The cached declaration accepts the old arguments and
rejects the token field. The refreshed declaration accepts both the old arguments
and their exact retry with the added token. This simulates the stale client;
Codex and ChatGPT connector cache invalidation were not exercised. The #107 SDK
tests separately verified `GUIDE_ACKNOWLEDGMENT_REQUIRED`, zero fixture mutations
before valid approval and acknowledgment, unchanged reviewed arguments and
plan pins, independent receipt hashing, and exact replay through a fresh
connection. The #110 tests separately verified summary fields and guide links.

Baseline verification ran 324 tests with one skip, plus the focused schema test
on Python 3.11 and 3.14. Combined verification ran the schema test with a
candidate-only repin, four guide tests and five summary tests. Ruff and Git
whitespace checks passed. The committed pin remains the initial review
baseline. At integration, take the `baseline` object from the candidate report
and rerun the schema test against the actual integration tree. The combined
full suite and #109 paired race were not run here.

## Independent audit against mcp-builder

- **Discoverability and context.** Compact discovery lists the advertised tools, names the first guide call and gives exact guide selectors. Full context retains grants, policy and the `guides[selector].call` alias. The focused TCP test reopens the publication guide and matches the advertised fingerprint against SDK discovery. The catalogue still sends all schemas on initialization of a fresh client. Compact context saves about 74% of the complete result payload relative to full, and the 20,871-byte compact result still carries repeated text fallback. #110 should measure its opt-in summaries on this same binding and confirm full discovery and inventory parity. Historical live P1–P3 observations in the merged plan established reference sharing and compact/full behavior on the deployed binding at that time. The present measurement uses a different disposable binding.
- **Annotation coverage.** `tools/list` explicitly annotates 13 tools, including eight with `readOnlyHint: true`, four with `readOnlyHint: false`, `destructiveHint: false`, and `idempotentHint: true`, and `govern_project` with explicit destructive and idempotent hints. Nineteen advertise no annotations, including `publish_approved_set`, `protected_edit`, and `align_reference`. Sparse hints leave clients to apply protocol defaults even where the repository has stronger per-operation evidence. The unit of review should be the whole tool, including write modes and external backend calls. Retryable pinned publication and apply paths do not establish whole-tool idempotency. Client approval hints cannot stand in for server-side owner approval.
- **Schemas and actual rendering.** Draft 2020-12 and local references pass across the SDK inventory, including discriminator mapping references. The SDK test exercises required fields, publication and governance execution modes, numeric geometry, fractional landmarks and historical numeric strings accepted by runtime. Codex preserved the tool inventory, publication's required fields and execution enum, and inspection's numeric arrays. It dropped inspection's `maxItems` and removed nested contracts in `build_edit_mask.compact_recipe`, `record_edit.provenance` and `govern_project.operation`. Smaller declarations can therefore carry less validation information. Compare the actual rendered request with `tools/list` and use full guides for nested arguments. The historical SDK/app-server equivalence is documented in the [deduplication handoff](mcp-schema-deduplication.md).
- **Actionable failures.** A crop with `preview: false` returns structured `invalid_region` and tells the caller to enable preview. The focused SDK test reissues that same inspection with preview enabled and verifies the sample. Existing `test_tool_errors.py` checks actionable stale preview, duplicate landmarks, invalid submission UUID and unexpected-error redaction. Its expected responses are text-only, so callers cannot assume that every error has a machine-callable recovery. P5 observed protected apply attempts carrying preview-only fields without their required request ID. Use the reviewed apply arguments or the recovery tool's exact `next_call`; retain separate preview delivery options. The finding and outcome are reproduced in the [P5 continuation](../../scripts/p5/integrated-continuation.md).
- **Approval and recovery coverage.** Existing tests cover preview reconnection after sealing (`test_recoverable_preview.py`), protected apply interruption and lost response (`test_workflow_resume.py`), publication's exact write replay and journal failure windows (`test_publish_approved_set.py`), governance receipt retry (`test_project_governance.py`) and fresh-client synthetic owner approval, publication and readback (`test_validation_server.py`). P5 also recorded exact publication replay and reopened protected review receipts on `9068c92`. Preserve the exact pinned reviewed plan and owner decision during reconnect or recovery. #107 adds an independent guide acknowledgment to the reviewed operation. #109 owns the coordinated two-session race and fresh recovery against the integrated gate. This audit does not establish that the gate or paired race is complete.

Protocol reference for tools, validation and result handling. [MCP tools specification](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)

## Independent ChatGPT acceptance checklist

1. Have the operator provide an authorized, disposable HTTPS Streamable HTTP fixture reachable by the ChatGPT client. Seed the 4 × 4 red `source.png` used by the local harness. Record the build, ChatGPT client surface, connector refresh time, fixture binding and expected direct SDK fingerprint. Use a fresh conversation and connector binding without the Character skill or prior transcript.
2. Run `get_context({})`, then `get_context({"detail":"full"})`. Compare the inventory, schema fingerprint, enabled operations, guide call and full-mode alias with the direct SDK result for that exact binding. Export whatever declaration view the client actually exposes, including required fields, mode enums, array shapes and nested union availability. Record inaccessible declaration details as unobserved, even if a call succeeded.
3. Call `inspect_file` with the exact `root`, `path`, `pixels` and `crop` in the harness. Expect the same native sample and crop and record whether a PNG reaches the UI. Try a three-value crop, then retry with four values. Record whether the client or server rejects the invalid request. On the synthetic job only, call `align_reference` with the fractional landmarks in the regression test and confirm the translation matrix and equality with the legacy runtime variant when the client can send it.
4. For #107, retain the baseline connector declaration until the candidate is available. Preserve exact reviewed fixture write arguments and evidence pins. Try the newly advertised optional `guide_ack` against the stale declaration, then refresh or reconnect and compare the schema. Exercise the missing-ack blocker, call its returned guide selector and challenge, then retry with the token as the only addition. Record where a stale request was blocked and whether it reached the server. Compare receipt and plan pins on an exact retry. Run the disabled-policy control with the original call shape.
5. For #110, use the candidate's documented summary selector and compare its result bytes, available guide calls and underlying required fields to SDK discovery. Repeat discovery without summaries in an independent conversation. Record tool choices, failures and calls separately from payload measurements.

This checklist was prepared without a disposable ChatGPT connection. ChatGPT rendering, model-generated argument selection, production, GPU execution and other client transports were not exercised in this baseline capture.

## Integrated schema pins

A fresh capture against the integrated guide and summary worktree measured
199,048 canonical schema bytes with MCP SDK 2.3.0. Only `get_context`,
`get_tool_guide`, `govern_project`, and `publish_approved_set` changed
from the baseline above. The Codex response-capture run passed the exact
acknowledgment fields and the summary request.

The deployment's SEP-2640 SDK (`2.3.1.dev20+77001c96`) uses a different
schema representation. Its integrated inventory measured 165,792 bytes and
passed the same raw SDK and rendered Codex contract probes. The suite selects
the corresponding exact fixture by SDK version. These are measurements from
disposable loopback servers. The independent ChatGPT checklist remains the
procedure for that client.

After the canonical Daisy rollout in PR #119, schema comparisons found three
expected differences from the earlier integrated baseline. Registry discovery
adds a scope to `discover_artifacts`, `inspect_file` accepts pinned JSON
paging, and `govern_project` accepts the new receipt pin for manifest-backed
registry transitions. The combined totals are 199,653 bytes on MCP SDK 2.3.0
and 166,279 bytes on the SEP-2640 build. The fresh Codex probes ran on both
profiles with the same guide acknowledgment and summary checks.

Scoped documentation adds reviewed Markdown operations to `govern_project`
and pinned Markdown paging to `inspect_file`. Both profile baselines include
these expected schema changes. The new totals are 202,274 bytes on
SDK 2.3.0 and 168,551 on SEP-2640. The Codex probes passed on both.
