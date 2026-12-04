# Character MCP contract and onboarding audit

[Issue #137](https://github.com/penica/character_mcp/issues/137)

The canonical production HTTPS endpoint was inspected with a fresh Streamable
HTTP MCP session. Production build `a0034be447771bb0593210085fa90e799d585bea`
reported contract 1.0 and the `daisy / master-body` binding. The production
calls were read-only.

## Raw protocol and discovery

The server returned one `tools/list` page with 35 tools and no continuation
cursor. Tool names matched compact and full `get_context`. The independently
computed fingerprint is
`5d124c4fd597b81cd92d19fc913413b2758b132a2b10055112c5fac99606b7d6`.
The computation sorted tools by name, selected name and input/output schemas,
used JSON null for absent output schemas, recursively sorted object keys,
preserved array order and hashed compact UTF-8 bytes.

The [raw tool page](mcp-contract-audit-evidence/raw-tools.json) preserves
descriptions, input schemas, output schemas where registered, and annotations
where present. Thirty-three tools have an output schema. Fifteen advertise
annotations. Twenty-eight input schemas use local `$defs`. All local schema
references resolved. The two schemas without registered output contracts
are `compare_native_views` and `build_review_card`. Several operations
with conditional runtime requirements expose a single top-level schema.
Their operation-specific prerequisites still require runtime validation and
guidance.

All [35 tool guide selectors](mcp-contract-audit-evidence/guides.json)
returned guide Markdown on the live binding. Compact context advertised
`guide_calls` and no `guides` alias. Full context advertised both.
The onboarding call was
`get_tool_guide({"tool_name":"character-protected-edit"})`.
`comfy_generate`'s [live summary](mcp-contract-audit-evidence/summary.json)
matched the optional workflow enum from the raw schema.

The separate public validation bootstrap admitted a fresh disposable run and
returned a distinct run endpoint. The fixture identity matched the allocation.
Its reported build was `d4e37e712079a9da50f6cc5536ccc52f128aac59` and its tool
inventory contained 21 tools. Its run URL, ephemeral IDs and private receipts
are intentionally omitted here.

## Fresh-agent routing

Ten clean Codex sessions ran five prompts with and without the preloaded
workflow guide. All sessions could still fetch server-side guides. The
[tool call traces](mcp-contract-audit-evidence/fresh-agent-calls.json) retain
arguments, selected response pins and stopping points. The first call was
context discovery in every arm. Five of five preloaded sessions used compact
context first, compared with one of five without a preloaded guide.

| Prompt | Observed outcome |
| --- | --- |
| Aligned donor | Both arms staged the pinned sources, prepared the donor, recovered the exact preview and stopped before apply. RGB changes stayed inside effective permission, and alpha and exclusions were preserved. |
| Regional reference inpaint | The original two sessions hit a missing synthetic dependency route. Both clean reruns with that fixture corrected reached the 80 × 64 native preview after submit, status and restore. Both stopped at `awaiting_review` with 254 RGB changes and zero outside-permission, exclusion or alpha changes. |
| Published release integrity | Both selected `validate_project` with `persist: false`, reopened manifest/member pins, and completed read-only. The overview intentionally contains seven panels for the eight-view set. |
| Interrupted preview recovery | Both restored the pinned preview with the original request ID and stopped before apply. The test simulated a missing response by handing off a pre-existing preview. |
| Publication preflight | Both sealed the reviewed selection, reopened the pinned overview, showed the exact publication intent and stopped before recording approval. |

## Scripted hosted acceptance

Candidate preparation and staging, exact retries, pinned readback, artifact
packets, alignment, mask creation, one protected RGBA preview, independent
RGB replay, and the second fixture layout passed. The [selected receipts](mcp-contract-audit-evidence/disposable-receipts.json)
redact the transient endpoint and run identifier. The visible review changed
one RGB pixel and zero pixels outside permission, in exclusions, or in alpha.

The guide requires an explicit owner decision before applying that exact
preview. Later dependent edit and supersession stages were held at that
boundary. The separate first-publication branch sealed and its exact retry
verified successfully. Its public validation build requires `owner_approval`
even for read-only `publish_approved_set` planning, so it could not produce the
digest for an owner decision. The canonical production schema makes that field
optional for planning. Resolving this hosted validation version mismatch
requires updating the separate validation profile and rerunning that branch.
No live generation or production publication was performed for this audit.
