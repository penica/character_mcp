# Interactive owner review evaluation

2026-12-03 · [Issue #31](https://github.com/penica/character_mcp/issues/31)

Defer the prototype. Codex Desktop and ChatGPT can render MCP App UI, but
Character MCP has yet to confirm rendering on an intended reviewer's host.
The CLI evidence establishes a working fallback and extra work to inspect a
detail. It does not establish that an owner needs an interactive component
to make a review decision.

## Target client

The discovery prerequisite is met at the level recorded for #30. Codex CLI
0.173.0 installed and upgraded the base plugin from a disposable Git source,
loaded the namespaced skill, and called only `get_context` on production from
the authorized network. The coordinator separately verified installation and the upgrade command from the GitHub marketplace.
[Git marketplace acceptance](../mcp-guides/codex-git-marketplace.md#issue-30-acceptance)

| Surface | Capability and evidence |
| --- | --- |
| Codex CLI 0.173.0 | The signed-in #29 client received native PNG bytes in JSON events and stopped at the exact review ID. The returned crop was opened in a local viewer. The terminal transcript did not display an inline image or widget. In this evaluation, `codex --version` confirmed 0.173.0 and the read-only `codex features list` showed `apps` stable and enabled, with `enable_mcp_apps` under development and disabled. A feature listing or resource URI cannot establish rendering. [Client evidence](../mcp-guides/codex-discovery-validation.md#observed-acceptance-for-issue-29) |
| Codex Desktop / Codex in ChatGPT Desktop | The OpenAI UI guide documents widget origins for directly configured servers. A report observed an MCP widget rendering in Desktop 26.715.61943 on macOS, with a sizing problem. An earlier inline-rendering failure was reported fixed in 26.616.51431. Desktop is the candidate for the existing Codex workflow. The reports establish rendering on those configurations. The #29 and #30 runs did not exercise the desktop renderer, and this evaluation did not run Character MCP in Desktop. [OpenAI widget origins](https://developers.openai.com/plugins/build/chatgpt-ui#widget-origins) · [Observed Desktop widget](https://github.com/openai/codex/issues/34531) · [Earlier renderer issue](https://github.com/openai/codex/issues/21019) |
| ChatGPT | OpenAI documents MCP App components running inside an iframe and the MCP Apps bridge. A public reproduction reports ChatGPT rendering an inline app over HTTPS. This is a viable host if it is the intended reviewer surface. Character MCP registration, network access, and rendering there remain unverified. [OpenAI quickstart](https://developers.openai.com/plugins/build/app-quickstart) · [Client reproduction](https://github.com/openai/codex/issues/21019) |

The MCP Apps standard associates `_meta.ui.resourceUri` on the tool
descriptor with a `ui://` HTML resource served as
`text/html;profile=mcp-app`. The host reads and renders that resource and
establishes the bridge. Codex app-server resource reads and tool-call UI
metadata support the transport. Renderer acceptance requires a visible
component in the reviewer's client. For a future capability check, use an
existing read-only example with synthetic data on an authorized disposable
host, record the client version and connection path, and observe the resource
read and a working control. [MCP Apps overview](https://modelcontextprotocol.io/extensions/apps/overview)
· [Codex 0.173.0 app-server protocol](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/app-server/README.md#mcp-app-ui)

## Review need

The strongest candidate is judging a thin feature at the permission boundary.
An owner may need to compare the original and exact proposed blend at the
same native pixel coordinates and toggle the permission or exclusion overlay
without changing the viewport. In #29, surface checks verified five native
PNG blocks and an 8× pinned crop. The CLI needed a separate crop request
after an enlargement request without crop bounds failed. The r02 acceptance
matrix also records an actual diagnostic case with three clipped strand
pixels. These cases identify a specific comparison task and inspection
friction. The evidence shows successful inspection with pinned crops and
static evidence, and records no owner decision blocked by that workflow.
[CLI preview trace](../mcp-guides/codex-discovery-validation.md#observed-acceptance-for-issue-29)
· [r02 evidence matrix](daisy-back-r02-acceptance-matrix.md)

Revisit the need gate when an owner can identify a review decision that was
blocked or materially slowed by static panels and pinned crops. An acceptance
case would reproduce that boundary with synthetic data, compare the current
review with a native-scale before/after slider and mask toggle, and check
whether the owner can make the same decision without reopening or requesting
another image. The end of the #29 run shows that the agent waited for the
owner. It supplies no owner verdict about the images or the workflow.

## Protected review

If both gates pass, retain native MCP image blocks and structured pins for
every client. Use the exact proposed pixels and pinned input evidence in
the component. Keep the existing `protected_edit` apply contract. The owner
must explicitly approve the exact returned `review_id` before the caller
attests with `confirmed: true` and the same reviewed inputs. The server
recomputes the proposal and checks the output after reopening it. A changed
reviewed input requires a fresh preview and owner decision. Widget interaction,
host tool permissions, and preview display confer no approval. Test stale or
mismatched review rejection using synthetic data and exercise the approval
path only with actual authorization. [Protected edit contract](../mcp-guides/protected_edit.md)

This evaluation used published client evidence, the repository's recorded
synthetic acceptance and read-only production connection evidence, and local
CLI version and feature inspection. It ran no new production calls and made
no changes to client settings, plugin packaging, server behavior, or approval.
