# Prepare candidates and seal an owner-review packet

Both tools require a server started with `--edit-root`. Use forward-slash paths relative to that root, including when a working folder is supplied separately. Both tools default to read-only `execution: "plan"`. Review the planned inputs and outputs, then call the same tool with the entire returned `write_arguments` object. Save that object before writing so you can retry after a disconnect.

## Prepare the next working batch

Call `prepare_candidates` with these arguments for the synthetic fixture below.

```json
{
  "release_root": "Release"
}
```

The tool reads `SET_MANIFEST.json` and verifies the hashes of the published members before planning next-minor seeds. `candidates_path` defaults to the release's `Candidates` directory. A fresh plan uses the current Europe/Ljubljana minute and returns it as `archive_timestamp`. For filenames the tool cannot bump automatically, pass `mappings` as an object mapping published basenames to new seed basenames with the next canonical `v.X.Y` token.

By default, archive selection uses eligible extensions inferred from published members. Supply one of `archive_extensions`, `archive_names`, or `no_archive: true` to override selection. Matching JSON and XMP sidecars are included by default. Use `sidecar_extensions` or `no_sidecars: true` to change this behavior. Matching AppleDouble entries travel with their selected assets.

- `status: "planned"` returns `release_version`, `candidate_version`, `candidate_filename_version`, normalized `release_root` and `candidates_path`, `release_manifest_path` and `release_manifest_sha256`, and `archive_path` and `archive_index_path`. Each `files` row includes `source_path`, `archived_path`, `source_sha256`, and `bytes`. Each `seeds` row includes `source_path`, `seed_path`, `sha256`, and `bytes`. Check `archive_count` and `seed_count` against the requested batch.
- Call `prepare_candidates` with the returned `write_arguments` after review. It includes `execution: "write"`, `action: "prepare"`, the normalized inputs, the exact `archive_timestamp`, and `expected_plan_sha256` copied from `plan_sha256`.
- After a write error or lost response, repeat the same reviewed write. If the response is `status: "resume_required"`, call `prepare_candidates` with its returned `write_arguments`. Those arguments use `execution: "write"` and `action: "resume"` with the original timestamp, digest, and normalized inputs. Retry those resume arguments if the resume response is lost. For a stale plan before a batch starts, run and review a fresh plan.
- `status: "completed"` returns `archive_index_sha256`, `verified_archive_count`, `verified_seed_count`, `verified_source_count`, `verified_manifest`, `verification`, and `drift_paths` alongside the batch identity and artifact paths. `verification: "verified"` means the archive, seeds, and approved inputs matched. A completed retry can return `completed_with_drift` when files have since changed. Report the listed paths and preserve later edits.

## Seal the exact selection

Use the owner's exact ordered selection and revisions. Supply `expected_member_ids` with exactly the selected IDs. Pin every source by hashing the file bytes. Regular candidates come from the working directory outside archive and review areas. For each carry-forward, use `carry_forward: true`, the exact published source path and hash from the active release, and the top-level `expected_current_manifest_sha256` pin.

Call `prepare_approval_set` with these arguments after preparing the fixture candidate.

```json
{
  "release_root": "Release",
  "release_version": "v1.2",
  "expected_member_ids": ["mesh"],
  "selection": [
    {
      "member_id": "mesh",
      "source_path": "Release/Candidates/mesh_v.1.2.glb",
      "source_revision": "seed",
      "sha256": "90795d05e46eba2964d79dfc24c8fea1647c95cac74c05548b71f5b5d9ede30e",
      "published_filename": "mesh-final_v.1.2.glb"
    }
  ]
}
```

`candidates_path` defaults to the release's `Candidates` directory. Each intended published basename must include one canonical version token, such as `v.1.2` for `release_version: "v1.2"`. Review-copy basenames and intended published basenames must be distinct across the packet. For selected PNGs, optionally supply an ordered `overview` array of `{"member_id": "front", "label": "Front"}` objects. An overview can cover a subset of the selected members.

- The plan returns `state: "planned"`, `selection_id`, `plan_sha256`, `packet_path`, `review_manifest_path`, `review_manifest_sha256`, the predicted `manifest`, and `write_arguments`. The selection ID hashes the canonical normalized selection specification, including ordering and overview. A changed specification produces a new packet ID.
- Call `prepare_approval_set` with the returned `write_arguments`. It includes the normalized selection and `execution: "write"` with `expected_plan_sha256`. A successful write returns `state: "completed"` with the same packet identity. Repeat that exact write after a lost response. The retry rechecks the pinned sources and verifies an existing packet before returning it. For changed inputs, review a fresh plan with the intended pins. If the packet itself fails verification, report the conflict and preserve the packet for inspection.
- Give the owner the packet path and manifest hash so their decision can name the exact packet. The completed packet is pending owner review.

### REVIEW_MANIFEST.json version 1

The packet lives at `<working>/_For_Approval/vX.Y/<selection_id>/`. The tool response uses job-root-relative paths, while paths for the packet's member copies and overview are relative to the packet.

| Field | Value |
| --- | --- |
| `schema_version`, `state` | Integer `1` and string `pending_owner_review`. |
| `selection_id`, `release_version` | Packet identity and intended release version. |
| `release_root`, `candidates_path`, `expected_member_ids` | Normalized roots and sorted expected IDs. |
| `expected_current_manifest_sha256` | Active manifest pin or JSON null. |
| `members` | Ordered selection. Each member has `member_id`, `source_path`, `source_revision`, `sha256`, `size_bytes`, `review_copy_path`, `published_filename`, and `carry_forward`. The copy preserves the source basename under `members/`. |
| `members[].carry_forward_proof` | Present for carry-forwards, with `manifest_path`, `manifest_sha256`, `published_filename`, and `sha256`. The manifest path is job-root-relative. |
| `overview` | Present when requested. Contains ordered `panels` with IDs and labels, plus the PNG's `path`, `width`, `height`, and `sha256`. |

`review_manifest_sha256` pins the encoded manifest bytes. Version 1 uses canonical UTF-8 JSON with sorted object keys, compact separators, and preserved array order. Keep the returned manifest hash alongside `selection_id` and the manifest path.

## Verify with a disposable fixture

From the checkout, create a fixture and start the local server. The placeholder mesh contains literal bytes for testing the non-image path.

```bash
lifecycle_fixture="$(mktemp -d)"
.venv/bin/python - "$lifecycle_fixture" <<'PY'
from hashlib import sha256
import json
from pathlib import Path
import sys

release = Path(sys.argv[1]) / "Release"
work = release / "Candidates"
work.mkdir(parents=True)
data = b"approved mesh\n"
name = "mesh_v.1.1.glb"
(release / name).write_bytes(data)
(work / "old.glb").write_bytes(b"previous candidate\n")
(release / "SET_MANIFEST.json").write_text(json.dumps({
    "release_version": "v1.1",
    "status": "approved_active",
    "members": [{"member_id": "mesh", "published_filename": name,
                 "sha256": sha256(data).hexdigest()}],
}), encoding="utf-8")
PY
.venv/bin/python server.py --port 8876 --edit-root "$lifecycle_fixture"
```

In a Streamable HTTP client, initialize at `http://127.0.0.1:8876/mcp`, check `tools/list` for both lifecycle tools, and send the two plan calls above, each followed by its returned write arguments. Repeat both writes after reconnecting.

- The candidate receipt reports `verified_archive_count: 1` and `verified_seed_count: 1`. Its `archive_index_path` is `Release/Candidates/Archive/<archive_timestamp>/ARCHIVE_INDEX.json`.
- The review receipt has `selection_id` equal to `f54c9eb56ea0240c301ed9241ccffecb86db145259488c1ea8f6a62217d421af` and `review_manifest_sha256` equal to `8778e2944d3f09f5061498cdd6a6af2bd3a10c4e7b4605839dee84acfe5f1942`. Open the version 1 manifest and verify `members/mesh_v.1.2.glb` against the SHA-256 from the selection.

From the checkout, `.venv/bin/python -m unittest discover -s tests -p test_streamable_http.py -v` also covers discovery without an edit root, an interrupted candidate write, and a PNG review packet with an overview.
