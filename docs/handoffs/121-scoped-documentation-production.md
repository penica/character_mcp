# Scoped Daisy documentation maintenance

Scoped maintenance is live on [the existing Character MCP connection](https://mcp.hp-z4.penic.net/character/mcp).
[PR #124](https://github.com/penica/character_mcp/pull/124) deployed as
`4e1e8f59fcd8770d0150863b8ae6a1397cc788e1`, contract `1.0`,
binding `daisy / master-body`. A coordinator with cached tool schemas should
refresh the existing connection. Keep the same endpoint.

## Access and integrity

The previous operations accepted only exact target and heading grants. Their
general Markdown path guard rejected documents under a release root, and
section bodies were limited to 8,192 characters. Existing operations retain
their contracts. The new scoped operations use exact, unique text anchors and
the existing hash-pinned governance transaction.

Production authorizes `DEVELOPMENT_PLAN.md` and `REVIEW.md` as direct children
of 23 workstream roots derived from the candidate directory grants. The
permanent template has its own exact grant. The existing checksum inventory
has exact entries for the hips development plan and regional template.
`AGENTS.md` updates need an operator-installed pair of owner-approved prior
and result hashes. No instruction edit pairs are active. Historical documents,
approved artwork, approval records and publication-backed operations retain
their separate controls. Use the existing typed decision log and publication
record operations for those actions.

Scoped operation fields support up to 65,536 Unicode characters each. A saved
document is limited to 1 MiB of UTF-8 bytes. Use pinned Markdown pages to read
large documents. Text anchors include any significant line endings, so the
selected replacement leaves unrelated bytes intact. Plan and review the exact
operation. For a scoped write, take the plan's `write_arguments` and add the
original unchanged `operation` object when it returns
`resubmit_operation: true`. Save the receipt and independently inspect the
output using `after_sha256`.

## Read-only coordinator verification

Call `get_context({"detail":"full"})` and
`get_tool_guide({"tool_name":"govern_project"})` on the existing endpoint.
These JSON objects are exact `govern_project` plan arguments for the two
owner-created files at the verified hashes. If a file changed afterward, use
its current hash and reopen the heading before requesting a fresh plan.

```json
{"project_id":"daisy","job_id":"master-body","execution":"plan","expected_before_sha256":"0db486676ba202c216abf3831266802af41d3fdc941b85dce540b88258cb5040","operation":{"kind":"append_markdown_text","target":"01_Character_Masters/Hips_Pelvis_and_Glutes/DEVELOPMENT_PLAN.md","anchor":"## 14. Resume point","content":"\n\nRead-only authorization check."}}
{"project_id":"daisy","job_id":"master-body","execution":"plan","expected_before_sha256":"062fdbd17fc6c353d7518939751166823d6c4a009d24c4f0b9ee06073dae3be4","operation":{"kind":"append_markdown_text","target":"06_Production_Rules/Templates/REGIONAL_MASTER_DEVELOPMENT_PLAN_TEMPLATE.md","anchor":"## 18. Resume instructions","content":"\n\nRead-only authorization check."}}
```

Check `status: "planned"` and the matching `before_sha256`. For this
verification, stop after planning. Reopen each `target` with `inspect_file`
using `root: "project"`, `preview: false`, and the same expected hash.

For creation and revision, use the [complete create, replace, append and
checksum examples](../mcp-guides/govern_project.md#scoped-working-markdown).
For an absent working plan, use `create_scoped_markdown`, the rendered content
and its exact UTF-8 `content_sha256`, with `expected_before_sha256: null`.
For a present plan, use `replace_markdown_text` with a unique anchor and the
replacement or `append_markdown_text` with the exact insertion anchor.
Replay the identical reviewed write if the transport drops.

## Evidence and rollback

- GitHub CI and disposable lifecycle acceptance passed on the deployed PR.
  The worker's isolated suite ran 329 tests with one SDK-specific skip.
- Disposable tests exercised exact before/after pins, stale and prohibited
  paths, interrupted receipt recovery, structured approvals and checksums.
  The integrated production-SDK test read back 65,536 four-byte characters in
  pinned pages. The eight-member regional first publication preserved the
  legacy regional source and companion.
- Production HTTPS returned successful plans at both pinned resume headings
  and independently reopened both original hashes. All 11 project registries,
  32 tools and nine workflows remained available. Master Body and wardrobe
  release validation passed. The regional release has no active manifest yet.
  Face validation still requires the historical review ZIP pin.
- Production artwork and owner-created documents were untouched during
  the deployment checks.
- The operator can remove the scoped-document service override and restart
  Character MCP with the preserved canonical build `4017daaa`. Confirm the
  same HTTPS endpoint and the original `daisy / master-body` binding.
  Preserve the job store, project files and ComfyUI service.

## Final engineering acceptance

On 2026-12-04 UTC, a fresh Streamable HTTP client initialized on
`https://mcp.hp-z4.penic.net/character/mcp` and independently verified build
`b92cfb87be075121ae825033287b515da80aefe3`, protocol `2025-03-26`, contract
`1.0`, binding `daisy / master-body / production`, 32 tools, 41 successful
guide calls and eight successful resource reads. The reported tool schema
SHA-256 was `431cec7d81d104d4a1769979488273f0667cdd1208d1a3f506c99bc7c022295a`.

The disposable mutation suite and the independent production readback
complete the engineering acceptance for #121. Full context showed 23 exact
workstream roots with direct-child grants for `DEVELOPMENT_PLAN.md` and
`REVIEW.md`, one separate exact template grant, and an empty
`markdown_instructions` map. Typed publication status remains separately granted.

### 01_Character_Masters/Hips_Pelvis_and_Glutes/DEVELOPMENT_PLAN.md

- Unique native anchor `## 14. Resume point` including its trailing LF.
- `append_markdown_text`, `execution: plan`, `status: planned`. Verified the 43-byte insertion at byte 8497 and independently computed the proposed digest.
- Before SHA-256 `0db486676ba202c216abf3831266802af41d3fdc941b85dce540b88258cb5040`.
- Proposed after SHA-256 `12bc30f13acd9f0eae1065e58b694cb00c3917e582f92b1f4eb05aedc80c5dcd`.
- Plan SHA-256 `d020c6e2ef129bcbea5e0880657a809309cddd6413815ba85d3d775e49d61701`.
- Fresh session reopened the full document with `expected_sha256` set to the before hash and returned identical Markdown and metadata.

### 06_Production_Rules/Templates/REGIONAL_MASTER_DEVELOPMENT_PLAN_TEMPLATE.md

- Unique native anchor `## 18. Resume instructions` including its trailing LF.
- `append_markdown_text`, `execution: plan`, `status: planned`. Verified the 43-byte insertion at byte 12321 and independently computed the proposed digest.
- Before SHA-256 `062fdbd17fc6c353d7518939751166823d6c4a009d24c4f0b9ee06073dae3be4`.
- Proposed after SHA-256 `a0bbd4eb75d05c3e645ef78ecd7aae0e897d5cd533a77611e74e472cd48c69d3`.
- Plan SHA-256 `9de333015d036487067dc35bfe38bc02927059aba210eb51ff8a7691e5a01ffe`.
- Fresh session reopened the full document with `expected_sha256` set to the before hash and returned identical Markdown and metadata.

### Feet and protected instructions

The Feet workstream used `create_scoped_markdown` for
`01_Character_Masters/Feet/DEVELOPMENT_PLAN.md`, with a null before hash.
The target returned `file_unavailable` before and after the
`planned` response. Plan SHA-256 `00f3c61e5523106c6cf728c18ebd20eb3faa7519f8c1e17dba152ef662b52d0f`, proposed
content SHA-256 `1ba66d70414d2a8039f8019dc7ea172a17f80eba812cab9d148f9b3762ad56fe`. This exercised the same scoped
Markdown grant class on an additional workstream. The exact granted non-hips
basenames probed returned no existing Markdown, so Feet exercised create.

For `01_Character_Masters/AGENTS.md`, both append and replacement plans
used its actual before hash and a native heading. Each returned
`status: blocked` with “Use an exact scoped Markdown grant for this target.”
The pinned readback matched SHA-256
`c39dd1d456d9d889886e548244373d6a5691418693d47b7e023052d5a6970771`.
This tests the current configuration with no operator instruction hash grant.
Operator-approved hash-pair behavior and typed publication-backed status writes
were outside this run.

The independent production run used plan-only governance calls. Production
checksum writes and owner decisions were outside the run, as was external
ChatGPT connector acceptance. Keep the existing endpoint as the single Daisy
production connection and preserve explicit owner approval for publication
and registry writes.

Local evidence is indexed by `/tmp/character-final-readback-dir`. Its
launcher handoff links the detailed report and raw MCP responses in
`/tmp/character-mcp-verification.PIsnyJ/`.
