# get_context

The MCP initialize response directs Character MCP requests to this tool first. It returns a read-only snapshot of the endpoint configuration. Omit `detail` for compact discovery.

```json
{"name":"get_context","arguments":{}}
```

## Compact discovery

The empty call and the following explicit call return the same response:

```json
{"name":"get_context","arguments":{"detail":"compact"}}
```

Read `structuredContent.binding` for the exact IDs and environment. `path_bases` maps applicable entries directly to portable path bases. For example, staging reads from `project_root` and writes to `job_root`. Lifecycle member paths can be relative to `release_root` or `review_packet`. Use the guide for the specific input before making a call.

`tools` lists the callable tools. `enabled_operations` also lists configured project-scoped lifecycle variants (the entries ending with `.with_project_id`). For those variants use the original tool name and supply the bound `project_id`. Check the full response for exact destination and scope grants, disabled capabilities, and limits. Callability and configuration alone do not confer owner approval. `generation_workflows` lists configured workflows. The `solid_color` entry is a connectivity probe, and discovery makes no backend requests.

Send `first_call` on the same connection. It opens the lifecycle runbook on a lifecycle validation endpoint and the canonical protected-edit guide on other bindings.

```json
{"name":"get_tool_guide","arguments":{"tool_name":"character-protected-edit"}}
```

In both response modes, send `guide_calls[selector]` on this connection. The `character-protected-edit` entry opens the workflow. The `character-protected-edit/references/protected-edit.md` entry opens its protected-edit reference. Disposable endpoints also advertise guides for their configured validation mode.

For example, send `guide_calls.acceptance` for the fresh-client runbook or
`guide_calls.export_job_results` on a project binding to open the export and
approval handoff guide. Each entry supplies both the tool name and its arguments.

```json
{"name":"get_tool_guide","arguments":{"tool_name":"export_job_results"}}
```

In full context, `workflows[workflow_id].runtime_state` reports current
backend readiness and stays `unchecked` until a runtime check supplies
independent evidence. Historical synthetic XPU qualification and live
acceptance of the public endpoint are listed separately where recorded.

## Pinned generation readiness

When an operator pins a disposable generation report, compact and full discovery include
`guide_calls.generation_readiness`. Send its call on the same connection:

```json
{"name":"get_tool_guide","arguments":{"tool_name":"generation_readiness"}}
```

The guide shows which recipes are enabled here, which were configured in the disposable
run, and which recorded a verified execution. Missing or invalid evidence yields
unknown test states. The guide includes an exact `inspect_file` call for the full pinned
report. Active backend installation and testing remain unknown, and production
qualification remains unassessed. The server reads only the pinned job file.

To inspect the retained Phase 1A report locally, set `JOB_ROOT` and `PROJECT_CONFIG`
to the disposable run's existing job root and binding file. Run the server on loopback:

```bash
.venv/bin/python server.py --port 8876 --edit-root "$JOB_ROOT" --project-config "$PROJECT_CONFIG" \
  --generation-readiness fixtures/phase129/generation-readiness-d32a8bd66f41bcfb.json \
  d32a8bd66f41bcfb88b08067c5fc79f6fe00c76f7e26c9d436b2b00b7d9351a0
```

Initialize a fresh client at `http://127.0.0.1:8876/mcp`, call `get_context({})`,
then follow the guide call above. With this invocation all nine recipes show
`Enabled here: no` and `Disposable test: verified`. Run the generated
`inspect_file` call and compare its returned SHA-256 with the operator pin.

## Scoped tool summary

After identifying a callable tool, request its summary by exact registered name.

```json
{"name":"get_context","arguments":{"detail":"summary","tool_name":"publish_approved_set"}}
```

The response covers one tool from this binding. Each argument shows its top-level name, whether the schema lists it as required, and its simple JSON type when available. `schema_choices` shows small string enums declared by the schema. For a tagged union with verifiable branches, `discriminator` identifies the nested selector that takes those values. Conditional requirements, nested fields, and effective grants come from the full contract and workflow. For an unresolved or complex type, the summary shows `see_contract`. If the argument list reaches its bounds, `arguments_omitted` is true.

Send `guide_call` for the packaged guide, and use the registered `tools/list` schema for the full input contract. Use full context to check the binding's grants. Summary lookup requires one exact name from `tools` and returns an error for an unavailable tool.

## Disposable validation routing

If `validation.available` is true, add a **separate Streamable HTTP MCP connection** using `validation.connection.url`. Initialize that connection with the MCP `initialize` request and `notifications/initialized`, then send `validation.call` on it as the `tools/call` parameters:

```json
{"name":"open_validation_run","arguments":{}}
```

Opening a run provisions a disposable fixture. Initialize a new Streamable HTTP connection to the returned `endpoint` and send its returned `first_call`. The bootstrap itself also exposes a zero-argument `get_context` with its exact first call.

If routing is unavailable, read `validation.reason` and request the operator's bootstrap URL. A configured URL still needs to be reachable from the calling client. If initialization fails, check that the client can reach the URL and has any required access, or ask the operator for a reachable bootstrap. Record disposable validation as BLOCKED until it is available.

## Full discovery

Request exact grants, public policies, capability details and diagnostic limits explicitly.

```json
{"name":"get_context","arguments":{"detail":"full"}}
```

Clients that previously relied on the default full response can send this call to retain its fields, including the compatibility alias `guides[selector].call`. New callers should use `guide_calls[selector]`.

Read `structuredContent.binding` for the environment and exact project and job IDs. An unbound ID is null. Use the matching tool entry in `path_bases` for scope and the relative-path entries for the origin of each path convention. `destinations` gives project-relative candidate and QC directories and the review packet convention and scope. The default `candidates_path` for approval preparation is `<release_root>/Candidates`. A configured QC bundle policy appears under `authorized_destinations.evidence_bundles`, with the bundle root, group paths and generated Markdown permission. A bound `record_edit` advertises job output and both reference path bases.

`workflows.solid_color` and `workflows.qwen_reference` report their configuration through `enabled`, with submit inputs and defaults. An enabled workflow has `runtime_state: "unchecked"` because this call makes no ComfyUI request. For status polling, pass `action: "status"` and the original `submission_key` to `comfy_generate`.

When a tool reports `binding_mismatch`, send the blocker's `next_call` and use the exact binding from the response.

`capabilities` describes registered inspection, inventory, region analysis, review, exact preview, replay, generation, documentation and edit record support. Each entry supplies `available`, `tool`, an unavailable `reason`, `path_bases`, `file_types` and applicable limits. Discovery also reports whether each scope has an authorized location or mapping. An enabled scope can still report a missing file or directory when opened. Replay's `history_check` indicates whether ComfyUI is configured. Runtime reachability is unchecked.

`job_retention.policy` is `operator_managed` when a job root is bound. Character MCP has no automatic job cleanup. Retention and deletion are controlled by the operator. With no job root, read `job_retention.reason`.

## Effective policies and schema fingerprint

- `policies.lifecycle` reports the default filename policy and the configured `project_publication_version_token` for any project binding. Check `allow_project_lifecycle` for effective authorization to use the bound `project_id` for approval and publication. External derivative grants are exposed only when project lifecycle is enabled. Use an exact project-relative entry from `authorized_release_roots` for authorized operations. Candidate preparation has a separate `prepare_candidates_with_project_id` flag. For the base used when omitting `project_id`, read the tool's entry in `path_bases`.
- `legacy` requires one lowercase dotted `v.X.Y` token for published member filenames. `dotted` and `undotted` require one lowercase `v.X.Y` or `vX.Y` token, respectively, in published member filenames and new or changed derivatives. Release version arguments use `vX.Y` in all modes.
- `external_release_derivatives` lists the exact project-relative path and SHA-256 pairs permitted outside each authorized release root. The object keys are exact release roots. These grants apply to project-scoped publication and still require the usual review and authorization.
- `policies.export` reports whether ordinary Markdown export is enabled and requires request opt-in. Bundle-generated Markdown requires its own bundle setting and a record reference. Find the configured bundle root and groups under `destinations.evidence_bundles`. `policies.asset_mappings_available` indicates whether exact mapped IDs can be discovered. The response exposes availability without enumerating the mapping table.
- `capabilities.validation` appears when `validate_project` is exposed. It gives the repository grant, exact validation release roots, and whether source and transport roots are configured. [Validation setup and calls](validate_project.md)
- `workflows.<id>.limits` reports the enabled workflow's limits. `capabilities` supplies file, batch and preview limits for the corresponding registered tools. Host roots, operator configuration filenames, private asset mappings and backend endpoints are omitted. An operator-designated public validation URL continues to appear under `validation`.

`tool_schema_sha256` hashes the inventory returned by `tools/list`. Sort the tools by name and build an array of objects with `name`, `inputSchema` and `outputSchema` (use JSON null when absent). Recursively sort object keys, retain array order, and serialize as UTF-8 JSON with no extra whitespace or ASCII escaping. Hash those bytes with SHA-256 and encode in lowercase hexadecimal. A change to a tool name or advertised schema changes the fingerprint. Compare the policy fields directly when checking a binding's authorization settings. Refresh context after reconnecting.
