"""Typed, immutable edit provenance for a bound project job."""

import json
from contextlib import ExitStack
from hashlib import sha256
from pathlib import PurePosixPath
from typing import Annotated, Literal

from pydantic import (
    BaseModel, ConfigDict, Field, StrictInt, StringConstraints, field_validator, model_serializer, model_validator,
)
from typing_extensions import NotRequired, TypeAliasType, TypedDict

from approval_set import _path_parts
from artifact_io import canonical_json, plan_sha256
from file_inspection import MAX_TEXT_BYTES
from image_coordinates import coordinate_schema
from project_config import ProjectConfig
from project_stage import MAX_PIXELS, _image_metadata
from receipt_evidence import JobReceiptPin, read_pin, receipt_edges

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4096)]
Identifier = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Version = Annotated[StrictInt, Field(ge=1, le=999999)]
Phase = Literal["drafted", "planned", "reviewed", "applied", "verified", "exported", "superseded"]
IMAGE_SUFFIXES = {"PNG": {".png"}, "JPEG": {".jpg", ".jpeg"}, "WEBP": {".webp"}}


class RecordModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class FileRef(RecordModel):
    root: Literal["job", "project"]
    path: Annotated[str, StringConstraints(max_length=1024)]
    sha256: Digest

    @field_validator("path")
    @classmethod
    def validate_path(cls, value):
        if len(_path_parts(value)) > 64 or len(value.encode("utf-8")) > 4096:
            raise ValueError("Use a bounded root-relative file path.")
        return value


class BundleRef(RecordModel):
    bundle_id: Identifier
    index: FileRef

    @model_validator(mode="after")
    def require_project_index(self):
        if self.index.root != "project":
            raise ValueError("Use a project-relative bundle index pin.")
        return self


class Authority(RecordModel):
    role: Identifier
    ref: FileRef
    authority: Text
    scope: Text
    status: Text


PlacementCrop = TypeAliasType(
    "PlacementCrop",
    Annotated[
        tuple[StrictInt, StrictInt, StrictInt, StrictInt],
        coordinate_schema("integer", 4, "Native half-open [left, top, right, bottom]. Use JSON integer tokens."),
    ],
)


class Placement(RecordModel):
    source: FileRef
    crop: PlacementCrop | None = None
    transform: FileRef | None = None

    @field_validator("crop")
    @classmethod
    def validate_crop(cls, value):
        if value is not None:
            left, top, right, bottom = value
            if not (0 <= left < right and 0 <= top < bottom):
                raise ValueError("Supply a nonempty native half-open crop.")
        return value


class Generation(RecordModel):
    prompt: FileRef
    settings: FileRef
    executed_graph: FileRef
    receipt: FileRef


class Technical(RecordModel):
    state: Literal["pending", "passed", "failed"] = "pending"
    candidate: FileRef | None = None
    independent_verification: FileRef | None = None

    @model_validator(mode="after")
    def require_verification(self):
        if self.state != "pending" and (self.candidate is None or self.independent_verification is None):
            raise ValueError("Supply the candidate and independent verification evidence.")
        if self.candidate == self.independent_verification and self.candidate is not None:
            raise ValueError("Supply separate candidate and verification files.")
        return self


class OwnerDecision(RecordModel):
    caller_attested: Literal[True]
    owner: Text
    instruction: Text
    evidence: FileRef
    reviewed_candidate: FileRef

    @field_validator("caller_attested", mode="before")
    @classmethod
    def require_explicit_true(cls, value):
        if value is not True:
            raise ValueError("Explicitly attest that the owner gave the recorded instruction.")
        return value


class Artistic(RecordModel):
    state: Literal["pending", "changes_requested", "rejected", "approved"] = "pending"
    owner_decision: OwnerDecision | None = None

    @model_validator(mode="after")
    def require_decision(self):
        if (self.state == "pending") != (self.owner_decision is None):
            raise ValueError("Supply the actual caller-attested owner decision for a decided artistic state.")
        return self


class NextAction(RecordModel):
    action: Identifier
    instruction: Text


class EditProvenance(RecordModel):
    phase: Phase
    sources: list[Authority] = Field(default_factory=list, max_length=32)
    references: list[Authority] = Field(default_factory=list, max_length=32)
    placements: list[Placement] = Field(default_factory=list, max_length=32)
    generation: Generation | None = None
    donor_history: list[FileRef] = Field(default_factory=list, max_length=32)
    mask_history: list[FileRef] = Field(default_factory=list, max_length=32)
    coverage: list[FileRef] = Field(default_factory=list, max_length=32)
    review_evidence: list[FileRef] = Field(default_factory=list, max_length=32)
    candidate: FileRef | None = None
    review_receipt: JobReceiptPin | None = None
    apply_receipt: JobReceiptPin | None = None
    technical: Technical = Field(default_factory=Technical)
    artistic: Artistic = Field(default_factory=Artistic)
    visual_findings: list[Text] = Field(default_factory=list, max_length=32)
    corrections: list[Text] = Field(default_factory=list, max_length=32)
    export_pins: list[FileRef] = Field(default_factory=list, max_length=32)
    bundle_refs: list[BundleRef] = Field(default_factory=list, max_length=8)
    superseded_by: FileRef | None = None
    next_action: NextAction

    @model_serializer(mode="wrap")
    def serialize_provenance(self, serialize):
        data = serialize(self)
        for field in ("review_receipt", "apply_receipt"):
            if data.get(field) is None:
                data.pop(field, None)
        if not data["bundle_refs"]:
            data.pop("bundle_refs")
        return data

    @model_validator(mode="after")
    def check_subjects(self):
        if self.apply_receipt and not (self.review_receipt and self.candidate):
            raise ValueError("Supply the exact review receipt and candidate with the apply receipt.")
        if self.candidate and PurePosixPath(self.candidate.path).suffix.lower() != ".png":
            raise ValueError("Pin a PNG as the candidate.")
        if self.phase in {"applied", "verified", "exported"} and self.candidate is None:
            raise ValueError("Pin the applied candidate for this phase.")
        if self.phase == "verified" and self.technical.state != "passed":
            raise ValueError("Record passing independent verification for the verified phase.")
        if self.phase == "exported" and not (self.export_pins or self.bundle_refs):
            raise ValueError("Pin exported project files or an evidence bundle for the exported phase.")
        if len({ref.bundle_id.casefold() for ref in self.bundle_refs}) != len(self.bundle_refs):
            raise ValueError("Use distinct evidence bundle IDs.")
        if any(ref.root != "project" for ref in self.export_pins):
            raise ValueError("Use project-relative export pins.")
        if (self.phase == "superseded") != (self.superseded_by is not None):
            raise ValueError("Pin the successor only for a superseded record.")
        if self.technical.candidate is not None and self.technical.candidate != self.candidate:
            raise ValueError("Technical evidence must refer to the exact candidate pin.")
        decision = self.artistic.owner_decision
        if decision is not None:
            if decision.reviewed_candidate != self.candidate:
                raise ValueError("The owner decision must refer to the exact candidate pin.")
            if PurePosixPath(decision.evidence.path).suffix.lower() not in {".json", ".md"}:
                raise ValueError("Pin a JSON or Markdown record of the owner instruction.")
        return self


class ExportedMember(RecordModel):
    member_id: Identifier
    source: FileRef
    candidate: FileRef
    export: FileRef
    image_verification: Literal["pending", "passed", "failed"]
    verification_evidence: FileRef | None = None

    @model_validator(mode="after")
    def check_export(self):
        if self.export.root != "project":
            raise ValueError("Use a project-relative export pin.")
        if any(PurePosixPath(ref.path).suffix.lower() != ".png" for ref in (self.candidate, self.export)):
            raise ValueError("Pin PNG files for the candidate and export.")
        if self.candidate == self.export or self.candidate.sha256 != self.export.sha256:
            raise ValueError("Pin a separate project export with the exact candidate bytes.")
        evidence = self.verification_evidence
        if self.image_verification != "pending" and evidence is None:
            raise ValueError("Pin the member's independent image verification evidence.")
        if evidence and any(
            (evidence.root, evidence.path.casefold()) == (ref.root, ref.path.casefold())
            for ref in (self.source, self.candidate, self.export)
        ):
            raise ValueError("Pin a separate image verification evidence file.")
        return self


class OwnerScope(RecordModel):
    owner: Text
    scope: Text
    evidence: FileRef | None = None


class ExportedSetProvenance(RecordModel):
    phase: Literal["exported"]
    members: Annotated[list[ExportedMember], Field(min_length=2, max_length=32)]
    aggregate_outcome: Literal["pending", "passed", "failed"]
    owner_scope: OwnerScope
    outstanding_actions: list[NextAction] = Field(max_length=32)
    bundle_refs: list[BundleRef] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def check_members(self):
        if len({member.member_id.casefold() for member in self.members}) != len(self.members):
            raise ValueError("Use distinct member IDs, ignoring case.")
        if len({member.export.path.casefold() for member in self.members}) != len(self.members):
            raise ValueError("Pin a distinct project export path for each member.")
        states = {member.image_verification for member in self.members}
        aggregate = "failed" if "failed" in states else "pending" if "pending" in states else "passed"
        if self.aggregate_outcome != aggregate:
            raise ValueError(f"The member image verdicts require aggregate_outcome={aggregate!r}.")
        if len({ref.bundle_id.casefold() for ref in self.bundle_refs}) != len(self.bundle_refs):
            raise ValueError("Use distinct evidence bundle IDs.")
        return self


def protected_evidence(provenance, read):
    if provenance.review_receipt is None:
        return {}
    edges = receipt_edges(read, provenance.review_receipt, provenance.apply_receipt)
    candidate = edges.get("candidate")
    if candidate and provenance.candidate != FileRef(root="job", **candidate.model_dump()):
        raise ValueError("Use the exact job candidate pin from the apply receipt.")
    technical = provenance.technical.independent_verification
    decision = provenance.artistic.owner_decision
    independent_refs = [technical, decision.evidence if decision else None]
    receipt_paths = {pin.path for role, pin in edges.items() if role in {"review_receipt", "apply_receipt"}}
    if any(ref and ref.root == "job" and ref.path in receipt_paths for ref in independent_refs):
        raise ValueError("Supply separate independent verification and artistic decision evidence.")
    return edges


class EditVersion(RecordModel):
    contract: Literal["record_edit/v1"] = "record_edit/v1"
    project_id: Identifier
    job_id: Identifier
    record_id: Identifier
    version: Version
    previous_sha256: Digest | None
    provenance: EditProvenance | ExportedSetProvenance

    @model_validator(mode="after")
    def check_predecessor(self):
        if (self.version == 1) != (self.previous_sha256 is None):
            raise ValueError("Version 1 has no predecessor. Later versions require the previous record SHA-256.")
        return self

    @property
    def path(self):
        return f"edit-records/{self.record_id}/{self.version:06d}.json"


def decode_version(data, config, path):
    """Check that the pinned file uses the bound canonical record envelope."""
    record = EditVersion.model_validate_json(data)
    if (
        record.project_id != config.project_id or record.job_id != config.job_id
        or record.path != path or version_bytes(record) != data
    ):
        raise ValueError("Select an exact canonical record_edit version from this job.")
    return record


def version_bytes(record):
    return canonical_json(record.model_dump(mode="json")) + b"\n"


def _includes_instruction(value, instruction):
    if isinstance(value, str):
        return instruction in value
    if isinstance(value, dict):
        return any(_includes_instruction(child, instruction) for child in value.values())
    if isinstance(value, list):
        return any(_includes_instruction(child, instruction) for child in value)
    return False


def _file_refs(value):
    if isinstance(value, FileRef):
        yield value
    elif isinstance(value, BaseModel) and not isinstance(value, BundleRef):
        for _, child in value:
            yield from _file_refs(child)
    elif isinstance(value, list):
        for child in value:
            yield from _file_refs(child)


class RecordResult(TypedDict):
    status: Literal["planned", "written", "blocked", "conflict"]
    blockers: list[dict[str, str]]
    record_ref: NotRequired[FileRef]
    plan_sha256: NotRequired[str]
    write_arguments: NotRequired[dict[str, object]]


def register_record_edit(mcp, config: ProjectConfig):
    from project_export import (
        MAX_MEMBER_BYTES, MAX_TOTAL_BYTES, ProjectLockBusy, _block, _destination_hash, _install_verified,
        _read_at, project_directory_lock, verify_bundle,
    )

    @mcp.tool(structured_output=True)
    def record_edit(
        project_id: Identifier,
        job_id: Identifier,
        record_id: Identifier,
        version: Version,
        provenance: EditProvenance | ExportedSetProvenance,
        previous_sha256: Digest | None = None,
        execution: Literal["plan", "write"] = "plan",
        expected_plan_sha256: Digest | None = None,
    ) -> RecordResult:
        """Plan or write one immutable, numbered job provenance record.

        Keep the returned write_arguments for retry. Reopen record_ref with inspect_file.
        For an exported set, supply ordered member pins, image verdicts, owner scope and outstanding actions.
        Record a single-image artistic decision only with the actual caller-attested owner instruction.
        """
        result = {"status": "blocked", "blockers": []}
        if (project_id, job_id) != (config.project_id, config.job_id):
            result["blockers"].append(_block("binding_mismatch", "Supply the IDs assigned to this server."))
            return result
        request = {
            "project_id": project_id, "job_id": job_id, "record_id": record_id,
            "version": version, "previous_sha256": previous_sha256,
            "provenance": provenance.model_dump(mode="json"),
        }
        try:
            record = EditVersion.model_validate(request)
            data = version_bytes(record)
            path = _path_parts(record.path)
        except (ValueError, UnicodeError):
            result["blockers"].append(_block(
                "invalid_record", "Use a safe record ID and supply the previous record pin for versions after 1.",
            ))
            return result
        if len(data) > MAX_TEXT_BYTES:
            result["blockers"].append(_block("record_oversize", "Keep the encoded record within 1 MiB."))
            return result
        digest = plan_sha256({"contract": record.contract, **request})
        if execution == "write" and expected_plan_sha256 != digest:
            result["blockers"].append(_block("plan_mismatch", "Send the exact reviewed write_arguments."))
            return result

        pin = sha256(data).hexdigest()
        try:
            with config.job_root.open() as job_fd, project_directory_lock(job_fd), ExitStack() as project_scope:
                actual = _destination_hash(job_fd, path)
                if actual is not None and actual != pin:
                    result["status"] = "conflict"
                    result["blockers"].append(_block(
                        "version_conflict", "Reopen the existing version and plan its successor.",
                        path=record.path, actual_sha256=actual,
                    ))
                    return result

                if actual is None:
                    if previous_sha256 is not None:
                        previous_path = "/".join([*path[:-1], f"{version - 1:06d}.json"])
                        try:
                            previous = _read_at(job_fd, _path_parts(previous_path), MAX_TEXT_BYTES)
                            if sha256(previous).hexdigest() != previous_sha256:
                                raise ValueError("Previous record pin differs.")
                            decode_version(previous, config, previous_path)
                        except (OSError, ValueError):
                            result["blockers"].append(_block(
                                "stale_predecessor", "Restore or inspect the preceding record and supply its exact pin.",
                                path=previous_path,
                            ))
                            return result
                    remaining = MAX_TOTAL_BYTES

                    def read_receipt(path, digest, limit):
                        nonlocal remaining
                        snapshot = read_pin(job_fd, path, digest, min(limit, remaining))
                        remaining -= len(snapshot)
                        return snapshot

                    image_refs = {}
                    decision = None
                    exported_set = isinstance(provenance, ExportedSetProvenance)
                    if exported_set:
                        for member in provenance.members:
                            for ref in (member.source, member.candidate, member.export):
                                image_refs.setdefault((ref.root, ref.path, ref.sha256), set()).add(member.member_id)
                    else:
                        try:
                            protected_evidence(provenance, read_receipt)
                        except (OSError, ValueError) as exc:
                            result["blockers"].append(_block("invalid_protected_evidence", str(exc)))
                            return result
                        decision = provenance.artistic.owner_decision
                    refs = {(ref.root, ref.path, ref.sha256) for ref in _file_refs(provenance)}
                    remaining_pixels = MAX_PIXELS
                    image_formats = {}
                    project_fd = project_scope.enter_context(config.project_root.open())
                    if exported_set:
                        project_scope.enter_context(project_directory_lock(project_fd))
                    for bundle_ref in provenance.bundle_refs:
                        verified = verify_bundle(config, project_fd, bundle_ref, remaining)
                        if verified["status"] != "complete":
                            result["blockers"].append(_block(
                                "unverified_bundle", "Reconcile the pinned project bundle before recording it.",
                                path=bundle_ref.index.path,
                            ))
                            return result
                        remaining -= verified["bytes_checked"]
                    for root, ref_path, ref_pin in sorted(refs):
                        owner_evidence = decision is not None and (root, ref_path, ref_pin) == (
                            decision.evidence.root, decision.evidence.path, decision.evidence.sha256,
                        )
                        try:
                            limit = MAX_TEXT_BYTES if owner_evidence else MAX_MEMBER_BYTES
                            snapshot = _read_at(
                                job_fd if root == "job" else project_fd, _path_parts(ref_path),
                                min(remaining, limit),
                            )
                            if sha256(snapshot).hexdigest() != ref_pin:
                                raise ValueError("Reference pin differs.")
                            if owner_evidence:
                                text = snapshot.decode("utf-8")
                                evidence = json.loads(text) if ref_path.lower().endswith(".json") else text
                                if not _includes_instruction(evidence, decision.instruction):
                                    result["blockers"].append(_block(
                                        "owner_instruction_missing",
                                        "Pin evidence containing the actual owner's instruction.",
                                        root=root, path=ref_path,
                                    ))
                                    return result
                            remaining -= len(snapshot)
                        except (OSError, ValueError, RecursionError):
                            result["blockers"].append(_block(
                                "unverified_reference", "Supply readable evidence matching the exact file pin.",
                                root=root, path=ref_path, expected_sha256=ref_pin,
                            ))
                            return result
                        member_ids = image_refs.get((root, ref_path, ref_pin))
                        if member_ids:
                            try:
                                if ref_pin not in image_formats:
                                    metadata = _image_metadata(snapshot, remaining_pixels)
                                    image_formats[ref_pin] = metadata["format"]
                                    width, height = metadata["size"]
                                    remaining_pixels -= width * height
                                if PurePosixPath(ref_path).suffix.lower() not in IMAGE_SUFFIXES[image_formats[ref_pin]]:
                                    raise ValueError("Image format differs from the extension.")
                            except (ValueError, OverflowError):
                                result["blockers"].append(_block(
                                    "invalid_member_image",
                                    "Use a readable single-frame image within the decoded pixel budget.",
                                    root=root, path=ref_path, member_ids=", ".join(sorted(member_ids)),
                                ))
                                return result

                if execution == "write":
                    pin = _install_verified(job_fd, path, {
                        "state": "verified" if actual else "missing", "expected_sha256": pin,
                    }, data)
        except ProjectLockBusy:
            result["blockers"].append(_block("record_busy", "Retry the same arguments when the storage lock clears."))
            return result
        except (OSError, ValueError):
            result["blockers"].append(_block(
                "record_unavailable", "Check job storage and retry the same reviewed arguments.",
            ))
            return result

        result.update(
            status="written" if execution == "write" else "planned",
            record_ref={"root": "job", "path": record.path, "sha256": pin},
            plan_sha256=digest,
            write_arguments={**request, "execution": "write", "expected_plan_sha256": digest},
        )
        return result

    return record_edit
