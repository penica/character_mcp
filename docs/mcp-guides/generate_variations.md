# generate_variations

On a job endpoint with `--enable-text-to-image`, use this tool to generate up
to four raw candidates with the qualified `text_to_image` recipe
(`flux2_klein_9b_v1`). The [single-job guide](comfy_generate.md#flux2-klein-text-to-image)
documents the recipe, prompt and size limits, runtime evidence, and receipt
verification. The tool schema lists the supported workflow.

Generate a group UUID. Supply a count from 1 through 4 and the FLUX prompt.
Width and height default to 512, steps to 12, and seed to 0. For zero-based
variation index `i`, the server assigns seed `seed + i` and derives the same
child UUID from the group UUID and index on every call. The last seed must fit
in an unsigned 64-bit integer.

```json
{
  "request": {
    "action": "submit",
    "group_key": "df7f500a-937b-4393-9c95-abf2c51a37fc",
    "workflow_id": "text_to_image",
    "prompt": "A teal ceramic cube on a neutral tabletop",
    "count": 3,
    "seed": 42
  }
}
```

Each submit refreshes existing receipts and can admit one waiting child through
the standard ComfyUI queue check. Admission shares the single-job lock within
the same job root. Repeat submit with the original settings
after the active child finishes. A busy queue or a preflight dependency issue
can be retried after it clears. A terminal child failure leaves later children
eligible for admission. Once every child finishes, the group reports
`completed`, `partial_failure`, or `failed`. During generation, read each
child's status, error, and recovery alongside the group status.

```json
{
  "request": {
    "action": "status",
    "group_key": "df7f500a-937b-4393-9c95-abf2c51a37fc"
  }
}
```

Status refreshes existing jobs and may save completed outputs. Admission
requires submit. Keep the job root across restarts. `group_ref` pins the
immutable normalized request and recipe template. A changed request using the
same UUID returns `conflict`. Use the original request to resume, or choose a
new UUID for different settings. An ambiguous child blocks further admission
until matching backend history resolves it. Poll using the same group UUID
and ask the operator to inspect the recorded prompt UUID if history stays
absent. Preserve the manifest and child records as the recovery state.

Each completed variation returns a `record_ref` for the standard
`artifact_verify_replay` live-receipt workflow and `job.outputs` with the raw
PNG path and SHA-256. Use those job-relative paths as inputs to
[review_images](review_images.md) for comparison. For placement and owner
review, follow the [protected edit workflow](protected_edit.md).
