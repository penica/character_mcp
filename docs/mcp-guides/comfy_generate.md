# comfy_generate

Use this tool only on an endpoint where generation is configured. `solid_color` is the default bundled connectivity probe. `qwen_reference` requires explicit operator enablement and the matching ComfyUI nodes and models. Check the discovered `workflow_id` choices. The bundled workflows construct their own graphs. Callers cannot supply graphs, job IDs, output paths or node overrides.

For submit, generate a fresh UUID as `submission_key` for each new request. For `solid_color`, optional `width` and `height` range from 1 through 512 and default to 64. `color` defaults to black and must be `#RRGGBB`. Omit the Qwen fields. The UUID below is for a disposable fixture.

<!-- example: solid comfy_generate -->
```json
{
  "action": "submit",
  "submission_key": "aaecb9db-197f-468a-8fe3-5592d83cc64b",
  "workflow_id": "solid_color",
  "width": 3,
  "height": 2,
  "color": "#c86e32"
}
```

For `qwen_reference`, supply `target_path`, exactly two ordered `reference_paths` (primary then secondary), and a nonblank `prompt`. Paths are relative to the edit root and point to single-frame PNGs. The tool captures and uploads source bytes in target, primary, secondary order. Seed is an unsigned 64-bit integer, default 0. Steps is an integer from 1 through 50, default 25. Omit width, height and color. The UUID below is for a separate disposable job.

<!-- example: qwen comfy_generate -->
```json
{
  "action": "submit",
  "submission_key": "919751cb-3bb6-4911-908f-d857159217f4",
  "workflow_id": "qwen_reference",
  "target_path": "base.png",
  "reference_paths": ["donor.png", "padded.png"],
  "prompt": "Make the object green."
}
```

Poll with the returned key, omitting generation options and workflow selection (explicit default `solid_color` is accepted even when looking up a Qwen job). For Qwen use `${qwen.submission_key}` in place of the solid key.

<!-- example: solid_status comfy_generate -->
```json
{
  "action": "status",
  "submission_key": "${solid.submission_key}"
}
```

Read `structuredContent` or the matching JSON text block. Use `status` and `recovery` when present. A recorded job supplies `record_path`, normalized `settings`, `seed`, and `inputs` with each snapshot's file hash and role. A pending prompt has `status: "submitted"` and a `prompt_id`. On completion, `outputs[0].path` and `outputs[0].sha256` pin the retained raw PNG, and `graph` identifies the submitted graph. A status call may download and retain that output. There is no inline image block. Use the path as `align_reference.source_path` when placing a crop, and trace the raw, aligned and protected result hashes separately. Downloads are byte-exact. Size is verified for solid_color. Inspect Qwen output dimensions before selecting placement geometry.

Retry busy queue or submit-time connectivity failures with the same key and arguments. During an upload interruption, retry submit with the same key, settings and PNG bytes. Poll for submitted jobs, including recoverable lookup or output errors. An ambiguous prompt submission is durable and never resubmitted with the same key. Inspect ComfyUI queue and history before authorizing a new UUID. Unknown means the job key has no local record. Failed means ComfyUI reported a terminal execution error. An identical completed submit or status reuses the recorded job. A Qwen submit retry checks original input pins even after completion, while status uses the record.

Completed Qwen results include `record_ref`, the path and SHA-256 of the
retained server record. Copy it directly into `regional_generation` restore
as `job_pin`, or into `artifact_verify_replay` as `receipt_ref`.
See [regional generation](regional_generation.md) for the placement workflow.

For completions without `record_ref`, hash the bytes at `record_path` and give that path and hash as `artifact_verify_replay.receipt_ref` using `check_kind: "live_receipt"` and `expected_prompt_id` from `prompt_id`. The receipt must be completed and its pinned PNGs retained. Use `check_history: true` only to request an additional GET-only history check. Read local verification in `metrics.local_check` and optional history match in `live_history`. The verifier computes a canonical graph SHA-256 and separate file and pixel hashes. A staged packet is inert. Receipt verification performs no submission and establishes provenance for the retained output.

<!-- example: receipt artifact_verify_replay -->
```json
{
  "task_id": "solid-guide-receipt",
  "check_kind": "live_receipt",
  "receipt_ref": {
    "path": "${solid_status.record_path}",
    "sha256": "${solid_receipt.sha256}"
  },
  "expected_prompt_id": "${solid_status.prompt_id}",
  "check_history": true
}
```

Here `solid_receipt.sha256` is the independently read file hash for `solid_status.record_path`. Keep the returned `plan_sha256` if you want to repeat with `execution: "write"` and `expected_plan_sha256` to persist evidence.

<!-- example: generated align_reference -->
```json
{
  "source_path": "${solid_status.outputs.0.path}",
  "target_width": 11,
  "target_height": 9,
  "placement": {"crop_box": [4, 3, 7, 5]}
}
```

For a native crop that will be restored and reviewed through protected edit,
see [protected regional Qwen reference generation](regional_generation.md).
