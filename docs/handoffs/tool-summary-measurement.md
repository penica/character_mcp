# Scoped tool summary measurement

[Issue #110](https://github.com/penica/character_mcp/issues/110) adds `get_context({"detail":"summary","tool_name":"publish_approved_set"})`. The lookup uses the live MCP tool registration on the same connection. It returns one description, up to 24 top-level arguments with required arguments first, and a callable guide reference. It reports direct schema choice values and verifies tagged union branches before exposing their selector. Nested contracts, conditional inputs and grants are available through the existing guides, full context and `tools/list`.

## Disposable comparison

Baseline source was `1f41516db185d04f9f8aca56f8b3c599be86f5a7`. Both checkouts served the same synthetic `provision_lifecycle_fixture` job and project, the same version label and 29 registered tools, via separate loopback `server.py --port 0` runs. The client initialized protocol `2025-11-25` before listing tools and invoking discovery. The server used Python 3.14.4, MCP SDK 2.3.0 and Pydantic 2.14.4.

| Response | Baseline HTTP body | Candidate HTTP body | Candidate text |
| --- | ---: | ---: | ---: |
| `tools/list` | 182,264 B | 183,831 B | — |
| Compact context | 17,891 B | 17,891 B | 9,471 B |
| Full context | 54,989 B | 54,989 B | 30,636 B |
| Publication summary | — | 3,529 B | 1,868 B |
| Canvas geometry summary | — | 1,192 B | 561 B |
| Publication guide | 43,452 B | 43,452 B | 20,870 B |

HTTP sizes count the uncompressed response body, including JSON-RPC, SSE framing, structured content and text blocks. Text sizes count UTF-8 bytes within the first content block. Compact data and full data matched across builds after excluding the full context schema fingerprint. The publication guide matched exactly. Only the `get_context` registration changed in `tools/list`. Its request exposes the summary selector, and its response schema now describes both top-level result shapes.

Two fresh Codex CLI 0.173.0 app-server processes used disposable profiles and called the candidate over loopback. Each listed the inventory, obtained compact context, and opened the publication guide. The summary arm made an additional scoped call and identified `execution` as an optional argument with the schema choices `plan` and `write`. It followed the returned guide call and received the same guide as the compact arm. Codex returned 9,471 bytes of compact text and 1,868 bytes of publication summary text. For a known target, the scoped response is about 80% smaller than compact discovery. Adding it after compact discovery costs one extra tool response. Direct app-server RPC verifies client transport and text availability. Model inference, ChatGPT rendering, and an integrated #107 run remain untested.

## Integration

The summary renderer and its tests are isolated. In `discovery.py`, retain the additive `get_context` signature and the early summary branch when integrating #107's policy projection and guide issuance. The summary's guide call is the regular read and contains no acknowledgment challenge. Rerun the schema fingerprint baseline for #108 and verify the resulting optional `guide_ack` fields against the registered guarded tools.

The schema-projection approach follows the [merged handoff](guide-acknowledgment-plan.md) and its [compact summary reference](https://github.com/homeassistant-ai/ha-mcp/blob/71724f2281c5d6daa5fc9f7b664e60077af4cae5/src/ha_mcp/transforms/compact_params.py).
