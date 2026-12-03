"""Read the public, typed provenance edges of protected-edit v1 receipts."""

from hashlib import sha256
import json
from pathlib import PurePosixPath
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator

from approval_set import _check_alias, _checked_directory, _path_parts
from artifact_io import _read_file
from feature_coverage import MAX_COVERAGE_CROP_EDGE
from pixel_digest import PIXEL_DIGEST_VERSION
from protected_receipts import (
    APPLY_FAMILY, DOCUMENT_LIMIT, OUTPUT_LIMIT, REVIEW_FAMILY, Approval, apply_identity,
    packet_path, receipt_json,
)
from strand_diagnostics import STRAND_FINDINGS, STRAND_INTENT_ROLES

Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
INPUT_ROLES = (
    "base", "mask", "exclusions", "donor", "opacity", "donor_feature",
    "source_feature", "preserve_feature", "restoration", "inspection_roi", *STRAND_INTENT_ROLES,
)
INDEPENDENT_CROP_ROLES = tuple(
    f"coverage-{finding}-{side}" for finding in (
        "incoming_clipping", "incoming_exclusion_overlap", "outgoing_exclusion_overlap",
        "unresolved_outgoing", "unchanged_outgoing_samples", "background_drift", "color_remnants", *STRAND_FINDINGS,
    ) for side in ("mask", "proposed")
)
INDEPENDENT_PREVIEW_ROLES = ("compositor_weight", *INDEPENDENT_CROP_ROLES)
PREVIEW_ROLES = (
    "original", "proposed", "comparison", "overlay", "difference", "coverage_overlay",
    *(f"detail-{index}-{side}" for index in range(1, 5) for side in ("original", "proposed")),
    *INDEPENDENT_PREVIEW_ROLES,
)


class JobReceiptPin(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: Annotated[str, StringConstraints(max_length=1024)]
    sha256: Digest

    @field_validator("path")
    @classmethod
    def validate_path(cls, value):
        if len(_path_parts(value)) > 64 or len(value.encode("utf-8")) > 4096:
            raise ValueError("Use a bounded job-relative receipt path.")
        return value


def read_pin(root_fd, path, digest, limit):
    parts = _path_parts(path)
    with _checked_directory(root_fd, parts[:-1]) as folder:
        _check_alias(folder, parts[-1])
        raw = _read_file(folder, [parts[-1]], limit)
    if sha256(raw).hexdigest() != digest:
        raise ValueError(f"Stale evidence pin at {path!r}.")
    return raw


def _receipt(read, ref, family):
    raw = read(ref.path, ref.sha256, DOCUMENT_LIMIT)
    document = json.loads(raw)
    if (
        not isinstance(document, dict)
        or document.get("kind") != family
        or type(document.get("version")) is not int
        or document["version"] != 1
        or document.get("path_base") != "job_root"
        or receipt_json(document) != raw
    ):
        raise ValueError("Use canonical v1 protected-edit receipt JSON.")
    return document


def _edges(section, roles, required):
    if not isinstance(section, dict) or not set(required) <= section.keys():
        raise ValueError("The review receipt is missing required evidence pins.")
    for role in roles:
        if role in section:
            edge = section[role]
            yield role, JobReceiptPin(path=edge["path"], sha256=edge["sha256"])


def receipt_edges(read, review_ref, apply_ref, *, verify_files=True):
    """Verify receipt joins and optionally read every referenced PNG.

    A caller using a different evidence store must verify the returned pins
    before claiming that their files are available.
    """
    try:
        review = _receipt(read, review_ref, REVIEW_FAMILY)
        key = review["apply_key"]
        review_id = review["review_id"]
        proposed = review["proposed_pixel_sha256"]
        for digest in (key, review_id, proposed):
            JobReceiptPin(path="digest", sha256=digest)
        if (
            review_ref.path != f"{packet_path(REVIEW_FAMILY, key)}/review.json"
            or review["pixel_digest_version"] != PIXEL_DIGEST_VERSION
            or review["preview_artifacts"]["proposed"]["pixel_sha256"] != proposed
        ):
            raise ValueError("The review receipt identity or proposed pixel evidence differs.")
        edges = {"review_receipt": review_ref}
        if apply_ref:
            applied = _receipt(read, apply_ref, APPLY_FAMILY)
            candidate = JobReceiptPin.model_validate(applied["candidate"])
            result = applied["result"]
            approval = Approval.model_validate(applied["owner_approval"])
            packet = packet_path(APPLY_FAMILY, apply_identity(key))
            if (
                apply_ref.path != f"{packet}/apply.json"
                or candidate.path != f"{packet}/result.png"
                or applied["apply_key"] != key
                or result["apply_key"] != key
                or result["review_id"] != review_id
                or applied["review_receipt"] != review_ref.model_dump()
                or result["review_receipt"] != review_ref.model_dump()
                or approval.review_sha256 != review_ref.sha256
                or result["status"] != "verified"
                or applied["verification"]["matches_proposed"] is not True
                or result["output_pixel_sha256"] != proposed
                or result["output_path"] != candidate.path
                or result["output_sha256"] != candidate.sha256
            ):
                raise ValueError("The apply receipt does not match the reviewed edit and candidate.")
            edges.update(apply_receipt=apply_ref, candidate=candidate)
        input_edges = dict(_edges(review["inputs"], INPUT_ROLES, ("base", "mask")))
        declared = review["edit_arguments"]["paths"]
        if {role: path for role, path in declared.items() if role in INPUT_ROLES} != {
            role: pin.path for role, pin in input_edges.items()
        }:
            raise ValueError("The review input pins differ from the declared edit inputs.")
        edges.update(input_edges)
        artifacts = review["preview_artifacts"]
        preview_edges = dict(_edges(artifacts, PREVIEW_ROLES, ("original", "proposed", "comparison")))
        roi = input_edges.get("inspection_roi")
        inspection = review["edit_arguments"].get("coverage_inspection", {})
        if inspection.get("roi") != (roi.model_dump() if roi else None):
            raise ValueError("The inspection ROI pin differs from the declared coverage input.")
        strand_inspection = inspection.get("strands", {})
        for role in STRAND_INTENT_ROLES:
            ref = input_edges.get(role)
            if strand_inspection.get(role) != (ref.model_dump() if ref else None):
                raise ValueError(f"The {role} pin differs from the declared strand inspection input.")
        proposed_path = PurePosixPath(preview_edges["proposed"].path)
        if any(f"coverage-{finding}-mask" in preview_edges or f"coverage-{finding}-proposed" in preview_edges
               for finding in STRAND_FINDINGS) and "strands" not in inspection:
            raise ValueError("Strand preview crops require a declared strand inspection.")
        for role in INDEPENDENT_PREVIEW_ROLES:
            if role not in preview_edges:
                continue
            if roi is None or preview_edges[role].path != str(proposed_path.with_name(f"{role}.png")):
                raise ValueError(f"Use the saved preview PNG and inspection ROI for receipt role {role!r}.")
            if role in INDEPENDENT_CROP_ROLES:
                crop = artifacts[role]
                left, top, right, bottom = crop["box"]
                width, height = artifacts["proposed"]["size"]
                if (
                    not all(type(value) is int for value in (left, top, right, bottom))
                    or not (0 <= left < right <= width and 0 <= top < bottom <= height)
                    or max(right - left, bottom - top) > MAX_COVERAGE_CROP_EDGE
                    or crop["size"] != [right - left, bottom - top]
                ):
                    raise ValueError(f"Use a bounded native crop for receipt role {role!r}.")
        if "compositor_weight" in preview_edges:
            weight = artifacts["compositor_weight"]
            measured = review["coverage"]["features"]["independent"]["compositor_weight"]
            if (
                weight["mode"] != "I;16" or weight["mode"] != measured["mode"]
                or weight["pixel_sha256"] != measured["pixel_sha256"]
                or weight["size"] != artifacts["proposed"]["size"]
                or measured["denominator"] != 65025
            ):
                raise ValueError("The compositor weight pin disagrees with the independent coverage report.")
        edges.update(preview_edges)
        for role, pin in edges.items():
            if role in {"review_receipt", "apply_receipt"}:
                continue
            if PurePosixPath(pin.path).suffix.lower() != ".png":
                raise ValueError(f"Use a PNG pin for receipt role {role!r}.")
            if verify_files:
                read(pin.path, pin.sha256, OUTPUT_LIMIT)
        return edges
    except (OSError, ValueError, AttributeError, KeyError, TypeError, RecursionError) as exc:
        raise ValueError(f"Verify the protected-edit receipts and their evidence. {exc}") from exc
