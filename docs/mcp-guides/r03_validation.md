# r03 protected-edit acceptance

This runbook covers [issue #53](https://github.com/penica/character_mcp/issues/53) gate 8 and its [integration goals](../handoffs/daisy-back-r03-tooling.md). The developer verdict covers fixture provisioning and the existing staging, inspection, alignment and normalization contracts. The integrated developer run and the registered disposable HTTPS run are pending gates 1–7. Keep separate verdicts for the developer and HTTPS runs.

## Start a disposable local run

From the checkout root, with the repository requirements installed:

```bash
r03_storage="$(mktemp -d)"
.venv/bin/python validation_server.py --storage-root "$r03_storage" \
  --port 8876 --route-prefix /validation/character-r03 --fixture-mode r03 \
  --server-version "$(git rev-parse HEAD)"
```

Connect a Streamable HTTP client to `http://127.0.0.1:8876/validation/character-r03/mcp`. Keep dedicated storage for each mode and retain the r03 directory only if you need to repeat a readback after restart. Stop the local process after verification. An existing default or r02 endpoint continues to use its own mode, route and storage. This command uses generated assets and no generation backend.

1. Initialize the bootstrap session and list tools. Expect `get_context` and `open_validation_run`. Send `get_context({})` and its returned `first_call`.
2. Initialize the run endpoint returned by `open_validation_run`. List tools and send the returned first call. Record the build, contract version, binding, tool schemas and guide calls. Verify the run exposes `get_fixture_manifest` and `inspect_file`. Fetch the advertised protected-edit guide and tool guides where relevant.
3. Call `get_fixture_manifest({})`. Require `fixture_mode: "r03"` and the matching run ID. Send `calls.inspect_oracle` to `inspect_file`. Compare the encoded SHA-256, canonical decoded pixel digest, RGBA dimensions and every sample with `oracle`. A native preview of `[1022,1534,1024,1536]` is 2 × 2 and includes pixel `[1023,1535]`. Reject out-of-range pixels, oversized sample lists, empty or out-of-range boxes, and stale pins.
4. Send `calls.stage` to `stage_project_inputs`, then send its complete `write_arguments`. Check the role, order and hash of each returned staged reference, and retry the same write arguments. The source PNGs are pinned in `project_refs`.
5. For the bootstrap smoke check, pass the staged primary path as `source_path` to `align_reference` with `calls.alignment_geometry`. Its crop removes 8 pixels at left and 12 at top without rescaling. Pass the aligned path and output hash as the `source` to `normalize_image_color`, the staged base path and hash as `target`, and `source_assumption: "srgb"`. Execute its returned `write_arguments`. Reopen the normalized pin with `inspect_file` and compare the decoded digest to `inputs.aligned_donor_control`. Require sRGB intent 0 and zero RGB and alpha changes on normalization.

The smoke check verifies a staged donor without generation. For the integrated run, align the raw result returned by generation. Use a disposable deterministic backend whose recorded output is the pinned padded donor. Record the workflow, staged role pins, submission ID, prompt ID, receipt and raw output pin. The fixture does not install a backend. The currently available solid-color route has a 512-pixel per-axis limit, and the Qwen route alone gives no deterministic donor hash. Count generation as pending unless a real MCP call exercises that contract against the disposable backend.

The socket smoke check used five tool calls, two initializations and two inventories, with no manual geometry, path or hash copies. It included one verification call, no export calls and no injected transport losses. The regression test also exercises stage retry, alignment, normalization, invalid regions and pins, and fixture persistence across restart. The fixed native oracle digest is `e9e4d4362e59750380e55fcfd2b2b8a1a142857e897ea26f12dd312cbd51c0a8`. Record the encoded PNG pin from the current run.

## Fixture expectations

Coordinates are native and boxes are half-open. The oracle is painted directly from synthetic colors and expected blend values. Compare decoded pixels even if PNG encoders produce different bytes. Use encoded hashes for pinning and identity checks.

- Full image coverage is 1,572,864 pixels. The corrected edit changes 66,261 RGB pixels within `[369,384,660,649]` with a maximum channel delta of 200. Alpha, hard exclusions and pixels outside final permission remain unchanged.
- The five-pixel-wide incoming strand narrows to three pixels at the tip. The initial permission clips nine incoming pixels in `[652,510,655,513]`. The initial restoration misses six outgoing pixels in `[369,510,372,512]`. Correct restoration covers thirty pixels. Keep the intentional gap and its separate two-pixel incoming group.
- At `[512,512]`, source alpha is 203, donor alpha is 128 and editable opacity is 128. The compositor numerator is 16,384 over 65,025. The expected output is RGBA `[100,120,130,203]`. Exercise supported duplicate attenuation separately from this deliberate blend.
- The neck opacity band occupies rows 640–648. Its nine native values are in `geometry.neck_opacity_levels`. Preserve the exact zero, half and full samples, and the neck and clothing exclusions beginning at rows 649 and 720. The half-open opening inside the crown is also protected.
- The comparison probe changes one channel by 1 across a four-pixel component straddling x=512 and y=1024, and by 7 at a distant singleton. Full coverage yields five exact mismatches, one above tolerance 1, maximum delta 7 and bounds `[511,1023,801,1101]`. The left-half ROI covers 786,432 pixels with two exact mismatches, zero above tolerance 1, maximum delta 1 and bounds `[511,1023,512,1025]`. Vary available tile sizes to force the seam through the four-pixel component.
- The 64 independently pinned native tiles in `bundle.members` reconstruct the oracle. Treat their roles and destinations as fixture inputs to the future bundle contract. Governance seed files describe initial registry, development and decision state. Their JSON is fixture data pending the final schema. The candidate and QC destinations are vacant. Preserve every unrelated pin in `untouched`, including the active release manifest and members.

## Integrated run and measurement matrix

Use one job from staging to governance on the integrated build. Run the developer check first. Run the same sequence on a separately authorized, registered disposable HTTPS binding. Use a fresh MCP client after injected disconnects and for project-only recovery. All workflow actions and evidence readbacks use MCP. Provisioning, controlled fault injection and taking the job offline occur in the disposable test harness. Never use a filesystem read as workflow evidence.

| Step | Evidence and pass condition | Groundwork status |
| --- | --- | --- |
| Discover and stage | Retain endpoint class, build, contract, tool input/output schemas, guide calls, ordered staged refs and all oracle pins. An identical stage retry preserves the packet. | Local verified |
| Generate, align and normalize | Retain generation receipt and raw output pin, align using the recorded crop and confirm normalization preserves native pixels against the donor control. | Alignment and normalization verified with the staged control. Generation pending |
| Analyze full image (gate 2) | At tolerance 0, compare base to output and output to oracle. Record covered pixels, exact and tolerance mismatch counts, maximum delta, global half-open boxes, sample coordinates, tile findings and pinned report readback. Run the tolerance probe with and without its mask. Keep the four-pixel component joined across seams before imposing component limits. | Pending |
| Build and refine compact masks (gate 3) | Use compact gradient, taper and curve definitions with stable IDs, feathering and imports wherever specified by the landed contract. Keep the previous definition pin. Edit only named components and verify the ramp, strands and hard exclusions at native resolution. Record geometry against an equivalent expanded representation. | Pending |
| Diagnose omissions and blending (gate 4) | In the initial review verify 9 clipped incoming and 6 missed outgoing pixels, reopen bounded defect crops, and review the local suggestions. Separate intentional disconnection and blend from heuristic contamination and verified defects. Reopen selected-pixel alpha, matte, opacity and final-weight evidence, and exercise an additional supported duplicate attenuation case. Correct the two omissions and compare with the oracle. | Pending |
| Recover sealed preview (gate 1) | Drop transport after seal and before receipt delivery. Recover from a fresh client using the same request ID, verify the original seal and artifact pins, and retry without regenerating. Record actual response bytes, including encoded images, for metadata-only, selected-image and compact fallback responses. Verify missing, pending, completed and conflict outcomes, changed inputs and concurrent retries. Execute returned inspection calls. | Pending |
| Resume review and apply (gates 1 and 7) | Resume from saved evidence in a fresh client and record status, completed steps, requirements, next tool and exact arguments, owner decisions, blockers, limitations and pins. Exercise interrupted, pending and rejected reviews. Obtain explicit owner approval for the exact recovered seal before apply. Verify applied pixel digest and exact protected counts, then retry with the original approved arguments and replay the edit from pinned inputs. | Pending |
| Export and recover evidence (gate 5) | Write the edit record, export the evidence and at least 64 pinned members, verify the index and member hashes in bulk, and read the compact bundle ref and relative dependency map. Exercise reconciliation and negative destination policy. Take the disposable job offline and recover the same evidence from a fresh project-bound client. Verify immutable pins and enforce the generated Markdown policy. | Pending |
| Update fixture governance (gate 6) | Plan candidate and QC registration, development status, decision append and authorized registry changes with prior file pins. Review exact changes, then apply under the landed scope and reread saved bytes. Retry idempotently and exercise stale pins, path escapes, conflicts and duplicate decisions. Verify unrelated pins and approval/release boundaries. Perform this after project-only readback. | Pending |
| Finish and hand off | Record developer and HTTPS verdicts, schema or guide gaps, unsupported operations, the measurements below and the pins needed for resumption. Keep issue #53 open while required checks remain. | Pending |

Fill one row per phase and a totals row for each environment. Use blank or `N/A` with a reason where a step is unsupported. Zero means the phase ran and the event did not occur.

| Phase | MCP calls attempted | Manual geometry | Manual path copies | Manual hash copies | Transport failures injected / recovered | Export calls | Verification calls | Receipt pins and verdict |
| --- | ---: | --- | ---: | ---: | --- | ---: | ---: | --- |
| Each phase above |  |  |  |  |  |  |  |  |
| Total |  |  |  |  |  |  |  |  |

- Count MCP `tools/call` attempts including retries, rejected calls, polls, discovery calls and guide calls. Log protocol initialization and `tools/list` separately. Report negative probes separately from the continuous happy path total.
- Count manually authored boxes, points, width or opacity values, and edits to them. Record compact and expanded component counts, coordinate/mark counts, serialized bytes and geometry reduction. Compare identical regions and label any fidelity difference. Machine-forwarded geometry counts as zero manual entries.
- Count each path and each hash manually copied between calls or re-entered, including after reconnect. Record fixture seed values separately from cross-call copies. Sending returned arguments intact counts as zero manual copies.
- Record each injected transport loss, whether recovery used the same request and seal, and any extra calls. Distinguish a recovered lost response from a regenerated preview.
- Count export plans, writes and retries as export calls. Count pinned reads, bulk verification, reconciliation and replay as verification calls, and split per-item from bulk. Assign dual-purpose calls by primary intent so these subtotals stay auditable. Record verified member count separately.
