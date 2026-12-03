# r03 protected-edit acceptance

[Issue #53](https://github.com/penica/character_mcp/issues/53) tracks the
1024 × 1536 disposable protected-edit acceptance. The [r03 handoff](../handoffs/daisy-back-r03-tooling.md)
defines the eight gates. Use dedicated r03 storage and a dedicated generation
backend. Keep the report with the job. It contains exact calls and pins,
including the review key and, in developer mode, the synthetic test consent.

## Coordinator rehearsal

From the checkout root, install `requirements.txt` and run:

```bash
.venv/bin/python r03_rehearsal.py --workspace /tmp/r03-coordinator-demo \
  --comfy-main /path/to/ComfyUI/main.py --comfy-python /path/to/ComfyUI/.venv/bin/python
```

Choose a new workspace for each run. Omit both ComfyUI options for the staged
donor control. In that case the report marks generation pending. With the
options, the harness starts a CPU ComfyUI process using disposable model,
input, output, temp, user and database locations. It uses the installed
ComfyUI code and Python environment. The validation-only `r03_fixture`
workflow executes a deterministic LoadImage → JoinImageWithAlpha → SaveImage
graph. It exercises upload, queue submission, polling and raw PNG retrieval
with a known RGBA donor. Model inference is outside this deterministic check.

For an already registered, disposable HTTPS binding:

```bash
.venv/bin/python r03_rehearsal.py --workspace /tmp/r03-https-demo \
  --bootstrap 'https://validation.example/character-validation/mcp'
```

The operator starts `validation_server.py --fixture-mode r03` with dedicated
storage, the registered `--public-origin`, route prefix, build and an isolated
`--comfy-url` if available. The program opens the synthetic run via the
bootstrap and verifies its binding over MCP. The coordinator executable runs
through the exact recovered review on both endpoint classes. Local mode
injects transport failures at preview reservation and after seal. On HTTPS,
the operator must arrange the equivalent controlled faults and project-only
isolation. A normal HTTPS coordinator run leaves those checks and apply pending.

**Stop for the owner at the exact recovered seal.** The report's `review_stop`
contains the proposed PNG pin, protected counts, review receipt, review ID,
apply key and exact edit arguments. Open the proposed PNG and supporting crops
from the saved inspection calls. The client also saves the display PNG
returned by the resume inspection. Show the owner the exact receipt SHA-256
with the review. Actual continuation requires explicit approval for that
SHA-256. An owner rejection or change request stops the selected workflow.

## Continue an existing HTTPS run

Use the private run endpoint, run ID and the three values under
`review_stop.apply_arguments_before_consent` (`review_receipt.path`,
`review_receipt.sha256`, and `review_id`). Save the owner's explicit
attestation for that SHA-256 as UTF-8. Keep the file and reports private.
The report retains the attestation verbatim inside the exact MCP calls.

```bash
.venv/bin/python r03_rehearsal.py --workspace /tmp/r03-owner-handoff \
  --run-endpoint "$r03_private_run_endpoint" --run-id "$r03_run_id" \
  --review-receipt-path "$r03_receipt_path" --review-receipt-sha256 "$r03_receipt_sha256" \
  --review-id "$r03_review_id" --owner-attestation-file "$r03_attestation_file"
```

This initializes directly on the existing endpoint and calls `tools/list`,
`get_context({})` and `get_fixture_manifest({})`. It checks that both
responses identify the exact disposable r03 binding. It then calls
`inspect_file` with `root="job"`, the supplied receipt path and SHA-256,
and `preview=false`. After comparing the receipt's review ID and proposed
pixel digest, it sends this `resume_protected_workflow` request:

```json
{
  "project_id": "r03-<run-id>",
  "job_id": "job-<run-id>",
  "review_receipt": {"path": "<sealed path>", "sha256": "<sealed sha256>"},
  "owner_approval": {
    "scope": "reviewed_protected_edit",
    "review_sha256": "<sealed sha256>",
    "evidence": "<exact attestation text>"
  }
}
```

The handoff saves the returned `next_call` as `coordinator_apply_call` for
a verified `ready_to_apply` or `apply_interrupted` status. The coordinator
alone executes this exact `protected_edit` MCP call and retains it for retry.
After committing the apply, repeat the command with the same pins and file,
a new `--workspace` and `--finish`. This requires an `applied` response and
checks the committed attestation. It reads back both receipts and the oracle
candidate, forwards the replay plan, and runs the record, export, bundle
reconciliation and fixture governance sequence below. The report retains
each exact call, arguments, reply, wire sizes and phase totals. Keep it with
the initial review and coordinator apply reports. If a write is interrupted,
use its saved arguments for retry, especially for governance operations.

HTTPS bundle reconciliation uses a fresh MCP session with the job online.
Transport fault injection, a missing project member and readback with the
job filesystem offline are developer-only. The HTTPS report marks these gaps
and records coordinator apply and retry as external to the harness.

Local results are persistent. To reopen a stopped local run, start
`validation_server.py` with the original `<workspace>/validation/runs`
storage, r03 mode and the original build label. Use the same origin and route
to reuse saved endpoint URIs or use the saved run ID at the new origin.

## Separate developer harness

```bash
.venv/bin/python r03_rehearsal.py --workspace /tmp/r03-developer-demo \
  --comfy-main /path/to/ComfyUI/main.py --comfy-python /path/to/ComfyUI/.venv/bin/python \
  --developer-synthetic-consent
```

This switch creates a fresh loopback fixture and uses **synthetic test consent**
at the sealed protected-edit boundary. It exercises validation of the apply
attestation, interrupted apply recovery, idempotent retry, exact pinned replay,
record plan/write, portable export and scoped fixture governance. The harness
takes the local job offline for project-only readback. All workflow actions and
evidence reads go through Streamable HTTP MCP. Process launch, serving fault
injection, parking the disposable job and saving MCP responses in the client
workspace are harness operations.

| Phase | MCP calls and evidence |
| --- | --- |
| Discover and stage | Initialize, list tools, call bootstrap context and its `first_call`, then initialize the run and call its `first_call`. Save build, contract, schemas and guide replies. Open the fixture manifest, verify oracle samples, plan staging, forward `write_arguments`, verify ordered role pins and retry. |
| Generate, align, normalize | Submit `comfy_generate` with the staged primary as `target_path` and a fresh UUID. Poll by submission key. Inspect the logged prompt ID and use the raw output pin with `calls.alignment_geometry`. Forward the normalization write plan and compare decoded pixels with the donor control. |
| Build and diagnose | Apply `calls.compact_mask` with the staged base, keeping the prior definition. Prepare the donor with the initial authorized restoration and precise source and incoming feature pins. Inspect independent clipping and unresolved outgoing crops. Exercise duplicate attenuation separately. Use `calls.compact_revisions` and the corrected restoration, then compare the compact mask, opacity and exclusion rasters with the expanded neck-row representation. |
| Recover and measure | Reopen the preview request through `resume_protected_workflow`, then forward its `next_call`. Check the seal and every advertised artifact pin. Exercise selected-image, metadata and compact delivery and record actual wire and base64 sizes. Compare base-to-proposed, proposed-to-oracle and both tolerance regions with `analyze_image_region` and reopen pinned reports. |
| Review and apply | Verify `awaiting_owner_review` and run its inspection call. Coordinator mode stops here. The local developer harness tests missing consent, uses fixture-only consent, resumes an interrupted apply and retries the exact call before advancing. |
| Replay and record | Pass the pinned receipt to `resume_protected_workflow` after apply. Forward the returned `artifact_verify_replay` plan and seal the same plan. Write an immutable `record_edit` entry with candidate and both receipt pins. |
| Export and recover | Plan and write a portable automatic bundle with the record, 64 explicit tile pins, the candidate and generated Markdown. Retry and preserve `bundle_ref` in a successor record. Recheck that index from a fresh project-bound client while the original job is offline. Verify bulk member checks and workflow-state recovery. |
| Govern | Export the fixture QC proof, then review and apply `govern_project` operations against exact configured documents and previous hashes after project-only readback. Retry, reinspect and verify all unrelated fixture pins. |

## Fixed evidence and metrics

- The oracle digest is
  `e9e4d4362e59750380e55fcfd2b2b8a1a142857e897ea26f12dd312cbd51c0a8`.
  Record the encoded PNG pin from the current run. Coverage is 1,572,864.
  The corrected edit changes 66,261 RGB pixels within `[369,384,660,649]`
  with maximum channel delta 200 and zero changes to alpha, exclusions or
  pixels outside permission.
- The initial permission clips nine incoming pixels in `[652,510,655,513]`.
  Initial restoration misses six outgoing pixels in `[369,510,372,512]`.
  Correct restoration covers thirty pixels. Leave the gap and detached
  two-pixel incoming group intact.
- At `[512,512]`, source alpha is 203, donor alpha is 128 and editable opacity
  is 128. The compositor numerator is 16,384 over 65,025. The expected output
  is RGBA `[100,120,130,203]`. The neck's nine native opacity levels are in
  the fixture manifest.
- The tolerance probe has one four-pixel component straddling x=512 and y=1024
  plus a distant singleton. Full coverage yields five exact mismatches, one
  above tolerance 1 and maximum delta 7. The left mask selects 786,432 pixels,
  with two exact mismatches, zero above tolerance 1 and maximum delta 1.
- The report lists each `tools/call` attempt, phase, primary purpose, negative
  probes, request, response and wire sizes. Initialization and inventories are
  counted separately. Manual counts refer to geometry entered or paths and
  hashes copied between calls by the operator. Manifest values and forwarded
  fields are machine supplied. Verification separates per-item calls from bulk
  reads. Geometry reports the member-style counts and compact JSON bytes for
  identical full-resolution rasters. Export counts include plan, write and retry.
- Keep separate developer and HTTPS verdicts. Record gaps by specific evidence
  or operation and keep #53 open until the registered HTTPS run and actual
  review authorization are verified.

## Authorized HTTPS completion

The owner explicitly approved the sealed disposable preview on build
`d96da8e`. Apply returned the reviewed decoded pixel digest and a fresh
client returned the same receipt on retry. The reopened composite and
independent replay matched the encoded bytes and decoded pixels. There
were 66,261 RGB changes, zero outside-permission changes, zero exclusion
changes and zero alpha changes. The follow-up verified 99 evidence bundle
members, exact replay, and scoped fixture governance. The HTTPS
continuation used 69 MCP calls after apply and retry. Fault injection and
job-offline verification were exercised separately in the developer
harness. No production artwork was involved.
