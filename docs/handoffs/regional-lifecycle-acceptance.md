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

## Production read-only checkpoint

The HTTPS endpoint returned build `134c2b55b018adb2d64dc9c2d84054da9c107dca` with the `daisy / master-body` binding and 32 tools. Body release validation passed with no findings at `01_Character_Masters/Master Character/Master Body`. Regional and Face release validation failed at the grant boundary. No mapped assets were advertised. The regional folder physically contains the legacy PNG and companion and lacks an active manifest and regional AGENTS.md. The exact hashes and authority scope are recorded in the coordinator plan. The same binding accepted a read-only staging plan for these three pinned paths with no blockers or mapped authority metadata. Only the plan ran.

| Source | Project-relative path | SHA-256 |
| --- | --- | --- |
| Body | `01_Character_Masters/Master Character/Master Body/Daisy_Front_v.1.2.png` | `9fef863986783a7b7d2771c5b834658c939a386c5ed4c00074c24c6a6b5e1259` |
| Face | `01_Character_Masters/Face/Daisy_Face_Front_v1.2.png` | `28e12a4168bcfdb3c36bc6f2b90d80e439ca8c4bdb7284696d8b0fb9889b9a1b` |
| Legacy regional | `01_Character_Masters/Hips_Pelvis_and_Glutes/Master_Hips_Pelvis_Glutes_v1.1.png` | `c0fc01759bf7f6ed6b75c245799746661e864fbdef998b5ac1077ab93acd0b22` |

The regional governance fixture uses sibling Markdown targets. Generic governance cannot create a regional `AGENTS.md` because it protects AGENTS files and keeps generic status and decision documents outside release roots. If the owner chooses to add regional instructions, provision that document through the applicable operator workflow. Inspect the native card by encoded hash and use the release validator for reopened native panel comparisons. The card exceeds the ordinary decoded inspection limit.

The fixture verifies 1536 × 1536 PNG handling and protected compositing. FLUX.2 Klein text-to-image and image-to-image accept dimensions through 1024 in multiples of 16. The two-reference recipe fixes both input and output at 512 × 512. Regional crop and restore can prepare a smaller generation input, then place the returned donor on the native canvas under a pinned permission mask. Synthetic ComfyUI responses exercised the public generation handoffs. Actual inference and production deployment were outside the fixture. See the [generation guide](../mcp-guides/comfy_generate.md) and [regional generation guide](../mcp-guides/regional_generation.md).

The operator must authorize any separate regional production service, route and connector. The fixture uses an internal SDK client over the public MCP transport contract. External ChatGPT coordinator acceptance and real owner approval remain separate.

The fixture grants exact first-release destinations and a release version without precomputing future hashes. Publication derives each identity from the reviewed encoded bytes and binds it to the owner decision. Registry transitions reopen the completed publication receipt using its plan SHA-256.

## Verification environment

Released Python MCP SDK 2.3.0 over loopback Streamable HTTP. Run the focused public transport acceptance with the repository's stable SDK environment.

```sh
PYTHONPATH=tests python -m unittest -v \
  test_regional_lifecycle \
  test_streamable_http.StreamableHTTPTest.test_regional_generation_public_round_trip \
  test_native_inpaint.NativeInpaintTests.test_reference_inpaint_from_prepare_to_approved_replay
```
