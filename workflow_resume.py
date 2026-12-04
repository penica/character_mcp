"""Read-only continuation for a pinned, bound protected-edit workflow."""

from hashlib import sha256
import json

from mcp.types import ToolAnnotations
from typing_extensions import NotRequired, TypedDict

from approval_set import _checked_directory, _path_parts
from artifact_io import canonical_json, plan_sha256
from edit_record import BundleRef, ExportedSetProvenance, FileRef, Identifier, _file_refs, decode_version
from project_export import MAX_TEXT_BYTES, MAX_TOTAL_BYTES, _read_at, verify_bundle
from protected_receipts import (
    APPLY_FAMILY, DOCUMENT_LIMIT, INTENT_FAMILY, OUTPUT_LIMIT, REVIEW_FAMILY, Approval,
    apply_identity, packet_path,
)
from receipt_evidence import INPUT_ROLES, JobReceiptPin, read_pin, receipt_edges
from strand_diagnostics import STRAND_INTENT_ROLES


class ToolCall(TypedDict):
    name: str
    arguments: dict[str, object]


class WorkflowResult(TypedDict):
    status: str
    completed: list[str]
    outstanding: list[str]
    blockers: list[dict[str, str]]
    limitations: list[str]
    evidence: dict[str, object]
    owner_decisions: dict[str, object]
    next_call: ToolCall | None
    recorded_next_action: NotRequired[dict[str, str]]


def call(name, **arguments):
    return {"name": name, "arguments": arguments}


def block(result, code, message, **context):
    result["status"] = "blocked"
    result["blockers"].append({"code": code, "message": message, **context})


def packet_member(job_fd, family, identity, name, members, *, optional=False, limit=DOCUMENT_LIMIT):
    packet = packet_path(family, identity)
    # Once the packet exists, a missing seal or member is damaged evidence.
    seal_path = f"{packet}/.seal.json"
    if optional:
        try:
            with _checked_directory(job_fd, _path_parts(packet)):
                pass
        except FileNotFoundError:
            return None
    raw = _read_at(job_fd, [*_path_parts(packet), ".seal.json"], DOCUMENT_LIMIT)
    seal = json.loads(raw)
    if (
        seal["plan_sha256"] != identity
        or set(seal["files"]) != set(members)
        or canonical_json(seal) != raw
        or (isinstance(members, dict) and any(
            seal["files"][member] != digest for member, digest in members.items()
        ))
    ):
        raise ValueError(f"Invalid packet seal at {seal_path!r}.")
    pin = JobReceiptPin(path=f"{packet}/{name}", sha256=seal["files"][name])
    return pin, read_pin(job_fd, pin.path, pin.sha256, limit)


def apply_arguments(review, review_ref, approval):
    edit = review["edit_arguments"]
    paths = edit["paths"]
    if not set(paths) <= set(INPUT_ROLES):
        raise ValueError("This review uses unsupported edit input roles.")
    nested_roles = {"inspection_roi", *STRAND_INTENT_ROLES}
    args = {f"{role}_path": path for role, path in paths.items() if role not in nested_roles}
    args.update({key: value for key, value in edit.items() if key != "paths"})
    return {
        **args, "stage": "apply", "confirmed": True, "apply_key": review["apply_key"],
        "review_id": review["review_id"], "review_receipt": review_ref.model_dump(),
        "owner_approval": approval.model_dump(),
    }


def replay_call(review, edges):
    edit = review["edit_arguments"]
    args = {
        f"{target}_ref": edges[source].model_dump()
        for source, target in (
            ("base", "base"), ("mask", "mask"), ("donor", "patch"), ("candidate", "expected"),
            ("opacity", "opacity"), ("exclusions", "exclusions"),
        ) if source in edges
    }
    return call(
        "artifact_verify_replay", task_id=review["apply_key"], check_kind="offline_fixture",
        recipe_id="protected_composite_v1", execution="plan",
        donor_blend=edit["donor_blend"], color=edit["color"], **args,
    )


def recover_bundle(config, result, binding, bundle_ref):
    with config.project_root.open() as project_fd:
        checked = verify_bundle(config, project_fd, bundle_ref)
        result["evidence"]["bundle"] = checked
        if checked["status"] == "complete":
            read_portable_receipts(project_fd, result, checked)
    if checked["status"] != "complete":
        result["status"] = "blocked"
        result["blockers"].extend(checked["blockers"])
        result["outstanding"].append(
            "Restore the pinned project evidence or retry the original reviewed export arguments if available.",
        )
        result["next_call"] = call("export_job_results", **binding, bundle_ref=bundle_ref.model_dump())
        return
    result.update(status="project_evidence_verified", completed=["project_bundle_verified"])
    recovery = checked["recovery"]
    if recovery.get("unmapped_dependencies"):
        result["limitations"].append("Some original job dependencies have no verified project copy.")
    record = recovery.get("record")
    if record:
        result["completed"].append("copied_record_verified")
        if "portable_candidate" in result["evidence"]:
            result["completed"].append("copied_apply_evidence_verified")
        provenance = record["provenance"]
        result["owner_decisions"]["recorded_artistic"] = provenance["artistic"]
        result["recorded_next_action"] = provenance["next_action"]
    result["limitations"].append("Project-only recovery reports copied evidence. Job writes require a live job and its own pins.")


def read_portable_receipts(project_fd, result, checked):
    recovery = checked["recovery"]
    record = recovery.get("record")
    if record is None:
        return
    mappings = {
        (item["source"]["root"], item["source"]["path"], item["source"]["sha256"]): item["project_paths"][0]
        for item in recovery["dependencies"] if item["project_paths"]
    }

    def mapped(pin):
        return mappings.get((pin.get("root", "job"), pin["path"], pin["sha256"]))

    def read(path, digest, limit):
        destination = mappings.get(("job", path, digest))
        if destination is None:
            raise ValueError(f"No verified project copy of {path!r}.")
        return read_pin(project_fd, destination, digest, limit)

    provenance = record["provenance"]
    review_pin, apply_pin = provenance.get("review_receipt"), provenance.get("apply_receipt")
    if not (review_pin and apply_pin and mapped(review_pin) and mapped(apply_pin)):
        return
    review_ref = JobReceiptPin.model_validate(review_pin)
    apply_ref = JobReceiptPin.model_validate(apply_pin)
    edges = receipt_edges(read, review_ref, apply_ref, verify_files=False)
    candidate = edges["candidate"].model_dump()
    if provenance["candidate"] != {"root": "job", **candidate}:
        raise ValueError("The copied record and apply receipt disagree about the candidate.")
    if mapped(candidate):
        result["evidence"]["portable_candidate"] = {
            "root": "project", "path": mapped(candidate), "sha256": candidate["sha256"],
        }
        receipt = json.loads(read(apply_ref.path, apply_ref.sha256, DOCUMENT_LIMIT))
        result["owner_decisions"]["copied_apply_attestation"] = Approval.model_validate(
            receipt["owner_approval"],
        ).model_dump()
        result["evidence"]["portable_apply_receipt"] = {
            "root": "project", "path": mapped(apply_pin), "sha256": apply_ref.sha256,
        }


def inspect_workflow(config, result, binding, record_ref, review_ref, approval, export_bundle_id):
    remaining = MAX_TOTAL_BYTES
    with config.job_root.open() as job_fd, config.project_root.open() as project_fd:
        def read(root_fd, path, digest, limit):
            nonlocal remaining
            try:
                raw = read_pin(root_fd, path, digest, min(remaining, limit))
            except (OSError, ValueError) as exc:
                raise ValueError(f"Restore or inspect the exact pinned file {path!r}.") from exc
            remaining -= len(raw)
            return raw

        def read_job(path, digest, limit):
            return read(job_fd, path, digest, limit)

        provenance = None
        apply_ref = None
        if record_ref:
            if record_ref.root != "job":
                raise ValueError("Use a job record pin or pass bundle_ref for project-only recovery.")
            raw = read_job(record_ref.path, record_ref.sha256, MAX_TEXT_BYTES)
            record = decode_version(raw, config, record_ref.path)
            result["evidence"]["record"] = record_ref.model_dump()
            result["completed"].append("record_version_verified")
            next_path = f"edit-records/{record.record_id}/{record.version + 1:06d}.json"
            try:
                successor = _read_at(job_fd, _path_parts(next_path), MAX_TEXT_BYTES)
            except FileNotFoundError:
                pass
            else:
                next_record = decode_version(successor, config, next_path)
                if next_record.previous_sha256 != record_ref.sha256:
                    raise ValueError("The adjacent record version does not match the pinned predecessor.")
                next_ref = FileRef(root="job", path=next_path, sha256=sha256(successor).hexdigest())
                block(result, "newer_record", "Resume with the newer verified record version.")
                result["evidence"]["successor"] = next_ref.model_dump()
                result["next_call"] = call("resume_protected_workflow", **binding, record_ref=next_ref.model_dump())
                return
            provenance = record.provenance
            if isinstance(provenance, ExportedSetProvenance):
                block(result, "exported_set_record", "Read the set record for its outstanding actions and member pins.")
                result["next_call"] = call(
                    "inspect_file", root="job", path=record_ref.path, expected_sha256=record_ref.sha256,
                )
                return
            if review_ref and review_ref != provenance.review_receipt:
                raise ValueError("The record and the supplied review refer to different evidence.")
            review_ref, apply_ref = provenance.review_receipt, provenance.apply_receipt
            for ref in dict.fromkeys((ref.root, ref.path, ref.sha256) for ref in _file_refs(provenance)):
                root, path, digest = ref
                # Verify the committed candidate through the apply packet below.
                if apply_ref and provenance.candidate and ref == (
                    provenance.candidate.root, provenance.candidate.path, provenance.candidate.sha256,
                ):
                    continue
                read(job_fd if root == "job" else project_fd, path, digest, OUTPUT_LIMIT)
            for bundle in provenance.bundle_refs:
                checked = verify_bundle(config, project_fd, bundle, remaining)
                if checked["status"] != "complete":
                    raise ValueError(f"Reconcile the pinned bundle at {bundle.index.path!r}.")
                remaining -= checked["bytes_checked"]
            if provenance.bundle_refs:
                result["evidence"]["bundle_refs"] = [ref.model_dump() for ref in provenance.bundle_refs]
            result["owner_decisions"]["artistic"] = provenance.artistic.model_dump()
            result["evidence"]["recorded_technical"] = provenance.technical.model_dump()
            result["recorded_next_action"] = provenance.next_action.model_dump()
            if provenance.phase == "superseded":
                result.update(status="superseded")
                ref = provenance.superseded_by.model_dump()
                result["next_call"] = call(
                    "inspect_file", root=ref["root"], path=ref["path"], expected_sha256=ref["sha256"],
                )
                return
        if review_ref is None:
            if provenance and provenance.artistic.state in {"rejected", "changes_requested"}:
                result["status"] = provenance.artistic.state
                result["outstanding"].append("Resolve the recorded owner decision before continuing this workflow.")
                return
            result["outstanding"].append("Supply a pinned protected-edit review receipt.")
            return

        review = json.loads(read_job(review_ref.path, review_ref.sha256, DOCUMENT_LIMIT))
        key = review["apply_key"]
        # Validate receipt identity before using its key to locate another packet.
        edges = receipt_edges(read_job, review_ref, None, verify_files=False)
        review_members = {"review.json": review_ref.sha256}
        if "preview_request" in review:
            prefix = packet_path(REVIEW_FAMILY, key) + "/"
            for role, artifact in review["preview_artifacts"].items():
                member = f"{role}.png"
                if len(_path_parts(member)) != 1 or artifact["path"] != prefix + member:
                    raise ValueError("A recoverable preview artifact lies outside the sealed review.")
                review_members[member] = artifact["sha256"]
        sealed_ref, _ = packet_member(job_fd, REVIEW_FAMILY, key, "review.json", review_members)
        if sealed_ref != review_ref:
            raise ValueError("The pinned review disagrees with its seal.")
        result["completed"].append("review_receipt_verified")
        result["evidence"]["review_receipt"] = review_ref.model_dump()
        identity = apply_identity(key)
        intent = packet_member(job_fd, INTENT_FAMILY, identity, "intent.json", ("intent.json",), optional=True)
        applied = packet_member(
            job_fd, APPLY_FAMILY, identity, "apply.json", ("apply.json", "result.png"), optional=True,
        )
        if intent:
            intent_ref, raw = intent
            saved = json.loads(raw)
            saved_approval = Approval.model_validate(saved["owner_approval"])
            expected = {
                "version": 1, "apply_key": key, "review_receipt": review_ref.model_dump(),
                "review_id": review["review_id"], "edit_arguments": review["edit_arguments"],
                "owner_approval": saved_approval.model_dump(),
            }
            if canonical_json(expected) != raw or saved_approval.review_sha256 != review_ref.sha256:
                raise ValueError("The saved apply intent does not match the review.")
            if approval and approval != saved_approval:
                raise ValueError("Use the owner attestation in the exact reserved apply intent.")
            approval = saved_approval
            result["evidence"]["apply_intent"] = intent_ref.model_dump()
            result["owner_decisions"]["apply_attestation"] = approval.model_dump()
        if applied:
            pin, raw = applied
            receipt = json.loads(raw)
            if (not intent or (apply_ref and apply_ref != pin)
                    or receipt["intent_sha256"] != plan_sha256(saved)
                    or receipt["owner_approval"] != approval.model_dump()):
                raise ValueError("The committed apply disagrees with the pinned receipt or reserved intent.")
            edges = receipt_edges(read_job, review_ref, pin, verify_files=False)
            candidate = edges["candidate"]
            candidate_pin, _ = packet_member(
                job_fd, APPLY_FAMILY, identity, "result.png", ("apply.json", "result.png"), limit=OUTPUT_LIMIT,
            )
            if candidate != candidate_pin or (provenance and provenance.candidate and
                    provenance.candidate != FileRef(root="job", **candidate.model_dump())):
                raise ValueError("The candidate disagrees with the committed apply.")
            result["evidence"].update(apply_receipt=pin.model_dump(), candidate=candidate.model_dump())
            result["completed"].append("apply_verified")
            result["status"] = "applied"
        elif apply_ref:
            raise ValueError("Restore the committed apply packet pinned by the record.")

        if not applied:
            for role, artifact in review["preview_artifacts"].items():
                if role not in edges:
                    edges[role] = JobReceiptPin(path=artifact["path"], sha256=artifact["sha256"])
        for role, pin in edges.items():
            if role in {"review_receipt", "apply_receipt", "candidate"}:
                continue
            if applied and role not in INPUT_ROLES:
                continue
            try:
                read_job(pin.path, pin.sha256, OUTPUT_LIMIT)
            except ValueError as exc:
                block(result, "stale_evidence", str(exc), role=role, path=pin.path, expected_sha256=pin.sha256)
        if result["blockers"]:
            result["outstanding"].append("Restore the exact pinned inputs or recover a verified project bundle.")
            first = result["blockers"][0]
            result["next_call"] = call(
                "inspect_file", root="job", mode="hash",
                path=first["path"], expected_sha256=first["expected_sha256"],
            )
            return

        result["evidence"]["review_dependencies"] = {role: pin.model_dump() for role, pin in edges.items()}
        if provenance and provenance.artistic.state in {"rejected", "changes_requested"}:
            result["status"] = provenance.artistic.state
            result["outstanding"].append("Resolve the recorded owner decision before continuing this workflow.")
            return
        if not applied:
            result["completed"].append("preview_evidence_verified")
            if review["warnings"] and any(warning.startswith("required_clear:") for warning in review["warnings"]):
                block(result, "required_clear_failed", "Correct the coverage failures and obtain a fresh review.")
                return
            if approval is None:
                result["status"] = "awaiting_owner_review"
                result["outstanding"].append("Obtain explicit owner approval for the exact sealed review.")
                proposed = edges["proposed"]
                result["next_call"] = call(
                    "inspect_file", root="job", path=proposed.path, expected_sha256=proposed.sha256,
                    mode="decoded", preview=True,
                )
                return
            if approval.review_sha256 != review_ref.sha256:
                raise ValueError("The supplied approval must attest to the exact review receipt.")
            result["owner_decisions"]["apply_attestation"] = approval.model_dump()
            result["status"] = "apply_interrupted" if intent else "ready_to_apply"
            result["outstanding"].append("Apply the exact owner-reviewed edit.")
            result["next_call"] = call("protected_edit", **apply_arguments(review, review_ref, approval))
        elif provenance and provenance.technical.state == "passed":
            result["completed"].append("recorded_technical_evidence_verified")
            if provenance.phase == "exported":
                result["status"] = "exported"
            else:
                result["outstanding"].append("Export the selected evidence under the configured policy.")
                if export_bundle_id and config.evidence_bundles and config.evidence_bundles.automatic:
                    result["next_call"] = call(
                        "export_job_results", **binding, bundle={
                            "bundle_id": export_bundle_id, "record_ref": record_ref.model_dump(),
                            "automatic": True, "portable": True,
                        },
                    )
        else:
            result["outstanding"].append("Independently verify and record the applied candidate.")
            result["next_call"] = replay_call(review, edges)


def register_resume_workflow(mcp, config):
    @mcp.tool(structured_output=True, annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    async def resume_protected_workflow(
        project_id: Identifier,
        job_id: Identifier,
        record_ref: FileRef | None = None,
        review_receipt: JobReceiptPin | None = None,
        owner_approval: Approval | None = None,
        bundle_ref: BundleRef | None = None,
        preview_request_id: Identifier | None = None,
        export_bundle_id: Identifier | None = None,
    ) -> WorkflowResult:
        """Find where a protected workflow stopped using the bound IDs and original
        preview_request_id, or pinned review receipt, record or bundle evidence.
        When using preview_request_id, supply it with the binding IDs alone.
        Read completed, outstanding, blockers and next_call for the supported continuation.
        Resume preserves the requirement for owner approval of the exact preview."""
        result = {
            "status": "needs_evidence", "completed": [], "outstanding": [], "blockers": [],
            "limitations": [
                "The result is a snapshot of the supplied pins. A pinned record version does not establish recency.",
                "Recorded artistic decisions and protected apply attestations are separate.",
                "Governance and release writes require their own plans and authorization.",
            ],
            "evidence": {}, "owner_decisions": {}, "next_call": None,
        }
        binding = {"project_id": project_id, "job_id": job_id}
        if (project_id, job_id) != (config.project_id, config.job_id):
            block(result, "binding_mismatch", "Call get_context and use the exact bound project and job IDs.")
            result["next_call"] = call("get_context")
            return result
        try:
            if preview_request_id is not None or bundle_ref is not None:
                if any(value is not None for value in (record_ref, review_receipt, owner_approval, export_bundle_id)):
                    raise ValueError("Use a bundle pin or preview request ID on its own with the binding IDs.")
                if bundle_ref is not None and preview_request_id is not None:
                    raise ValueError("Select either a bundle pin or a preview request ID.")
            if bundle_ref is not None:
                recover_bundle(config, result, binding, bundle_ref)
            elif preview_request_id is not None:
                tools = await mcp.list_tools()
                if any(tool.name == "protected_edit" and "request_id" in tool.input_schema.get("properties", {})
                       for tool in tools):
                    result["status"] = "preview_lookup_required"
                    result["outstanding"].append("Recover the sealed review pin before resuming.")
                    result["next_call"] = call(
                        "protected_edit", stage="recover_preview", request_id=preview_request_id, preview_mode="metadata",
                    )
                else:
                    block(result, "preview_recovery_unavailable", "Supply the saved review receipt pin on this build.")
            else:
                inspect_workflow(config, result, binding, record_ref, review_receipt, owner_approval, export_bundle_id)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
            # Evidence documents may be incomplete or damaged. Only explicit,
            # root-relative recovery data should be returned to the caller.
            message = str(exc) if type(exc) is ValueError else "Restore and reopen the exact pinned workflow evidence."
            block(result, "unverified_workflow", message)
        return result
