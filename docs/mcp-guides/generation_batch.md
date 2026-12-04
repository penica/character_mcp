# Durable generation batches

Enable `--enable-generation-batches` alongside an existing edit root, loopback ComfyUI binding, and one or more versioned recipes. Open `get_context`, then follow its `generation_batch` guide call. Phase 1 supports up to seven versioned recipes, limited to those enabled on this server. Supported workflows are `text_to_image`, `image_to_image`, `multi_reference_generate`, `masked_inpaint`, `reference_inpaint`, `upscale_detail`, and `structure_control`. These recipes persist the requested ComfyUI prompt UUID and graph digest before posting, so the server can reconcile a lost response against the exact queue or history entry. Legacy `solid_color`, `qwen_reference`, and the validation-only fixture rely on a backend-assigned prompt ID returned after the POST. If that reply is lost, the server has no exact ID to reconcile. Use their single-job entry points.

## Plan and submit

Supply an ordered list of 1–16 sets of [generation recipe arguments](comfy_generate.md). Use one UUID per batch. The server validates and hashes the normalized settings, reads exact job-relative source PNGs, and records the ordered input roles, recipe version and template SHA-256 for each member. For path-only native inputs, the plan records the actual source hashes for review. Inspect these pins before submitting. Planning writes only batch state under the job root and makes zero backend calls.

```json
{
  "request": {
    "action": "plan",
    "batch_key": "53fff843-2ea7-4565-9f22-0e2166614044",
    "members": [
      {"workflow_id": "text_to_image", "prompt": "Synthetic blue cube on white", "seed": 41},
      {"workflow_id": "text_to_image", "prompt": "Synthetic blue cube on white", "seed": 42}
    ]
  }
}
```

```json
{
  "request": {
    "action": "submit",
    "batch_key": "53fff843-2ea7-4565-9f22-0e2166614044",
    "plan_sha256": "<64 lowercase hex characters from plan>"
  }
}
```

An operator-authorized `submit` or `resume` with the exact plan SHA-256 persists admission authorization before attempting the first eligible member. A single worker owned by the HTTP service polls the bound job root and advances authorized batches after the client disconnects. It makes one serial pass at a time, with at most one new admission per batch per pass and a one-second wait between passes. A fresh process with the same root, backend binding and recipes reopens the manifest and continues automatically. Planning and inspection do not authorize admission. Manifests written by earlier builds require an explicit submit or resume because they lack a durable authorization field. The original gateway, single-generation root lock and empty-queue admission still apply. Keep all clients for one batch on the same job root and configured backend, and reserve batch attempt keys for the batch tool. The ordinary `comfy_generate` status call can also reopen an attempt by UUID.

## Lifecycle and recovery

| Action | Additional request fields | Behavior |
| --- | --- | --- |
| `inspect` | None | Reopen the plan and all attempts, poll current prompts and retain completed output. |
| `pause` | None | Persist a pause on new submissions. Active or ambiguous prompts can still settle. |
| `resume` | `plan_sha256` | Persist ready mode and admission authorization. The service continues in plan order. |
| `cancel_pending` | None | Permanently cancel members still before prompt admission, including interrupted uploads. Accepted and possibly accepted prompts retain their state. The call issues no backend cancellation request. |
| `retry_failed` | `members` list of `member_id` and `failed_submission_key` | Atomically schedule selected current definitive failures. Every selected member receives a new attempt key and keeps earlier receipts and prompt IDs. A later `submit` or `resume` authorizes admission of those attempts. |
| `export` | None | Export a sealed snapshot from local evidence. Use `inspect` first to import recent completions. |

For a selective retry, copy IDs from the latest result. If the retry response is lost, inspect the attempt list. A stale failure key cannot allocate another attempt.

```json
{
  "request": {
    "action": "retry_failed",
    "batch_key": "53fff843-2ea7-4565-9f22-0e2166614044",
    "members": [
      {"member_id": "<UUID from inspect>", "failed_submission_key": "<current failed attempt UUID>"}
    ]
  }
}
```

After a transport failure or process restart, use `inspect` with the same batch UUID, root and backend binding to see what the service recovered. Each member UUID derives from its batch and position. Each submission UUID derives from its member and attempt number. The same receipt drives recovery even if the client lost the response. A matching prompt ID and graph in the queue confirms acceptance. Verified history may confirm success or definitive execution failure. Missing queue and history evidence leaves a possibly sent prompt ambiguous and holds further admissions. Restore backend visibility and inspect again using the recorded prompt ID. A backend outage, missing output, or graph mismatch never authorizes a fresh attempt. A definitive failure is explicit prompt rejection or verified error history. The limit is five attempts per member.

The worker can recover an interrupted upload using the existing submission key. If the journal records an upload error, check backend storage and use submit or resume to retry the upload with the same key. This avoids repeated uploads when the backend accepts bytes but loses the reply. A changed source or recipe blocks that member before admission. Restore the exact bytes or original recipe to continue. For intentionally revised inputs, cancel still-pending work in the old batch and plan a new UUID. Retain the old evidence and resolve any active prompt before separately authorizing replacement work.

## State and attempt evidence

The MCP tool exposes a discriminated request schema keyed by `request.action` and a structured response schema. Version 1 stores the batch state in `character-mcp-batch-<batch_key>.json`. Its immutable `plan` contains the batch UUID, backend binding hash and ordered members. `plan_sha256` hashes the canonical JSON of that plan. Mutable `admission_authorized` and `mode` record operator authorization and pause. Per-member `progress` tracks attempt counts, retry holds and pending cancellation. Every attempt retains its single-job receipt at `character-mcp-comfy-<submission_key>/job.json` once the generation journal exists. A member can be cancelled while its last attempt still shows why it was pending.

`state_ref` pins the manifest snapshot. Attempt `record_ref` pins the corresponding single-job receipt. Compare the attempt status and recovery text when the batch reports `blocked`, and inspect the member outcomes when it reports `settled`. A settled batch may contain completed, failed and cancelled members.

## Export and rollback

`export_ref` pins `members.json` in a content-addressed, sealed packet under `artifact-packets/generation-batch/`. The packet includes the exact `batch.json` state, all available attempt receipts and verified completed PNGs. Receipt and output paths in the index apply relative to the packet root. The packet permits partial batches, verifies every included file against its pin, and caps payload bytes at 64 MiB per export. Plan smaller batches when projected output exceeds that budget. Export stays inside the job root. Use the existing project export workflow for any separately authorized project destination.

To disable orchestration, pause the batch and restart the disposable application without `--enable-generation-batches`. Preserve the manifest, single-job receipts and packet directories together with their job root. Use single-job status to recover already submitted prompts. Re-enable the flag with the original binding and versioned recipes to inspect or explicitly resume. Budget for retained source PNGs, generation receipts, outputs and each distinct export snapshot.
