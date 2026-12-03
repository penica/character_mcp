# get_context

The MCP initialize response directs Character MCP requests to this tool first. It takes no arguments and returns a read-only snapshot of the endpoint configuration.

```json
{"name":"get_context","arguments":{}}
```

Read `structuredContent.binding` for the environment and exact project and job IDs. An unbound ID is null. Use the matching tool entry in `path_bases` for scope and the relative-path entries for the origin of each path convention. `destinations` gives project-relative candidate and QC directories and the review packet convention and scope. The default `candidates_path` for approval preparation is `<release_root>/Candidates`. A configured QC bundle policy appears under `authorized_destinations.evidence_bundles`, with the bundle root, group paths and generated Markdown permission. A bound `record_edit` advertises job output and both reference path bases.

`workflows.solid_color` and `workflows.qwen_reference` report their configuration through `enabled`, with submit inputs and defaults. An enabled workflow has `runtime_state: "unchecked"` because this call makes no ComfyUI request. For status polling, pass `action: "status"` and the original `submission_key` to `comfy_generate`.

To read a guide, send `guides[tool_name].call` on this connection. If `validation.available` is true, connect using `validation.connection` and send `validation.call` on that bootstrap connection. Otherwise read `validation.reason`. A configured connection is reported without a reachability check.

When a tool reports `binding_mismatch`, send the blocker's `next_call` and use the exact binding from the response.

For a protected edit, send `guides["character-protected-edit"].call`. It loads the canonical workflow. To fetch a linked reference such as `references/protected-edit.md`, send `guides["character-protected-edit/references/protected-edit.md"].call` when you need it.

`capabilities` describes registered inspection, inventory, region analysis, review, exact preview, replay, generation, documentation and edit record support. Each entry supplies `available`, `tool`, an unavailable `reason`, `path_bases`, `file_types` and applicable limits. Discovery also reports whether each scope has an authorized location or mapping. An enabled scope can still report a missing file or directory when opened. Replay's `history_check` indicates whether ComfyUI is configured. Runtime reachability is unchecked.

`job_retention.policy` is `operator_managed` when a job root is bound. Character MCP has no automatic job cleanup. Retention and deletion are controlled by the operator. With no job root, read `job_retention.reason`.
