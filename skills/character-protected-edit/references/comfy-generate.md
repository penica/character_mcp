# Local ComfyUI generation

Use `comfy_generate` for the bundled `solid_color` workflow. Call with `action: "submit"` and a UUID `submission_key` for the intended job. Optional settings are `workflow_id` (defaults to `solid_color`), integer `width` and `height` (1–512 each, default 64), and `color` (`#RRGGBB`, default `#000000`). Keep the exact key and settings for any submit retry.

Poll or recover a timed-out submit with `action: "status"` and the same `submission_key` alone. Use the response to decide the next action.

| Status | Next action |
| --- | --- |
| `submitted` | Poll with the same key. |
| `busy` | The queue check found running or pending work before submission. Wait for the queue to clear, then retry submit with the original key and settings. |
| `unavailable` | Check the configured service. For a submit that failed at the queue check, retry with the original key and settings. For an existing submission, resume status polling. |
| `unknown` | Check the key. If it is the intended key and the job is still wanted, retry submit with the original key and settings. |
| `ambiguous` | The server recorded the attempt and acceptance is uncertain. Have the operator inspect ComfyUI queue and history before authorizing a new key. Reusing the key returns the recorded outcome. |
| `output_error` | Check the recorded prompt's output on ComfyUI, then poll status again. |
| `failed` | Execution failed and the record is terminal. Report the failure and have the operator inspect history using `prompt_id`. Any new attempt needs a new key and authorization to submit again. |
| `completed` | Report the saved job record and raw PNG. |

Use `record_path` for the job record, which includes `settings`, `graph`, and `prompt_id` when available. On completion, use `outputs[0].path` and `outputs[0].sha256` for the saved raw PNG. The tool checks the returned PNG's format and dimensions. Review the image separately when requested.
