# Regional master lifecycle acceptance

[Issue #115](https://github.com/penica/character_mcp/issues/115) · [MCP call examples and response handoffs](regional-mcp-workflow.md)

The disposable test starts the normal server CLI twice on loopback. A Python MCP SDK client runs the regional writer against a synthetic project and then reconnects to verify its outputs. A separate read-only Body binding verifies the independent Body release against the same project. Run the test from the repository root with the approved Python environment.

```sh
PYTHONPATH=tests python -m unittest -v test_regional_lifecycle
```

The test seeds a regional-only approved composite and companion, a same-name unapproved copy, and Body and Face references. Its job store is a sibling of the project root. Only the regional writer receives the regional revision root, candidate directory and QC directory. Exact operator asset mappings bind the regional, Body and Face source reads. The regional mapping reports both the registry identity and the narrow scope. A direct project path can stage bytes as a generic source. It supplies no registry authority even when the caller uses an authority-like role label. Use the exact mapped asset ID and hash where authority matters. A full Daisy registry ID is longer than the staging API's short-ID limit, so use a short operator alias carrying the registry ID as authority metadata or an exact mapped Asset MCP relative PNG ID.

## Call sequence

1. Initialize Streamable HTTP and call `get_context` with `detail: full`, then list tools. Use the returned project and job IDs. Read the legacy PNG, companion and registry row by exact pins.
2. Plan `stage_project_inputs` with mapped asset IDs and expected SHA-256 values, then submit its returned write arguments. Keep the staging evidence pin and source authority with job provenance. Body and Face reads confer no candidate, QC or publication grant for those workstreams.
3. Preview each synthetic protected edit, inspect the native crop, then apply using the same inputs and review ID with fixture confirmation. Export each candidate PNG and the QC crop by exact source and destination pins using `export_job_results` and its returned write arguments.
4. Plan and seal `prepare_approval_set` for exactly eight members at release version `v1.2`, with dotted `v.1.2` filenames and an absent current-manifest pin. The native card is a lossless seven-panel strip. Eight 1536 × 1536 panels exceed the 16,777,216-pixel strip limit. All eight release members appear in the approval overview. The native card lives inside the regional release root. An external derivative requires an exact separate path and digest grant for publication and validation.
5. Call `plan_publication_intent` with `publication_kind: first` and the sealed review and derivative pins. Record a fixture-only decision against that exact intent digest via `record_project_owner_decision`. Plan `publish_approved_set` with its decision reference, then submit the returned write arguments. An exact write retry reopens the completed result. The first publication has no predecessor archive. The legacy PNG and companion stay at their original paths. A later manifest-backed supersession uses the existing archive flow and exact current-manifest pin.
6. Plan and commit each governed change against the latest exact document pin. The test records the eight release rows, source authority decision, progress and publication status, and adds exact checksum entries. Reopen all documents and the published set in a new SDK session. Call `validate_project` with `persist: false` on each binding against its exact release root. Validation grants must be entries in that binding's revision roots, so the fixture uses a separate Body validator with project lifecycle disabled.

The fixture resolves mapped sources through `discover_artifacts` and uses fresh-client discovery for the paged active release, retained candidates and QC exports. It verifies the cyan and magenta overlay against native samples, reopens the saved comparisons and QC report, and checks a 24 × 24 native image block against exact boundary samples. It writes and reopens two `record_edit` versions using the previous version's pin. The exported snapshot links the verified candidate and evidence without recording an artistic approval.

The regional writer also advertises both reference-generation workflows. It runs `reference_inpaint` against a synthetic loopback ComfyUI backend with the staged legacy reference, independent sampler mask and protected permission on a native-size canvas. The test restores a donor from the completed record, checks pin continuity and the protected owner gate, then verifies an exact offline replay. The generated test candidate is retained in the disposable job and stays outside the eight-member selection.

The protected edit fixture uses an approved synthetic Body image as a permitted supporting input and checks each result independently against that source. It changes exactly 400 RGB pixels inside the permission mask, preserves all samples outside it, and exercises native crop readback. The legacy regional composite is staged and verified separately. The test exercises authority substitution with the unapproved duplicate's hash, wrong hash, missing review and publication consent, incomplete membership, cross-workstream export and publication, mismatched decision intent and bytes changed after approval. Deliberate file drift occurs only inside the disposable fixture.

## Historical production read-only checkpoint

The HTTPS endpoint returned build `134c2b55b018adb2d64dc9c2d84054da9c107dca` with the `daisy / master-body` binding and 32 tools. Body release validation passed with no findings at `01_Character_Masters/Master Character/Master Body`. Regional and Face release validation failed at the grant boundary. No mapped assets were advertised. The regional folder physically contains the legacy PNG and companion and lacks an active manifest and regional AGENTS.md. The exact hashes and authority scope are recorded in the coordinator plan. The same binding accepted a read-only staging plan for these three pinned paths with no blockers or mapped authority metadata. Only the plan ran.

| Source | Project-relative path | SHA-256 |
| --- | --- | --- |
| Body | `01_Character_Masters/Master Character/Master Body/Daisy_Front_v.1.2.png` | `9fef863986783a7b7d2771c5b834658c939a386c5ed4c00074c24c6a6b5e1259` |
| Face | `01_Character_Masters/Face/Daisy_Face_Front_v1.2.png` | `28e12a4168bcfdb3c36bc6f2b90d80e439ca8c4bdb7284696d8b0fb9889b9a1b` |
| Legacy regional | `01_Character_Masters/Hips_Pelvis_and_Glutes/Master_Hips_Pelvis_Glutes_v1.1.png` | `c0fc01759bf7f6ed6b75c245799746661e864fbdef998b5ac1077ab93acd0b22` |

The regional governance fixture uses sibling Markdown targets. Generic governance cannot create a regional `AGENTS.md` because it protects AGENTS files and keeps generic status and decision documents outside release roots. If the owner chooses to add regional instructions, provision that document through the applicable operator workflow. Inspect the native card by encoded hash and use the release validator for reopened native panel comparisons. The card exceeds the ordinary decoded inspection limit.

The fixture verifies 1536 × 1536 PNG handling and protected compositing. FLUX.2 Klein text-to-image and image-to-image accept dimensions through 1024 in multiples of 16. The two-reference recipe fixes both input and output at 512 × 512. Regional crop and restore can prepare a smaller generation input, then place the returned donor on the native canvas under a pinned permission mask. Synthetic ComfyUI responses exercised the public generation handoffs. Actual inference and production deployment were outside the fixture. See the [generation guide](../mcp-guides/comfy_generate.md) and [regional generation guide](../mcp-guides/regional_generation.md).

The canonical connection serves all Daisy production workstreams through project-relative paths and exact grants. The disposable fixture uses an internal SDK client over the public MCP transport contract.

The fixture grants exact first-release destinations and a release version without precomputing future hashes. Publication derives each identity from the reviewed encoded bytes and binds it to the owner decision. Registry transitions reopen the completed publication receipt using its plan SHA-256.

## Verification environment

Released Python MCP SDK 2.3.0 over loopback Streamable HTTP. Run the focused public transport acceptance with the repository's stable SDK environment.

```sh
PYTHONPATH=tests python -m unittest -v \
  test_regional_lifecycle \
  test_streamable_http.StreamableHTTPTest.test_regional_generation_public_round_trip \
  test_native_inpaint.NativeInpaintTests.test_reference_inpaint_from_prepare_to_approved_replay
```

## Final engineering acceptance

On 2026-12-04 UTC, a fresh Streamable HTTP client initialized on
`https://mcp.hp-z4.penic.net/character/mcp` and independently verified build
`b92cfb87be075121ae825033287b515da80aefe3`, protocol `2025-03-26`, contract
`1.0`, binding `daisy / master-body / production`, 32 tools, 41 successful
guide calls and eight successful resource reads. The reported tool schema
SHA-256 was `431cec7d81d104d4a1769979488273f0667cdd1208d1a3f506c99bc7c022295a`.

The coordinator's supplied handover is the owner-reported production
evidence for regional staging, export and validation authorization on
`4017daaa4bcd66b8538536146f1b1af6ba25752a`. The fresh worker provided
independent read-only MCP evidence on `b92cfb8`, including a combined
staging plan and the two release validator responses below. The disposable
mutation suite passed, including the eight-member first-release fixture,
derived card, legacy source retention, governance and cross-workstream
rejections. Together these checks complete the engineering work for #115.

### Registry and source authority

Registry discovery returned 11 verified entries at offsets 0 and 8.
All 11 were reopened using their discovered pins. JSON pagination continued
to completion wherever advertised. The Master Asset Registry JSON exposed
599 rows at SHA-256 `10539da86a3c16a8a1dc89599aed6243842b65b6e66a506dd887f4d949a51b0e`.
The raw `registry-source-matches.json` contains the exact regional authority
row and all eight Body member identities.

- `hips-pelvis-glutes-v1-1` resolved to `01_Character_Masters/Hips_Pelvis_and_Glutes/Master_Hips_Pelvis_Glutes_v1.1.png`, `verification: verified`, SHA-256 `c0fc01759bf7f6ed6b75c245799746661e864fbdef998b5ac1077ab93acd0b22`. Mapping fields `authority_status: APPROVED_REGIONAL_ONLY` and `authority_scope: Approved external hip/pelvis/gluteal geometry.`. The registry row reports `approval_status: APPROVED_REGIONAL_ONLY`.

- `master-body-back-v1-2` resolved to `01_Character_Masters/Master Character/Master Body/Daisy_Back_v.1.2.png`, `verification: verified`, SHA-256 `a35f1533623729cb98d24c8a17d085c986ba552853002a40fdb7e27539a6df43`. Mapping fields `authority_status: APPROVED` and `authority_scope: release_and_derivatives`. The registry row reports `approval_status: APPROVED`.


The regional source PNG was independently reopened in hash mode. Its legacy
companion Markdown SHA-256 was `fd837dfbe6a0d816c3e7706b2705630ce43cc52a7aeed74e04e45b432a2c8f4a`.
The two mapped assets were submitted together to `stage_project_inputs` with
`execution: plan`. Response `status: planned`, `blockers: []`,
plan SHA-256 `2c272360feb2d50bfafd2843a9ab62760422d6db802cddbd7eba79b31386bf45`. Both inputs retained the
mapped registry identity, authority scope and exact hash.

### Release verification

Master Body discovery reported `v1.2`, manifest authority status
`approved_active`, scope `release_and_derivatives`, manifest SHA-256
`496207643b5e6e88a8bcc2844de2b67c7677e85b7f457ea670ff091e9aaffce7`. All eight entries matched their manifest
pins, and individual pinned hash-mode reopens agreed.

| Member ID | Verified SHA-256 |
| --- | --- |
| front | `9fef863986783a7b7d2771c5b834658c939a386c5ed4c00074c24c6a6b5e1259` |
| front right | `f3d5f588e9ce7d5ee4f0e7519c51d6e57e43de205e665a95818d693efa32d805` |
| right | `a30ea5019247d98e3211186140d1748fbb69efd6b51d6f3d1552b3b65ae15486` |
| rear right | `5ee25f1676e6187da4e333fcfd3ca9f0c4ee0d98b0f142aa03c9c765a23c45ec` |
| back | `a35f1533623729cb98d24c8a17d085c986ba552853002a40fdb7e27539a6df43` |
| rear left | `4cb17417afce316ca312ea520118fbfb66d0ac7e75b12f285e32093d9b5fa291` |
| left | `90d4dc984cd410e54dde6616c249dfbcab12192815e541de3a176788e08f0043` |
| front left | `584b12e209b83c8f086f46940b267249276667b252507434e73db35879e3be52` |

Both release validators used `scope.mode: release` and `persist: false`.

- Master Body returned `pass` with zero errors, warnings, unavailable checks
  or omitted findings.
- Hips/Pelvis/Glutes returned `fail` with one error
  (`active_release / active_manifest_invalid`) and two unavailable checks
  (`release_panels` and `release_archive`, both
  `active_manifest_unverified`). Its exact `01_Character_Masters/Hips_Pelvis_and_Glutes/SET_MANIFEST.json` returned
  `file_unavailable` in inspection and release discovery returned
  `path_unavailable`. These HTTPS results establish that the active
  regional manifest could not be opened and leave the underlying filesystem
  cause undetermined. The legacy regional source authority was independently
  verified through the registry mapping.

The owner-reported project state is still pre-publication, with the legacy
regional active manifest absent. Owner art, the actual owner decision and
first real publication remain separate work. The independent evidence
covers the HTTPS application interface. External ChatGPT connector acceptance
and production checksum writes were outside the run.

Local evidence is indexed by `/tmp/character-final-readback-dir`. Its
launcher handoff links the detailed report and raw MCP responses in
`/tmp/character-mcp-verification.PIsnyJ/`.
