"""Generate disposable governance documents, exact pins, and MCP plan calls."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from PIL import Image

RELEASE = "01_Character_Masters/Example Body"
CANDIDATE_DIR = f"{RELEASE}/Candidates"
QC_DIR = f"{RELEASE}/QC"
CANDIDATE = f"{CANDIDATE_DIR}/Example_Back_v.1.2-r03.png"
QC = f"{QC_DIR}/Rear review/report.json"
REGISTRY = "MASTER_ASSET_REGISTRY.json"
STATUS = "10_Development/DEVELOPMENT_STATUS.md"
DECISION_LOG = "00_Project_Management/Decision_Log.md"
APPROVALS = "00_Project_Management/Approval_Registry.md"
TARGETS = {
    "register_candidate": f"{CANDIDATE_DIR}/REVIEW.md",
    "register_qc": f"{QC_DIR}/Rear review/REVIEW.md",
    "development_status": STATUS,
    "decision": DECISION_LOG,
    "update_registry": REGISTRY,
}


def _write(root, relative, text):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def provision_governance_fixture(root):
    root = Path(root).absolute()
    root.mkdir()
    project = root / "project"
    job = root / "job"
    job.mkdir()
    for path in TARGETS.values():
        _write(project, path, "# Synthetic project record\n")
    _write(project, STATUS, "# DEVELOPMENT STATUS\n\nExisting milestone.\n")
    _write(project, DECISION_LOG, "# Decision Log\n\nD-01: Keep historical records.\n")
    _write(project, APPROVALS, "# Owner approvals\n\nFacial identity scope only.\n")
    _write(project, f"{RELEASE}/SET_MANIFEST.json", '{"version":"v1.1"}\n')
    _write(project, "90_Archive/Historical_Documentation/Decision_Log.md", "# Historical decision\n")
    _write(project, "unrelated.md", "# Keep these bytes\n")
    Image.new("RGB", (4, 4), (48, 96, 144)).save(project / CANDIDATE)
    _write(project, QC, '{"changed_pixels_outside":0}\n')

    def pin(path):
        return {"path": path, "sha256": sha256((project / path).read_bytes()).hexdigest()}

    candidate = pin(CANDIDATE)
    approved = {"asset_id": "example-face", "approval_status": "APPROVED",
                "approved_scope": ["facial identity"], "approval_evidence": ["D-01"]}
    working = {"asset_id": "example-back-r03", "relative_path": CANDIDATE, "sha256": candidate["sha256"],
               "approval_status": "CANDIDATE", "approved_scope": [], "approval_evidence": [],
               "approved_applications": [], "known_limitations": ["Awaiting technical QC."]}
    _write(project, REGISTRY, json.dumps([working, approved], indent=2) + "\n")

    binding = {"project_id": "example", "job_id": "back-r03"}
    config = _write(root, "binding.json", json.dumps({
        **binding, "project_root": str(project),
        "candidate_dirs": [CANDIDATE_DIR], "qc_dirs": [QC_DIR], "revision_roots": [RELEASE],
        "governance": {"targets": {kind: [path] for kind, path in TARGETS.items()},
                       "candidate_files": [CANDIDATE], "qc_files": [QC],
                       "registry_rows": {REGISTRY: {working["asset_id"]: CANDIDATE}}},
    }, indent=2) + "\n")
    data = {
        "register_candidate": {"entry_id": "back-r03", "candidate": candidate,
                               "provenance": "Local protected edit of the synthetic rear plate."},
        "register_qc": {"entry_id": "back-r03-qc", "candidate": candidate, "evidence": [pin(QC)], "outcome": "pass"},
        "development_status": {"entry_id": "back-r03-review", "workstream": "rear-view", "state": "ready_for_review",
                               "summary": "Technical QC complete."},
        "decision": {"entry_id": "D-02", "disposition": "recorded", "subject": "Retain rear candidate",
                     "rationale": "Retain the checked candidate for review."},
        "update_registry": {"asset_id": working["asset_id"], "artifact": candidate,
                            "known_limitations": ["Technical QC passed. Artistic review is pending."]},
    }
    calls = {kind: {**binding, "operation": {"kind": kind, "target": TARGETS[kind], **fields}}
             for kind, fields in data.items()}
    _write(root, "plan-calls.json", json.dumps(calls, indent=2) + "\n")
    return config, job, project, calls


def provision_controlled_fixture(root, *, release_case="supersession"):
    config, job, project, legacy = provision_governance_fixture(root)
    binding = json.loads(config.read_bytes())
    policy = binding["governance"]
    status = "PROJECT_STATUS.md"
    changelog = "CHANGELOG.md"
    history = "Release_Path_Map.json"
    inventory = "SHA256SUMS.txt"
    manifest = f"{RELEASE}/SET_MANIFEST.json"
    published = f"{RELEASE}/Example_Back_v.1.2.png"
    archived = f"{RELEASE}/Approved/v1.1/Example_Back_v.1.1.png"
    old_published = f"{RELEASE}/Example_Back_v.1.1.png"
    archived_manifest = f"{RELEASE}/Approved/v1.1/SET_MANIFEST.json"
    (project / published).write_bytes((project / CANDIDATE).read_bytes())
    _write(project, archived_manifest, "{}")
    Image.new("RGB", (4, 4), (5, 6, 7)).save(project / archived)
    if release_case == "carry_forward":
        (project / archived).write_bytes((project / published).read_bytes())

    def pin(path):
        return {"path": path, "sha256": sha256((project / path).read_bytes()).hexdigest()}

    artifact = pin(published)
    prior = pin(archived)
    old_id = f"DAISY-SHA256-{prior['sha256']}"
    new_id = f"DAISY-SHA256-{artifact['sha256']}"

    def member(pin, filename):
        return {"member_id": "back", "published_filename": filename.rsplit("/", 1)[-1],
                "sha256": pin["sha256"]}

    _write(project, archived_manifest, json.dumps({
        "release_version": "v1.1", "members": [member(prior, archived)],
    }))
    _write(project, manifest, json.dumps({
        "schema_version": 1, "release_root": RELEASE, "release_version": "v1.2",
        "status": "approved_active", "approval": {"scope": "body turnaround", "limitations": ["rear only"]},
        "intended_applications": ["turnaround"],
        "members": [member(artifact, published)],
        "supersedes": None if release_case == "first" else {
            "archive_path": archived.rsplit("/", 1)[0], "archived_manifest_path": archived_manifest,
            "archived_manifest_sha256": pin(archived_manifest)["sha256"],
            "archived_files": {old_published: {"archived_path": archived, "sha256": prior["sha256"]}},
        },
    }))

    def asset(asset_id, ref, path, status):
        return {"asset_id": asset_id, "relative_path": path, "filename": path.rsplit("/", 1)[-1],
                "sha256": ref["sha256"], "version": "v1.1" if status == "APPROVED" else None,
                "approval_status": status, "approved_scope": ["body"] if status == "APPROVED" else [],
                "approval_evidence": [{"relative_path": "Old_Proof.md"}] if status == "APPROVED" else [],
                "approved_applications": [], "supersedes": [], "superseded_by": None,
                "companion_documentation": [changelog], "custom": {"untouched": [1, 2]}}

    rows = []
    if release_case != "first":
        rows.append(asset(old_id, prior, old_published, "APPROVED"))
    if release_case != "carry_forward":
        rows.append(asset(new_id, artifact, CANDIDATE, "CANDIDATE"))
    rows.append({"unrelated": "byte for byte"})
    _write(project, REGISTRY, json.dumps(rows, indent=2) + "\n")
    (project / status).write_bytes(b"# Project\r\n\r\n## Publication\r\n\r\nPending.\r\n\r\n## Validation\r\n\r\nOpen.\r\n")
    _write(project, history, '[ {"source_path":"old.png","source_sha256":"' + "1" * 64
           + '","archived_path":"Somewhere/old.png","untouched":true} ]\n')
    (project / inventory).write_bytes(f"# inventory\r\n{'1' * 64} *{published}\r\n{'2' * 64}  other.png\r\n".encode())
    targets = {
        "create_markdown": changelog, "update_markdown_section": status, "decision": DECISION_LOG,
        "record_release_transition": REGISTRY, "append_historical_mapping": history, "update_checksum": inventory,
    }
    policy["targets"] = {kind: [target] for kind, target in targets.items()}
    policy["candidate_files"] = []
    policy["qc_files"] = []
    policy["registry_rows"] = {}
    policy["markdown_sections"] = {status: ["Publication"]}
    granted = {new_id: [published]}
    if release_case == "supersession":
        granted[old_id] = [archived]
    policy["release_registries"] = {REGISTRY: {"release_root": RELEASE, "rows": granted}}
    pair = {"source_path": old_published, "archived_path": archived}
    policy["historical_mappings"] = {history: [pair]}
    policy["checksum_entries"] = {inventory: [published, status]}
    config.write_text(json.dumps(binding, indent=2) + "\n")
    fields = {
        "create_markdown": {"content": "# Changelog\n\nFixture release published.\n"},
        "update_markdown_section": {"heading": "Publication", "body": "Committed as v1.2."},
        "decision": {key: value for key, value in legacy["decision"]["operation"].items() if key not in {"kind", "target"}},
        "record_release_transition": {"manifest": pin(manifest), "member": {"asset_id": new_id, "artifact": artifact}},
        "append_historical_mapping": {**pair, "source_sha256": prior["sha256"]},
        "update_checksum": {"artifact": artifact, "previous_sha256": "1" * 64},
    }
    if release_case == "supersession":
        fields["record_release_transition"]["previous"] = {"asset_id": old_id, "artifact": prior}
    ids = {key: binding[key] for key in ("project_id", "job_id")}
    calls = {
        kind: {**ids, "operation": {"kind": kind, "target": target, **fields[kind]},
               "expected_before_sha256": pin(target)["sha256"] if (project / target).exists() else None}
        for kind, target in targets.items()
    }
    _write(Path(root), "plan-calls.json", json.dumps(calls, indent=2) + "\n")
    return config, job, project, calls


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="New directory for the disposable fixture")
    parser.add_argument("--controlled", action="store_true", help="Provision gate 3 release documentation calls")
    args = parser.parse_args()
    provision = provision_controlled_fixture if args.controlled else provision_governance_fixture
    provision(args.directory)
