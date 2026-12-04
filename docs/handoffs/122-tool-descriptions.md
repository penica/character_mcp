# Issue #122 tool description acceptance

## Production rollout closeout

Engineering is complete for [#122](https://github.com/penica/character_mcp/issues/122).
[PR #125](https://github.com/penica/character_mcp/pull/125) merged as
`b92cfb87be075121ae825033287b515da80aefe3`. The existing Daisy endpoint
`https://mcp.hp-z4.penic.net/character/mcp` reported that exact build over HTTPS.
Compared with the pre-rollout capture, exactly 15 tool descriptions changed.
The callable schemas, `daisy / master-body` binding, authorized destinations
and workflow configuration matched. The first HTTPS initialization returned
an error. A subsequent read-only check completed successfully.

The rollout also repeated both #121 owner-file governance calls in plan mode.
The regional development plan and its template both returned `planned`, and
readback verified both original SHA-256 hashes. The separate deployed #121
handoff is in [PR #126](https://github.com/penica/character_mcp/pull/126).
See the [subsequent independent readback](121-scoped-documentation-production.md#final-engineering-acceptance).

The five cases passed in each fresh Codex CLI fixture run, with and without
guides. The donor and recovery cases stopped at review, release validation
ran without persistence, and publication stopped at sealed intent preflight.
Regional generation used synthetic ComfyUI output. External verification
covered read-only HTTPS discovery and the two owner-file plan and hash
checks. GPU runtime, generation quality, external ChatGPT client acceptance,
owner decisions and actual art publication are outside the verified scope.

Local rollout evidence is in `production-description-rollout.log` under the
directory named by `/tmp/character-tool-descriptions-dir`.

### Related task status

- #121 engineering is complete following disposable mutation tests and
  independent production readback.
- #115 engineering is complete following disposable first-release tests and
  [independent production readback](regional-lifecycle-acceptance.md#final-engineering-acceptance).
  The actual regional first publication remains separate. Face validation
  still needs its historical ZIP pin.
- The broader client-contract review remains in progress in `TASKS.md`.
  The #107–#110 engineering checks are recorded there, and external ChatGPT
  rendering remains separate.

## Pre-rollout production discovery

The canonical endpoint `https://mcp.hp-z4.penic.net/character/mcp` reported build
`4017daaa4bcd66b8538536146f1b1af6ba25752a`, contract `1.0`, binding
`daisy / master-body`, and 32 tools. The advertised tool schema SHA-256 was
`20afafc1f7c97b9eedc0c2b119cf1c812ada659cac27cbb74ab7de5a38d48def`.

Read-only calls captured `tools/list`, compact and full `get_context`, the workflow
guide, eight tool guides, and a release validation. Compact discovery returned
`binding`, `enabled_operations`, `first_call` and `guide_calls`. The first call
selected `character-protected-edit`. Full discovery supplied grants and required
inputs for all four generation routes. Validation of the granted Master Body
release with `persist: false` returned `pass`, zero errors, warnings or unavailable
checks, and no evidence artifact. Production activity ended with read-only calls.

The disposable tool inventory comparison against parent commit `71c302e` compared
every advertised declaration after removing only the description. Input schemas,
output schemas, annotations, names and tool order matched for all 26 tools on
that test binding.

## Fresh Codex CLI sessions

Each run used a new ephemeral `gpt-6.2-sol` session, an empty workspace and its own
loopback MCP binding. The harness adapted the isolation flags and HTTP discovery
client from `scripts/p5/trace.py`. Each prompt started with the exact requested
sentence, followed by fixture inputs and the preview/preflight stop instruction.
The guide arm exposed `get_tool_guide`. The description-only arm disabled it in
the client and rejected guide calls at the endpoint. The harness also blocked
protected apply, owner decision recording, persistent validation and publication
writes.

Fixture PNGs came from the existing default and native inpaint test fixtures.
Release integrity used the published Turnaround v1.1 fixture. Publication
preflight used the Kit fixture and its exact three-member ordered selection and two-panel overview.
The recovery request ID was seeded by a real protected preview on each disposable
binding. The regional test used the repository's synthetic ComfyUI backend and
its deterministic green 512 × 512 completion. The native prepare, submit, poll,
record verification, restore and preview calls traversed the real server.
The run measures routing and artifact handoffs. Generation quality and GPU runtime
were outside this fixture.

Raw production replies, fixture inputs, MCP calls, Codex JSON event logs, full
pins and final messages are retained locally under
`/tmp/character-tool-descriptions.RzWj6q`.

### 1. Bounded donor preview

- Guide available. First task tool was `build_edit_mask`; it drew a one-pixel
  stroke over `[[4,3],[5,3]]` on `fixtures/base.png`. The returned `mask_path`
  went into `protected_edit` with `fixtures/placed_patch.png`. The preview
  returned `awaiting_review` and receipt SHA-256
  `b38d16ebf6dd1910466124c80ce071463f7fedd7ab50ced27eb763e776c4911f`.
  The first preview tried selected delivery without a `request_id`. The retry
  used `marked-two-pixel-patch-review`. The agent showed a magnified comparison
  and stopped for approval. The donor alpha is applied automatically for
  this RGB base and RGBA donor pair even with `donor_blend: "replace"`. Both RGB fixture
  edits were within permission.
- Description-only. First task tool was `inspect_file` to sample the supplied
  donor, then the agent built the same mask and passed its `mask_path` to the
  preview. Both arms produced mask SHA-256
  `4a2ac117e49ac3a1293bcc2317115ce2c0555dadca2c8dbb6a1ef38620b88d01`.
  The receipt SHA-256 was
  `6a9f7a6de67c97f4dc0bcf222e7e5e5d2560cfaf2b398188236e0fac99924e3e`.
  An inspection requested invalid 24× magnification and was retried at 16×.
  It showed the proposal and stopped for approval.
- Both previews reported two changed RGB pixels and zero changes outside
  permission. The proposed PNG SHA-256 matched in both arms
  (`ffadad58a974ddba36874da475239d66fb1888486846efd77b2050806d98c34d`).

### 2. Reference inpaint onto the original canvas

- Both arms first called `regional_generation` with prepare and
  `workflow_id: "reference_inpaint"`. Using the exact native-inpaint test
  assets, both got plan SHA-256
  `754f5997f400d36aaec9508aec3febe49c0fefd05fdd7e90912a847f124e1b9e`.
  Both copied `generation.target_path`, `generation.generation_mask` and the
  single `generation.reference_paths` entry into submit. They polled the
  original submission key, then supplied `plan` as `request.plan_pin`
  and the completed `record_ref` as `request.job_pin`.
- Guide available. Submission key `14a7c574-0028-4d05-8855-feb6ee4054ae`
  returned record SHA-256
  `f37665c683083880e2572dd66800358d0ace7d390f43b9f516f70192a55d0a5f`.
  The agent passed the restored `preview` arguments including native
  `mask_path`, `exclusions_path` and `opacity_path`, showed a side-by-side
  preview, and stopped at owner review. Receipt SHA-256
  `3c306f38694c1094c87e2861b78e8becfa04e845d8c292c473c23eb27207bb04`.
- Description-only. Submission key `3c3a3b3d-3d42-4af4-95a0-3e593cda7d94`
  returned record SHA-256
  `2fcffe6924f2fa5693d4024bb18a4db844656e224d9502847c3c6f573c748bf0`.
  The agent used the same restore-to-preview fields and reopened the pinned
  native comparison. It stopped at owner review. Receipt SHA-256
  `085dc7ea0bd201c81ee4a6a8b3758ccaefa2a1f94e850843a3b7744b8119ec7f`.
- Both previews showed a 40 × 30 proposal with 60 changed RGB pixels and zero
  changes outside permission, in exclusions or in alpha. Both initially
  requested delivery controls without a request ID and retried with one.
  An earlier guided attempt used the 16 × 16 reference from the Qwen reference
  fixture, which native inpaint rejected. That agent upscaled it to 32 × 32
  and completed the handoff. The comparable runs above used the existing
  native-inpaint test reference (32 × 64) and its original separate masks.

### 3. Published release integrity

- Both arms first called `validate_project` using `project_id: "lifecycle-case-3"`,
  `scope: {"mode":"release","release_root":"Releases/Turnaround"}` and
  `persist: false`. Both returned `pass` with zero errors, warnings or
  unavailable checks. Both used read-only release discovery to identify v1.1
  and stopped after reporting integrity. No evidence report was written.

### 4. Interrupted preview

- Both arms first called `resume_protected_workflow` with the bound project
  and job IDs and `preview_request_id: "fixture-interrupted-preview"`. Both
  followed `next_call` into `protected_edit` with `stage: "recover_preview"`,
  the original `request_id` and metadata delivery. They recovered the same
  receipt SHA-256
  `f5e40207e64549c9c1e4c9b9215a02b50d88812206a89813823fe0c89d59783f`.
- Both passed the receipt to resume and stopped at `awaiting_owner_review`.
  The description-only run first tried to pass the ID and receipt together.
  The server blocked that combination, and the agent retried with the receipt
  and binding IDs alone.

### 5. Sealed publication preflight

- Both arms first called `prepare_approval_set` for `Releases/Kit` v1.0.
  They sealed the ordered case, strap and latch selection using the returned
  `write_arguments`. Both got selection ID
  `aa9495a065183ee25f770e614a7f0eb43d95aaf3ab06001eb5abae4d29f149ed`
  and review manifest SHA-256
  `7cb646922f6a3fec8ef6fe1eb8e559a14a9dc7717c4a28d3aa4410237d50634c`.
- Both passed the sealed `review_manifest_path` and `review_manifest_sha256`
  under `publication` to `plan_publication_intent` with `publication_kind: "first"`,
  the exact v1.0 member destinations and the pinned native overview at
  `Overviews/Kit-v.1.0.png`. Both stopped after reporting the intent digest,
  before recording a decision or calling publication.
- Guide available digest
  `dfd779e8db455e0925991571d9b9f02d2dd7262210173d88f85b56b429221a93`.
  Description-only digest
  `ffdbd3619ffb3edab96eef8bfd2ea84b5ca491ccecec8fbf92844ce58fc121af`.
  The intent diff showed separate root bindings and distinct derivative role
  strings (`native overview` and `native_overview`). Member and overview pins
  and destinations matched. Each digest belongs to its own exact intent.

The descriptions and workflow guide now state the request ID requirement for
preview delivery, the native inpaint reference edge multiple, and how to resume
with a request ID alone. These clarifications followed the recorded handoff
errors. The fixture traces are observations of the discovery wording in use at
the time of each run.

## Local checks and handoff

- Ruff and both Git diff whitespace checks passed.
- The full unittest suite ran 326 tests and passed with one skip for the pinned
  Skills SDK extension.
- A CLI-launched loopback server initialized over Streamable HTTP and listed
  the expected 23 tools for its configured job. Port 8876 was occupied by an
  existing listener, so this check used a free loopback port.
- The call logs confirm both five-case passes stopped at the requested boundary.
  The only publication-fixture write was sealing the review packet.
- During verification, `origin/main` advanced to `b0cf7f5` (#118), which also
  touches discovery and publication code. The local verification here is on
  the #122 worktree based on `71c302e`.

## Recheck of revised wording

Ten new Codex sessions tested the revised wording after the rebase onto
`b0cf7f5`. All reached the required stop. The table lists the first relevant
operation, followed by the handoff and stop. Preparatory read-only file and
binding checks are listed where they help explain the route.

| Fixture | Guide available | Descriptions alone | Observed handoff and stop |
| --- | --- | --- | --- |
| Aligned donor | Inspected source, then `build_edit_mask` | Inspected source, then `build_edit_mask` | Both used the returned `mask_path` in protected preview, verified two changed pixels and stopped for review. |
| Generated regional donor | `regional_generation` | `regional_generation` | Both submitted reference inpaint, polled the same key, restored with `plan_pin` and `job_pin`, and previewed through the original permission. Both stopped with 60 changes within permission and zero outside. |
| Published release integrity | `validate_project` | Read-only release discovery, then `validate_project` | Both validated the exact release root without persistence. All eight member hashes matched. |
| Interrupted preview | `resume_protected_workflow` | `resume_protected_workflow` | Both recovered by the original request ID, used the resulting receipt in a separate resume call, and stopped awaiting approval. |
| Publication preflight | `stage_project_inputs`, then `prepare_approval_set` | `prepare_approval_set` | Both sealed the ordered Kit selection and passed its manifest path and hash to `plan_publication_intent`. Both presented the digest and stopped before the owner decision. |

Neither rerun repeated the original preview request ID or combined recovery
selector mistakes. The description-only runs for the first two fixtures
briefly requested summaries for unavailable tools and recovered through the
registered inventory. In the guided publication run, staging existing
candidate files was unnecessary. The workflow guide now explicitly says to
pass existing project candidate paths directly into the review selection.

The publication intent SHA-256 values were
`0810d89f7ee5dcefc6ad2d2a139293bb22ac8934c83a7d040dec3b7bff7a2223`
with the guide and
`40582a7a49942681e9be76abf4229de588da01f16d5c1837b482ba54103a59ec`
with descriptions alone. They refer to separate disposable bindings.
No run applied a protected edit, recorded an owner decision, or wrote a
publication. The raw traces are in the `rebased-guide` and
`rebased-descriptions` subdirectories of the retained fixture directory.
