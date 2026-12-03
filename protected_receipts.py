"""Portable protected-edit receipts and durable apply identity."""

from contextlib import ExitStack, contextmanager
import fcntl
from hashlib import sha256
import json
import os
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field
from typing_extensions import TypedDict

from artifact_io import (
    _DIRECTORY, _directory, _parts, _read_file, canonical_json, plan_sha256, publish_packet, read_pinned,
)

PREVIEW_REQUEST_FAMILY = "protected-preview-request"
PREVIEW_LOCK_FAMILY = "protected-preview-lock"
REVIEW_FAMILY = "protected-edit-review"
INTENT_FAMILY = "protected-edit-intent"
APPLY_FAMILY = "protected-edit-apply"
RECEIPT_VERSION = 1
DOCUMENT_LIMIT = 128 * 1024
OUTPUT_LIMIT = 40 * 1024 * 1024
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
ApplyKey = Digest


class ReceiptPin(TypedDict):
    path: str
    sha256: Digest


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: Literal["reviewed_protected_edit"]
    review_sha256: Digest
    evidence: Annotated[str, Field(min_length=1, max_length=2048, pattern=r"\S")]


def validate_input_paths(paths):
    for path in paths.values():
        _parts(path)


def receipt_json(document):
    raw = canonical_json(document)
    if len(raw) > DOCUMENT_LIMIT:
        raise ValueError("The protected-edit receipt exceeds its JSON size limit.")
    return raw


def packet_path(family, identity):
    return f"artifact-packets/{family}/{identity}"


def pin(path, data):
    return {"path": path, "sha256": sha256(data).hexdigest()}


def load_review(root, ref, key):
    expected_path = packet_path(REVIEW_FAMILY, key) + "/review.json"
    if ref["path"] != expected_path:
        raise ValueError("Use the apply_key and review_receipt returned together by preview.")
    raw = read_pinned(root, expected_path, ref["sha256"], DOCUMENT_LIMIT)
    review = json.loads(raw)
    files = {"review.json": ref["sha256"]}
    if "preview_request" in review:
        for role, artifact in review["preview_artifacts"].items():
            name = f"{role}.png"
            if artifact["path"] != f"{packet_path(REVIEW_FAMILY, key)}/{name}":
                raise ValueError("Invalid sealed review artifact path.")
            files[name] = artifact["sha256"]
    seal = {"plan_sha256": key, "files": files}
    read_pinned(root, packet_path(REVIEW_FAMILY, key) + "/.seal.json", plan_sha256(seal), DOCUMENT_LIMIT)
    if (review.get("kind"), review.get("version"), review.get("path_base"), review.get("apply_key")) != (
        REVIEW_FAMILY, RECEIPT_VERSION, "job_root", key,
    ):
        raise ValueError("Use a supported protected-edit review receipt.")
    return review


def verify_review_artifacts(root, review):
    for ref in review["preview_artifacts"].values():
        read_pinned(root, ref["path"], ref["sha256"], OUTPUT_LIMIT)


def publish_review(root, key, document, artifacts=()):
    data = receipt_json(document)
    packet = publish_packet(root, REVIEW_FAMILY, key, {**dict(artifacts), "review.json": data},
                            verify_published=True, durable=True)
    return pin(f"{packet}/review.json", data)


@contextmanager
def lock_preview(root_fd, key):
    """Serialize a single request across processes without blocking other requests."""
    with _directory(root_fd, ["artifact-packets", PREVIEW_LOCK_FAMILY, key], create=True) as folder:
        try:
            fcntl.flock(folder, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True


def preview_key(project_id, job_id, request_id):
    return plan_sha256({"kind": PREVIEW_REQUEST_FAMILY, "project_id": project_id,
                        "job_id": job_id, "request_id": request_id})


def read_preview_member(root_fd, family, key, name):
    """Read an atomically published document and its seal pin, or return missing."""
    with ExitStack() as stack:
        try:
            parent = stack.enter_context(_directory(root_fd, ["artifact-packets", family]))
            folder = stack.enter_context(_directory(parent, [key]))
        except FileNotFoundError:
            return None
        seal = json.loads(_read_file(folder, [".seal.json"], DOCUMENT_LIMIT))
        raw = _read_file(folder, [name], DOCUMENT_LIMIT)
        ref = pin(f"{packet_path(family, key)}/{name}", raw)
        if seal["plan_sha256"] != key or seal["files"][name] != ref["sha256"]:
            raise ValueError("The preview packet seal differs from its document.")
        # Finish durability if the previous writer exited immediately after rename.
        os.fsync(parent)
        return json.loads(raw), ref


def preview_intent(root_fd, key):
    entry = read_preview_member(root_fd, PREVIEW_REQUEST_FAMILY, key, "request.json")
    if entry is None:
        return None
    document, ref = entry
    seal = {"plan_sha256": key, "files": {"request.json": ref["sha256"]}}
    read_pinned(root_fd, packet_path(PREVIEW_REQUEST_FAMILY, key) + "/.seal.json",
                plan_sha256(seal), DOCUMENT_LIMIT)
    return document


def reserve_preview(root_fd, key, intent):
    publish_packet(root_fd, PREVIEW_REQUEST_FAMILY, key, {"request.json": receipt_json(intent)},
                   verify_published=True, durable=True)


def completed_preview(root_fd, key, intent):
    entry = read_preview_member(root_fd, REVIEW_FAMILY, key, "review.json")
    if entry is None:
        return None
    _, ref = entry
    review = load_review(root_fd, ref, key)
    if review.get("preview_request") != plan_sha256(intent) or review["inputs"] != intent["inputs"]:
        raise ValueError("The sealed review differs from its preview request.")
    verify_review_artifacts(root_fd, review)
    return review, ref


def apply_identity(key):
    return plan_sha256({"kind": APPLY_FAMILY, "apply_key": key})


def reserve_apply(root, identity, intent):
    try:
        publish_packet(root, INTENT_FAMILY, identity, {"intent.json": intent},
                       verify_published=True, durable=True)
    except ValueError as exc:
        raise ValueError(f"Unable to reserve this apply key. {exc}") from exc


def completed_apply(root, identity, intent_sha256):
    """Read back the committed packet without relying on mutable review inputs."""
    packet = packet_path(APPLY_FAMILY, identity)
    try:
        with ExitStack() as stack:
            root_fd = os.open(root, _DIRECTORY)
            stack.callback(os.close, root_fd)
            try:
                parent = stack.enter_context(_directory(root_fd, packet.split("/")[:-1]))
                folder = stack.enter_context(_directory(parent, [identity]))
            except FileNotFoundError:
                return None
            seal = json.loads(_read_file(folder, [".seal.json"], DOCUMENT_LIMIT))
            if seal["plan_sha256"] != identity or set(seal["files"]) != {"apply.json", "result.png"}:
                raise ValueError("Invalid apply seal.")
            receipt_ref = {"path": f"{packet}/apply.json", "sha256": seal["files"]["apply.json"]}
            receipt = json.loads(read_pinned(root, receipt_ref["path"], receipt_ref["sha256"], DOCUMENT_LIMIT))
            if (receipt["kind"], receipt["version"], receipt["path_base"]) != (
                APPLY_FAMILY, RECEIPT_VERSION, "job_root",
            ):
                raise ValueError("Invalid apply receipt format.")
            if receipt["intent_sha256"] != intent_sha256:
                raise ValueError("The apply key is already bound to another request.")
            output = receipt["candidate"]
            if output != {"path": f"{packet}/result.png", "sha256": seal["files"]["result.png"]}:
                raise ValueError("Invalid apply candidate pin.")
            result = receipt["result"]
            if result["output_path"] != output["path"] or result["output_sha256"] != output["sha256"]:
                raise ValueError("The apply result differs from the candidate pin.")
            read_pinned(root, output["path"], output["sha256"], OUTPUT_LIMIT)
            # Finish durability even if the previous writer died immediately after rename.
            os.fsync(parent)
            return {**result, "apply_receipt": receipt_ref}
    except ValueError as exc:
        raise ValueError(f"Unable to replay the committed apply. {exc}") from exc
    except (OSError, KeyError, TypeError) as exc:
        raise ValueError("The committed apply packet is invalid. Inspect it before retrying.") from exc
