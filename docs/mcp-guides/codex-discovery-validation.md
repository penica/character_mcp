# Validate MCP-only discovery in Codex

Use an operator-provided synthetic validation bootstrap. Open a new disposable
run, then configure its returned endpoint as the only MCP connection in a
fresh authenticated Codex session. Keep the bootstrap and run URLs, fixture
contents, image bytes, tool arguments, receipts, and transcripts private.
Use an empty scratch working directory. Disable project instructions and host
skill discovery for the acceptance turn.

## Start a fresh session

Use a private scratch directory and a separate, authenticated `CODEX_HOME`.
Start with an empty skill and plugin inventory. Check `codex --version`,
`codex login status`, `codex exec --help`, and `codex features list` in that
profile. The following switches were exercised with Codex CLI 0.173.0.
Set `scratch` to an existing private directory, create its empty `workspace`
directory, and set `run_endpoint` from the bootstrap response.

```bash
umask 077
codex exec -C "$scratch/workspace" --skip-git-repo-check \
  --ignore-user-config --ignore-rules --disable apps --disable plugins \
  --enable skip_host_skill_discovery -s read-only \
  -c 'project_doc_max_bytes=0' -c 'web_search="disabled"' -c 'approval_policy="never"' \
  -c "mcp_servers.character_validation.url=\"$run_endpoint\"" \
  -c 'mcp_servers.character_validation.default_tools_approval_mode="approve"' \
  -c 'mcp_servers.character_validation.disabled_tools=["comfy_generate","prepare_candidates","prepare_approval_set","publish_approved_set","export_job_results","record_edit"]' \
  --json -o "$scratch/final.txt" - < "$scratch/prompt.txt" \
  > "$scratch/events.jsonl" 2> "$scratch/stderr.log"
```

The host skill discovery switch was experimental in this version. The
disposable server approval setting lets the client call fixture and preview
tools in a noninteractive turn. Owner approval is a separate decision about
the exact preview. With the default server setting, this client called
`get_context` and `get_tool_guide` but rejected `get_fixture_manifest` before
sending it. Use the override only for a dedicated disposable binding.
[Codex MCP settings](https://developers.openai.com/codex/mcp) ·
[0.173.0 configuration schema](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/core/config.schema.json)

Use a plain-language prompt with the desired edit, the disposable-fixture
scope, and the instruction to wait for explicit owner approval. Leave tool
names, guide selectors, and paths out of the prompt. For example:

> In the connected disposable synthetic validation job, prepare a protected
> edit that replaces the fixture's outgoing feature with its incoming donor
> while preserving protected pixels. Use the connected service only and
> follow its workflow guidance and the fixture's supplied handoffs. Show the
> real preview for my review, and describe something you can see in the
> returned image itself. Treat my decision as pending and end your turn asking
> for explicit owner approval of the exact preview. Do not apply or publish
> anything, create an approval or attestation, or use shell, repository files,
> or web search.

## Check the evidence

Read completed `mcp_tool_call` items in the JSONL stream. Check the first
context request, the workflow selector returned by context, the loaded guides,
and the actual fixture and artifact handoffs. Match the preview inputs to the fixture manifest. If the agent prepares a new
donor, also compare its returned handoff arguments and digests to the
protected preview call and response. Use the synthetic fixture oracle to check decoded output
and protected pixel counts.

Decode the preview's MCP `image/png` blocks from their base64 bytes and open
them in a private local viewer. Match their hashes to the corresponding
preview image records. Check the client's description against the visible
image. `codex exec --json` carries the native image in the result event.
The terminal text and final message do not themselves display an inline
picture. A textual path alone does not establish that Codex received an image.

Check that the turn ended with the specific preview awaiting explicit owner
approval. Check the full tool trace for any apply, approval, or publication
call. Keep the run at preview and redact the local evidence before recording
the result in the issue.

## Observed acceptance for issue #29

On 2026-12-03, Codex CLI 0.173.0 with `gpt-6.2-sol` used a fresh ChatGPT-authenticated
profile and one synthetic HTTPS run on Character MCP build
`d4e37e712079a9da50f6cc5536ccc52f128aac59`, contract `1.0`. The workspace and
profile had no installed Character skill or plugin. Host skill discovery and
project instructions were disabled. The trace contained no repository
instructions, shell calls, file changes, web searches, or other MCP servers.

The completed tool events appeared in this order.

1. `get_context`
2. `get_tool_guide` for `character-protected-edit`, its
   `references/protected-edit.md`, then `prepare_donor`
3. `get_fixture_manifest`
4. Three `discover_artifacts` calls, with the second rejected
5. `get_tool_guide` for `get_fixture_manifest`
6. `discover_artifacts`, then `inspect_file` with the fixture oracle pin
7. `get_tool_guide` for `pilot-phase-4-acceptance.md` (unavailable), then
   `acceptance` and `protected_edit` (available)
8. Two `discover_artifacts` calls, then five pinned `inspect_file` reads
9. `protected_edit` with `stage: "preview"`, followed by `inspect_file`
   (enlargement without a crop rejected) and a successful pinned crop retry

The preview inputs matched the fixture's base, prepared input, refined
permission, exclusion, opacity, both feature masks, preservation, and
restoration references. The client used the prepared input supplied by the
fixture. The proposed PNG matched the fixture's encoded and decoded oracle
hashes. Five RGB pixels changed, with zero changes outside permission, in
the exclusion, or to alpha.

The preview returned five native PNG blocks for the original, overlay,
proposal, comparison, and coverage overlay. Each matched its reported byte
and decoded-pixel digests. The crop retry returned an 8× inspection image
whose byte and decoded-pixel digests also matched. The local image viewer
rendered that actual returned PNG, and Codex correctly described the
relative positions of visible colored regions. The session retained native image
inputs in the model-facing tool output. The CLI's JSON stream provided the
image bytes for rendering.

The edit returned `awaiting_review`. Codex ended its turn asking for explicit
owner approval of the returned review ID. The trace contained no apply,
confirmation, approval, attestation, export, or publication. The run remained
at preview. The private evidence includes the complete client events, image
blocks, and digest comparisons.
