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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="New directory for the disposable fixture")
    args = parser.parse_args()
    provision_governance_fixture(args.directory)
