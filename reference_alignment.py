"""Align a reference PNG using corresponding pixel-center landmarks."""

from hashlib import sha256
from math import fsum, isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from PIL import Image
from typing_extensions import TypedDict

from protected_edit import MAX_PIXELS, ActionableToolError, ExpectedJobError, load_png

MAX_RESIDUAL = 1.0


class LandmarkPair(TypedDict):
    source: tuple[float, float]
    target: tuple[float, float]


class AlignmentResult(TypedDict):
    status: str
    output_path: str
    input_sha256: str
    output_sha256: str
    transform: list[list[float]]
    landmark_residuals: list[float]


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
        landmarks: list[LandmarkPair],
    ) -> AlignmentResult:
        """Align a root-relative RGB/RGBA PNG onto a transparent target canvas.

        Supply landmark pairs as source and target [x, y] coordinates, with
        [0, 0] at the center of the first pixel. The result reports the forward
        affine matrix and Euclidean residuals in landmark order.
        """
        if min(target_width, target_height) < 1 or target_width * target_height > MAX_PIXELS:
            raise ActionableToolError(f"Supply positive target dimensions within {MAX_PIXELS} pixels.")
        try:
            source, source_hash = load_png(root, source_path, {"RGB", "RGBA"})
            multiplier, offset, residuals = fit_similarity(landmarks)
            result = resample(source, (target_width, target_height), multiplier, offset)
        except ExpectedJobError as exc:
            raise ActionableToolError(str(exc)) from exc
        except ArithmeticError as exc:
            raise ActionableToolError("Supply landmark coordinates with a usable numeric range.") from exc
        try:
            output, digest = save_alignment(root, result, source.info.get("icc_profile"))
        except OSError as exc:
            raise ActionableToolError("Check free space and write access to the configured project root.") from exc
        return {
            "status": "aligned",
            "output_path": output,
            "input_sha256": source_hash,
            "output_sha256": digest,
            "transform": [
                [multiplier.real, -multiplier.imag, offset.real],
                [multiplier.imag, multiplier.real, offset.imag],
            ],
            "landmark_residuals": residuals,
        }
