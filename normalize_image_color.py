"""Reconcile a pinned job PNG with a pinned reference color declaration."""

from contextlib import nullcontext
from hashlib import sha256
from io import BytesIO
from typing import Annotated, Literal

from mcp.types import CallToolResult, ToolAnnotations
from PIL import ImageChops, ImageCms, features
from typing_extensions import NotRequired, TypedDict

from artifact_io import plan_sha256, publish_packet
from file_inspection import PixelPin, inspection_result
from pixel_digest import PIXEL_DIGEST_VERSION, decoded_pixel_sha256
from png_snapshot import PNGHeader, Profile, decode_png, read_pinned_png
from project_config import BoundDirectory
from prepare_donor import ArtifactRef, PinnedPNG
from protected_edit import png_color_description, png_color_options

Assumption = Literal["srgb"]
Method = Literal["unchanged", "relabel", "icc_conversion"]
HeaderValue = bool | int | float | str | tuple[int, ...] | tuple[float, ...] | Profile | None
SRGB_GAMMA = 0.45455
SRGB_CHROMATICITY = (0.3127, 0.329, 0.64, 0.33, 0.3, 0.6, 0.15, 0.06)
INTENT = 1  # Relative colorimetric, fixed independently of the PNG sRGB intent.


class ImagePin(PixelPin):
    sha256: str
    png_header: PNGHeader


class InputPin(ImagePin):
    path: str
    assumed_color_space: Assumption | None


class WriteArguments(TypedDict):
    source: ArtifactRef
    target: ArtifactRef
    source_assumption: Assumption | None
    target_assumption: Assumption | None
    execution: Literal["write"]
    expected_plan_sha256: str


class MetadataMismatch(TypedDict):
    field: str
    source: HeaderValue
    target: HeaderValue


class ColorResult(TypedDict):
    schema_version: Literal["1.0"]
    status: Literal["compared", "verified"]
    method: NotRequired[Method]
    source: InputPin
    target: InputPin
    metadata_mismatches: list[MetadataMismatch]
    blocked_reason: NotRequired[str]
    output: NotRequired[ImagePin]
    changed_rgb_pixels: NotRequired[int]
    max_rgb_delta: NotRequired[int]
    changed_alpha_pixels: NotRequired[int]
    color_engine: NotRequired[str | None]
    rendering_intent: NotRequired[int | None]
    plan_sha256: NotRequired[str]
    write_arguments: NotRequired[WriteArguments]
    artifact: NotRequired[ArtifactRef]


def _color_space(image, header, assumption, role):
    if (header["color_type"] not in (2, 6) or header["bit_depth"] != 8
            or header["alpha_representation"] not in {"none", "channel"}):
        raise ValueError(f"{role}: supply an 8-bit RGB or RGBA PNG with explicit alpha if needed.")
    icc, srgb, gamma, chromaticity = png_color_description(image)
    profile_ref = {"bytes": len(icc), "sha256": sha256(icc).hexdigest()} if icc else None
    if (profile_ref, srgb, gamma, chromaticity) != tuple(
        header[key] for key in ("icc_profile", "srgb_intent", "gamma", "chromaticity")
    ):
        raise ValueError(f"{role}: the decoded and encoded color declarations disagree.")
    cicp = header["cicp"]
    if cicp is not None and (cicp[2] != 0 or cicp[3] not in (0, 1)):
        raise ValueError(f"{role}: cICP requires RGB matrix coefficients and a valid range flag.")
    if assumption is not None and any(value is not None for value in (icc, srgb, gamma, chromaticity, cicp)):
        raise ValueError(f"{role}: use an sRGB assumption only for an untagged PNG.")
    if srgb is not None:
        if icc is not None:
            raise ValueError(f"{role}: mixed ICC and sRGB declarations are unsupported.")
        if gamma not in (None, SRGB_GAMMA) or chromaticity not in (None, SRGB_CHROMATICITY):
            raise ValueError(f"{role}: sRGB contradicts gAMA or cHRM. Resolve the declarations before retrying.")
    if chromaticity and any(
        x < 0 or y <= 0 or x + y > 1.00001
        for x, y in zip(chromaticity[::2], chromaticity[1::2])
    ):
        raise ValueError(f"{role}: supply valid cHRM coordinates.")
    if icc is not None:
        if not features.check_module("littlecms2"):
            raise ValueError("Install Pillow with Little CMS support to use ICC profiles.")
        try:
            profile = ImageCms.getOpenProfile(BytesIO(icc))
        except (OSError, ValueError, ImageCms.PyCMSError) as exc:
            raise ValueError(f"{role}: supply a valid RGB ICC profile.") from exc
        if profile.profile.xcolor_space.strip() != "RGB":
            raise ValueError(f"{role}: supply an ICC profile with an RGB color space.")
        if cicp is not None:
            return ("cicp", cicp), None
        if gamma is not None or chromaticity is not None:
            return ("icc_fallback",), None
        return ("icc", icc), profile
    if cicp is not None:
        return ("cicp", cicp), None
    if srgb is not None:
        return ("srgb",), None
    if gamma is not None or chromaticity is not None:
        return ("legacy", gamma, chromaticity), None
    if assumption != "srgb":
        raise ValueError(f"{role}: untagged PNG. Supply {role}_assumption=srgb if its samples are known to be sRGB.")
    return ("srgb",), None


def _convert(image, source_profile, target_profile):
    if not features.check_module("littlecms2"):
        raise ValueError("Install Pillow with Little CMS support to convert ICC profiles.")
    try:
        srgb = ImageCms.createProfile("sRGB")
        transform = ImageCms.buildTransform(
            source_profile or srgb, target_profile or srgb, "RGB", "RGB", renderingIntent=INTENT,
        )
        output = ImageCms.applyTransform(image.convert("RGB"), transform)
    except (OSError, ValueError, ImageCms.PyCMSError) as exc:
        raise ValueError("Supply RGB ICC profiles supporting a relative colorimetric conversion.") from exc
    if image.mode == "RGBA":
        output.putalpha(image.getchannel("A"))
    return output


def _pin(raw, image, header):
    return {
        "sha256": sha256(raw).hexdigest(), "pixel_digest_version": PIXEL_DIGEST_VERSION,
        "pixel_sha256": decoded_pixel_sha256(image), "png_header": header,
    }


def _preview_color(source, target, source_color, target_color, raw):
    source_space, source_profile = source_color
    target_space, target_profile = target_color
    method = "unchanged"
    rgb_delta = changed_rgb = 0
    output = source.copy()
    if source_space != target_space:
        method = "icc_conversion"
        output = _convert(source, source_profile, target_profile)
        red, green, blue = ImageChops.difference(source.convert("RGB"), output.convert("RGB")).split()
        delta = ImageChops.lighter(ImageChops.lighter(red, green), blue)
        changed_rgb = source.width * source.height - delta.histogram()[0]
        rgb_delta = delta.getextrema()[1]
    elif png_color_description(source) != png_color_description(target):
        method = "relabel"
    if method != "unchanged":
        buffer = BytesIO()
        output.info.clear()
        output.save(buffer, format="PNG", **png_color_options(target))
        raw = buffer.getvalue()

    with decode_png(raw) as (saved, header):
        if (
            saved.size != source.size or saved.mode != source.mode or saved.tobytes() != output.tobytes()
            or png_color_description(saved) != png_color_description(target)
            or (source.mode == "RGBA" and saved.getchannel("A").tobytes() != source.getchannel("A").tobytes())
        ):
            raise ValueError("PNG readback differs from the intended samples, alpha, or target declaration.")
        return raw, {
            "method": method, "output": _pin(raw, saved, header),
            "changed_rgb_pixels": changed_rgb, "max_rgb_delta": rgb_delta, "changed_alpha_pixels": 0,
            "color_engine": f"Little CMS {features.version_module('littlecms2')}" if method == "icc_conversion" else None,
            "rendering_intent": INTENT if method == "icc_conversion" else None,
        }


def normalize(root, source, target, source_assumption, target_assumption, execution, expected_plan_sha256):
    if (execution == "write") != (expected_plan_sha256 is not None):
        raise ValueError("Supply expected_plan_sha256 from compare for write only.")
    raw = {}
    for role, ref in (("source", source), ("target", target)):
        try:
            raw[role] = read_pinned_png(root, ref.path, ref.sha256)
        except ValueError as exc:
            raise ValueError(f"{role}: {exc}") from exc
    with decode_png(raw["source"]) as (image, header), decode_png(raw["target"]) as (reference, target_header):
        source_color = _color_space(image, header, source_assumption, "source")
        target_color = _color_space(reference, target_header, target_assumption, "target")
        mismatches = [
            {"field": field, "source": value, "target": target_header[field]}
            for field, value in header.items() if value != target_header[field]
        ]
        evidence = {
            "schema_version": "1.0",
            "source": {"path": source.path, "assumed_color_space": source_assumption,
                       **_pin(raw["source"], image, header)},
            "target": {"path": target.path, "assumed_color_space": target_assumption,
                       **_pin(raw["target"], reference, target_header)},
        }
        source_space, target_space = source_color[0], target_color[0]
        kinds = {source_space[0], target_space[0]}
        blocked_reason = None
        if "cicp" in kinds:
            blocked_reason = (
                "cICP is unsupported for normalization. Re-encode the tagged input in a supported RGB ICC "
                "or sRGB encoding with a color-managed tool."
            )
        elif "icc_fallback" in kinds:
            blocked_reason = (
                "ICC with gAMA/cHRM fallback declarations is unsupported for normalization. "
                "Re-export the tagged input with a color-managed encoder using a standalone RGB ICC or sRGB encoding."
            )
        elif "legacy" in kinds and source_space != target_space:
            blocked_reason = (
                "Differing standalone gAMA/cHRM declarations need a supported RGB ICC or sRGB encoding. "
                "Re-encode the inputs with a color-managed tool."
            )
        if blocked_reason:
            if execution == "write":
                raise ValueError(blocked_reason)
            return {**evidence, "metadata_mismatches": mismatches, "status": "compared", "blocked_reason": blocked_reason}
        output, metrics = _preview_color(image, reference, source_color, target_color, raw["source"])
        evidence.update(metrics)
    # Mismatches are derived from pinned headers already covered by the plan digest.
    digest = plan_sha256(evidence)
    evidence["metadata_mismatches"] = mismatches
    if execution == "compare":
        return {**evidence, "plan_sha256": digest, "status": "compared", "write_arguments": {
            "source": source.model_dump(), "target": target.model_dump(), "source_assumption": source_assumption,
            "target_assumption": target_assumption, "execution": "write", "expected_plan_sha256": digest,
        }}
    if digest != expected_plan_sha256:
        raise ValueError("The normalization plan changed. Compare the pinned inputs again before writing.")
    path = publish_packet(root, "image-color", digest, {"normalized.png": output}, verify_published=True)
    return {
        **evidence, "status": "verified", "plan_sha256": digest,
        "artifact": {"path": f"{path}/normalized.png", "sha256": evidence["output"]["sha256"]},
    }


def register_normalize_image_color(mcp, root):
    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True))
    def normalize_image_color(
        source: PinnedPNG, target: PinnedPNG, source_assumption: Assumption | None = None,
        target_assumption: Assumption | None = None, execution: Literal["compare", "write"] = "compare",
        expected_plan_sha256: str | None = None,
    ) -> Annotated[CallToolResult, ColorResult]:
        """Compare a pinned job PNG with a pinned target PNG's color declaration.

        Supply an sRGB assumption for each untagged input whose samples are known to be sRGB.
        Compare reports metadata mismatches and predicts output pins when supported. Replay returned
        write_arguments to save a verified job-only PNG while preserving source alpha and size.
        """
        try:
            with (root.open() if isinstance(root, BoundDirectory) else nullcontext(root)) as job:
                return inspection_result(normalize(
                    job, source, target, source_assumption, target_assumption, execution, expected_plan_sha256,
                ))
        except OSError:
            return inspection_result({
                "code": "binding_unavailable", "message": "Ask the operator to restore access to the job root.",
            }, error=True)
        except ValueError as exc:
            return inspection_result({"code": "normalization_blocked", "message": str(exc)}, error=True)
