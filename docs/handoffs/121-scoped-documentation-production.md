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
- Production artwork and owner-created documents were untouched. Independent
  coordinator verification of the deployed documentation grants is pending.
- The operator can remove the scoped-document service override and restart
  Character MCP with the preserved canonical build `4017daaa`. Confirm the
  same HTTPS endpoint and the original `daisy / master-body` binding.
  Preserve the job store, project files and ComfyUI service.
