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
    "legacy_archive_manifest_pins": {
      "Releases/Body": {
        "Releases/Body/Approved/v1.0/SET_MANIFEST.json": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
      }
    },
    "work_budget": {
      "max_entries": 30000,
      "max_read_bytes": 8589934592,
      "max_hash_file_bytes": 2147483648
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
`get_context({"detail":"full"})` shows validation scope grants, the effective work budget and which
optional roots are configured.

For a linked legacy archive without a manifest digest, configure the exact
release key, canonical project-relative manifest path and independently
reviewed lowercase SHA-256. The grant applies only when the release's archive
chain links that manifest. Validation checks the digest on a fresh no-symlink
read before parsing and then checks the archived version and payloads.
A conflicting manifest digest in the archive pointer fails validation.
Modern indexed archive pointers still require their own consistent metadata
and index. Replace the illustrative digest before use.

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
Transport TSV audit checks listed files. Both original inventories use
`source_path`, `size` and `sha256` columns in the respective
`99_Reconstruction/*_INVENTORY.tsv`. Missing operator grants for source or
transport and unchecked live dependencies are reported as unavailable, even
when the local scan exhausts its budget.

Broken Markdown links produce warnings in registered historical or
superseded documents and in either file of a byte-verified release
compatibility copy. Other broken local links produce errors. The link sweep
excludes Markdown under Staging and Assemblies. The validator can check
whether an explicitly linked, excluded in-root path exists without scanning
the excluded tree or following symlinks. Python sources are parsed as data.
Project scripts are never executed.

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

Each validation call shares one operator-configured budget across all its
checks, including configured external inventories and linked releases.
All budget fields are optional positive integers.

| `work_budget` field | Default | Maximum | What it bounds |
| --- | ---: | ---: | --- |
| `max_entries` | 20,000 | 100,000 | Traversal entries, inventory rows and file read operations |
| `max_read_bytes` | 2 GiB | 64 GiB | Snapshot bytes, PNG pixel charges and ZIP expansion. Repeated reads are charged again. |
| `max_hash_file_bytes` | 256 MiB | 16 GiB | Each pinned file hashed in blocks of up to 1 MiB |

Validation reserves the file's byte charge before reading, checks the open
file for changes and reopens the path to verify its identity. An oversized
input produces `input_exceeds_limit`. Exhausting the shared budget stops the
scan and reports `scan_budget_exhausted` with the exhausted field in
`detail`. A partial scan is `incomplete` unless it already found errors, in
which case it is `fail` with an unavailable scan.

The hash limit applies to checksum, asset, release and external inventory
pins. For registered ZIPs, the same limit applies separately to the encoded
file and total declared expansion. CRC verification supports stored and
Deflate members, with a 4 MiB central-directory read cap and a 20,000-member
cap. The verifier hashes and reads from the same open snapshot in bounded
blocks, charges compressed reads and expansion to the shared budget, and
extracts no files. A checksum-only ZIP gets a byte digest check.
Other fixed limits include 4 MiB for text, 64 MiB and 32 Mi pixels per PNG,
512 files per release, 32 panels per derivative, and 32 linked archives.
Results include counts for findings omitted by the response limit.

Release validation checks the encoded-content IDs of reopened published members
when their manifest declares an asset ID policy. For the active release it also
checks policy agreement and exact registry grants. A compatible working row, a
granted new row awaiting registration, or an approved identical predecessor
awaiting a path update produces `registry_registration_pending`. Missing
registration without an authorized row, conflicting identity or paths, and
inconsistent predecessor links are errors. Archived releases with an identity
policy use the policy recorded in their archived manifest. Legacy manifests
continue through the existing byte, archive and derivative checks.

For manifest-backed regional grants, the validator reopens the pinned owner
decision and checks its member and registry destination bindings. An absent row
reports pending registration. An existing row must match the verified member,
configured metadata and active manifest approval evidence.
