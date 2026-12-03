# Guide acknowledgment and MCP client contracts

## Scope and priorities

Implement a discoverable guide acknowledgment for high-consequence writes, prove that concurrent callers cannot execute one approved operation twice, and make the tool surface easier to inspect from a fresh client. All development and acceptance writes use disposable roots. Existing production bindings, artwork, approval requirements, transport configuration and enabled tool behavior are the compatibility baseline. Production activation of a strict policy requires separate approval.

| Priority | Task | Dependency | Suggested ownership |
| --- | --- | --- | --- |
| P1 | Pilot strict guide acknowledgment on publication and governance writes [#107](https://github.com/penica/character_mcp/issues/107) | None | Guide issuance, configuration, gate and fixture integration |
| P1 | Race identical approved writes and verify recovery [#109](https://github.com/penica/character_mcp/issues/109) | None for baseline tests. Rerun against the integrated guide gate before release. | Disposable lifecycle and governance concurrency harness |
| P2 | Add compact, schema-derived tool summaries [#110](https://github.com/penica/character_mcp/issues/110) | None | Discovery and client payload measurement |
| P2 | Baseline advertised schema sizes and exercise actual client declarations [#108](https://github.com/penica/character_mcp/issues/108) | None for baseline. Use the guide gate and summaries as integration cases. | Schema measurement and Codex/ChatGPT acceptance |

The four lanes may start independently. Give each a topic worktree. Keep shared discovery edits disjoint where practical. The guide lane owns policy discovery and guide issuance. The summary lane owns its renderer and focused tests. Reconcile discovery together before merging. Land baseline concurrency and schema tests early where ready, then replay them against the final gate and summary branches. Treat deferred tool catalogs and blanket enforcement on all writes as follow-up decisions informed by measured client traces.

## Cross-cutting baseline review

Before changing the contracts, audit current tool annotations, client-visible schemas, discovery cost, error handoffs, and existing approval and recovery flows against the `mcp-builder` guidance. Record the observed build, transport, tool or field, expected behavior, actual result and reproduction for each finding. Keep the report portable so workers can use it without the skill installed.

The production P1–P3 checks provide starting evidence. Raw Streamable HTTP schemas contain shared references, and a no-argument context call is compact. Explicit full detail retains the compatibility alias. Carry the remaining tester-rendered schema comparison into #108 and the fresh disposable protected edit and publication recovery check into #109. Share findings with #107 before finalizing the acknowledgment contract.

## Source patterns and decisions

- [Home Assistant strict gate](https://github.com/homeassistant-ai/ha-mcp/blob/71724f2281c5d6daa5fc9f7b664e60077af4cae5/src/ha_mcp/strict_bps.py) maps guarded tools to specific guides, advertises the acknowledgment parameter, and keeps it out of semantic argument hashes. Character MCP should use guide- and operation-scoped receipts and block a new guarded write if configured guide issuance is unavailable.
- [Approval queue](https://github.com/homeassistant-ai/ha-mcp/blob/71724f2281c5d6daa5fc9f7b664e60077af4cae5/src/ha_mcp/policy/approval_queue.py) separates one owner decision from exclusive execution. Reuse Character MCP's persistent decisions, locks, journals and receipts for that invariant.
- [Compact summaries](https://github.com/homeassistant-ai/ha-mcp/blob/71724f2281c5d6daa5fc9f7b664e60077af4cae5/src/ha_mcp/transforms/compact_params.py) derive the summary from the registered schema. [Catalog modes](https://github.com/homeassistant-ai/ha-mcp/blob/71724f2281c5d6daa5fc9f7b664e60077af4cae5/src/ha_mcp/tool_catalog.py) show why changing the advertised inventory mid-session can break cached clients.
- [Schema baseline inspiration](https://github.com/homeassistant-ai/ha-mcp/blob/71724f2281c5d6daa5fc9f7b664e60077af4cae5/tests/src/unit/test_module_size_ratchet.py) allows targeted CI enforcement without an unrelated cleanup. Character MCP should measure schemas rather than module line counts for this task.

## P1 · Strict guide acknowledgment

### Existing entry points

Use `get_tool_guide` and `get_context` in `discovery.py`, binding configuration in `project_config.py`, and the existing write boundaries in `publish_approved_set.py` and `project_governance.py`. Trace any alternate authorized public route into the same mutation before adding the gate. Preserve publication intent, review and owner-decision validation. Keep read-only plans callable, including plans that identify the exact expected write digest. Test protected apply in a separate later expansion if warranted.

### Proposed contract

Add an operator-configured allowlist of guarded operations and canonical guide selectors, disabled by default. Advertise the effective operation map in full context. Include the optional `guide_ack` string in the real schemas of the supported tools so clients can submit it. Validate it for guarded writes before the first mutation, including intent or journal creation. Keep the token out of canonical plan hashes and persisted request or approval evidence. Keep existing `write_arguments` reusable verbatim by adding the token separately at the call site.

The guide call should accept an optional acknowledgment challenge from the blocker and return the normal guide content plus a structured receipt. The challenge carries or identifies the bound project, job, operation, guide and exact write identity. Derive the latter from the actual reviewed write digest and canonical operation scope. Audit governance operation variants and publication decision references before choosing the existing digest fields. Issue only for allowlisted selectors and the current binding. Validate at least the guide-content digest, operation, project, job, reviewed write identity, policy version and expiry. Use an authenticated, opaque server-issued value with a bounded lifetime and document signing-key lifetime across restart. A controlled restart can require a new guide read for uncommitted operations. Token refresh must preserve the existing approval and reviewed plan. Validate type and bound input size before decoding. Use a central helper shared by the two write entry points without switching SDKs.

Use an explicit read-only receipt/recovery path, or a retry branch that proves the write already committed, before enforcing a fresh acknowledgment on that completed write. An unauthenticated or incomplete transaction must never be treated as a completed retry. Preserve all existing binding, approval, destination, input-hash and concurrency checks.

### Example client exchange

These JSON objects illustrate proposed fields. Values in braces are copied from the preceding response, and fixture plans and approval records supply the underlying call arguments.

1. Obtain the plan with the existing read-only tool and save its `write_arguments`.
2. Call the write with those arguments. In strict mode the expected initial result is:

```json
{
  "status": "blocked",
  "code": "GUIDE_ACKNOWLEDGMENT_REQUIRED",
  "message": "Read the publication guide and attach its acknowledgment to this reviewed write.",
  "next_call": {
    "name": "get_tool_guide",
    "arguments": {
      "tool_name": "publish_approved_set",
      "acknowledgment_challenge": "{challenge from server}"
    }
  },
  "retry_field": "guide_ack"
}
```

3. Execute `next_call`. Read the returned guide and save `structuredContent.guide_ack`. Repeat the original write, adding `guide_ack` at the top level. Do not edit the reviewed write arguments or ask the owner to approve again.
4. For an expired or stale acknowledgment, consume the new `next_call`. When the client rejects an advertised field locally, reconnect or refresh tools, compare the effective schema, and retry using the original reviewed plan.
5. For a lost response, recover the original transaction and verify the receipt. An identical completed retry returns the saved result even after guide expiry because it makes no additional write.

### Acceptance

Cover missing, malformed, expired and wrong-guide receipts, changed plan, changed guide, cross-project and cross-job reuse, disabled strict policy, and unavailable configured guide. Check zero changes to manifests, records and transaction directories on blocked new writes. Check that a valid guide receipt still leaves missing or mismatched owner approval blocked. Compare plan, approval, transaction and receipt hashes before and after acknowledgment refresh. Test fresh clients on the disposable MCP endpoint. Report rendered ChatGPT and Codex schema results separately from SDK tests. Do not claim that fetching a receipt verifies comprehension.

## P1 · Approval concurrency and recovery

Use the disposable lifecycle project in `lifecycle_validation_fixture.py`, the existing Streamable HTTP and validation service tests, and `scripts/run-disposable-lifecycle-acceptance.sh`. Start two independent MCP sessions against the same disposable binding. Seal and approve one exact synthetic intent under fixture consent. Obtain one write argument object, then release both clients concurrently. Verify one manifest switch, one archive, one decision record, one receipt and an independently matching active release. Accept a documented transient busy/in-progress result from the losing request only if the exact retry recovers the same receipt. Capture post-state from a fresh MCP session and independently inspect persisted state in the harness.

Repeat for a publication-backed governance write. Race conflicting destinations or changed inputs and prove the rejected request preserved all verified prior state. Exercise lost response, server restart during an unfinished transaction and identical post-commit retry through existing fault hooks or a test-only harness. Use a deterministic barrier for race coverage. When testing the strict gate, one authorized write must not permit an independent changed write, and two valid acknowledgments for the same operation must still converge on one commit. If an actual gap exists, isolate the narrow recovery repair and preserve historical receipts. Avoid a new in-memory approval queue.

## P2 · Compact tool summaries

Keep the normal `tools/list` catalogue and current compact default. Add an opt-in compact summary path to existing discovery, such as a filterable `get_context` detail or a single-guide summary option. Choose one after inspecting current client consumption. Derive the short description, argument names, required markers, simple types and supported modes from the registered schemas. Omit nested expansion from summaries, but provide an exact callable link to the full guide and retain the original schema. Treat unresolved complex unions as a link to the full contract, not as permission to guess fields.

Illustrative summary row:

```json
{
  "tool_name": "publish_approved_set",
  "summary": "Plan or publish an explicitly approved set.",
  "modes": ["plan", "write"],
  "guide_call": {"name": "get_tool_guide", "arguments": {"tool_name": "publish_approved_set"}}
}
```

Measure encoded response bytes and rendered context on identical bindings before and after. Compare fresh-client discovery tasks using and omitting the summaries. Verify every summary and guide reference against actual registered tools. Add no wrapper dispatch or alternate catalog unless a later trace shows that it is needed.

## P2 · Client schema regression baseline

Reuse canonical JSON, `tool_schema_sha256` in `discovery_policies.py`, the schema lessons recorded in `docs/handoffs/mcp-schema-deduplication.md` and the paired client harness in `scripts/p5/`. Record a representative full disposable catalogue and its raw per-tool and total schema bytes, including compact summaries when available. Resolve local references in the SDK validation harness. Observe actual Codex declarations and run equivalent public requests against ChatGPT when a disposable connection is available. Label deployment/client checks independently from local tests.

Pin required fields, mode constraints, numeric point and box arrays, fractional landmarks, `$ref` resolution, and the optional acknowledgment field. Cover a stale-schema client with a documented reconnect and exact retry. Preserve older compatible inputs. Make legitimate additions update a reviewed baseline in the same PR, with a reason and before/after numbers. Keep the byte check focused on schema representation. Do not introduce a blanket limit that delays necessary functionality.

## Worker handoff and release gate

Each handoff should include the branch and exact head, affected client contracts, commands and results, expected negative blocker codes, fixture plan/receipt pins, and any unverified behaviors. Run Ruff, relevant focused tests, the full suite, and Git whitespace checks. Run disposable MCP acceptance with a fresh client and record reachability of the guide, end-to-end guarded writes, retries, concurrent outcomes and baseline measurements. Preserve existing plan/write and owner decision flows and supported transports. Keep secrets and private endpoints out of GitHub. Verify the default-disabled configuration on a production-style fixture. Final approval covers the exact accepted build and policy before any production activation.
