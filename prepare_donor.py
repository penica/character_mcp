"""Prepare a target-native donor and verifiable background restoration packet."""

from hashlib import sha256
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from uuid import uuid4

from mcp.server.mcpserver import Image as MCPImage
from mcp.types import CallToolResult, TextContent
from PIL import Image, ImageChops, ImageFilter, ImageMath, ImageOps
from pydantic import BaseModel, ConfigDict, Field
from typing_extensions import NotRequired, TypedDict

from artifact_io import canonical_json, read_pinned
from artifact_replay import decode_png
from pixel_digest import PIXEL_DIGEST_VERSION, decoded_pixel_sha256
from protected_edit import (
    ActionableToolError, ChangeCounts, MAX_BYTES, MAX_INLINE_BYTES, change_counts, compose_edit,
    png_color_description, png_color_options,
)
from review_images import save_pair
from strand_diagnostics import SelectedPixels, matching_factor_pairs, repeated_at, validate_samples

Restoration = Literal["preserve_base", "solid_color", "reference_plate", "explicit_patch"]
MatteMode = Literal["multiply", "unmix_only"]
CONTRACT_VERSION = "1.0"


class PinnedPNG(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str
    sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class ArtifactRef(TypedDict):
    path: str
    sha256: str


class PreparedArtifact(ArtifactRef):
    pixel_sha256: str
    size: tuple[int, int]
    mode: str
    scale: NotRequired[float]
    panel_boxes: NotRequired[dict[str, list[int]]]
    content_index: NotRequired[int | None]


class PreparationParameters(TypedDict):
    restoration: Restoration
    solid_color: str | None
    donor_background: str | None
    matte_mode: MatteMode
    feather_width: int
    strict: bool


class PreviewArguments(TypedDict):
    stage: Literal["preview"]
    base_path: str
    donor_blend: Literal["alpha"]
    include_proposed: Literal[True]
    mask_path: str
    donor_path: str
    donor_feature_path: str
    source_feature_path: str
    restoration_path: str
    preserve_feature_path: NotRequired[str]
    exclusions_path: NotRequired[str]
    required_clear: NotRequired[list[Literal["unresolved_old_only"]]]


class PreviewCall(TypedDict):
    name: Literal["protected_edit"]
    arguments: PreviewArguments
    input_sha256: dict[str, str]
    proposed_pixel_sha256: str


class Region(TypedDict):
    pixels: int
    bbox: tuple[int, int, int, int] | None


class PreparationResult(TypedDict):
    contract_version: str
    pixel_digest_version: str
    status: Literal["prepared", "blocked"]
    warnings: list[str]
    inputs: dict[str, ArtifactRef]
    parameters: PreparationParameters
    regions: dict[str, Region]
    counts: ChangeCounts
    restoration_rgb_exact: Literal[True]
    artifacts: dict[str, PreparedArtifact]
    next_call: PreviewCall | None
    evidence: ArtifactRef
    opacity_diagnostics: NotRequired[dict]


def color(value, field):
    if not re.fullmatch(r"#[a-fA-F0-9]{6}", value):
        raise ValueError(f"Supply {field} as #RRGGBB in the base sample space.")
    return tuple(bytes.fromhex(value[1:]))


def quantized_product(first, second):
    return ImageMath.lambda_eval(
        lambda p: p["convert"]((p["first"] * p["second"] + 127) / 255, "L"),
        first=first, second=second,
    )


def inward_ramp(support, width):
    """Use successive square erosions with zero padding at the canvas boundary."""
    eroded = ImageOps.expand(support, border=1)
    count = support.point([0] * 255 + [1])
    for _ in range(width):
        eroded = eroded.filter(ImageFilter.MinFilter(3))
        interior = eroded.crop((1, 1, support.width + 1, support.height + 1))
        if not interior.getbbox():
            break
        count = ImageChops.add(count, interior.point([0] * 255 + [1]))
    divisor = width + 1
    return count.point([min(255, (255 * step + divisor // 2) // divisor) for step in range(256)])


def remove_backdrop(donor, matte, background):
    """Invert C = F*m + B*(1-m) in stored RGB sample space."""
    denominator = matte.point([1] + list(range(1, 256)))
    channels = []
    for channel, sample in zip("RGB", background, strict=True):
        channels.append(ImageMath.lambda_eval(
            lambda p: p["convert"](
                (p["observed"] * 255 - sample * (255 - p["matte"]) + p["denom"] / 2)
                / p["denom"], "L",
            ),
            observed=donor.getchannel(channel), matte=matte, denom=denominator,
        ))
    return Image.merge("RGB", channels)


def region(mask):
    return {"pixels": mask.histogram()[255], "bbox": mask.getbbox()}


def load_inputs(root, refs):
    images = {}
    for role, ref in refs.items():
        modes = {"RGB", "RGBA"} if role in {"base", "donor", "restoration_image"} else {"L"}
        try:
            raw = read_pinned(root, ref.path, ref.sha256, MAX_BYTES)
            image = decode_png(raw, modes, role)
        except ValueError as exc:
            raise ValueError(f"{role}: {exc}") from exc
        if "transparency" in image.info:
            raise ValueError(f"Use explicit alpha instead of PNG transparency metadata for {role}.")
        base = images.get("base")
        if base is not None and image.size != base.size:
            raise ValueError(f"Align {role} to the native base dimensions.")
        if modes == {"L"} and role not in {"matte", "incoming_opacity"} and any(image.histogram()[1:255]):
            raise ValueError(f"Supply a binary L PNG for {role}.")
        if base is not None and modes != {"L"}:
            if png_color_description(image) != png_color_description(base):
                raise ValueError(f"Convert {role} to the base PNG color description before preparing.")
        images[role] = image
    return images


def restoration_source(images, mode, solid_color, old_only, editable):
    base = images["base"]
    blank = Image.new("L", base.size)
    if mode == "preserve_base":
        return base, blank
    if mode == "solid_color":
        support = images["external_restoration"]
        source = Image.new("RGB", base.size, color(solid_color, "solid_color"))
    else:
        support = images["restoration_support"]
        source = images["restoration_image"]
        if source.mode == "RGBA":
            opaque = source.getchannel("A").point([0] * 255 + [255])
            support = ImageChops.darker(support, opaque)
    restored = ImageChops.darker(ImageChops.darker(old_only, editable), support)
    return source, restored


def write_packet(root, images, base, proposed, metadata, next_call):
    name = f"character-mcp-donor-{uuid4().hex}"
    blocks = []
    with TemporaryDirectory(prefix=".character-mcp-", dir=root) as temporary:
        packet = Path(temporary) / name
        packet.mkdir(mode=0o700)
        artifacts = {}
        for role, image in images.items():
            path = packet / f"{role}.png"
            options = png_color_options(base) if image.mode in {"RGB", "RGBA"} else {}
            expected = decoded_pixel_sha256(image)
            image.save(path, format="PNG", **options)
            with Image.open(path, formats=["PNG"]) as saved:
                if decoded_pixel_sha256(saved) != expected or (
                    options and png_color_description(saved) != png_color_description(base)
                ):
                    raise ValueError(f"Saved {role} failed pixel or profile verification.")
            artifacts[role] = {
                "path": f"{name}/{path.name}", "sha256": sha256(path.read_bytes()).hexdigest(),
                "pixel_sha256": expected, "size": image.size, "mode": image.mode,
            }
        comparison_path = packet / "comparison.png"
        comparison = save_pair(base, proposed, comparison_path, **png_color_options(base))
        raw = comparison_path.read_bytes()
        with Image.open(comparison_path) as saved:
            artifacts["comparison"] = {
                "path": f"{name}/comparison.png", "sha256": sha256(raw).hexdigest(),
                "pixel_sha256": decoded_pixel_sha256(saved), "size": saved.size, "mode": saved.mode,
                "scale": comparison["scale"], "panel_boxes": comparison["panel_boxes"],
                "content_index": 1 if len(raw) <= MAX_INLINE_BYTES else None,
            }
        if len(raw) <= MAX_INLINE_BYTES:
            blocks.append(MCPImage(data=raw, format="png").to_image_content())
        metadata["artifacts"] = artifacts
        if next_call:
            for field, role in (
                ("donor_path", "prepared_donor"), ("restoration_path", "restored"),
                ("donor_feature_path", "donor_feature"),
            ):
                next_call["arguments"][field] = artifacts[role]["path"]
                next_call["input_sha256"][field.removesuffix("_path")] = artifacts[role]["sha256"]
        metadata["next_call"] = next_call
        record = canonical_json(metadata)
        (packet / "evidence.json").write_bytes(record)
        packet.rename(root / name)
    metadata["evidence"] = {"path": f"{name}/evidence.json", "sha256": sha256(record).hexdigest()}
    return CallToolResult(
        content=[TextContent(type="text", text=canonical_json(metadata).decode()), *blocks],
        structured_content=metadata,
    )


def prepare(root, refs, mode, solid_color, backdrop, matte_mode, feather, strict, samples=None):
    images = load_inputs(root, refs)
    base, donor = images["base"], images["donor"]
    blank = Image.new("L", base.size)
    keep = images.get("preservation", blank)
    excluded = images.get("exclusions", blank)
    editable = ImageChops.subtract(images["permission"], ImageChops.lighter(keep, excluded))
    feature = images["donor_feature"]
    old_only = ImageChops.subtract(ImageChops.subtract(images["source_feature"], keep), feature)
    source, restored = restoration_source(images, mode, solid_color, old_only, editable)
    unresolved = ImageChops.subtract(old_only, restored)

    validate_samples(samples or [], base)
    matte = images.get("matte")
    incoming_opacity = images.get("incoming_opacity")
    raw_alpha = donor.getchannel("A") if donor.mode == "RGBA" else Image.new("L", base.size, 255)
    alpha = raw_alpha
    if matte_mode == "unmix_only" and donor.mode != "RGBA":
        raise ValueError("Use an RGBA donor whose alpha already includes the matte with unmix_only.")
    if matte is not None:
        if matte_mode == "multiply":
            alpha = quantized_product(alpha, matte)
        else:
            alpha = ImageChops.darker(alpha, matte.point([0] + [255] * 255))
    after_matte = alpha
    alpha = ImageChops.darker(alpha, ImageChops.darker(feature, editable))
    feather_factor = None
    if feather:
        feather_factor = inward_ramp(alpha.point([0] + [255] * 255), feather)
        alpha = quantized_product(alpha, feather_factor)
    before_incoming_opacity = alpha
    if incoming_opacity is not None:
        alpha = quantized_product(alpha, incoming_opacity)
    incoming_alpha = alpha
    rgb = remove_backdrop(donor, matte, color(backdrop, "donor_background")) if backdrop else donor.convert("RGB")
    # Use base RGB outside the applied donor so the packet carries no unused background samples.
    rgb = Image.composite(rgb, base.convert("RGB"), alpha.point([0] + [255] * 255))
    rgb.paste(source.convert("RGB"), mask=restored)
    alpha = ImageChops.lighter(alpha, restored)
    rgb.putalpha(alpha)

    proposed = compose_edit(base, rgb, editable, use_alpha=True, alpha=alpha, opacity=None)
    counts = change_counts(base, proposed, editable, excluded)
    if any(counts[key] for key in ("changed_pixels_outside", "changed_exclusion_pixels", "changed_alpha_pixels")):
        raise ValueError("Prepared composite failed protected-pixel verification.")
    restored_expected = Image.composite(source.convert("RGB"), base.convert("RGB"), restored)
    restoration_diff = ImageChops.difference(proposed.convert("RGB"), restored_expected)
    if any(ImageChops.multiply(channel, restored).getbbox() for channel in restoration_diff.split()):
        raise ValueError("Prepared composite failed exact restoration verification.")

    preserved = ImageChops.invert(alpha.point([0] + [255] * 255))
    regions = {"old_only": old_only, "restored": restored, "preserved": preserved, "unresolved": unresolved}
    warnings = []
    has_unresolved = bool(unresolved.getbbox())
    has_permission = bool(editable.getbbox())
    if has_unresolved:
        warnings.append("Supply authorized restoration for unresolved old-only pixels or designate deliberate preservation.")
    if not has_permission:
        warnings.append("Supply permission with editable pixels after exclusions and preservation.")
    blocked = not has_permission or (strict and has_unresolved)
    metadata = {
        "contract_version": CONTRACT_VERSION, "pixel_digest_version": PIXEL_DIGEST_VERSION,
        "status": "blocked" if blocked else "prepared",
        "warnings": warnings,
        "inputs": {role: ref.model_dump() for role, ref in refs.items()},
        "parameters": {
            "restoration": mode, "solid_color": solid_color, "donor_background": backdrop,
            "matte_mode": matte_mode, "feather_width": feather, "strict": strict,
        },
        "regions": {role: region(mask) for role, mask in regions.items()},
        "counts": counts, "restoration_rgb_exact": True,
    }
    if samples is not None or incoming_opacity is not None:
        factors = {"raw_alpha": raw_alpha}
        if matte is not None and matte_mode == "multiply":
            factors["matte"] = matte
        if feather_factor is not None:
            factors["feather"] = feather_factor
        if incoming_opacity is not None:
            factors["incoming_opacity"] = incoming_opacity
        pairs = matching_factor_pairs(factors) if samples else []
        records = []
        for point in samples or []:
            restored_here = bool(restored.getpixel(point))
            final_alpha = alpha.getpixel(point)
            records.append({
                "point": point,
                "base": base.getpixel(point), "raw_donor": donor.getpixel(point),
                "prepared_donor": rgb.getpixel(point), "proposed": proposed.getpixel(point),
                "effective_permission": editable.getpixel(point),
                "incoming_support": feature.getpixel(point),
                "raw_alpha": raw_alpha.getpixel(point),
                "matte": matte.getpixel(point) if matte is not None else None,
                "matte_mode": matte_mode,
                "alpha_after_matte": after_matte.getpixel(point),
                "feather": feather_factor.getpixel(point) if feather_factor is not None else None,
                "alpha_before_incoming_opacity": before_incoming_opacity.getpixel(point),
                "incoming_opacity": incoming_opacity.getpixel(point) if incoming_opacity is not None else None,
                "incoming_alpha": incoming_alpha.getpixel(point),
                "exterior_restoration": restored_here,
                "weight": {"numerator": final_alpha * 255, "denominator": 65025},
                "repeated_attenuation": repeated_at(point, factors, pairs) if final_alpha and not restored_here else [],
            })
        metadata["opacity_diagnostics"] = {
            "version": 1,
            "applied_factor_pixel_sha256": {name: decoded_pixel_sha256(image) for name, image in factors.items()},
            "samples": records,
        }
    next_call = None
    if not blocked:
        next_call = {
            "name": "protected_edit",
            "arguments": {
                "stage": "preview", "base_path": refs["base"].path,
                "donor_blend": "alpha", "include_proposed": True,
                "mask_path": refs["permission"].path, "source_feature_path": refs["source_feature"].path,
            },
            "input_sha256": {
                "base": refs["base"].sha256, "mask": refs["permission"].sha256,
                "source_feature": refs["source_feature"].sha256,
            },
            "proposed_pixel_sha256": decoded_pixel_sha256(proposed),
        }
        if strict:
            next_call["arguments"]["required_clear"] = ["unresolved_old_only"]
        for role, field in (("exclusions", "exclusions"), ("preservation", "preserve_feature")):
            if role in refs:
                next_call["arguments"][f"{field}_path"] = refs[role].path
                next_call["input_sha256"][field] = refs[role].sha256

    return write_packet(root, {
        "prepared_donor": rgb, "effective_alpha": alpha,
        "permission": editable, "donor_feature": feature, "proposed": proposed, **regions,
    }, base, proposed, metadata, next_call)


def register_prepare_donor(mcp, root: Path):
    @mcp.tool()
    def prepare_donor(
        base: PinnedPNG,
        donor: PinnedPNG,
        permission: PinnedPNG,
        source_feature: PinnedPNG,
        donor_feature: PinnedPNG,
        preservation: PinnedPNG | None = None,
        exclusions: PinnedPNG | None = None,
        matte: PinnedPNG | None = None,
        matte_mode: MatteMode = "multiply",
        restoration: Restoration = "preserve_base",
        external_restoration: PinnedPNG | None = None,
        solid_color: str | None = None,
        restoration_image: PinnedPNG | None = None,
        restoration_support: PinnedPNG | None = None,
        donor_background: str | None = None,
        feather_width: Annotated[int, Field(strict=True, ge=0, le=16)] = 0,
        strict: bool = False,
        incoming_opacity: PinnedPNG | None = None,
        samples: SelectedPixels | None = None,
    ) -> Annotated[CallToolResult, PreparationResult]:
        """Prepare an aligned RGBA replacement donor for protected_edit preview.

        Use matte cleanup, feathering and old-only background restoration as needed.
        Resolve strict-mode gaps before using the returned next_call preview arguments.

        Inputs are pinned PNGs in native target space. A solid color needs explicit
        external authorization. Plate and patch restoration need an aligned source
        and support mask. Strict mode with unresolved old-only pixels withholds
        the downstream call. Incoming opacity applies only to incoming donor alpha.
        Request native samples for exact stages and full-weight exterior restoration evidence.
        """
        refs = {role: ref for role, ref in {
            "base": base, "donor": donor, "permission": permission, "source_feature": source_feature,
            "donor_feature": donor_feature, "preservation": preservation, "exclusions": exclusions,
            "matte": matte, "incoming_opacity": incoming_opacity, "external_restoration": external_restoration,
            "restoration_image": restoration_image, "restoration_support": restoration_support,
        }.items() if ref is not None}
        supplied = {key for key, value in {
            "external_restoration": external_restoration, "solid_color": solid_color,
            "restoration_image": restoration_image, "restoration_support": restoration_support,
        }.items() if value is not None}
        required = {
            "preserve_base": set(), "solid_color": {"external_restoration", "solid_color"},
            "reference_plate": {"restoration_image", "restoration_support"},
            "explicit_patch": {"restoration_image", "restoration_support"},
        }[restoration]
        if supplied != required:
            fields = ", ".join(sorted(required)) or "no restoration source fields"
            raise ActionableToolError(f"For {restoration}, supply {fields} and omit other restoration source fields.")
        if donor_background is not None and matte is None:
            raise ActionableToolError("Supply the mixing matte when specifying donor_background.")
        if matte_mode == "unmix_only" and donor_background is None:
            raise ActionableToolError("Supply donor_background and its mixing matte with unmix_only.")
        try:
            return prepare(root, refs, restoration, solid_color, donor_background, matte_mode, feather_width, strict, samples)
        except ValueError as exc:
            raise ActionableToolError(str(exc)) from exc
        except OSError as exc:
            raise ActionableToolError("Check free space and write access to the configured edit root.") from exc
