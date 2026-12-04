"""Plan and apply narrowly scoped project governance changes."""

import json
import os
import re
import stat
from contextlib import ExitStack
from hashlib import sha256
from pathlib import PurePosixPath
from typing import Annotated, Literal
from uuid import uuid4

from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from typing_extensions import NotRequired

from approval_set import VERSION, _check_alias, _checked_directory, _name_key, _path_parts, _validate_version_token
from artifact_io import _directory, _read_file, _rename_new, canonical_json, hash_snapshot, plan_sha256
from guide_ack import GuideBlockerFields, GuideToken, write_blocker

MAX_DOCUMENT = 8 * 1024 * 1024
MAX_ARTIFACT = 32 * 1024 * 1024
MAX_JOURNAL = 64 * 1024
MAX_SCOPED_MARKDOWN_CHARS = 65_536
MAX_SCOPED_DOCUMENT_BYTES = 1024 * 1024
SCOPED_MARKDOWN_KINDS = {"create_scoped_markdown", "replace_markdown_text", "append_markdown_text"}
STATE_DIR = "governance-receipts"
PUBLICATION_STATUS_TARGETS = frozenset({
    "01_Character_Masters/AGENTS.md",
    "99_Reconstruction/RECONSTRUCTION_PROGRESS.md",
})
OperationName = Literal[
    "register_candidate", "register_qc", "development_status", "decision", "update_registry",
    "create_markdown", "update_markdown_section", "record_release_transition",
    "append_historical_mapping", "update_checksum", "record_publication_approval", "remove_retired_checksum",
    "record_publication_status",
]
NEW_OPERATIONS = {
    "create_markdown", "update_markdown_section", "record_release_transition",
    "append_historical_mapping", "update_checksum", "record_publication_approval", "remove_retired_checksum",
    "record_publication_status",
}
ScopedText = Annotated[str, StringConstraints(max_length=MAX_SCOPED_MARKDOWN_CHARS, pattern=r"^[^\x00]*$")]
Anchor = Annotated[ScopedText, Field(min_length=1)]
Markdown = Annotated[str, StringConstraints(min_length=1, max_length=8192, pattern=r"^[^\x00]+$")]
Key = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")]
Digest = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
PathText = Annotated[str, StringConstraints(min_length=1, max_length=1024)]
Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600,
                                        pattern=r"^[^\x00-\x1f\x7f\x85\u2028\u2029]+$")]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class NewRegistryRow(StrictModel):
    category: Key
    companion_documentation: list[PathText] = Field(min_length=1, max_length=16)


class RegistryGrant(StrictModel):
    release_root: PathText
    rows: dict[Key, list[PathText]] = Field(default_factory=dict)
    new_rows: dict[Key, NewRegistryRow] = Field(default_factory=dict)
    manifest_release_version: str | None = None
    manifest_new_rows: dict[PathText, NewRegistryRow] = Field(default_factory=dict)

    @model_validator(mode="after")
    def require_destinations(self):
        if not (self.rows or self.manifest_new_rows):
            raise ValueError("Supply exact registry destination grants.")
        return self


class MappingPaths(StrictModel):
    source_path: PathText
    archived_path: PathText


class MarkdownWorkstream(StrictModel):
    roots: list[PathText] = Field(min_length=1, max_length=64)
    basenames: list[PathText] = Field(min_length=1, max_length=32)


class InstructionGrant(StrictModel):
    before_sha256: Digest
    after_sha256: Digest


class GovernancePolicy(StrictModel):
    targets: dict[OperationName, list[PathText]] = Field(default_factory=dict)
    markdown_workstreams: list[MarkdownWorkstream] = Field(default_factory=list, max_length=32)
    markdown_exact: list[PathText] = Field(default_factory=list, max_length=128)
    markdown_instructions: dict[PathText, InstructionGrant] = Field(default_factory=dict, max_length=128)
    candidate_files: list[PathText] = Field(default_factory=list)
    qc_files: list[PathText] = Field(default_factory=list)
    markdown_sections: dict[PathText, list[Line]] = Field(default_factory=dict)
    release_registries: dict[PathText, RegistryGrant | list[RegistryGrant]] = Field(default_factory=dict)
    historical_mappings: dict[PathText, list[MappingPaths]] = Field(default_factory=dict)
    checksum_entries: dict[PathText, list[PathText]] = Field(default_factory=dict)
    approval_registries: dict[PathText, list[PathText]] = Field(default_factory=dict)
    publication_status_releases: dict[PathText, list[PathText]] = Field(default_factory=dict)
    checksum_retirement_releases: dict[PathText, list[PathText]] = Field(default_factory=dict)
    registry_rows: dict[PathText, dict[Key, PathText]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def require_grants(self):
        if not (self.targets or self.markdown_workstreams or self.markdown_exact or self.markdown_instructions):
            raise ValueError("Supply at least one governance grant.")
        return self

    def registry_grants(self, target):
        grants = self.release_registries.get(target, [])
        return [grants] if isinstance(grants, RegistryGrant) else grants

    def registry_grant_for_manifest(self, target, manifest):
        for grant in self.registry_grants(target):
            if manifest == f"{grant.release_root}/SET_MANIFEST.json":
                return grant
        raise ValueError("Use the configured release root's active SET_MANIFEST.json pin.")


class Pin(StrictModel):
    path: PathText
    sha256: Digest


class Targeted(StrictModel):
    target: PathText


class Entry(Targeted):
    entry_id: Key


class Candidate(Entry):
    kind: Literal["register_candidate"]
    candidate: Pin
    provenance: Line


class QC(Entry):
    kind: Literal["register_qc"]
    candidate: Pin
    evidence: list[Pin] = Field(min_length=1, max_length=16)
    outcome: Literal["pass", "fail", "inconclusive"]


class Development(Entry):
    kind: Literal["development_status"]
    workstream: Key
    state: Literal["planned", "in_progress", "blocked", "ready_for_review"]
    summary: Line


class Decision(Entry):
    kind: Literal["decision"]
    disposition: Literal["proposed", "recorded", "deferred"]
    subject: Line
    rationale: Line


class Registry(Targeted):
    kind: Literal["update_registry"]
    asset_id: Key
    artifact: Pin
    known_limitations: list[Line] = Field(min_length=1, max_length=8)


class CreateMarkdown(Targeted):
    kind: Literal["create_markdown"]
    content: Markdown


class UpdateSection(Targeted):
    kind: Literal["update_markdown_section"]
    heading: Line
    body: Markdown


class CreateScopedMarkdown(Targeted):
    kind: Literal["create_scoped_markdown"]
    content: Anchor
    content_sha256: Digest


class ReplaceMarkdownText(Targeted):
    kind: Literal["replace_markdown_text"]
    anchor: Anchor
    replacement: ScopedText


class AppendMarkdownText(Targeted):
    kind: Literal["append_markdown_text"]
    anchor: Anchor
    content: Anchor


class VerifyChecksum(Targeted):
    kind: Literal["verify_checksum"]
    artifact: Pin


class TransitionMember(StrictModel):
    asset_id: Key
    artifact: Pin


class ReleaseTransition(Targeted):
    kind: Literal["record_release_transition"]
    manifest: Pin
    member: TransitionMember
    previous: TransitionMember | None = None
    publication_plan_sha256: Digest | None = None


class HistoricalMapping(Targeted, MappingPaths):
    kind: Literal["append_historical_mapping"]
    source_sha256: Digest


class ChecksumUpdate(Targeted):
    kind: Literal["update_checksum"]
    artifact: Pin
    previous_sha256: Digest | None


class CompletedPublication(Targeted):
    manifest: Pin
    publication_plan_sha256: Digest


class PublicationApproval(CompletedPublication):
    kind: Literal["record_publication_approval"]


class PublicationStatus(CompletedPublication):
    kind: Literal["record_publication_status"]
    receipt: Pin


class RetiredChecksum(CompletedPublication):
    kind: Literal["remove_retired_checksum"]
    artifact: Pin


Operation = Annotated[
    Candidate | QC | Development | Decision | Registry | CreateMarkdown | UpdateSection |
    ReleaseTransition | HistoricalMapping | ChecksumUpdate | PublicationApproval | PublicationStatus | RetiredChecksum |
    CreateScopedMarkdown | ReplaceMarkdownText | AppendMarkdownText | VerifyChecksum,
    Field(discriminator="kind"),
]


class Review(StrictModel):
    before_sha256: Digest | None
    after_sha256: Digest
    plan_sha256: Digest


def _safe_parts(path, *, kind=None):
    from project_export import ARCHIVE_TIMESTAMP, PROTECTED_NAMES, PROTECTED_TOKEN, _bounded_parts

    parts = _bounded_parts(path)
    if kind == "record_publication_status":
        if path not in PUBLICATION_STATUS_TARGETS:
            raise ValueError("Use an exact protected publication status target.")
        return parts
    for index, part in enumerate(map(_name_key, parts)):
        if kind == "record_publication_approval" and index == len(parts) - 1 and part == "approval_registry.md":
            continue
        if (kind in SCOPED_MARKDOWN_KINDS and index == len(parts) - 1
                and parts[-1] == "AGENTS.md"):
            continue
        if (part in PROTECTED_NAMES or part in {"agents.md", "security.md"}
                or PROTECTED_TOKEN.search(part) or ARCHIVE_TIMESTAMP.fullmatch(part)
                or re.search(r"historical|superseded|archived|reconstruction|recovered|original_transport", part)):
            raise ValueError("Governance paths must be outside approval, release manifests and historical areas.")
    return parts


def _under(path, directories):
    keys = list(map(_name_key, _path_parts(path)))
    return any(keys[:len(prefix)] == prefix for prefix in
               (list(map(_name_key, _path_parts(folder))) for folder in directories))


def _working_location(path, folders, release_roots):
    releases = [tuple(map(_name_key, _path_parts(release)))
                for release in release_roots if _under(path, [release])]
    for folder in folders:
        if path.startswith(folder + "/"):
            prefix = tuple(map(_name_key, _path_parts(folder)))
            if all(len(prefix) > len(root) and prefix[:len(root)] == root for root in releases):
                return True
    return False


def _scoped_targets(policy):
    for grant in policy.markdown_workstreams:
        for basename in grant.basenames:
            if len(_safe_parts(basename)) != 1:
                raise ValueError("Workstream grants require exact Markdown basenames.")
        for root in grant.roots:
            for basename in grant.basenames:
                yield f"{root}/{basename}", "workstream"
    yield from ((path, "exact") for path in policy.markdown_exact)
    yield from ((path, "instruction") for path in policy.markdown_instructions)


def _validate_scoped_markdown(config, reserved, bundle_roots, targets_seen):
    policy = config.governance
    seen = set()
    registries = {tuple(map(_name_key, _path_parts(path))) for path in config.registry_paths}
    companions = {
        tuple(map(_name_key, _path_parts(path)))
        for target in policy.release_registries
        for grant in policy.registry_grants(target)
        for row in (*grant.new_rows.values(), *grant.manifest_new_rows.values())
        for path in row.companion_documentation
    }
    for path, source in _scoped_targets(policy):
        parts = _safe_parts(path, kind="replace_markdown_text")
        key = tuple(map(_name_key, parts))
        name = key[-1]
        existing = targets_seen.get(key)
        publication_instruction = source == "instruction" and existing == (path, {"record_publication_status"})
        if (len(path) > 1024 or key in seen or key in reserved or (existing and not publication_instruction)
                or key in registries or key in companions
                or any(re.search(r"(?:^|[_. -])(?:history|legacy|retired)(?:$|[_. -])", part) for part in key)
                or not parts[-1].endswith(".md") or _under(path, bundle_roots)
                or re.search(r"(?:decision|publication|releases?|provenance|receipt|evidence|retired)", name)
                or re.search(r"(?:^|[_. -])v\.?[0-9]+[._][0-9]+", name)
                or (source == "instruction") != (parts[-1] == "AGENTS.md")):
            raise ValueError("Grant distinct working Markdown paths outside protected evidence and governance logs.")
        seen.add(key)
        # Exact paths can reach instructions and templates. Workstream grants cover
        # only direct children, including standing working docs beside a release.
        if source == "workstream" and "template" in name:
            raise ValueError("Grant Markdown templates by independent exact path.")
        if source == "instruction":
            pins = policy.markdown_instructions[path]
            if pins.before_sha256 == pins.after_sha256:
                raise ValueError("Instruction grants must pin a substantive change.")


def _authorize_scoped_markdown(policy, operation):
    target = operation.target
    if target in policy.markdown_instructions:
        if isinstance(operation, CreateScopedMarkdown):
            raise ValueError("Instruction grants authorize changes to an existing file only.")
        return
    if target in policy.markdown_exact:
        return
    parent, _, name = target.rpartition("/")
    if any(parent in grant.roots and name in grant.basenames for grant in policy.markdown_workstreams):
        return
    raise ValueError("Use an exact scoped Markdown grant for this target.")


def validate_governance(config):
    """Reject overlapping or protected grants before exposing the tool."""
    policy = config.governance
    if policy is None:
        return
    targets_seen = {}
    release_files = [path for paths in config.external_release_derivatives.values() for path in paths]
    release_files.extend(asset.project_path for asset in config.assets.values())
    reserved = {tuple(map(_name_key, _path_parts(path))) for path in release_files}
    bundle_roots = [config.evidence_bundles.qc_root] if config.evidence_bundles else []
    for kind, targets in policy.targets.items():
        if not targets:
            raise ValueError("Each enabled governance operation requires an exact target.")
        for path in targets:
            parts = _safe_parts(path, kind=kind)
            key = tuple(map(_name_key, parts))
            suffix = {
                "update_registry": ".json", "record_release_transition": ".json",
                "append_historical_mapping": ".json", "update_checksum": ".txt", "remove_retired_checksum": ".txt",
            }.get(kind, ".md")
            existing = targets_seen.get(key)
            shared_kinds = (existing[1] | {kind}) if existing else {kind}
            compatible = existing and existing[0] == path and kind not in existing[1] and (
                shared_kinds <= {"create_markdown", "update_markdown_section", "decision"}
                or shared_kinds in ({"update_registry", "record_release_transition"},
                                    {"update_checksum", "remove_retired_checksum"})
            )
            if PurePosixPath(path).suffix != suffix or (existing and not compatible) or key in reserved:
                raise ValueError("Use distinct governance targets with the documented extension and scope.")
            targets_seen[key] = (path, shared_kinds)
            if _under(path, bundle_roots):
                raise ValueError("Keep governance targets outside sealed evidence bundles.")
            if kind in {"register_candidate", "register_qc"}:
                folders = config.candidate_dirs if kind == "register_candidate" else config.qc_dirs
                if not _working_location(path, folders, config.revision_roots):
                    raise ValueError("Place registration documents in the corresponding working directories.")
            elif _under(path, config.revision_roots + config.candidate_dirs + config.qc_dirs):
                raise ValueError("Keep status, decision and registry documents outside release and evidence roots.")
    _validate_scoped_markdown(config, reserved, bundle_roots, targets_seen)
    for kind, releases in (
        ("record_publication_approval", policy.approval_registries),
        ("record_publication_status", policy.publication_status_releases),
        ("remove_retired_checksum", policy.checksum_retirement_releases),
    ):
        if set(releases) != set(policy.targets.get(kind, [])):
            raise ValueError(f"Supply exact release grants for every {kind} target.")
        for target, roots in releases.items():
            _validate_paths(roots, target)
            if any(root not in config.revision_roots for root in roots):
                raise ValueError("Use exact configured revision roots for publication-backed governance.")
            if kind == "record_publication_approval" and _name_key(_path_parts(target)[-1]) != "approval_registry.md":
                raise ValueError("Use an explicit Approval_Registry.md target.")
    checksum_targets = set(policy.targets.get("update_checksum", []) + policy.targets.get("remove_retired_checksum", []))
    if set(policy.checksum_entries) != checksum_targets:
        raise ValueError("Supply exact entry grants for every checksum target.")
    for target, paths in policy.checksum_entries.items():
        _validate_paths(paths, target)
    for kind, grants in (
        ("update_markdown_section", policy.markdown_sections),
        ("record_release_transition", policy.release_registries),
        ("append_historical_mapping", policy.historical_mappings),
    ):
        if set(grants) != set(policy.targets.get(kind, [])):
            raise ValueError(f"Supply exact scoped grants for every {kind} target.")
        for target, grant in grants.items():
            if kind == "record_release_transition":
                registry_grants = policy.registry_grants(target)
                if not registry_grants or len({row.release_root for row in registry_grants}) != len(registry_grants):
                    raise ValueError("Grant each exact release root at most once per registry.")
                for grant in registry_grants:
                    if grant.release_root not in config.revision_roots:
                        raise ValueError("Use an exact configured revision root in release_registries.")
                    for paths in grant.rows.values():
                        _validate_paths(paths, target, within=grant.release_root)
                    if not grant.new_rows.keys() <= grant.rows.keys():
                        raise ValueError("Grant exact row paths for every new registry row.")
                    if grant.manifest_new_rows:
                        version = grant.manifest_release_version
                        if version is None or not VERSION.fullmatch(version):
                            raise ValueError("Configure a canonical manifest_release_version for manifest_new_rows.")
                        if config.publication_asset_id_policy is None or config.publication_version_token != "dotted":
                            raise ValueError("Manifest-backed registry grants require an asset ID policy and dotted versions.")
                        static_paths = {_name_key(path) for paths in grant.rows.values() for path in paths}
                        _validate_paths(grant.manifest_new_rows, target, within=grant.release_root)
                        for path in grant.manifest_new_rows:
                            parts = _path_parts(path)
                            if ("/".join(parts[:-1]) != grant.release_root or not path.endswith(".png")
                                    or _name_key(path) in static_paths):
                                raise ValueError("Grant distinct direct release PNG paths without overlapping static grants.")
                            _validate_version_token(parts[-1], version, "dotted")
                    for row in (*grant.new_rows.values(), *grant.manifest_new_rows.values()):
                        _validate_paths(row.companion_documentation, target)
                        if any(PurePosixPath(path).suffix != ".md" for path in row.companion_documentation):
                            raise ValueError("Grant exact Markdown companion paths for new registry rows.")
            elif kind == "append_historical_mapping":
                if not grant or len({(row.source_path, row.archived_path) for row in grant}) != len(grant):
                    raise ValueError("List distinct exact historical path pairs.")
                for row in grant:
                    _validate_paths([row.source_path, row.archived_path], target)
            elif not grant or len({_name_key(heading) for heading in grant}) != len(grant):
                raise ValueError("List distinct exact headings for the Markdown target.")
    spellings = set()
    for paths, folders, suffixes in (
        (policy.candidate_files, config.candidate_dirs, {".png"}),
        (policy.qc_files, config.qc_dirs, {".png", ".json"}),
    ):
        for path in paths:
            key = tuple(map(_name_key, _safe_parts(path)))
            if (key in spellings or key in targets_seen or PurePosixPath(path).suffix.lower() not in suffixes
                    or not _working_location(path, folders, config.revision_roots)):
                raise ValueError("Grant exact, distinct evidence files in the corresponding working directories.")
            spellings.add(key)
    if set(policy.registry_rows) != set(policy.targets.get("update_registry", [])):
        raise ValueError("Supply exact asset ID and working file grants for every registry target.")
    for rows in policy.registry_rows.values():
        if not rows or any(path not in policy.candidate_files + policy.qc_files for path in rows.values()):
            raise ValueError("Registry rows must identify exact configured candidate or QC files.")
    if ({"register_candidate", "register_qc"} & policy.targets.keys()) and not policy.candidate_files:
        raise ValueError("Candidate and QC registration require exact candidate file grants.")
    if "register_qc" in policy.targets and not policy.qc_files:
        raise ValueError("QC registration requires exact QC file grants.")


def _validate_paths(paths, target, within=None):
    keys = [tuple(map(_name_key, _path_parts(path))) for path in paths]
    if (not keys or len(set(keys)) != len(keys)
            or tuple(map(_name_key, _path_parts(target))) in keys
            or (within and any(not path.startswith(within + "/") for path in paths))):
        raise ValueError("Grant distinct exact evidence paths within the operation's scope.")


def _authorize(policy, operation):
    if operation.kind in SCOPED_MARKDOWN_KINDS:
        _authorize_scoped_markdown(policy, operation)
        return []
    if isinstance(operation, VerifyChecksum):
        if operation.artifact.path not in policy.checksum_entries.get(operation.target, []):
            raise ValueError("Use an exact allowlisted checksum inventory and entry path.")
        return []
    if operation.target not in policy.targets.get(operation.kind, []):
        raise ValueError("Use an exact target granted for this governance operation.")
    if isinstance(operation, UpdateSection):
        if operation.heading not in policy.markdown_sections[operation.target]:
            raise ValueError("Use an exact allowlisted Markdown heading.")
    if isinstance(operation, ReleaseTransition):
        grant = policy.registry_grant_for_manifest(operation.target, operation.manifest.path)
        if operation.member.artifact.path in grant.manifest_new_rows:
            if operation.previous or not operation.publication_plan_sha256:
                raise ValueError("Supply the completed first publication plan SHA-256 and omit the predecessor.")
        else:
            if operation.publication_plan_sha256:
                raise ValueError("Use the publication plan SHA-256 only for manifest-backed new registry rows.")
            for member in filter(None, (operation.member, operation.previous)):
                if member.artifact.path not in grant.rows.get(member.asset_id, []):
                    raise ValueError("Use an exact allowlisted registry asset ID and destination path.")
    if isinstance(operation, HistoricalMapping):
        if not any((row.source_path, row.archived_path) == (operation.source_path, operation.archived_path)
                   for row in policy.historical_mappings[operation.target]):
            raise ValueError("Use an exact allowlisted historical path pair.")
    if isinstance(operation, CompletedPublication):
        releases = {
            "record_publication_approval": policy.approval_registries,
            "record_publication_status": policy.publication_status_releases,
            "remove_retired_checksum": policy.checksum_retirement_releases,
        }[operation.kind]
        if operation.manifest.path not in {f"{root}/SET_MANIFEST.json" for root in releases[operation.target]}:
            raise ValueError("Use an exact allowlisted active release manifest.")
    if isinstance(operation, (ChecksumUpdate, RetiredChecksum)):
        if operation.artifact.path not in policy.checksum_entries[operation.target]:
            raise ValueError("Use an exact allowlisted checksum entry path.")
    if isinstance(operation, Registry):
        if policy.registry_rows[operation.target].get(operation.asset_id) != operation.artifact.path:
            raise ValueError("Use the exact asset ID and working file authorized for this registry.")
        return [operation.artifact]
    if isinstance(operation, (Candidate, QC)):
        if operation.candidate.path not in policy.candidate_files:
            raise ValueError("Use an exact allowlisted candidate file.")
        if isinstance(operation, QC):
            paths = [pin.path for pin in operation.evidence]
            if len(set(paths)) != len(paths) or any(path not in policy.qc_files for path in paths):
                raise ValueError("Use distinct exact allowlisted QC files.")
            return [operation.candidate, *operation.evidence]
        return [operation.candidate]
    return []


def _verify_evidence(root, pins):
    for pin in pins:
        parts = _safe_parts(pin.path)
        with _checked_directory(root, parts[:-1]) as folder:
            _check_alias(folder, parts[-1])
            if os.stat(parts[-1], dir_fd=folder, follow_symlinks=False).st_nlink != 1:
                raise ValueError(f"Use evidence without hard links at {pin.path!r}.")
            if pin.path.lower().endswith(".json"):
                raw = _read_file(folder, parts[-1:], MAX_ARTIFACT)
                actual = sha256(raw).hexdigest()
                prefix = None
                if actual == pin.sha256:
                    json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_pairs, parse_constant=_reject_json_constant)
            else:
                actual, _, prefix = hash_snapshot(folder, parts[-1:], MAX_ARTIFACT, prefix_bytes=8)
        if actual != pin.sha256:
            raise ValueError(f"Evidence changed at {pin.path!r}. Restore the pin or review a fresh plan.")
        if pin.path.lower().endswith(".png") and prefix != b"\x89PNG\r\n\x1a\n":
            raise ValueError(f"Expected PNG evidence at {pin.path!r}.")


def _inline(value):
    # Encode Markdown and HTML punctuation as literal text, including path separators.
    return "".join(char if char.isalnum() or char == " " else f"&#{ord(char)};" for char in value)


def _pin_text(pin):
    return f"{pin.path} (SHA-256 {pin.sha256})"


def _append_entry(before, operation):
    original = before.decode("utf-8")
    marker = f"governance-entry: {plan_sha256(_name_key(operation.entry_id))}"
    existing = re.compile(rf"^(?:<!-- {marker} -->|{re.escape(operation.entry_id)}:)", re.I | re.M)
    if existing.search(original):
        raise ValueError("This entry ID already exists. Retry the original write or choose a new entry ID.")
    if isinstance(operation, Candidate):
        title = "Working candidate registration"
        fields = [("Candidate", _pin_text(operation.candidate)), ("Provenance", operation.provenance)]
    elif isinstance(operation, QC):
        title = "Technical QC registration"
        fields = [("Candidate", _pin_text(operation.candidate)), ("Technical outcome", operation.outcome)]
        fields.extend(("Evidence", _pin_text(pin)) for pin in operation.evidence)
    elif isinstance(operation, Development):
        title = "Development status"
        fields = [("Workstream", operation.workstream), ("State", operation.state), ("Summary", operation.summary)]
    else:
        title = "Development decision"
        fields = [("Disposition", operation.disposition), ("Subject", operation.subject),
                  ("Rationale", operation.rationale)]
    lines = ["", "", f"<!-- {marker} -->"]
    if isinstance(operation, (Candidate, QC)):
        evidence = sorted((pin.path, pin.sha256) for pin in operation.evidence) if isinstance(operation, QC) else []
        fingerprint = plan_sha256({"candidate": operation.candidate.model_dump(), "evidence": evidence})
        registration = f"<!-- governance-registration: {fingerprint} -->"
        if registration in original.splitlines():
            raise ValueError("This pinned evidence already has an entry. Retry the original write if applicable.")
        lines.append(registration)
    lines.extend([f"## {title} ({operation.entry_id})", ""])
    lines.extend(f"- {label}: {_inline(value)}" for label, value in fields)
    if isinstance(operation, (Candidate, QC, Decision)):
        lines.append("- Scope: development only. No artistic approval or release authority.")
    newline = "\r\n" if "\r\n" in original and "\n" not in original.replace("\r\n", "") else "\n"
    entry = newline.join(lines) + newline
    return before + entry.encode("utf-8"), {"append": entry}


def _unique_pairs(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Resolve duplicate registry JSON keys before planning.")
    return result


def _reject_json_constant(value):
    raise ValueError(f"Invalid registry JSON value {value}.")


def _update_registry(before, operation):
    document = before.decode("utf-8")
    decoder = json.JSONDecoder(object_pairs_hook=_unique_pairs, parse_constant=_reject_json_constant)
    rows = decoder.decode(document.lstrip(" \t\r\n"))
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("Use a registry consisting of a JSON array of asset objects.")
    matches = [index for index, row in enumerate(rows)
               if isinstance(row.get("asset_id"), str) and _name_key(row["asset_id"]) == _name_key(operation.asset_id)]
    path_matches = [row for row in rows if isinstance(row.get("relative_path"), str)
                    and _name_key(row["relative_path"]) == _name_key(operation.artifact.path)]
    if len(matches) != 1 or len(path_matches) != 1:
        raise ValueError("Resolve missing or duplicate registry IDs and paths before planning.")
    index = matches[0]
    row = rows[index]
    if (row["asset_id"] != operation.asset_id or row.get("relative_path") != operation.artifact.path
            or row.get("sha256") != operation.artifact.sha256):
        raise ValueError("The authorized registry row must match the exact asset ID, path and SHA-256.")
    if (row.get("approval_status") not in ("PROVISIONAL", "CANDIDATE", "QC")
            or any(row.get(key) != [] for key in ("approved_scope", "approval_evidence", "approved_applications"))
            or row.get("supersedes") or row.get("superseded_by")):
        raise ValueError("Only working registry rows with explicit empty approval fields may be updated.")
    previous = row.get("known_limitations")
    if not isinstance(previous, list) or not all(isinstance(item, str) for item in previous):
        raise ValueError("The registry row must have a known_limitations string list.")
    if previous == operation.known_limitations:
        raise ValueError("The registry row already has these limitations. Retry the original write if applicable.")

    # Replace only the selected object. All other entries retain their original bytes.
    cursor = document.index("[") + 1
    for _ in range(index + 1):
        while document[cursor] in " \t\r\n,":
            cursor += 1
        start = cursor
        _, cursor = decoder.raw_decode(document, cursor)
    row["known_limitations"] = operation.known_limitations
    replacement = json.dumps(row, ensure_ascii=False, allow_nan=False)
    return (document[:start] + replacement + document[cursor:]).encode("utf-8"), {
        "field": "known_limitations", "before": previous, "after": operation.known_limitations,
    }


def _candidate_bytes(root, before, operation, config):
    policy = config.governance
    if operation.kind in SCOPED_MARKDOWN_KINDS:
        from governance_documents import scoped_markdown_change

        after, change = scoped_markdown_change(before, operation)
    elif operation.kind in NEW_OPERATIONS:
        from governance_documents import document_change

        grant = (policy.registry_grant_for_manifest(operation.target, operation.manifest.path)
                 if isinstance(operation, ReleaseTransition) else None)
        after, change = document_change(root, before, operation, grant, config=config)
    else:
        after, change = (
            _update_registry(before, operation) if isinstance(operation, Registry) else _append_entry(before, operation)
        )
    if before == after:
        raise ValueError("The reviewed change would leave the file unchanged. Retry the original write if applicable.")
    if len(after) > MAX_DOCUMENT:
        raise ValueError("The proposed governance document exceeds the byte limit.")
    return after, change


def _read_operation_target(folder, name, operation):
    if operation.kind in SCOPED_MARKDOWN_KINDS:
        # A same-stem artwork companion may be release evidence even when its
        # path predates the registry. Fail closed if there is any such sibling.
        artwork = {_name_key(name[:-3] + extension)
                   for extension in (".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".psd", ".kra")}
        if any(_name_key(entry) in artwork for entry in os.listdir(folder)):
            raise ValueError("Keep same-stem artwork companion documents outside scoped Markdown writes.")
    return _read_target(folder, name, allow_missing=isinstance(operation, (CreateMarkdown, CreateScopedMarkdown)))


def _read_target(folder, name, *, allow_missing=False):
    _check_alias(folder, name)
    try:
        info = os.stat(name, dir_fd=folder, follow_symlinks=False)
    except FileNotFoundError:
        if allow_missing:
            return None, 0o600
        raise
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Use an existing regular governance document without links.")
    return _read_file(folder, [name], MAX_DOCUMENT), stat.S_IMODE(info.st_mode) & 0o777


def _save(folder, name, data, mode=0o600, *, create=False):
    _check_alias(folder, name)
    temporary = f".governance-tmp-{uuid4().hex}"
    fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=folder)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fchmod(stream.fileno(), mode)
            os.fsync(stream.fileno())
        if create:
            _rename_new(folder, temporary, name)
        else:
            os.replace(temporary, name, src_dir_fd=folder, dst_dir_fd=folder)
        os.fsync(folder)
    finally:
        try:
            os.unlink(temporary, dir_fd=folder)
        except FileNotFoundError:
            pass


def _optional_read(folder, name):
    _check_alias(folder, name)
    try:
        return _read_file(folder, [name], MAX_JOURNAL)
    except FileNotFoundError:
        return None


def _completed_receipt(state, receipt, evidence):
    saved = _optional_read(state, receipt)
    if saved is None:
        return False
    if saved != evidence:
        raise ValueError("The governance receipt conflicts with this write. Ask the operator to inspect it.")
    return True


def _active_intent(state, pending, intent):
    active = _optional_read(state, pending)
    if active is None or active == intent:
        return active
    try:
        prior = json.loads(active)
        prior_digest = Review.model_validate({key: prior[key] for key in Review.model_fields}).plan_sha256
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError("The pending governance record is invalid. Ask the operator to inspect it.") from exc
    completed = canonical_json({"status": "verified", "verified": True, **prior})
    if _optional_read(state, f"{prior_digest}.json") != completed:
        raise ValueError(f"Retry the interrupted governance plan first: {prior_digest}.")
    return None


def _apply(root, parts, job, operation, pins, review, plan, config, guide_ack):
    digest = review.plan_sha256
    record = {"status": "verified", "verified": True, **plan, "plan_sha256": digest}
    evidence = canonical_json(record)
    receipt = f"{digest}.json"
    pending = plan_sha256({"target": operation.target}) + ".pending"
    intent = canonical_json({**plan, "plan_sha256": digest})
    result = {**record, "receipt": {
        "path": f"{STATE_DIR}/{receipt}", "root": "job", "sha256": sha256(evidence).hexdigest(),
    }}
    if operation.kind in NEW_OPERATIONS | SCOPED_MARKDOWN_KINDS or isinstance(operation, Decision):
        result["readback"] = {"path": operation.target, "root": "project", "sha256": review.after_sha256}
    with ExitStack() as stack:
        _check_alias(job, STATE_DIR)
        try:
            state = stack.enter_context(_directory(job, [STATE_DIR]))
        except FileNotFoundError:
            state = None
        if state is not None and _completed_receipt(state, receipt, evidence):
            os.fsync(state)
            return result
        active = None if state is None else _active_intent(state, pending, intent)
        folder = stack.enter_context(_checked_directory(root, parts[:-1]))
        name = parts[-1]
        before, mode = _read_operation_target(folder, name, operation)
        actual = _byte_pin(before)
        blocker = write_blocker(config, "govern_project", digest, guide_ack)
        if blocker is not None:
            return blocker
        if actual == review.before_sha256:
            _verify_evidence(root, pins)
            after, _ = _candidate_bytes(root, before, operation, config)
            if sha256(after).hexdigest() != review.after_sha256:
                raise ValueError("The proposed output differs from the reviewed plan. Plan again.")
            if state is None:
                state = stack.enter_context(_directory(job, [STATE_DIR], create=True, durable=True))
            if active is None:
                _save(state, pending, intent)
            if _read_operation_target(folder, name, operation)[0] != before:
                raise ValueError(f"{operation.target!r}: The target changed before replacement. "
                                 f"Restore the reviewed bytes, then retry saved plan {digest}.")
            if before is None:
                _save(folder, name, after, mode, create=True)
            else:
                _save(folder, name, after, mode)
        elif actual != review.after_sha256 or active != intent:
            raise ValueError(f"{operation.target!r}: The target changed since planning (observed {actual}). "
                             "Inspect the target and review a new plan, or restore the pinned bytes to retry.")
        if sha256(_read_target(folder, name)[0]).hexdigest() != review.after_sha256:
            raise ValueError("Saved governance bytes differ. Restore the reviewed bytes and retry.")
        os.fsync(folder)
        _save(state, receipt, evidence)
        if not _completed_receipt(state, receipt, evidence):
            raise ValueError("The governance receipt could not be verified. Retry the same arguments.")
        if _optional_read(state, pending) == intent:
            os.unlink(pending, dir_fd=state)
        os.fsync(state)
    return result


def _byte_pin(data):
    return None if data is None else sha256(data).hexdigest()


def run_governance(config, project_id, job_id, operation, execution="plan", review=None,
                   expected_before_sha256=None, guide_ack=None):
    """Execute only the typed transformation and its reviewed byte delta."""
    from project_export import project_directory_lock

    if config.governance is None or (project_id, job_id) != (config.project_id, config.job_id):
        raise ValueError("Use the project and job bound to this governance endpoint.")
    pins = _authorize(config.governance, operation)
    parts = _safe_parts(operation.target, kind=operation.kind)
    if (execution == "write") != (review is not None):
        raise ValueError("Pass the reviewed arguments for write, or request a new plan without a review.")
    scoped = operation.kind in SCOPED_MARKDOWN_KINDS
    verify_only = isinstance(operation, VerifyChecksum)
    if verify_only and execution != "plan":
        raise ValueError("Checksum verification is read-only. Omit execution and review.")
    with config.project_root.open() as root, project_directory_lock(root), config.job_root.open() as job:
        if execution == "plan":
            with _checked_directory(root, parts[:-1]) as folder:
                before, _ = _read_operation_target(folder, parts[-1], operation)
            actual = _byte_pin(before)
            if ((scoped or verify_only or operation.kind in NEW_OPERATIONS or expected_before_sha256 is not None)
                    and expected_before_sha256 != actual):
                raise ValueError(f"Expected old SHA-256 does not match {operation.target!r} (observed {actual}). "
                                 "Inspect the target and review a new plan.")
            if verify_only:
                from governance_documents import verify_checksum

                return {"status": "verified", "verified": True, "before_sha256": actual,
                        "operation": operation.model_dump(mode="json"), "change": verify_checksum(root, before, operation)}
            _verify_evidence(root, pins)
            after, change = _candidate_bytes(root, before, operation, config)
            hashes = {"before_sha256": actual, "after_sha256": _byte_pin(after)}
        else:
            if expected_before_sha256 is not None or (review.before_sha256 is None) != isinstance(
                operation, (CreateMarkdown, CreateScopedMarkdown)
            ):
                raise ValueError("Use the exact write_arguments returned by planning.")
            hashes = review.model_dump(exclude={"plan_sha256"})
        excluded = (
            {"publication_plan_sha256"}
            if isinstance(operation, ReleaseTransition) and operation.publication_plan_sha256 is None else None
        )
        args = {"project_id": project_id, "job_id": job_id,
                "operation": operation.model_dump(mode="json", exclude=excluded)}
        if scoped:
            grant = config.governance.markdown_instructions.get(operation.target)
            if grant and hashes != grant.model_dump():
                raise ValueError("Instruction change differs from the operator-pinned prior and result SHA-256.")
            args["operation"] = {"kind": operation.kind, "target": operation.target,
                                 "payload_sha256": plan_sha256(args["operation"])}
        plan = {"schema_version": "1.0", **args, **hashes}
        digest = plan_sha256({"plan": plan, "binding": [config.project_root.identity, config.job_root.identity]})
        if execution == "plan":
            if scoped:
                return {"status": "planned", **plan, "change": change, "plan_sha256": digest,
                        "resubmit_operation": True, "write_arguments": {
                            "project_id": project_id, "job_id": job_id, "execution": "write",
                            "review": {**hashes, "plan_sha256": digest},
                        }}
            return {"status": "planned", **plan, "change": change, "plan_sha256": digest, "write_arguments": {
                **args, "execution": "write", "review": {**hashes, "plan_sha256": digest},
            }}
        if digest != review.plan_sha256:
            raise ValueError("The arguments differ from the reviewed governance plan. Plan again.")
        return _apply(root, parts, job, operation, pins, review, plan, config, guide_ack)


class GovernanceResult(GuideBlockerFields):
    status: Literal["planned", "verified", "blocked"]
    message: NotRequired[str]
    verified: NotRequired[bool]
    schema_version: NotRequired[str]
    project_id: NotRequired[str]
    job_id: NotRequired[str]
    operation: NotRequired[dict[str, object]]
    before_sha256: NotRequired[str | None]
    after_sha256: NotRequired[str]
    plan_sha256: NotRequired[str]
    change: NotRequired[dict[str, object]]
    write_arguments: NotRequired[dict[str, object]]
    resubmit_operation: NotRequired[bool]
    receipt: NotRequired[dict[str, str]]
    readback: NotRequired[dict[str, str]]


def register_project_governance(mcp, config):
    if config.governance is None:
        return

    @mcp.tool(
        structured_output=True,
        annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=False),
    )
    def govern_project(
        project_id: Key,
        job_id: Key,
        operation: Operation,
        execution: Literal["plan", "write"] = "plan",
        review: Review | None = None,
        expected_before_sha256: Digest | None = None,
        guide_ack: GuideToken | None = None,
    ) -> GovernanceResult:
        """Plan or apply one operator-granted documentation or registry operation.

        If a write asks for guide acknowledgment, follow next_call and add guide_ack to the exact write.
        """
        try:
            return run_governance(
                config, project_id, job_id, operation, execution, review, expected_before_sha256, guide_ack,
            )
        except (ValueError, RecursionError) as exc:
            return {"status": "blocked", "message": str(exc)}
        except OSError:
            return {"status": "blocked", "message": (
                "Check the exact file paths, access and storage. Retry with the same reviewed arguments."
            )}
