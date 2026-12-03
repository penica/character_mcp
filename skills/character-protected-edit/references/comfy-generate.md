# Local ComfyUI generation

Use `comfy_generate` for the bundled `solid_color` connectivity probe or the opt-in [reference-guided workflow](#reference-guided-generation). For solid color, call with `action: "submit"` and a UUID `submission_key` for the intended job. Optional settings are `workflow_id` (defaults to `solid_color`), integer `width` and `height` (1–512 each, default 64), and `color` (`#RRGGBB`, default `#000000`). Keep the exact key and settings for any submit retry.

Poll or recover a timed-out submit with `action: "status"` and the same `submission_key` alone. Use the response to decide the next action.

| Status | Next action |
| --- | --- |
| `uploading` or `upload_error` | Check the service and retry with the same key, settings, and input bytes. |
| `submitted` | Poll with the same key. |
| `busy` | The queue check found running or pending work before submission. Wait for the queue to clear, then retry submit with the original key and settings. |
| `unavailable` | Check the configured service. For a submit that failed at the queue check, retry with the original key and settings. For an existing submission, resume status polling. |
| `unknown` | Check the key. If it is the intended key and the job is still wanted, retry submit with the original key and settings. |
| `ambiguous` | The server recorded the attempt and acceptance is uncertain. Have the operator inspect ComfyUI queue and history before authorizing a new key. Reusing the key returns the recorded outcome. |
| `output_error` | Check the recorded prompt's output on ComfyUI, then poll status again. |
| `failed` | Execution failed and the record is terminal. Report the failure and have the operator inspect history using `prompt_id`. Any new attempt needs a new key and authorization to submit again. |
| `completed` | Report the saved job record and raw PNG. |

Use `record_path` for the job record, which includes `settings`, `graph`, and `prompt_id` when available. On completion, use `outputs[0].path` and `outputs[0].sha256` for the saved raw PNG. The tool checks the returned PNG's format and dimensions. Review the image separately when requested.

## Reference-guided generation

With `--edit-root`, `--comfy-url`, and `--enable-qwen-reference` enabled, submit `qwen_reference` with three root-relative PNG paths. Slot 1 is the target canvas to edit. Slot 2 is the primary subject or product reference. Slot 3 is the secondary appearance or detail reference. Choose a new UUID for each intended job.

```json
{
  "action": "submit",
  "submission_key": "12345678-1234-4234-8234-123456789abc",
  "workflow_id": "qwen_reference",
  "target_path": "target.png",
  "reference_paths": ["primary.png", "secondary.png"],
  "prompt": "Update the accessory on the target using the primary reference and match the surface detail in the secondary reference.",
  "seed": 0,
  "steps": 25
}
```

Supply a nonempty prompt, an optional unsigned 64-bit seed (default 0), and optional steps from 1 to 50 (default 25). Leave out the solid-color settings `width`, `height`, and `color`. On retry, keep the same settings, source PNG bytes, and key.

Use the same key to check status.

```json
{
  "action": "status",
  "submission_key": "12345678-1234-4234-8234-123456789abc"
}
```

Use `status`, `prompt_id`, and `record_path` to track the job. The record retains `settings`, `inputs` with slot, role, source path and SHA-256, and the executed `graph`. When `status` is `completed`, `outputs[0].path` and `outputs[0].sha256` identify the raw PNG candidate. Route the candidate to review for owner approval.
