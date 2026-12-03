# prepare_candidates

Prepare the next minor-version working batch from the active SET_MANIFEST.json. The call archives selected loose candidates and their recognized sidecars, then seeds the working directory with pinned approved bytes. With project_id, paths are bound-project-relative and release_root and the effective candidate directory must match configured revision_roots and candidate_dirs. Without project_id, paths are relative to the job root.

| execution and action | Required | Inapplicable |
| --- | --- | --- |
| plan / prepare (defaults) | release_root | Omit archive_timestamp and expected_plan_sha256. |
| write / prepare | release_root, execution = write, reviewed archive_timestamp and expected_plan_sha256 | Use the reviewed write_arguments. |
| plan / resume | release_root, action = resume, reviewed archive_timestamp and expected_plan_sha256 | Inspect the matching interrupted batch or completed receipt without writing. |
| write / resume | release_root, execution = write, action = resume, reviewed archive_timestamp and expected_plan_sha256 | Use the matching resume_required write_arguments. |

All modes accept the same selection and working folder options. candidates_path defaults to Candidates under the release. Supply at most one of candidates_path and candidates_root. candidates_root requires project_id. mappings is an optional map from approved basenames to candidate basenames for filenames needing an explicit mapping. Choose at most one of archive_extensions, archive_names or no_archive. Default archive extensions are inferred from approved members, excluding reserved extensions. Choose at most one of sidecar_extensions or no_sidecars. Default sidecars are .json and .xmp. Omit unused lists. The server assigns archive_timestamp in Europe/Ljubljana local time as YYYY-MM-DD-HH-MM.

## Response and handoff

Read structuredContent or its JSON text counterpart. No image is returned. Tool errors use MCP isError with actionable text in content. Resolve stale manifests or same-minute archive collisions before planning again. If a reviewed write was interrupted, first retry its exact arguments.

- status = planned or resume_required provides write_arguments with action = prepare or resume respectively. Use this object exactly.
- status = completed gives archive_index_sha256, verified_archive_count, verified_seed_count, verified_source_count, verified_manifest, verification and drift_paths. verification = completed_with_drift indicates a completed transaction whose current files differ. Check the returned verification before staging any seeds.
- All successful result forms include archive_timestamp, plan_sha256, release_root, candidates_path, release_manifest_path, release_manifest_sha256, release_version, candidate_version, candidate_filename_version, archive_path, archive_index_path, files, seeds, archive_count and seed_count, with project_id in bound-project mode. files[] gives filename, source_path, source_sha256, archived_path and bytes, with apple_double_for where applicable. seeds[] gives published_filename, seed_filename, source_path, seed_path, sha256 and bytes.
- In bound-project mode, pass completed and verified seeds[i].seed_path as stage_project_inputs.inputs[i].project_path and seeds[i].sha256 as expected_sha256. Supply the assigned project_id and job_id to staging.

## Example

The synthetic project has Release/SET_MANIFEST.json with active v1.0 and one pinned member named rear_v.1.0.png. It authorizes Release and Release/Candidates.

~~~json
{"tool":"prepare_candidates","save":"prepare_plan","arguments":{"project_id":"character","release_root":"Release","candidates_root":"Release/Candidates"}}
~~~

~~~json
{"tool":"prepare_candidates","save":"prepare_write","arguments":"$prepare_plan.write_arguments"}
~~~

~~~json
{"tool":"prepare_candidates","save":"prepare_retry","arguments":"$prepare_plan.write_arguments"}
~~~

If a write returns resume_required, use prepare_write.write_arguments instead to resume that interrupted batch. If a write returns completed, a repeat checks the completion record and current files.

For independent project archive readback, pass each completed row's `archived_path`
and `source_sha256` to [inspect_file](inspect_file.md). Set `preview: false` for
indexed AppleDouble or XMP sidecars.
