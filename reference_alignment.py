"""Align a reference PNG using pixel-center landmarks or native crop geometry."""

from hashlib import sha256
from math import fsum, isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from uuid import uuid4

from PIL import Image, ImageChops
from pydantic import BaseModel, ConfigDict, Field
from typing_extensions import NotRequired, TypedDict

from image_coordinates import NativeBox, NativePair, coordinate_schema
from protected_edit import MAX_PIXELS, ActionableToolError, ExpectedJobError, load_png

MAX_RESIDUAL = 1.0


PixelCenter = Annotated[
    tuple[float, float],
    coordinate_schema("number", 2, "Pixel center [x, y] from the upper left, exactly two numbers."),
]
PlacementBox = Annotated[
    NativeBox,
    Field(description="Exactly four integers [left, top, right, bottom], with exclusive right and bottom edges."),
]


class LandmarkPair(TypedDict):
    source: PixelCenter
    target: PixelCenter


class Placement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    crop_box: PlacementBox
    source_canvas_size: NativePair | None = None
    source_content_box: PlacementBox | None = None
    opacity_path: str | None = None


class PlacementEvidence(TypedDict):
    crop_box: tuple[int, int, int, int]
    target_canvas_size: tuple[int, int]
    source_canvas_size: tuple[int, int]
    source_content_box: tuple[int, int, int, int]
    interpolation: Literal["none", "bicubic"]
    opacity_sha256: str | None
    protected_edit_guidance: NotRequired[str]


class AlignmentResult(TypedDict):
    status: Literal["aligned"]
    output_path: str
    input_sha256: str
    output_sha256: str
    transform: tuple[tuple[float, float, float], tuple[float, float, float]]
    landmark_residuals: list[float]
    placement: NotRequired[PlacementEvidence]


def fit_similarity(landmarks: list[LandmarkPair]):
    """Fit target = multiplier * source + offset in the complex plane."""
    if len(landmarks) < 2:
        raise ExpectedJobError("Supply at least two source/target landmark pairs.")
    source = [complex(*pair["source"]) for pair in landmarks]
    target = [complex(*pair["target"]) for pair in landmarks]
    for points in (source, target):
        if any(not (isfinite(point.real) and isfinite(point.imag)) for point in points):
            raise ExpectedJobError("Supply finite landmark coordinates.")
        if len(set(points)) != len(points):
            raise ExpectedJobError("Supply distinct landmarks in both images.")

    def centroid(points):
        return complex(fsum(point.real for point in points),
                       fsum(point.imag for point in points)) / len(points)

    source_center = centroid(source)
    target_center = centroid(target)
    centered_source = [point - source_center for point in source]
    variance = fsum(point.real ** 2 + point.imag ** 2 for point in centered_source)
    if not isfinite(variance) or variance == 0:
        raise ExpectedJobError("Supply source landmarks with a usable separation.")
    products = [point.conjugate() * (match - target_center)
                for point, match in zip(centered_source, target)]
    multiplier = complex(fsum(product.real for product in products),
                         fsum(product.imag for product in products)) / variance
    if not isfinite(abs(multiplier)) or multiplier == 0:
        raise ExpectedJobError("Supply landmarks that define a finite, nonzero scale.")
    offset = target_center - multiplier * source_center
    residuals = [abs(multiplier * point + offset - match)
                 for point, match in zip(source, target)]
    if any(not isfinite(error) or error > MAX_RESIDUAL for error in residuals):
        raise ExpectedJobError("Adjust landmark correspondences until all residuals are within 1 pixel.")
    return multiplier, offset, residuals


def resample(source, size, multiplier, offset):
    inverse = 1 / multiplier
    # Pillow's affine coefficients use corner coordinates. Landmark (0, 0)
    # denotes the center of the first pixel.
    half_pixel = complex(0.5, 0.5)
    origin = inverse * (-offset - half_pixel) + half_pixel
    coefficients = (inverse.real, -inverse.imag, origin.real,
                    inverse.imag, inverse.real, origin.imag)
    if not all(map(isfinite, coefficients)):
        raise ExpectedJobError("Supply landmarks that define a finite inverse transform.")
    return source.convert("RGBa").transform(
        size, Image.Transform.AFFINE, coefficients,
        resample=Image.Resampling.BICUBIC, fillcolor=(0, 0, 0, 0),
    ).convert("RGBA")


def box_size(box, canvas_size, field):
    left, top, right, bottom = box
    width, height = canvas_size
    if not (0 <= left < right <= width and 0 <= top < bottom <= height):
        raise ExpectedJobError(f"Supply a nonempty half-open {field} inside its canvas.")
    return right - left, bottom - top


def place_crop(root, source, target_size, placement):
    crop_size = box_size(placement.crop_box, target_size, "crop_box")
    canvas_size = placement.source_canvas_size
    content_box = placement.source_content_box
    if (canvas_size is None) != (content_box is None):
        raise ExpectedJobError("Supply both source_canvas_size and source_content_box together.")
    if canvas_size is None:
        if source.size != crop_size:
            raise ExpectedJobError("Supply source_canvas_size and source_content_box for a resized or padded source.")
        canvas_size = source.size
        content_box = (0, 0, *source.size)
    if canvas_size != source.size:
        raise ExpectedJobError("source_canvas_size must match the decoded source PNG dimensions.")
    content_size = box_size(content_box, canvas_size, "source_content_box")

    content = source.crop(content_box).convert("RGBA")
    evidence: PlacementEvidence = {
        "crop_box": placement.crop_box,
        "target_canvas_size": target_size,
        "source_canvas_size": canvas_size,
        "source_content_box": content_box,
        "interpolation": "none",
        "opacity_sha256": None,
    }
    if placement.opacity_path is not None:
        opacity, digest = load_png(root, placement.opacity_path, {"L"})
        if opacity.size != canvas_size:
            raise ExpectedJobError("The L opacity PNG must match source_canvas_size.")
        content.putalpha(ImageChops.multiply(content.getchannel("A"), opacity.crop(content_box)))
        evidence["opacity_sha256"] = digest
        evidence["protected_edit_guidance"] = (
            "Use donor_blend=alpha in protected_edit and omit this opacity map. "
            "Its values are already included in the aligned donor alpha."
        )

    if content_size != crop_size:
        content = content.convert("RGBa").resize(crop_size, Image.Resampling.BICUBIC).convert("RGBA")
        evidence["interpolation"] = "bicubic"

    left, top = placement.crop_box[:2]
    result = Image.new("RGBA", target_size)
    result.paste(content, (left, top))
    sx, sy = (target / original for target, original in zip(crop_size, content_size))
    # Report the forward mapping in the same pixel-center coordinates as landmarks.
    transform = [
        [sx, 0, left - sx * content_box[0] + (sx - 1) / 2],
        [0, sy, top - sy * content_box[1] + (sy - 1) / 2],
    ]
    return result, transform, evidence


def save_alignment(root, result, icc_profile):
    with TemporaryDirectory(prefix=".character-mcp-", dir=root) as temporary:
        path = Path(temporary) / "aligned.png"
        result.save(path, format="PNG", icc_profile=icc_profile)
        digest = sha256(path.read_bytes()).hexdigest()
        destination = root / f"character-mcp-alignment-{uuid4().hex}"
        destination.mkdir(mode=0o700)
        try:
            path.replace(destination / path.name)
        except OSError:
            destination.rmdir()
            raise
        return f"{destination.name}/{path.name}", digest


def register_alignment(mcp, root: Path):
    @mcp.tool(structured_output=True)
    def align_reference(
        source_path: str,
        target_width: int,
        target_height: int,
        landmarks: Annotated[
            list[LandmarkPair] | None, Field(description="At least two pairs. Omit when using placement.")
        ] = None,
        placement: Annotated[
            Placement | None, Field(description="Place a crop on the target canvas. Omit when using landmarks.")
        ] = None,
    ) -> AlignmentResult:
        """Align a root-relative RGB/RGBA PNG onto a transparent target canvas.

        Supply either placement with a half-open crop_box, or landmarks as
        source and target [x, y] pixel centers. For resized or padded sources,
        placement also requires source_canvas_size and source_content_box.
        The result reports the forward affine matrix and landmark residuals.
        """
        if min(target_width, target_height) < 1 or target_width * target_height > MAX_PIXELS:
            raise ActionableToolError(f"Supply positive target dimensions within {MAX_PIXELS} pixels.")
        if (landmarks is None) == (placement is None):
            raise ActionableToolError("Supply exactly one of landmarks or placement.")
        evidence = None
        try:
            source, source_hash = load_png(root, source_path, {"RGB", "RGBA"})
            size = (target_width, target_height)
            if placement is not None:
                result, transform, evidence = place_crop(root, source, size, placement)
                residuals = []
            else:
                multiplier, offset, residuals = fit_similarity(landmarks)
                result = resample(source, size, multiplier, offset)
                transform = [
                    [multiplier.real, -multiplier.imag, offset.real],
                    [multiplier.imag, multiplier.real, offset.imag],
                ]
        except ExpectedJobError as exc:
            raise ActionableToolError(str(exc)) from exc
        except ArithmeticError as exc:
            raise ActionableToolError("Supply landmark coordinates with a usable numeric range.") from exc
        try:
            output, digest = save_alignment(root, result, source.info.get("icc_profile"))
        except OSError as exc:
            raise ActionableToolError("Check free space and write access to the configured project root.") from exc
        response: AlignmentResult = {
            "status": "aligned",
            "output_path": output,
            "input_sha256": source_hash,
            "output_sha256": digest,
            "transform": transform,
            "landmark_residuals": residuals,
        }
        if evidence is not None:
            response["placement"] = evidence
        return response
