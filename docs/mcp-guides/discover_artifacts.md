# discover_artifacts

Call `get_context({"detail":"full"})` for the exact discovery scopes. The tool is available with an operator-bound project and job. Read `capabilities.discovery.scopes` for availability and `authorized_destinations` for the configured project-relative roots. All calls are read-only.

| `scope` | `path` or `asset_id` | Returned evidence |
| --- | --- | --- |
| `release` | Exact configured `revision_roots` path. Omit `path` when exactly one root is configured. | Active `SET_MANIFEST.json` path, SHA-256, version, declared approval and scope, and ordered members with paths, declared metadata and verification. |
| `candidate` | Configured candidate directory or a descendant. Omit `path` when exactly one root is configured. | Immediate directories and files. Follow directory entries to find batches, views and revisions under the project's own naming convention. |
| `qc` | Configured QC directory or a descendant. Omit `path` when exactly one root is configured. | Immediate directories and files. Follow directories to the relevant QC evidence. |
| `job` | Optional job-relative directory. Omit `path` for the job root. | Immediate job directories and files, including supported receipt and image suffixes. |
| `asset` | Exact `asset_id` from the operator mapping. | Mapped project path, pinned and observed SHA-256, verification and configured authority. |
| `registry` | Omit `path` and `asset_id`. | Project-wide registry catalogue with project-relative paths and verified file hashes. |

Release metadata comes from the manifest, including explicit member scopes when present. A release manifest with an explicit inactive or unsupported approval status is blocked. Legacy manifests may omit approval metadata. A candidate, QC, or job directory entry carries path information only. Use release or mapped authority evidence when making an approval decision.

`limit` defaults to 8 and accepts 1–8. `offset` defaults to 0 and accepts 0–4096. Use `next_offset` until it is null. Directory pages sort by exact name and release pages use manifest order. The directory result counts unsafe, ambiguous, unsupported and nonregular entries in `skipped`. Each page is a fresh read. Restart from offset zero if the directory or manifest changes between calls.

Discovery accepts paths of up to 32 components and 4096 UTF-8 bytes. Each directory scanned under a bound root may contain up to 4096 entries. The release manifest is limited to 1 MiB and 4096 members. The file snapshot limit is 16 MiB per file. Directory listings include PNG, JPEG, WebP, JSON and Markdown by suffix. Hashing verifies the encoded bytes and does not decode content. Use `inspect_file` for supported native content and preview.

A successful response has `status: "ok"`, `scope`, `path_base`, `directory`, `entries`, `total` and `next_offset`. Release results also have `manifest`, and directory results have `skipped`. Directory rows carry `kind: "directory"` and `path`. File rows report `verification` and, when a snapshot succeeded, `sha256` and `bytes`. Release and Asset rows include `expected_sha256` and `authority`. A `verified` row confirms a stable read and a match when an expected pin exists. Treat `hash_mismatch`, `file_changed`, `file_unavailable`, `ambiguous_path` and `oversize` as blockers for using that row. A failed call returns `status: "blocked"`, `code` and `message`. Check the exact spelling and binding, or ask the operator to restore the file or correct the pin.

## Explicit Asset resolution

Use the exact Asset MCP `asset_id` from the authorized category listing or verified metadata. Character MCP accepts portable short IDs and existing path-shaped PNG IDs. An ID that looks like a path still requires an exact operator mapping. The mapping establishes the project-relative path and expected bytes. Compare the returned `expected_sha256` and verified `sha256` with Asset MCP metadata when available. For staging, pass `asset_id` and `expected_sha256` with a role. For inspection, use the mapped `path` with `root: "project"`.

For an unmapped ID, ask the operator for a mapping or obtain the exact authorized project-relative path and independent pin, then use `inspect_file` or a `stage_project_inputs` plan with that pair. An Asset namespace and a Character project root can have different path bases. Character MCP never translates prefixes or guesses filenames. It performs local discovery only, so an Asset MCP outage or a category listing with zero results does not prevent bound discovery.

## Synthetic fixture calls

Open a fresh validation fixture as described in the acceptance guide, then run these calls on its job endpoint. The fixture has a prop release with a separate candidate directory.

```json
{"name":"get_context","arguments":{"detail":"full"}}
{"name":"discover_artifacts","arguments":{"scope":"release","path":"Props/Travel Kit","limit":1}}
{"name":"discover_artifacts","arguments":{"scope":"release","path":"Props/Travel Kit","offset":1}}
{"name":"discover_artifacts","arguments":{"scope":"candidate","path":"Working/Travel Kit"}}
{"name":"discover_artifacts","arguments":{"scope":"qc"}}
{"name":"discover_artifacts","arguments":{"scope":"job","path":"fixtures","limit":2}}
{"name":"discover_artifacts","arguments":{"scope":"asset","asset_id":"props/case.png"}}
```

The first release row gives the case member's project-relative `path` and `sha256`. Copy the values into `inspect_file` as `path` and `expected_sha256` with `root: "project"`.

## Project registry discovery

Call `discover_artifacts({"scope":"registry"})` on the existing project
connection. Follow `next_offset` to enumerate the configured catalogue. Open
each JSON or Markdown entry with `inspect_file` using `root: "project"` and
the returned `path` and `sha256` as `expected_sha256`. Operators configure
the read catalogue with `registry_paths`. The catalogue grants read
discovery. For writes, use the separate exact governance grants advertised
in full context and the applicable plan and owner approval.

For larger JSON documents, pass `json_offset: 0` to `inspect_file`. Read
`json_page.next_offset` until it is null. Keep using the original file pin
so a changed registry cannot mix snapshots across pages. Use `json_field`
to page an exact top-level array or object within a registry. Each page
returns up to `json_limit` entries within the response budget.
