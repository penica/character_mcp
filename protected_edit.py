"""Preview and verify lossless masked edits on local PNG files."""

from contextlib import ExitStack
from functools import partial
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
from secrets import token_hex
import stat
from struct import pack
from tempfile import TemporaryDirectory
from typing import Annotated, Literal, get_args
from uuid import uuid4

from mcp.server.mcpserver import Image as MCPImage
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent
from PIL import Image, ImageChops, ImageMath, PngImagePlugin
from pydantic import Field
from typing_extensions import NotRequired, TypedDict

from artifact_io import canonical_json, plan_sha256, publish_packet, read_pinned
from feature_coverage import (
    COVERAGE_COLORS, MAX_COVERAGE_CROP_EDGE, CoverageCondition, CoverageRegion, FeatureCoverage,
    coverage_overlay, measure_coverage,
    measure_independent,
)
from image_coordinates import NativeBox
from pixel_digest import PIXEL_DIGEST_VERSION, decoded_pixel_sha256
from protected_receipts import (
    APPLY_FAMILY, OUTPUT_LIMIT, RECEIPT_VERSION, REVIEW_FAMILY, ApplyKey, Approval, ReceiptPin,
    apply_identity, completed_apply, completed_preview, load_review, lock_preview, packet_path, pin, preview_intent,
    preview_key, publish_review, receipt_json, reserve_apply, reserve_preview, validate_input_paths,
    verify_review_artifacts,
)

MAX_BYTES = 32 * 1024 * 1024
MAX_PIXELS = 8_000_000
MAX_REVIEW_BOXES = 4
MAX_REVIEW_EDGE = 768
MAX_INLINE_EDGE = 1560
MAX_INLINE_BYTES = 2 * 1024 * 1024
REVIEW_CONTRACT_VERSION = 3


class ExpectedJobError(ValueError):
    """A job failure with an authored, client-safe recovery message."""


class ActionableToolError(ToolError, ValueError):
    """Expose expected failures through MCP and preserve direct-call compatibility."""


class EditInputHashes(TypedDict):
    base: str
    mask: str
    exclusions: NotRequired[str]
    donor: NotRequired[str]
    opacity: NotRequired[str]
    donor_feature: NotRequired[str]
    source_feature: NotRequired[str]
    preserve_feature: NotRequired[str]
    restoration: NotRequired[str]
    inspection_roi: NotRequired[str]
    deliberate_blend: NotRequired[str]
    intentional_breaks: NotRequired[str]


class UnavailableCoverage(TypedDict):
    threshold: int
    available: Literal[False]
    reason: Literal["opaque_donor_requires_feature_mask"]


class MeasuredCoverage(TypedDict):
    threshold: int
    available: Literal[True]
    meaningful_pixels: int
    outside_permission: CoverageRegion
    over_exclusions: CoverageRegion


class EditOverlay(TypedDict):
    editable: Literal["cyan"]
    excluded: Literal["magenta"]
    clipped_donor: NotRequired[Literal["orange"]]


class ChangeCounts(TypedDict):
    changed_rgb_pixels: int
    changed_pixels_outside: int
    changed_exclusion_pixels: int
    changed_alpha_pixels: int


class PreviewArtifact(TypedDict):
    role: str
    path: str
    sha256: str
    pixel_sha256: str
    size: tuple[int, int]
    mode: str
    content_index: int | None
    box: NotRequired[tuple[int, int, int, int]]
    scale: NotRequired[float]
    inspect: NotRequired[dict]


class EditResult(TypedDict):
    review_id: NotRequired[str]
    input_sha256: NotRequired[EditInputHashes]
    color: NotRequired[str | None]
    review_contract_version: NotRequired[int]
    pixel_digest_version: NotRequired[str]
    proposed_pixel_sha256: NotRequired[str]
    counts: NotRequired[ChangeCounts]
    output_pixel_sha256: NotRequired[str]
    artifacts: NotRequired[list[PreviewArtifact]]

    status: Literal["awaiting_review", "verified", "missing", "pending", "conflict"]
    overlay: NotRequired[EditOverlay]
    donor_coverage: NotRequired[MeasuredCoverage | UnavailableCoverage]
    feature_coverage: NotRequired[FeatureCoverage]
    coverage_overlay_legend: NotRequired[dict[str, str]]
    confirmation: NotRequired[Literal["caller_attestation"]]
    output_path: NotRequired[str]
    output_sha256: NotRequired[str]
    changed_pixels_outside: NotRequired[Literal[0]]
    apply_key: NotRequired[ApplyKey]
    review_receipt: NotRequired[ReceiptPin]
    apply_receipt: NotRequired[ReceiptPin]
    request_id: NotRequired[str]
    recovery_status: NotRequired[Literal["missing", "pending", "completed", "conflict"]]
    message: NotRequired[str]
    inspect_receipt: NotRequired[dict]
    delivery: NotRequired[dict]


PreviewRequestId = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")]
PreviewMode = Literal["all", "selected", "metadata"]
PreviewRoles = Annotated[list[Annotated[str, Field(min_length=1, max_length=80)]], Field(max_length=32)]


def load_png(root, name, modes):
    parts = name.split("/")
    if any(part in {"", ".", ".."} or "\\" in part or "\0" in part for part in parts):
        raise ExpectedJobError("Supply a root-relative PNG path without traversal.")
    directories = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        with ExitStack() as stack:
            fd = os.dup(root) if isinstance(root, int) else os.open(root, directories)
            stack.callback(os.close, fd)
            for part in parts[:-1]:
                fd = os.open(part, directories, dir_fd=fd)
                stack.callback(os.close, fd)
            file_fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            with os.fdopen(file_fd, "rb") as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
                    raise ExpectedJobError("Use a regular PNG file within the size limit.")
                raw = stream.read(MAX_BYTES + 1)
                if len(raw) != info.st_size:
                    raise ExpectedJobError("The PNG changed while reading. Retry with a stable source.")
        return decode_edit_png(raw, modes), sha256(raw).hexdigest()
    except OSError as exc:
        raise ExpectedJobError("Use a readable PNG within the configured edit root, without symlinks.") from exc


def decode_edit_png(raw, modes):
    if raw[24:25] != b"\x08":
        raise ExpectedJobError("Use an 8-bit PNG.")
    try:
        with Image.open(BytesIO(raw), formats=["PNG"]) as image:
            if (image.mode not in modes or image.width * image.height > MAX_PIXELS
                    or getattr(image, "n_frames", 1) != 1
                    or "transparency" in image.info):
                raise ExpectedJobError("Use a single-frame PNG with the required mode and pixel limit.")
            return image.copy()
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ExpectedJobError("Use a readable PNG within the configured edit root, without symlinks.") from exc


def load_mask(root, path, size):
    return read_edit_mask(partial(load_png, root), path, size)


def read_edit_mask(load, path, size):
    mask, digest = load(path, {"L"})
    if mask.size != size or any(mask.histogram()[1:255]):
        raise ExpectedJobError("Use a native-size L-mode mask containing only 0 and 255.")
    return mask, digest


def normalize_edit_color(donor, color):
    if (donor is None) == (color is None):
        raise ExpectedJobError("Supply exactly one of donor_path or color.")
    if color is not None:
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ExpectedJobError("Supply a solid color in #RRGGBB form.")
        return color.lower()
    return None


def load_edit_inputs(load, base_path, mask_path, exclusions_path, donor_path,
                     opacity_path, color, donor_blend, donor_feature_path=None):
    base, base_hash = load(base_path, {"RGB", "RGBA"})
    permission, mask_hash = read_edit_mask(load, mask_path, base.size)
    editable = permission
    excluded = None
    hashes = {"base": base_hash, "mask": mask_hash}
    if exclusions_path is not None:
        excluded, hashes["exclusions"] = read_edit_mask(load, exclusions_path, base.size)
        editable = ImageChops.subtract(editable, excluded)
    if not editable.getbbox():
        raise ExpectedJobError("Supply a mask with editable pixels after exclusions.")
    opacity = feature = alpha = None
    if opacity_path is not None:
        opacity, hashes["opacity"] = load(opacity_path, {"L"})
        if opacity.size != base.size:
            raise ExpectedJobError("Use a native-size L-mode opacity PNG.")
    if donor_feature_path is not None:
        feature, hashes["donor_feature"] = read_edit_mask(load, donor_feature_path, base.size)
    use_alpha = opacity is not None
    if donor_path is not None:
        donor, hashes["donor"] = load(donor_path, {"RGB", "RGBA"})
        if donor.size != base.size or donor.info.get("icc_profile") != base.info.get("icc_profile"):
            raise ExpectedJobError("Use an aligned donor with the base dimensions and ICC profile.")
        use_alpha = use_alpha or donor_blend == "alpha" or (base.mode, donor.mode) == ("RGB", "RGBA")
        if use_alpha and donor.mode == "RGBA":
            alpha = donor.getchannel("A")
        if not use_alpha and donor.mode != base.mode:
            raise ExpectedJobError("Use donor_blend='alpha' for an RGB donor on an RGBA base.")
    else:
        donor = Image.new("RGB", base.size, color)
        if base.mode == "RGBA":
            donor.putalpha(base.getchannel("A"))
    return base, donor, permission, editable, excluded, opacity, feature, alpha, use_alpha, hashes


def change_counts(base, result, editable, excluded):
    if base.mode != result.mode or base.size != result.size:
        raise ExpectedJobError("Saved PNG geometry or mode changed. Ask the operator to inspect verification before retrying.")
    red, green, blue, *alpha_channels = ImageChops.difference(base, result).split()
    rgb = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    alpha = alpha_channels[0] if alpha_channels else None
    changed = ImageChops.lighter(rgb, alpha) if alpha is not None else rgb
    total = base.width * base.height
    outside = ImageChops.multiply(changed, ImageChops.invert(editable))
    return {
        "changed_rgb_pixels": total - rgb.histogram()[0],
        "changed_pixels_outside": total - outside.histogram()[0],
        "changed_exclusion_pixels": (
            total - ImageChops.multiply(changed, excluded).histogram()[0] if excluded is not None else 0
        ),
        "changed_alpha_pixels": total - alpha.histogram()[0] if alpha is not None else 0,
    }


def meaningful_donor(donor, feature, threshold):
    alpha = donor.getchannel("A") if donor.mode == "RGBA" else None
    if alpha is None or alpha.getextrema() == (255, 255):
        return feature
    meaningful = alpha.point(lambda value: 255 if value >= threshold else 0)
    return ImageChops.darker(meaningful, feature) if feature is not None else meaningful


def donor_coverage(donor, editable, excluded, feature, threshold):
    meaningful = meaningful_donor(donor, feature, threshold)
    if meaningful is None:
        return {"threshold": threshold, "available": False,
                "reason": "opaque_donor_requires_feature_mask"}, None
    coverage = {"threshold": threshold, "available": True}
    clipped = ImageChops.subtract(meaningful, editable)
    over_exclusions = ImageChops.darker(meaningful, excluded) if excluded is not None else None
    coverage["meaningful_pixels"] = meaningful.histogram()[255]
    for region, mask in (("outside_permission", clipped), ("over_exclusions", over_exclusions)):
        box = mask.getbbox() if mask is not None else None
        coverage[region] = {
            "pixels": mask.histogram()[255] if box else 0,
            "bbox": list(box) if box else None,
        }
    return coverage, clipped


def blend_rgb(base, donor, alpha, opacity):
    if alpha is None and opacity is None:
        blended = donor.convert("RGB")
    elif alpha is None or opacity is None:
        weight = opacity if alpha is None else alpha
        blended = Image.composite(donor.convert("RGB"), base.convert("RGB"), weight)
    else:
        # Round once after multiplying the two independent 8-bit weights.
        weight = ImageMath.lambda_eval(lambda args: args["alpha"] * args["opacity"],
                                       alpha=alpha, opacity=opacity)

        def blend_channel(args):
            weight = args["weight"]
            return args["convert"](
                (args["donor"] * weight + args["base"] * (65025 - weight) + 32512) / 65025,
                "L",
            )

        blended = Image.merge("RGB", [
            ImageMath.lambda_eval(blend_channel, base=base.getchannel(channel),
                                  donor=donor.getchannel(channel), weight=weight)
            for channel in "RGB"
        ])
    if base.mode == "RGBA":
        blended.putalpha(base.getchannel("A"))
    return blended


def compose_edit(base, donor, editable, *, use_alpha, alpha, opacity):
    result = base.copy()
    if use_alpha:
        donor = blend_rgb(base, donor, alpha, opacity)
    result.paste(donor, mask=editable)
    return result


def edit_overlay(base, editable, excluded, clipped=None):
    overlay = base.convert("RGBA")
    overlay.paste((0, 255, 255, 255), mask=editable.point(lambda value: value // 2))
    if excluded is not None:
        overlay.paste((255, 0, 255, 255), mask=excluded.point(lambda value: value // 2))
    if clipped is not None:
        overlay.paste((255, 165, 0, 255), mask=clipped)
    return overlay


def inline_overlay(overlay):
    overlay.thumbnail((MAX_REVIEW_EDGE, MAX_REVIEW_EDGE))
    buffer = BytesIO()
    overlay.save(buffer, format="PNG")
    return MCPImage(data=buffer.getvalue(), format="png").to_image_content()


def validate_preview_boxes(boxes, width, height):
    for left, top, right, bottom in boxes:
        if not (0 <= left < right <= width and 0 <= top < bottom <= height):
            raise ExpectedJobError("Use nonempty native review boxes within the base dimensions.")
        if max(right - left, bottom - top) > MAX_REVIEW_EDGE:
            raise ExpectedJobError("Use review boxes at most 768 pixels on each edge.")


def save_preview(root, base, result, overlay, include_proposed, include_difference, boxes, blocks,
                 coverage_image=None, *, durable=False, independent_masks=None, compositor_weight=None,
                 sealed_key=None, sealed_files=None):
    from review_images import save_pair

    validate_preview_boxes(boxes, *base.size)

    job_name = f"character-mcp-preview-{uuid4().hex}"
    artifact_dir = packet_path(REVIEW_FAMILY, sealed_key) if sealed_key else job_name
    artifacts = []
    remaining = MAX_INLINE_BYTES
    with TemporaryDirectory(prefix=".character-mcp-", dir=root) as temporary:
        packet = Path(temporary) / job_name
        packet.mkdir(mode=0o700)

        def record(role, image, *, box=None, scale=None, inline=True):
            nonlocal remaining
            path = packet / f"{role}.png"
            if image is not None:
                options = png_color_options(base) if role in {"original", "proposed"} or (
                    box and image.mode == base.mode
                ) else {}
                image.save(path, format="PNG", **options)
            else:
                with Image.open(path, formats=["PNG"]) as saved:
                    image = saved.copy()
            raw = path.read_bytes()
            if role.startswith("coverage-"):
                with Image.open(BytesIO(raw), formats=["PNG"]) as saved:
                    if decoded_pixel_sha256(saved) != decoded_pixel_sha256(image):
                        raise ExpectedJobError("Saved native coverage crop differs from its source pixels.")
            content_index = None
            if sealed_files is not None:
                if len(raw) > OUTPUT_LIMIT:
                    raise ExpectedJobError("A preview artifact exceeds the receipt output size limit.")
                sealed_files[path.name] = raw
            elif inline and len(raw) <= remaining and max(image.size) <= MAX_INLINE_EDGE:
                content_index = len(blocks) + 1
                blocks.append(MCPImage(data=raw, format="png").to_image_content())
                remaining -= len(raw)
            artifact = {
                "role": role, "path": f"{artifact_dir}/{path.name}", "sha256": sha256(raw).hexdigest(),
                "pixel_sha256": decoded_pixel_sha256(image), "size": image.size,
                "mode": image.mode, "content_index": content_index,
            }
            if box is not None:
                artifact["box"] = box
            if scale is not None:
                artifact["scale"] = scale
            if sealed_key:
                artifact["inspect"] = preview_inspect(artifact, png=True)
            artifacts.append(artifact)

        if include_proposed:
            record("original", base)
        if overlay is not None:
            record("overlay", overlay)
        if include_proposed:
            record("proposed", result)
            comparison = save_pair(base, result, packet / "comparison.png", **png_color_options(base))
            record("comparison", None, scale=comparison["scale"])
        if include_difference:
            record("difference", ImageChops.difference(base.convert("RGB"), result.convert("RGB")))
        for index, box in enumerate(boxes, 1):
            record(f"detail-{index}-original", base.crop(box), box=box)
            record(f"detail-{index}-proposed", result.crop(box), box=box)
        if coverage_image is not None:
            record("coverage_overlay", coverage_image)
        if compositor_weight is not None:
            record("compositor_weight", compositor_weight, inline=False)
        for name, mask in (independent_masks or {}).items():
            bounds = mask.getbbox()
            if bounds is not None:
                left, top, right, bottom = bounds
                if right - left > MAX_COVERAGE_CROP_EDGE or bottom - top > MAX_COVERAGE_CROP_EDGE:
                    first_row = mask.crop((left, top, right, top + 1)).getbbox()
                    left += first_row[0]
                box = (left, top, min(right, left + MAX_COVERAGE_CROP_EDGE),
                       min(bottom, top + MAX_COVERAGE_CROP_EDGE))
                record(f"coverage-{name}-mask", mask.crop(box), box=box)
                record(f"coverage-{name}-proposed", result.crop(box), box=box)
        if sealed_files is not None:
            return artifacts
        if durable:
            for artifact in packet.iterdir():
                sync_path(artifact)
            sync_path(packet)
        packet.rename(root / job_name)
        if durable:
            sync_path(root)
            sync_path(temporary)
    return artifacts


def png_color_description(image):
    return tuple(image.info.get(key) for key in ("icc_profile", "srgb", "gamma", "chromaticity"))


def png_color_options(image):
    icc, srgb, gamma, chromaticity = png_color_description(image)
    metadata = PngImagePlugin.PngInfo()
    if srgb is not None:
        metadata.add(b"sRGB", pack(">B", srgb))
    if gamma is not None:
        metadata.add(b"gAMA", pack(">I", round(gamma * 100000)))
    if chromaticity is not None:
        metadata.add(b"cHRM", pack(">8I", *(round(value * 100000) for value in chromaticity)))
    return {"icc_profile": icc, "pnginfo": metadata}


def encode_edit_png(base, result, destination):
    result.save(destination, format="PNG", **png_color_options(base))


def sync_path(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def verify_encoded_edit(base, encoded, editable, excluded, *, proposed_digest, proposed_counts, preserve_alpha):
    with Image.open(encoded, formats=["PNG"]) as saved:
        saved.load()
        counts = change_counts(base, saved, editable, excluded)
        saved_digest = decoded_pixel_sha256(saved)
        if png_color_description(saved) != png_color_description(base):
            raise ExpectedJobError("Saved PNG color description changed. Ask the operator to inspect verification.")
    if counts["changed_pixels_outside"] or counts["changed_exclusion_pixels"]:
        raise ExpectedJobError("Protected pixels changed. Ask the operator to inspect verification before retrying.")
    if preserve_alpha and counts["changed_alpha_pixels"]:
        raise ExpectedJobError("Base alpha changed. Ask the operator to inspect verification.")
    if proposed_digest is not None and (saved_digest != proposed_digest or counts != proposed_counts):
        raise ExpectedJobError("Saved PNG differs from the proposed composite. Ask the operator to inspect verification.")
    return saved_digest, counts


def save_verified(root, base, result, editable, excluded=None, *,
                  proposed_digest=None, proposed_counts=None, preserve_alpha=False):
    with TemporaryDirectory(prefix=".character-mcp-", dir=root) as temporary:
        path = Path(temporary) / "result.png"
        encode_edit_png(base, result, path)
        saved_digest, counts = verify_encoded_edit(
            base, path, editable, excluded, proposed_digest=proposed_digest,
            proposed_counts=proposed_counts, preserve_alpha=preserve_alpha,
        )
        digest = sha256(path.read_bytes()).hexdigest()
        job_name = f"character-mcp-edit-{uuid4().hex}"
        destination = root / job_name
        destination.mkdir(mode=0o700)
        try:
            path.replace(destination / "result.png")
        except OSError:
            destination.rmdir()
            raise
        return f"{job_name}/result.png", digest, saved_digest, counts


def save_review_receipt_document(root, metadata, build, edit_arguments, presentation, *,
                                 key=None, intent=None, sealed_files=()):
    paths = edit_arguments["paths"]
    key = key or token_hex(32)
    donor_report = metadata.get("donor_coverage")
    warnings = []
    if donor_report is not None:
        if not donor_report["available"]:
            warnings.append("donor_coverage_unavailable")
        else:
            warnings.extend(f"donor_{region}" for region in ("outside_permission", "over_exclusions")
                            if donor_report[region]["pixels"])
    feature_report = metadata.get("feature_coverage", {})
    warnings.extend(f"feature:{name}" for name in feature_report.get("warnings", []))
    warnings.extend(f"required_clear:{name}" for name in feature_report.get("failures", []))
    document = {
        "kind": REVIEW_FAMILY, "version": RECEIPT_VERSION, "path_base": "job_root",
        "apply_key": key, "build": build, "review_id": metadata["review_id"],
        "review_contract_version": REVIEW_CONTRACT_VERSION,
        "pixel_digest_version": PIXEL_DIGEST_VERSION, "proposed_pixel_sha256": metadata["proposed_pixel_sha256"],
        "counts": metadata["counts"], "edit_arguments": edit_arguments,
        "inputs": {role: {"path": paths[role], "sha256": digest} for role, digest in metadata["input_sha256"].items()},
        "presentation": presentation,
        "preview_artifacts": {item["role"]: {k: v for k, v in item.items()
                                             if k not in {"role", "content_index"}}
                              for item in metadata["artifacts"]},
        "coverage": {"donor": donor_report, "features": metadata.get("feature_coverage")},
        "overlay_legends": {"permission": metadata.get("overlay"),
                            "coverage": metadata.get("coverage_overlay_legend")},
        "warnings": warnings,
    }
    if intent is not None:
        document["preview_request"] = plan_sha256(intent)
    return key, publish_review(root, key, document, sealed_files)


def commit_receipted_edit(root, base, result, editable, excluded, *, metadata, build, intent, preserve_alpha):
    apply_key = intent["apply_key"]
    review_receipt = intent["review_receipt"]
    identity = apply_identity(apply_key)
    intent_digest = plan_sha256(intent)
    reserve_apply(root, identity, canonical_json(intent))
    previous = completed_apply(root, identity, intent_digest)
    if previous is not None:
        return previous
    encoded = BytesIO()
    encode_edit_png(base, result, encoded)
    raw = encoded.getvalue()
    if len(raw) > OUTPUT_LIMIT:
        raise ExpectedJobError("The encoded candidate exceeds the receipt output size limit.")
    encoded.seek(0)
    saved_digest, saved_counts = verify_encoded_edit(
        base, encoded, editable, excluded, proposed_digest=metadata["proposed_pixel_sha256"],
        proposed_counts=metadata["counts"], preserve_alpha=preserve_alpha,
    )
    candidate = pin(packet_path(APPLY_FAMILY, identity) + "/result.png", raw)
    metadata.update(status="verified", confirmation="caller_attestation", output_path=candidate["path"],
                    output_sha256=candidate["sha256"], output_pixel_sha256=saved_digest,
                    counts=saved_counts, changed_pixels_outside=saved_counts["changed_pixels_outside"],
                    apply_key=apply_key, review_receipt=review_receipt)
    receipt = {
        "kind": APPLY_FAMILY, "version": RECEIPT_VERSION, "path_base": "job_root",
        "build": build, "intent_sha256": intent_digest, "apply_key": apply_key,
        "review_receipt": review_receipt, "owner_approval": intent["owner_approval"],
        "candidate": candidate, "result": metadata,
        "verification": {"color_description_preserved": True,
                         "geometry_and_mode_preserved": True,
                         "matches_proposed": True,
                         "base_alpha_required": preserve_alpha},
    }
    try:
        publish_packet(root, APPLY_FAMILY, identity,
                       {"result.png": raw, "apply.json": receipt_json(receipt)},
                       verify_published=True, durable=True)
    except ValueError:
        previous = completed_apply(root, identity, intent_digest)
        if previous is not None:
            return previous
        raise
    return completed_apply(root, identity, intent_digest)


def edit_response(metadata, blocks=()):
    return CallToolResult(
        content=[TextContent(type="text", text=json.dumps(metadata)), *blocks],
        structured_content=metadata,
    )


def preview_inspect(ref, *, png=False):
    arguments = {"root": "job", "path": ref["path"], "expected_sha256": ref["sha256"], "preview": False}
    if png:
        arguments["mode"] = "hash"
    return {"tool": "inspect_file", "arguments": arguments}


def preview_outcome(request_id, status, message):
    return edit_response({"status": status, "request_id": request_id, "recovery_status": status, "message": message})


def deliver_preview(root_fd, request_id, review, ref, mode, roles, policy):
    """Build the existing image reply within the serialized result and block budgets."""
    artifacts = [{"role": role, **artifact, "content_index": None}
                 for role, artifact in review["preview_artifacts"].items()]
    by_role = {artifact["role"]: artifact for artifact in artifacts}
    # The receipt is canonical JSON with sorted keys. Keep the primary review images first.
    if mode == "all":
        primary = ["original", "overlay", "proposed", "comparison", "difference"]
        roles = [role for role in primary if role in by_role] + sorted(set(by_role) - set(primary))
        roles = [role for role in roles if role != "compositor_weight"]
    elif mode == "selected" and set(roles) - by_role.keys():
        raise ValueError("Select artifact roles from the sealed review. Recover in metadata mode to list roles.")
    delivery = {
        "mode": mode, "compact": False, "omitted_images": len(roles),
        "max_response_bytes": policy.max_response_bytes, "max_image_blocks": policy.max_image_blocks,
    }
    core = {
        "status": "awaiting_review", "recovery_status": "completed", "request_id": request_id,
        "review_id": review["review_id"], "apply_key": review["apply_key"], "review_receipt": ref,
        "inspect_receipt": preview_inspect(ref), "delivery": delivery,
    }
    metadata = {
        **core, "artifacts": artifacts, "input_sha256": {role: item["sha256"] for role, item in review["inputs"].items()},
        "color": review["edit_arguments"]["color"], "counts": review["counts"],
        **{field: review[field] for field in ("review_contract_version", "pixel_digest_version",
                                              "proposed_pixel_sha256")},
    }
    for field, value in {
        "overlay": review["overlay_legends"]["permission"],
        "coverage_overlay_legend": review["overlay_legends"]["coverage"],
        "donor_coverage": review["coverage"]["donor"], "feature_coverage": review["coverage"]["features"],
    }.items():
        if value is not None:
            metadata[field] = value

    def serialized_size(reply):
        return len(reply.model_dump_json(by_alias=True, exclude_unset=True).encode("utf-8"))

    remaining = policy.max_response_bytes - serialized_size(edit_response(metadata))
    if remaining < 0:
        delivery["compact"] = True
        return edit_response(core)

    blocks = []
    for role in roles:
        if len(blocks) >= policy.max_image_blocks:
            break
        artifact = by_role[role]
        raw = read_pinned(root_fd, artifact["path"], artifact["sha256"], OUTPUT_LIMIT)
        if 4 * ((len(raw) + 2) // 3) > remaining:
            continue
        block = MCPImage(data=raw, format="png").to_image_content()
        artifact["content_index"] = len(blocks) + 1
        delivery["omitted_images"] -= 1
        candidate_size = serialized_size(edit_response(metadata, [*blocks, block]))
        if candidate_size <= policy.max_response_bytes:
            blocks.append(block)
            remaining = policy.max_response_bytes - candidate_size
        else:
            artifact["content_index"] = None
            delivery["omitted_images"] += 1
    return edit_response(metadata, blocks)


def recover_preview(root_fd, key, request_id, mode, roles, policy):
    intent = preview_intent(root_fd, key)
    if intent is None:
        return preview_outcome(request_id, "missing", "Submit the original preview request to create a review.")
    sealed = completed_preview(root_fd, key, intent)
    if sealed is None:
        return preview_outcome(request_id, "pending", "Retry the same preview request with its original inputs.")
    return deliver_preview(root_fd, request_id, *sealed, mode, roles, policy)


def register_protected_edit(mcp, root: Path, *, server_version="unversioned", contract_version="1.0", config=None):
    from feature_selection import CoverageInspection, predicate_mask
    from strand_diagnostics import STRAND_INTENT_ROLES, diagnose_strands

    @mcp.tool()
    def protected_edit(
        stage: Literal["preview", "apply", "recover_preview"],
        base_path: str | None = None,
        mask_path: str | None = None,
        exclusions_path: str | None = None,
        donor_path: str | None = None,
        color: str | None = None,
        review_id: str | None = None,
        confirmed: bool = False,
        donor_blend: Literal["replace", "alpha"] = "replace",
        opacity_path: str | None = None,
        donor_feature_path: str | None = None,
        coverage_threshold: Annotated[int, Field(strict=True, ge=1, le=255)] = 16,
        include_proposed: bool = False,
        include_overlay: bool = True,
        include_difference: bool = False,
        review_boxes: Annotated[list[NativeBox] | None, Field(max_length=MAX_REVIEW_BOXES)] = None,
        source_feature_path: str | None = None,
        preserve_feature_path: str | None = None,
        restoration_path: str | None = None,
        required_clear: Annotated[list[CoverageCondition], Field(max_length=len(get_args(CoverageCondition)))] | None = None,
        save_review_receipt: bool = False,
        review_receipt: ReceiptPin | None = None,
        apply_key: ApplyKey | None = None,
        owner_approval: Approval | None = None,
        coverage_inspection: CoverageInspection | None = None,
        request_id: PreviewRequestId | None = None,
        preview_mode: PreviewMode = "all",
        preview_roles: PreviewRoles | None = None,
    ) -> Annotated[CallToolResult, EditResult]:
        """Preview a bounded edit using binary permission and a donor PNG or #RRGGBB.

        Recover an interrupted sealed preview with stage=recover_preview and its original
        request_id. Obtain owner approval of that exact preview before apply.

        Use build_edit_mask for permission and prepare_donor for a prepared donor.
        Use review_images to compare the applied result with the base.
        Preview returns a PNG overlay and review_id. Set include_proposed for a
        full-resolution original and uncommitted composite plus a comparison.
        Request include_difference for an RGB difference and review_boxes for
        native half-open crop pairs. Set include_overlay=false to omit the overlay.
        Supply source_feature_path for bidirectional coverage, optionally with
        preserve_feature_path. Declare authorized old-only restoration with
        restoration_path and explicit donor geometry. List coverage conditions in required_clear to
        block apply when any selected region is nonempty.
        After owner review, apply with the same edit inputs, that review_id,
        and confirmed=true. Use alpha blending to
        preserve base alpha and blend stored RGB samples. Apply reopens the saved PNG
        and verifies that all channels outside effective permission are unchanged.
        Set save_review_receipt on preview to pin full proposed evidence. For durable
        apply, supply its review_receipt and apply_key plus owner_approval for that pin.
        On a configured job, a caller request_id seals a recoverable preview.
        Use stage=recover_preview and request_id to reopen it without edit inputs.
        Inline delivery controls require request_id. Use preview_mode=metadata or
        preview_mode=selected with distinct preview_roles.
        Set coverage_inspection with a pinned ROI and explicit incoming and outgoing
        mask hashes for independent native findings and optional color-based suspects.
        Its strands option adds native repair suggestions and exact pixel weights.
        """
        if request_id is not None and (
            not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", request_id) or config is None or stage == "apply"
        ):
            raise ActionableToolError("Use a portable request_id on preview or recover_preview with a configured job.")
        if request_id is None and (stage == "recover_preview" or preview_mode != "all" or preview_roles is not None):
            raise ActionableToolError("Supply request_id to recover a preview or control its delivery.")
        roles = preview_roles or []
        if (preview_mode == "selected") != bool(roles) or len(roles) != len(set(roles)):
            raise ActionableToolError("Use selected mode with a nonempty list of distinct preview roles.")
        key = preview_key(config.project_id, config.job_id, request_id) if request_id else None
        if stage == "recover_preview":
            try:
                with config.job_root.open() as fd:
                    return recover_preview(fd, key, request_id, preview_mode, roles, config.protected_preview)
            except (ValueError, KeyError, TypeError, OSError) as exc:
                raise ActionableToolError(f"Unable to recover the preview. {exc}" if isinstance(exc, ValueError)
                                          else "The preview packet is invalid. Inspect job storage.") from exc
        if base_path is None or mask_path is None:
            raise ActionableToolError("Supply base_path and mask_path for preview or apply.")
        if key:
            save_review_receipt = True
        try:
            color = normalize_edit_color(donor_path, color)
        except ExpectedJobError as exc:
            raise ActionableToolError(str(exc)) from exc
        if donor_blend not in {"replace", "alpha"}:
            raise ActionableToolError("Use replace or alpha for donor_blend.")
        if type(coverage_threshold) is not int or not 1 <= coverage_threshold <= 255:
            raise ActionableToolError("Use an integer coverage_threshold from 1 to 255.")
        if donor_feature_path is not None and donor_path is None:
            raise ActionableToolError("Supply donor_feature_path with a donor_path.")
        required_clear = sorted(set(required_clear or []))
        if set(required_clear) - set(get_args(CoverageCondition)):
            raise ActionableToolError("Select supported coverage conditions in required_clear.")
        if source_feature_path is None and (preserve_feature_path is not None or required_clear
                                            or restoration_path is not None):
            raise ActionableToolError("Supply source_feature_path for preservation, restoration or strict coverage checks.")
        if source_feature_path is not None and donor_path is None:
            raise ActionableToolError("Supply donor_path for bidirectional feature coverage.")
        if restoration_path is not None and donor_feature_path is None:
            raise ActionableToolError("Supply explicit donor_feature_path with restoration_path.")
        if "unresolved_old_only" in required_clear and restoration_path is None:
            raise ActionableToolError("Supply restoration_path to require unresolved_old_only to be clear.")
        if coverage_inspection is not None and (source_feature_path is None or donor_feature_path is None):
            raise ActionableToolError("Supply explicit source_feature_path and donor_feature_path for coverage_inspection.")
        use_receipt = any(value is not None for value in (review_receipt, apply_key, owner_approval))
        if (stage == "preview" and use_receipt) or (stage == "apply" and save_review_receipt):
            raise ActionableToolError("Use save_review_receipt on preview and receipt, key and approval on apply.")
        paths = {
            "base": base_path, "mask": mask_path, "exclusions": exclusions_path, "donor": donor_path,
            "opacity": opacity_path, "donor_feature": donor_feature_path, "source_feature": source_feature_path,
            "preserve_feature": preserve_feature_path, "restoration": restoration_path,
        }
        if coverage_inspection is not None:
            paths["inspection_roi"] = coverage_inspection.roi["path"]
        strands = coverage_inspection.strands if coverage_inspection is not None else None
        strand_refs = {
            role: ref for role in STRAND_INTENT_ROLES
            if strands is not None and (ref := getattr(strands, role)) is not None
        }
        paths.update({role: ref["path"] for role, ref in strand_refs.items()})
        edit_arguments = {
            "paths": {role: path for role, path in paths.items() if path is not None},
            "color": color, "donor_blend": donor_blend, "coverage_threshold": coverage_threshold,
            "required_clear": required_clear,
        }
        if coverage_inspection is not None:
            edit_arguments["coverage_inspection"] = coverage_inspection.model_dump(mode="json", exclude_none=True)
        if use_receipt or save_review_receipt:
            try:
                validate_input_paths(edit_arguments["paths"])
            except ValueError as exc:
                raise ActionableToolError(str(exc)) from exc
        presentation = {
            "include_overlay": include_overlay, "include_proposed": True,
            "include_difference": include_difference, "review_boxes": review_boxes or [],
        }
        request_arguments = (
            json.loads(canonical_json({"edit": edit_arguments, "presentation": presentation})) if key else None
        )
        build = {"server_version": server_version, "contract_version": contract_version}
        if use_receipt:
            if not (review_receipt and apply_key and owner_approval and confirmed and review_id):
                raise ActionableToolError("Supply the review receipt, key, review ID and explicit owner approval.")
            if owner_approval.review_sha256 != review_receipt["sha256"]:
                raise ActionableToolError("Owner approval must attest to the exact review receipt SHA-256.")
            intent = {
                "version": RECEIPT_VERSION, "apply_key": apply_key, "review_receipt": review_receipt,
                "review_id": review_id, "edit_arguments": edit_arguments,
                "owner_approval": owner_approval.model_dump(mode="json"),
            }
            identity = apply_identity(apply_key)
            intent_digest = plan_sha256(intent)
            try:
                previous = completed_apply(root, identity, intent_digest)
                if previous is not None:
                    return edit_response(previous)
                pinned_review = load_review(root, review_receipt, apply_key)
                if pinned_review["review_id"] != review_id or pinned_review["edit_arguments"] != edit_arguments:
                    raise ValueError("Repeat the exact edit arguments and review ID from the pinned review.")
                verify_review_artifacts(root, pinned_review)
            except (ValueError, KeyError, TypeError) as exc:
                raise ActionableToolError(f"Check the pinned review and retry. {exc}") from exc
        try:
            with ExitStack() as stack:
                input_root = root
                previous_intent = None
                if key:
                    input_root = stack.enter_context(config.job_root.open())
                    locked = stack.enter_context(lock_preview(input_root, key))
                    if not locked:
                        return preview_outcome(request_id, "pending", "A preview writer holds this request. Retry shortly.")
                    previous_intent = preview_intent(input_root, key)
                    if previous_intent is not None and previous_intent["arguments"] != request_arguments:
                        return preview_outcome(request_id, "conflict", "Use the original arguments or a new request_id.")
                restoration = None
                strand_intent = {}
                try:
                    base, donor, permission, editable, excluded, opacity, feature, alpha, use_alpha, hashes = load_edit_inputs(
                        partial(load_png, input_root), base_path, mask_path, exclusions_path, donor_path,
                        opacity_path, color, donor_blend, donor_feature_path,
                    )
                    if source_feature_path is not None:
                        source, hashes["source_feature"] = load_mask(input_root, source_feature_path, base.size)
                        empty = Image.new("L", base.size)
                        preservation = empty
                        if preserve_feature_path is not None:
                            preservation, hashes["preserve_feature"] = load_mask(input_root, preserve_feature_path, base.size)
                        if restoration_path is not None:
                            restoration, hashes["restoration"] = load_mask(input_root, restoration_path, base.size)
                        donor_geometry = feature if feature is not None else meaningful_donor(
                            donor, None, coverage_threshold,
                        )
                        if donor_geometry is None:
                            raise ExpectedJobError("Supply donor_feature_path for bidirectional coverage with an opaque donor.")
                    if coverage_inspection is not None:
                        roi, hashes["inspection_roi"] = load_mask(input_root, paths["inspection_roi"], base.size)
                        for role, expected in (
                            ("inspection_roi", coverage_inspection.roi["sha256"]),
                            ("source_feature", coverage_inspection.outgoing_sha256),
                            ("donor_feature", coverage_inspection.incoming_sha256),
                        ):
                            if hashes[role] != expected:
                                raise ExpectedJobError(f"{role} SHA-256 differs from the requested pin.")
                    for role, ref in strand_refs.items():
                        strand_intent[role], hashes[role] = load_mask(input_root, ref["path"], base.size)
                        if hashes[role] != ref["sha256"]:
                            raise ExpectedJobError(f"{role} SHA-256 differs from the requested pin.")
                except ExpectedJobError as exc:
                    if previous_intent is not None:
                        return preview_outcome(request_id, "conflict", "Restore the original pinned inputs or use a new request_id.")
                    raise ActionableToolError(str(exc)) from exc
                if key:
                    intent = {
                        "version": RECEIPT_VERSION, "request_id": request_id, "arguments": request_arguments,
                        "inputs": {role: {"path": paths[role], "sha256": digest} for role, digest in hashes.items()},
                    }
                    if previous_intent is not None:
                        if intent != previous_intent:
                            return preview_outcome(request_id, "conflict", "Restore the original inputs or use a new request_id.")
                        if sealed := completed_preview(input_root, key, intent):
                            return deliver_preview(input_root, request_id, *sealed, preview_mode, roles, config.protected_preview)
                    else:
                        validate_preview_boxes(review_boxes or [], *base.size)
                        reserve_preview(input_root, key, intent)

                result = compose_edit(base, donor, editable, use_alpha=use_alpha, alpha=alpha, opacity=opacity)
                proposed_digest = decoded_pixel_sha256(result)
                counts = change_counts(base, result, editable, excluded)
                review = {
                    "contract": REVIEW_CONTRACT_VERSION,
                    "pixel_digest_version": PIXEL_DIGEST_VERSION,
                    "proposed_pixel_sha256": proposed_digest,
                    "counts": counts,
                    "inputs": hashes,
                    "paths": [base_path, mask_path, exclusions_path, donor_path, opacity_path, donor_feature_path],
                    "color": color,
                    "donor_blend": donor_blend,
                    "coverage_threshold": coverage_threshold,
                }
                independent_masks = compositor_weight = None
                if source_feature_path is not None:
                    report, coverage_regions = measure_coverage(
                        source, donor_geometry, permission, excluded if excluded is not None else empty,
                        editable, preservation, alpha, opacity, base, result, required_clear, restoration,
                    )
                    if coverage_inspection is not None:
                        try:
                            selector = coverage_inspection.suspected_selector
                            suspects = predicate_mask(result, selector) if selector is not None else None
                        except ValueError as exc:
                            raise ActionableToolError(str(exc)) from exc
                        independent, independent_masks, compositor_weight = measure_independent(
                            roi, coverage_regions, restoration, alpha, opacity, result, suspects,
                        )
                        independent["inputs"] = {
                            role: {"path": paths[role], "sha256": digest} for role, digest in hashes.items()
                        }
                        independent["suspected_selector"] = selector.model_dump(mode="json") if selector else None
                        if strands is not None:
                            try:
                                independent["strands"], independent_masks = diagnose_strands(
                                    strands, roi, strand_intent, coverage_regions, independent_masks,
                                    compositor_weight, base, donor, result, alpha, opacity,
                                )
                            except ValueError as exc:
                                raise ActionableToolError(str(exc)) from exc
                        report["independent"] = independent
                    review["feature_coverage"] = {
                        "source_path": source_feature_path,
                        "preserve_path": preserve_feature_path, "report": report,
                    }
                    if restoration_path is not None:
                        review["feature_coverage"]["restoration_path"] = restoration_path
                expected_id = sha256(json.dumps(review, sort_keys=True).encode()).hexdigest()
                if key or (use_receipt and "preview_request" in pinned_review):
                    expected_id = plan_sha256({"review_id": expected_id, "apply_key": key or apply_key})
                if use_receipt and expected_id != review_id:
                    raise ActionableToolError("The reviewed inputs or composite changed. Restore the pins or obtain a fresh review.")
                metadata = {
                    "review_id": expected_id, "input_sha256": hashes, "color": color,
                    "review_contract_version": REVIEW_CONTRACT_VERSION,
                    "pixel_digest_version": PIXEL_DIGEST_VERSION,
                    "proposed_pixel_sha256": proposed_digest, "counts": counts,
                }
                if source_feature_path is not None:
                    metadata["feature_coverage"] = report
                blocks = []
                if stage == "preview":
                    legend = {"editable": "cyan", "excluded": "magenta"}
                    clipped = None
                    if donor_path is not None:
                        metadata["donor_coverage"], clipped = donor_coverage(
                            donor, editable, excluded, feature, coverage_threshold,
                        )
                        if clipped is not None:
                            legend["clipped_donor"] = "orange"
                    metadata["status"] = "awaiting_review"
                    overlay = edit_overlay(base, editable, excluded, clipped) if include_overlay else None
                    if overlay is not None:
                        metadata["overlay"] = legend
                    coverage_image = None
                    if source_feature_path is not None and include_overlay:
                        coverage_image = coverage_overlay(base, coverage_regions)
                        metadata["coverage_overlay_legend"] = {
                            name: color for name, color in COVERAGE_COLORS.items() if name in coverage_regions
                        }
                    if save_review_receipt:
                        include_proposed = True
                    sealed_files = {} if key else None
                    if include_proposed or include_difference or review_boxes or coverage_image is not None or (
                        independent_masks and any(mask.getbbox() for mask in independent_masks.values())
                    ):
                        try:
                            metadata["artifacts"] = save_preview(
                                Path(f"/proc/self/fd/{input_root}") if key else root,
                                base, result, overlay, include_proposed, include_difference,
                                review_boxes or [], blocks, coverage_image, durable=save_review_receipt,
                                independent_masks=independent_masks,
                                compositor_weight=compositor_weight if save_review_receipt else None,
                                sealed_key=key, sealed_files=sealed_files,
                            )
                        except ExpectedJobError as exc:
                            raise ActionableToolError(str(exc)) from exc
                        except OSError as exc:
                            raise ActionableToolError("Check free space and write access to the configured edit root.") from exc
                    elif overlay is not None:
                        blocks.append(inline_overlay(overlay))
                    if save_review_receipt:
                        try:
                            applied_key, receipt_ref = save_review_receipt_document(
                                input_root, metadata, build, edit_arguments, presentation,
                                key=key, intent=intent if key else None, sealed_files=sealed_files or (),
                            )
                            if key:
                                return recover_preview(input_root, key, request_id, preview_mode, roles, config.protected_preview)
                            metadata.update(apply_key=applied_key, review_receipt=receipt_ref)
                        except ValueError as exc:
                            raise ActionableToolError(str(exc)) from exc
                else:
                    if not confirmed or review_id != expected_id:
                        raise ActionableToolError("Run a fresh preview and obtain owner confirmation before applying.")
                    if source_feature_path is not None and report["failures"]:
                        failures = ", ".join(report["failures"])
                        raise ActionableToolError(
                            f"Required coverage conditions failed: {failures}. Resolve them and run a fresh preview."
                        )
                    if use_receipt:
                        reviewed_inputs = {role: {"path": paths[role], "sha256": digest} for role, digest in hashes.items()}
                        if pinned_review["inputs"] != reviewed_inputs:
                            raise ActionableToolError("Input pins differ from the pinned review. Restore them or preview again.")
                        try:
                            applied = commit_receipted_edit(
                                root, base, result, editable, excluded, metadata=metadata,
                                build=build, intent=intent, preserve_alpha=use_alpha or color is not None,
                            )
                            return edit_response(applied)
                        except (ValueError, OSError) as exc:
                            raise ActionableToolError(str(exc) if isinstance(exc, ValueError) else
                                                      "Check job storage and retry the identical apply call.") from exc
                    try:
                        output, digest, saved_digest, saved_counts = save_verified(
                            root, base, result, editable, excluded, proposed_digest=proposed_digest,
                            proposed_counts=counts, preserve_alpha=use_alpha or color is not None,
                        )
                    except ExpectedJobError as exc:
                        raise ActionableToolError(str(exc)) from exc
                    except OSError as exc:
                        raise ActionableToolError("Check free space and write access to the configured edit root.") from exc
                    metadata.update(status="verified", confirmation="caller_attestation", output_path=output,
                                    output_sha256=digest, output_pixel_sha256=saved_digest, counts=saved_counts,
                                    changed_pixels_outside=saved_counts["changed_pixels_outside"])
                return edit_response(metadata, blocks)
        except ActionableToolError:
            raise
        except (ValueError, KeyError, TypeError, OSError) as exc:
            if key is None:
                raise
            raise ActionableToolError(f"Unable to complete the preview. {exc}" if isinstance(exc, ValueError)
                                      else "Inspect job storage and retry the same preview request.") from exc
