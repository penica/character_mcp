# Validate a bound project

`validate_project` checks a disposable project's files or a single release and its
linked archives. It reports technical findings. Run it after the release files
and documentation have settled. The scan is a sequence of bounded snapshots.

## Operator configuration

Start with `--edit-root /tmp/job --project-config /tmp/project-config.json`.
Place the configuration outside the disjoint project and job directories. Add
this optional object to the existing project configuration.

```json
{
  "validation": {
    "repository": true,
    "release_roots": ["Releases/Body"],
    "external_derivatives": {
      "Releases/Body": {
        "Presentation/body-strip.png": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
      }
    },
    "source_root": "/tmp/source",
    "transport_root": "/tmp/transport"
  }
}
```

By default, repository validation is disabled and the release list is empty.
Each release grant must exactly match a `revision_roots` entry. A current
derivative outside the release requires its exact project-relative path and
SHA-256 in `external_derivatives` for that release. Replace the illustrative
hash with the actual pin. These read grants are independent of publication.
The source and transport roots are individually optional, absolute operator
paths disjoint from the project and job. Missing roots and inventory files
produce unavailable findings. Project documents cannot override the roots.
`get_context` shows validation grants and which optional roots are configured.

## Tool calls

```json
{
  "project_id": "sample-project",
  "scope": {"mode": "release", "release_root": "Releases/Body"},
  "persist": true
}
```

Use `{"mode":"repository"}` as the scope for a repository scan. It includes
release checks only for the granted release roots. Release mode reads the active
manifest, its authorized payloads, and the archive chain linked through
`supersedes`. Archive versions resolve under the same release's
`Approved/<version>`. Modern archive entries are reconciled with the archived
manifest and publication archive index. Legacy archive pins and manifest-derived
members are checked where available. An unpinned legacy manifest produces an
unavailable finding.

Native derivative entries can declare ordered `panels` with a
`published_filename`, `member_id`, or `angle_degrees`, and half-open
`box_xyxy` coordinates. The validator reopens each source and compares the
derivative crop's pixels, mode and ICC profile. It supports the legacy Daisy
edge-to-edge angle order and explicit `LANCZOS` resampling declarations. A
declared overview or native strip without panel metadata reports the missing
verification. Unrecognized or missing layout data needs an explicit declaration
in the release manifest.

Repository mode checks filesystem inventory, JSON and Python syntax, local
Markdown links, checksum coverage, asset registry payloads and references,
reconstruction-required paths and external originals. It retains Daisy's
checksum exclusions for the review ZIP, events handover, administrative
subtrees and bytecode caches. VCS metadata and virtual environments are
also excluded. Source TSV audit requires the exact source file set.
Transport TSV audit checks listed files. Both use `source_path`, `size` and
`sha256` columns in the respective `99_Reconstruction/*_INVENTORY.tsv`.
Live dependencies are reported as unavailable. Python sources are parsed as
data. Project scripts are never executed.

## Read and compare a report

The response provides overall `status`, per-check status and checked item
counts, severity totals, and up to 200 findings. A finding gives its
`check_id`, `code`, `severity`, portable `root` and `path`, optional
`detail`, and a stable fingerprint. A null path identifies a check or root
without a specific file. `unavailable_checks` includes checks that have any
unavailable findings, even when they also failed. An error yields `fail`.
Unavailable checks without errors yield `incomplete`. The remaining statuses
are `pass_with_warnings` and `pass`.

`persist` defaults to false. With true, reuse `evidence.path` and
`evidence.sha256` in `inspect_file` with `root: "job"` and `preview: false`.
The sealed JSON under `artifact-packets/project-validation/` contains the result
before the evidence reference is attached. Repeating an unchanged result
returns the same pin.

To compare, pass the saved reference as `baseline: {"path": "…", "sha256": "…"}`
using the same project and scope. The report retains the findings and status.
Retained fingerprints are marked `known` or `new`. When the earlier report
omitted findings, unmatched fingerprints are `unknown`. Baseline comparison
does not infer resolution from absence.

The scan budget is 20,000 traversal entries and read operations combined and
2 GiB of bytes read plus charged PNG pixels and ZIP expansion. Individual
limits are 4 MiB for text, 256 MiB for streamed files, 64 MiB for ZIP and PNG
snapshots, 32 Mi pixels per PNG, 512 files per release, 32 panels per derivative,
and 32 linked archives. Exhaustion is reported as an unavailable scan. Results
include counts for findings omitted by the response limit.
