"""Plan bounded evidence collection from canonical edit records."""

from pathlib import PurePosixPath

from approval_set import _name_key
from edit_record import ExportedSetProvenance, FileRef, decode_version, protected_evidence
from file_inspection import MAX_TEXT_BYTES
from project_stage import MAX_INPUTS, MAX_MEMBER_BYTES, MAX_TOTAL_BYTES
from receipt_evidence import read_pin
from strand_diagnostics import STRAND_INTENT_ROLES

MAX_RECORD_VERSIONS = 32
GROUPS = frozenset({"sources", "masks", "donor", "protected", "verification", "records"})
RECEIPT_GROUPS = {
    "base": "sources",
    "mask": "masks",
    "exclusions": "masks",
    "opacity": "masks",
    "donor_feature": "masks",
    "source_feature": "masks",
    "preserve_feature": "masks",
    "restoration": "masks",
    "inspection_roi": "masks",
    **dict.fromkeys(STRAND_INTENT_ROLES, "masks"),
    "compositor_weight": "masks",
    "donor": "donor",
}


def _record_edges(provenance):
    if isinstance(provenance, ExportedSetProvenance):
        for index, member in enumerate(provenance.members, 1):
            yield "sources", f"set-source-{index}", member.source
            yield "verification", f"set-candidate-{index}", member.candidate
            yield "verification", f"set-export-{index}", member.export
            if member.verification_evidence:
                yield "verification", f"set-verification-{index}", member.verification_evidence
        if provenance.owner_scope.evidence:
            yield "verification", "set-owner-scope", provenance.owner_scope.evidence
        return
    for group, role, items in (
        ("sources", "source", [item.ref for item in provenance.sources]),
        ("sources", "reference", [item.ref for item in provenance.references]),
        ("sources", "placement-source", [item.source for item in provenance.placements]),
        ("sources", "placement-transform", [item.transform for item in provenance.placements]),
        ("donor", "donor-history", provenance.donor_history),
        ("masks", "mask-history", provenance.mask_history),
        ("verification", "coverage", provenance.coverage),
        ("verification", "review-evidence", provenance.review_evidence),
        ("verification", "export-pin", provenance.export_pins),
    ):
        for index, ref in enumerate(items, 1):
            if ref:
                yield group, f"{role}-{index}", ref
    if provenance.generation:
        for field in ("prompt", "settings", "executed_graph", "receipt"):
            yield "donor", f"generation-{field}", getattr(provenance.generation, field)
    if provenance.candidate and not provenance.apply_receipt:
        yield "protected", "protected-candidate", provenance.candidate
    if provenance.technical.independent_verification:
        yield "verification", "independent-verification", provenance.technical.independent_verification


def collect_outputs(config, job_fd, project_fd, bundle, dependencies=None):
    """Expand only typed, anchored edges. Keep project files verification-only."""
    namespace = config.evidence_bundles
    if bundle.automatic and (namespace is None or not namespace.automatic or not GROUPS <= namespace.groups.keys()):
        raise ValueError("Ask the operator to enable automatic bundles and configure all six groups.")
    if bundle.record_ref is None or bundle.record_ref.root != "job":
        raise ValueError("Evidence collection requires a pinned job edit record.")

    remaining = MAX_TOTAL_BYTES
    seen_pins = {}
    seen_members = set()
    rows = []

    def read(root, path, digest, limit):
        nonlocal remaining
        identity = (root, path)
        prior = seen_pins.get(identity)
        if prior is not None:
            if prior[0] != digest or len(prior[1]) > limit:
                raise ValueError(f"Conflicting or oversized provenance pin at {path!r}.")
            return prior[1]
        if len(seen_pins) >= MAX_INPUTS:
            raise ValueError(f"Automatic bundles can verify at most {MAX_INPUTS} distinct evidence paths.")
        fd = job_fd if root == "job" else project_fd
        raw = read_pin(fd, path, digest, min(limit, remaining))
        seen_pins[identity] = (digest, raw)
        remaining -= len(raw)
        return raw

    def add(group, role, ref, prefix):
        if dependencies is not None:
            dependencies[(ref.root, ref.path, ref.sha256)] = len(seen_pins[(ref.root, ref.path)][1])
        if not bundle.automatic:
            return
        suffix = PurePosixPath(ref.path).suffix.lower()
        member = (group, role, ref.path, ref.sha256)
        if ref.root != "job" or suffix not in {".png", ".json"} or member in seen_members:
            return
        if len(rows) >= MAX_INPUTS:
            raise ValueError(f"Automatic bundles can include at most {MAX_INPUTS} evidence outputs.")
        seen_members.add(member)
        name = f"{prefix}{role}"
        root = f"{namespace.qc_root}/{bundle.bundle_id}/{namespace.groups[group]}"
        rows.append({
            "role": name, "group": group, "job_path": ref.path,
            "destination": f"{root}/{name}{suffix}", "expected_sha256": ref.sha256,
        })

    def collect_legacy_edges(record, prefix):
        decision = record.provenance.artistic.owner_decision
        if decision:
            read(decision.evidence.root, decision.evidence.path, decision.evidence.sha256, MAX_TEXT_BYTES)
            if dependencies is not None:
                add("verification", "owner-decision", decision.evidence, prefix)
        successor = record.provenance.superseded_by
        if successor:
            data = read(successor.root, successor.path, successor.sha256, MAX_MEMBER_BYTES)
            if dependencies is not None:
                dependencies[(successor.root, successor.path, successor.sha256)] = len(data)
            if successor.root == "job" and _name_key(successor.path.split("/")[0]) == "edit-records":
                successor_record = decode_version(data, config, successor.path)
                if successor_record.record_id == record.record_id:
                    raise ValueError("A successor cannot point back into its own predecessor chain.")
        for role, pin in protected_evidence(
            record.provenance, lambda path, digest, limit: read("job", path, digest, limit),
        ).items():
            group = RECEIPT_GROUPS.get(role, "protected")
            export_role = "protected-candidate" if role == "candidate" else role
            add(group, export_role, FileRef(root="job", **pin.model_dump()), prefix)

    ref = bundle.record_ref
    for depth in range(MAX_RECORD_VERSIONS):
        data = read("job", ref.path, ref.sha256, MAX_TEXT_BYTES)
        record = decode_version(data, config, ref.path)
        prefix = f"v{record.version}-" if depth else ""
        if depth:
            add("records", f"record-{record.version:06d}", ref, "")
        for bundle_ref in record.provenance.bundle_refs if dependencies is not None else ():
            index = bundle_ref.index
            index_data = read(index.root, index.path, index.sha256, MAX_TEXT_BYTES)
            dependencies[(index.root, index.path, index.sha256)] = len(index_data)
        for group, role, edge in _record_edges(record.provenance):
            if edge.root == "job" and _name_key(edge.path.split("/")[0]) == "edit-records":
                raise ValueError("Record links must use the pinned predecessor field. Evidence cannot point into edit-records.")
            read(edge.root, edge.path, edge.sha256, MAX_MEMBER_BYTES)
            parts = PurePosixPath(edge.path).parts
            if parts[-1] != ".seal.json" and "protected-edit-intent" not in parts[:-1]:
                add(group, role, edge, prefix)
        if not isinstance(record.provenance, ExportedSetProvenance):
            collect_legacy_edges(record, prefix)
        if record.previous_sha256 is None:
            return rows
        ref = FileRef(
            root="job", path=f"edit-records/{record.record_id}/{record.version - 1:06d}.json",
            sha256=record.previous_sha256,
        )
    raise ValueError(f"Automatic bundles can follow at most {MAX_RECORD_VERSIONS} record versions.")
