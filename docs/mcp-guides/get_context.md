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

## Effective policies and schema fingerprint

- `policies.lifecycle` reports the default filename policy and the configured `project_publication_version_token` for any project binding. Check `allow_project_lifecycle` for effective authorization to use the bound `project_id` for approval and publication. External derivative grants are exposed only when project lifecycle is enabled. Use an exact project-relative entry from `authorized_release_roots` for authorized operations. Candidate preparation has a separate `prepare_candidates_with_project_id` flag. For the base used when omitting `project_id`, read the tool's entry in `path_bases`.
- `legacy` requires one lowercase dotted `v.X.Y` token for published member filenames. `dotted` and `undotted` require one lowercase `v.X.Y` or `vX.Y` token, respectively, in published member filenames and new or changed derivatives. Release version arguments use `vX.Y` in all modes.
- `external_release_derivatives` lists the exact project-relative path and SHA-256 pairs permitted outside each authorized release root. The object keys are exact release roots. These grants apply to project-scoped publication and still require the usual review and authorization.
- `policies.export` reports whether ordinary Markdown export is enabled and requires request opt-in. Bundle-generated Markdown requires its own bundle setting and a record reference. Find the configured bundle root and groups under `destinations.evidence_bundles`. `policies.asset_mappings_available` indicates whether exact mapped IDs can be discovered. The response exposes availability without enumerating the mapping table.
- `workflows.<id>.limits` reports the enabled workflow's limits. `capabilities` supplies file, batch and preview limits for the corresponding registered tools. Host roots, operator configuration filenames, private asset mappings and backend endpoints are omitted. An operator-designated public validation URL continues to appear under `validation`.

`tool_schema_sha256` hashes the inventory returned by `tools/list`. Sort the tools by name and build an array of objects with `name`, `inputSchema` and `outputSchema` (use JSON null when absent). Recursively sort object keys, retain array order, and serialize as UTF-8 JSON with no extra whitespace or ASCII escaping. Hash those bytes with SHA-256 and encode in lowercase hexadecimal. A change to a tool name or advertised schema changes the fingerprint. Compare the policy fields directly when checking a binding's authorization settings. Refresh context after reconnecting.
