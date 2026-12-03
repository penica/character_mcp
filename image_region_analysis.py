"""Native, aligned region statistics and pinned difference evidence."""

from collections import Counter
from hashlib import sha256
from heapq import nsmallest
from io import BytesIO
from pathlib import Path
from typing import Annotated, Literal

from mcp.types import CallToolResult, ToolAnnotations
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field
from typing_extensions import NotRequired, TypedDict

from artifact_io import plan_sha256, publish_packet
from file_inspection import inspection_result, png_bytes
from image_coordinates import NativeInteger
from native_image import open_pinned_png
from pixel_digest import PIXEL_DIGEST_VERSION, decoded_pixel_sha256

MAX_REGION_PIXELS = 1_048_576
MAX_SAMPLES = 64
MAX_COLORS = 32
MAX_COMPONENTS = 256
Box = tuple[NativeInteger, NativeInteger, NativeInteger, NativeInteger]
Values = tuple[int, ...]


class ImageRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str
    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class Pin(TypedDict):
    path: str
    sha256: str


class NativePin(Pin):
    pixel_sha256: str
    pixel_digest_version: str
    mode: str
    width: int
    height: int


class Channel(TypedDict):
    min: int
    max: int
    mean: float


class Color(TypedDict):
    value: Values
    count: int


class Stats(TypedDict):
    channels: dict[str, Channel]
    dominant_colors: list[Color]
    alpha: Channel | None
    has_transparency_metadata: bool


class Sample(TypedDict):
    x: int
    y: int
    source: Values
    comparison: Values
    max_delta: int


class Difference(TypedDict):
    exact_mismatch_count: int
    within_tolerance_count: int
    mismatch_count: int
    max_delta: int | None
    bbox: Box | None
    samples: list[Sample]


class Component(TypedDict):
    count: int
    bbox: Box


class Components(TypedDict):
    connectivity: Literal[4]
    items: list[Component]
    truncated: bool


class Analysis(TypedDict):
    schema_version: Literal["1.0"]
    source: NativePin
    comparison: NotRequired[NativePin]
    mask: NotRequired[NativePin]
    box: Box
    analyzed_pixels: int
    tolerance: int
    source_stats: Stats
    comparison_stats: NotRequired[Stats]
    difference: NotRequired[Difference]
    components: NotRequired[Components]
    diagnostic: NotRequired[NativePin]


def native_pin(ref, image):
    return {
        **ref, "mode": image.mode, "width": image.width, "height": image.height,
        "pixel_sha256": decoded_pixel_sha256(image), "pixel_digest_version": PIXEL_DIGEST_VERSION,
    }


def samples_in_box(image, box):
    # Pillow returns scalars for single-band images, including 16-bit grayscale.
    values = image.crop(box).getdata()
    if len(image.getbands()) == 1:
        return ((value,) for value in values)
    return iter(values)


def summarize(image, counts, limit):
    total = counts.total()
    channels = {}
    if total:
        for index, name in enumerate(image.getbands()):
            histogram = Counter()
            for color, count in counts.items():
                histogram[color[index]] += count
            channels[name] = {
                "min": min(histogram), "max": max(histogram),
                "mean": sum(value * count for value, count in histogram.items()) / total,
            }
    # Stable tie order without sorting the entire set of distinct pixels.
    colors = nsmallest(limit, counts.items(), key=lambda item: (-item[1], item[0]))
    return {
        "channels": channels,
        "dominant_colors": [{"value": value, "count": count} for value, count in colors],
        "alpha": channels.get("A"),
        "has_transparency_metadata": "transparency" in image.info,
    }


def native_bbox(points, width, left, top):
    min_x, min_y, max_x, max_y = width, None, 0, 0
    count = 0
    for index in points:
        y, x = divmod(index, width)
        min_x, max_x = min(min_x, x), max(max_x, x)
        min_y = y if min_y is None else min(min_y, y)
        max_y = max(max_y, y)
        count += 1
    return count, (left + min_x, top + min_y, left + max_x + 1, top + max_y + 1) if count else None


def flood(bitmap, start, width):
    stack = [start]
    bitmap[start] = 0
    while stack:
        index = stack.pop()
        yield index
        column = index % width
        for neighbor in (
            index - width, index + width, index - 1 if column else -1,
            index + 1 if column + 1 < width else -1,
        ):
            if 0 <= neighbor < len(bitmap) and bitmap[neighbor]:
                bitmap[neighbor] = 0
                stack.append(neighbor)


def connected_components(bitmap, width, left, top, limit):
    remaining = bytearray(bitmap)
    items = []
    for index in range(len(remaining)):
        if not remaining[index]:
            continue
        if len(items) == limit:
            return {"connectivity": 4, "items": items, "truncated": True}
        count, bbox = native_bbox(flood(remaining, index, width), width, left, top)
        items.append({"count": count, "bbox": bbox})
    return {"connectivity": 4, "items": items, "truncated": False}


def analyze_native_region(source, box, *, comparison=None, mask=None, tolerance=0, sample_limit=16,
                          color_limit=8, component_limit=0):
    """Analyze decoded images and return report fields plus a crop-sized mismatch bitmap."""
    left, top, right, bottom = box
    if not (0 <= left < right <= source.width and 0 <= top < bottom <= source.height):
        raise ValueError("Supply a nonempty half-open box inside the source PNG.")
    width, height = right - left, bottom - top
    if width * height > MAX_REGION_PIXELS:
        raise ValueError(f"Choose a region within {MAX_REGION_PIXELS} pixels.")
    if comparison is not None and (comparison.size != source.size or comparison.mode != source.mode):
        raise ValueError("Align the comparison to the full source canvas and use the same native mode.")
    if mask is not None:
        if mask.mode not in {"1", "L"} or mask.size != source.size or "transparency" in mask.info:
            raise ValueError("Supply a full-canvas binary 1 or L mask without transparency metadata.")
        if mask.mode == "L" and any(mask.histogram()[1:255]):
            raise ValueError("Use only mask samples 0 and 255.")

    source_counts, comparison_counts = Counter(), Counter()
    bitmap = bytearray(width * height) if comparison is not None else None
    selected = iter(mask.crop(box).getdata()) if mask is not None else None
    pairs = samples_in_box(comparison, box) if comparison is not None else None
    representatives = []
    exact_count, maximum = 0, None
    for index, value in enumerate(samples_in_box(source, box)):
        other = next(pairs) if pairs is not None else None
        if selected is not None and not next(selected):
            continue
        source_counts[value] += 1
        if other is None:
            continue
        comparison_counts[other] += 1
        delta = max(abs(first - second) for first, second in zip(value, other)) if value != other else 0
        exact_count += delta != 0
        maximum = delta if maximum is None else max(maximum, delta)
        if delta > tolerance:
            bitmap[index] = 255
            if len(representatives) < sample_limit:
                y, x = divmod(index, width)
                representatives.append({
                    "x": left + x, "y": top + y, "source": value, "comparison": other, "max_delta": delta,
                })

    total = source_counts.total()
    report = {
        "box": box, "analyzed_pixels": total, "tolerance": tolerance,
        "source_stats": summarize(source, source_counts, color_limit),
    }
    if bitmap is not None:
        mismatch_count, bbox = native_bbox(
            (index for index, value in enumerate(bitmap) if value), width, left, top,
        )
        report["comparison_stats"] = summarize(comparison, comparison_counts, color_limit)
        report["difference"] = {
            "exact_mismatch_count": exact_count, "within_tolerance_count": total - mismatch_count,
            "mismatch_count": mismatch_count, "max_delta": maximum, "bbox": bbox,
            "samples": representatives,
        }
        if component_limit:
            report["components"] = connected_components(bitmap, width, left, top, component_limit)
    return report, bitmap


def write_diagnostic(root, report, bitmap):
    left, top, right, bottom = report["box"]
    image = Image.frombytes("L", (right - left, bottom - top), bytes(bitmap))
    encoded = png_bytes(image)
    digest = sha256(encoded).hexdigest()
    packet = publish_packet(
        root, "region-analysis", plan_sha256({"analysis": report, "diagnostic_sha256": digest}),
        {"mismatches.png": encoded}, verify_published=True,
    )
    with Image.open(BytesIO(encoded), formats=["PNG"]) as saved:
        return native_pin({"path": f"{packet}/mismatches.png", "sha256": digest}, saved)


def register_region_analysis(mcp, root: Path):
    @mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True))
    def analyze_image_region(
        source: ImageRef,
        box: Annotated[Box, Field(description="Native half-open [left, top, right, bottom] box.")],
        comparison: ImageRef | None = None,
        mask: ImageRef | None = None,
        tolerance: Annotated[NativeInteger, Field(ge=0, le=65535)] = 0,
        sample_limit: Annotated[NativeInteger, Field(ge=0, le=MAX_SAMPLES)] = 16,
        color_limit: Annotated[NativeInteger, Field(ge=0, le=MAX_COLORS)] = 8,
        component_limit: Annotated[NativeInteger, Field(ge=0, le=MAX_COMPONENTS)] = 0,
        diagnostic: bool = False,
    ) -> Annotated[CallToolResult, Analysis]:
        """Measure pinned native PNG samples inside a box and optional full-canvas binary mask.

        Supply an aligned comparison in the same native mode for per-pixel differences.
        Components use four neighbors. Set diagnostic=true to save a job-only mismatch PNG.
        """
        try:
            if comparison is None and (tolerance or component_limit or diagnostic):
                raise ValueError("Supply a comparison to use tolerance, components, or a diagnostic PNG.")
            images = {}
            report = {"schema_version": "1.0"}
            snapshots = {}
            for role, ref in (("source", source), ("comparison", comparison), ("mask", mask)):
                if ref is None:
                    continue
                key = (ref.path, ref.sha256)
                if key not in snapshots:
                    try:
                        image = open_pinned_png(root, *key)
                    except ValueError as exc:
                        raise ValueError(f"{role}: {exc}") from exc
                    snapshots[key] = (image, native_pin(ref.model_dump(), image))
                images[role], report[role] = snapshots[key]
            metrics, bitmap = analyze_native_region(
                box=box, **images, tolerance=tolerance, sample_limit=sample_limit,
                color_limit=color_limit, component_limit=component_limit,
            )
            report.update(metrics)
            if diagnostic:
                report["diagnostic"] = write_diagnostic(root, report, bitmap)
        except ValueError as exc:
            return inspection_result({"code": "analysis_blocked", "message": str(exc)}, error=True)
        return inspection_result(report)
