"""Discover sealed project reviews and retain caller-attested owner decisions."""

import os
import re
from contextlib import contextmanager
from datetime import date
from typing import Annotated, Any, Literal

from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter
from typing_extensions import NotRequired, TypedDict

from approval_set import (
    CURRENT_MANIFEST,
    OWNER_DECISION_DIR,
    REVIEW_MANIFEST,
    VERSION,
    _checked_directory,
    _path_parts,
    _validate_text,
)
from artifact_io import _validate_sha256, canonical_json, plan_sha256
from lifecycle_scope import authorize_release_file, authorize_working, open_lifecycle_root, project_scope
from protected_edit import ActionableToolError
from publish_approved_set import (
    CONTROL,
    JOURNAL_LIMIT,
    MANIFEST_LIMIT,
    DecisionRef,
    DerivedFile,
    PriorDerivedPin,
    RequestId,
    _atomic_file,
    _authorize_project_spec,
    _check_pending,
    _digest,
    _manifest_pin,
    _object,
    _optional,
    _plan,
    _release_lock,
    _review_packet,
    _root_binding,
    _spec,
)

DECISION_LIMIT = 16 * 1024 * 1024
DIGEST = re.compile(r"[0-9a-f]{64}")
DecisionScope = Literal["art_only", "release", "release_and_derivatives"]
_REQUEST_ID = TypeAdapter(RequestId)


class PublicationInputs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    review_manifest_path: str
    review_manifest_sha256: str
    release_version: str
    publication_kind: Literal["first", "supersession"]
    expected_current_manifest_sha256: str | None = None
    derived_files: list[DerivedFile] = Field(default_factory=list)
    prior_derived_pins: list[PriorDerivedPin] = Field(default_factory=list)

    def publication_spec(self, scope, release_root):
        release, spec = _spec(
            release_root, self.review_manifest_path, self.review_manifest_sha256,
            self.release_version, self.publication_kind, None, self.expected_current_manifest_sha256,
            self.derived_files, self.prior_derived_pins,
        )
        _authorize_project_spec(scope, spec)
        return release, spec


class DecisionAttestation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["caller_attested"]
    decision: Literal["approve", "reject"]
    scope: DecisionScope
    owner: str
    date: date
    instruction: str


class ReviewSummary(TypedDict):
    selection_id: str
    review_manifest_path: str
    review_manifest_sha256: str
    manifest: NotRequired[dict[str, Any]]
    sealed_bytes_verified: NotRequired[bool]


class ReviewDiscoveryResult(TypedDict):
    reviews: list[ReviewSummary]
    next_after: str | None
    active_manifest_sha256: str | None


class PublicationIntentResult(TypedDict):
    publication_intent: dict[str, Any]
    publication_intent_sha256: str


class DecisionResult(TypedDict):
    decision_ref: DecisionRef
    decision_path: str
    record: dict[str, Any]


class DecisionLookupResult(TypedDict, total=False):
    state: Literal["not_found"]
    decision_ref: DecisionRef
    decision_path: str
    record: dict[str, Any]


@contextmanager
def _project_release(config, project_id, release_root, *, write=False):
    try:
        scope = project_scope(config, project_id, release_root)
        release = _path_parts(release_root)
        authorize_release_file(scope, release, f"{release_root}/{OWNER_DECISION_DIR}")
        with open_lifecycle_root(None, scope, "write" if write else "plan") as root:
            with _checked_directory(root, release) as release_fd:
                if write:
                    with _release_lock(release_fd):
                        yield scope, root, release_fd
                else:
                    yield scope, root, release_fd
    except ValueError as exc:
        raise ActionableToolError(str(exc)) from exc
    except OSError as exc:
        raise ActionableToolError(
            "Project review or decision I/O failed. Check path access, symlinks, storage and filesystem support. "
            "Retry an interrupted decision with the exact request ID and arguments."
        ) from exc


def _publication_intent(root, release_fd, release, spec, scope):
    try:
        with _checked_directory(release_fd, [CONTROL]) as control:
            _check_pending(control, None)
    except FileNotFoundError:
        pass
    active = _optional(release_fd, [CURRENT_MANIFEST], MANIFEST_LIMIT)
    intent, _ = _plan(root, release, spec, active, scope, _root_binding(root, scope.project_root.path))
    if len(canonical_json(intent)) > JOURNAL_LIMIT:
        raise ValueError("The publication intent exceeds the journal size limit.")
    return intent["publication_review"]


def _decision_name(request_id):
    return f"{_REQUEST_ID.validate_python(request_id)}.json"


def _read_decision(release_fd, request_id):
    return _optional(release_fd, [OWNER_DECISION_DIR, _decision_name(request_id)], DECISION_LIMIT)


def _decision_result(raw, project_id, release_root, request_id):
    record = _object(raw)
    if (
        record.get("schema_version") != 1
        or record.get("project_id") != project_id
        or record.get("release_root") != release_root
        or record.get("request_id") != request_id
        or canonical_json(record) != raw
        or plan_sha256(record.get("publication_intent")) != record.get("publication_intent_sha256")
    ):
        raise ValueError("The stored owner decision conflicts with its project, release, request or intent.")
    return {
        "decision_ref": {"request_id": request_id, "sha256": _digest(raw)},
        "decision_path": f"{release_root}/{OWNER_DECISION_DIR}/{_decision_name(request_id)}",
        "record": record,
    }


def require_publication_decision(release_fd, project_id, release_root, decision_ref, publication_intent):
    """Verify a pinned record against the exact shared preflight result under the publication locks."""
    raw = _read_decision(release_fd, decision_ref.request_id)
    record = verify_publication_decision(raw, project_id, release_root, decision_ref)
    if record["publication_intent_sha256"] != plan_sha256(publication_intent):
        raise ValueError("The owner decision binds a different publication intent. Obtain a fresh decision.")
    return record


def verify_publication_decision(raw, project_id, release_root, decision_ref):
    """Verify the encoded approval record and its bound review."""
    _validate_sha256(decision_ref.sha256)
    if raw is None or _digest(raw) != decision_ref.sha256:
        raise ValueError("Supply the exact pinned project owner decision.")
    record = _decision_result(raw, project_id, release_root, decision_ref.request_id)["record"]
    attestation = DecisionAttestation.model_validate(record["attestation"])
    derivatives = record["publication_intent"]["inputs"]["derived_files"]
    if attestation.decision != "approve" or attestation.scope == "art_only":
        raise ValueError("This owner decision does not authorize publication.")
    if derivatives and attestation.scope != "release_and_derivatives":
        raise ValueError("This owner decision does not authorize the selected derivatives.")
    return record


def _discover(root, scope, release_root, candidates_path, version, selection_id, after, limit):
    parent = [*_path_parts(candidates_path), "_For_Approval", version]
    authorize_working(scope, parent[:-2])
    if not VERSION.fullmatch(version):
        raise ValueError("Supply a canonical vX.Y release version.")
    for value in (selection_id, after):
        if value is not None:
            _validate_sha256(value)
    try:
        with _checked_directory(root, parent) as folder:
            ids = [selection_id] if selection_id else sorted(
                name for name in os.listdir(folder) if DIGEST.fullmatch(name) and (after is None or name > after)
            )
    except FileNotFoundError:
        ids = []
    items = []
    for identity in ids:
        path = [*parent, identity, REVIEW_MANIFEST]
        raw = _optional(root, path, MANIFEST_LIMIT)
        if raw is None:
            continue
        review = _object(raw)
        if review.get("release_root") != release_root or review.get("project_id") != scope.project_id:
            continue
        if len(items) == limit:
            return {"reviews": items, "next_after": items[-1]["selection_id"]}
        item = {
            "selection_id": identity,
            "review_manifest_path": "/".join(path),
            "review_manifest_sha256": _digest(raw),
        }
        if selection_id:
            inputs = PublicationInputs(
                review_manifest_path=item["review_manifest_path"],
                review_manifest_sha256=item["review_manifest_sha256"],
                release_version=version,
                publication_kind="first" if review.get("expected_current_manifest_sha256") is None
                else "supersession",
                expected_current_manifest_sha256=review.get("expected_current_manifest_sha256"),
            )
            release, spec = inputs.publication_spec(scope, release_root)
            item["manifest"], _, _, _ = _review_packet(root, spec, release)
            item["sealed_bytes_verified"] = True
        items.append(item)
    return {"reviews": items, "next_after": None}


def register_project_owner_decisions(mcp, config):
    if not config.allow_project_lifecycle or not config.revision_roots:
        return

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=True))
    def discover_project_reviews(
        project_id: str,
        release_root: str,
        candidates_path: str,
        release_version: str,
        selection_id: str | None = None,
        after: str | None = None,
        expected_review_manifest_sha256: str | None = None,
        limit: Annotated[int, Field(ge=1, le=50)] = 20,
    ) -> ReviewDiscoveryResult:
        """List sealed review pins or verify one selection and return its ordered manifest."""
        with _project_release(config, project_id, release_root) as (scope, root, release_fd):
            if selection_id is not None and after is not None:
                raise ValueError("Use after only when listing reviews.")
            result = _discover(root, scope, release_root, candidates_path, release_version, selection_id, after, limit)
            if expected_review_manifest_sha256 is not None:
                _validate_sha256(expected_review_manifest_sha256)
                if selection_id is None or not result["reviews"] or (
                    result["reviews"][0]["review_manifest_sha256"] != expected_review_manifest_sha256
                ):
                    raise ValueError("Supply the exact selection ID and review manifest pin.")
            active = _optional(release_fd, [CURRENT_MANIFEST], MANIFEST_LIMIT)
            return {**result, "active_manifest_sha256": _manifest_pin(active)}

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=True))
    def plan_publication_intent(
        project_id: str, release_root: str, publication: PublicationInputs,
    ) -> PublicationIntentResult:
        """Run read-only project publication preflight on the sealed review manifest pin.
        Show the exact publication_intent and publication_intent_sha256 to the owner
        and wait for approval before recording a decision."""
        with _project_release(config, project_id, release_root) as (scope, root, release_fd):
            release, spec = publication.publication_spec(scope, release_root)
            intent = _publication_intent(root, release_fd, release, spec, scope)
            return {"publication_intent": intent, "publication_intent_sha256": plan_sha256(intent)}

    @mcp.tool()
    def record_project_owner_decision(
        project_id: str,
        release_root: str,
        request_id: RequestId,
        publication: PublicationInputs,
        publication_intent_sha256: str,
        attestation: DecisionAttestation,
    ) -> DecisionResult:
        """Record an actual owner approval for the exact sealed review and publication intent.
        Use the reviewed publication arguments and publication_intent_sha256 with the
        caller attestation of the owner instruction. Retain decision_ref for publish_approved_set."""
        with _project_release(config, project_id, release_root, write=True) as (scope, root, release_fd):
            _validate_sha256(publication_intent_sha256)
            _validate_text(attestation.owner, "owner", 256)
            _validate_text(attestation.instruction.translate(str.maketrans("\r\n\t", "   ")), "instruction", 8192)
            release, spec = publication.publication_spec(scope, release_root)
            request = {
                "schema_version": 1,
                "project_id": project_id,
                "release_root": release_root,
                "request_id": request_id,
                "publication_intent_sha256": publication_intent_sha256,
                "attestation": attestation.model_dump(mode="json"),
            }
            raw = _read_decision(release_fd, request_id)
            if raw is not None:
                result = _decision_result(raw, project_id, release_root, request_id)
                record = result["record"]
                inputs = {key: value for key, value in spec.items() if key != "owner_approval"}
                if any(record.get(key) != value for key, value in request.items()) or (
                    record["publication_intent"]["inputs"] != inputs
                ):
                    raise ValueError("This request ID already records a different owner decision or publication intent.")
                with _checked_directory(release_fd, [OWNER_DECISION_DIR]) as folder:
                    os.fsync(folder)
                return result
            intent = _publication_intent(root, release_fd, release, spec, scope)
            if plan_sha256(intent) != publication_intent_sha256:
                raise ValueError("The publication intent changed. Review a fresh plan and obtain a fresh owner decision.")
            raw = canonical_json({**request, "publication_intent": intent})
            if len(raw) > DECISION_LIMIT:
                raise ValueError("The owner decision exceeds the record size limit.")
            with _checked_directory(release_fd, [OWNER_DECISION_DIR], create=True) as folder:
                _atomic_file(folder, _decision_name(request_id), raw)
            saved = _read_decision(release_fd, request_id)
            if saved != raw:
                raise ValueError("Read-back owner decision differs from the submitted record.")
            return _decision_result(saved, project_id, release_root, request_id)

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=True))
    def get_project_owner_decision(
        project_id: str, release_root: str, request_id: RequestId,
    ) -> DecisionLookupResult:
        """Reopen the durable historical decision and return its exact byte pin."""
        with _project_release(config, project_id, release_root) as (_, _, release_fd):
            raw = _read_decision(release_fd, request_id)
            if raw is None:
                return {"state": "not_found"}
            return _decision_result(raw, project_id, release_root, request_id)
