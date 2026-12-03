"""Native, aligned region statistics and pinned difference evidence."""

from array import array
from collections import Counter
from hashlib import sha256
from heapq import merge, nsmallest
from io import BytesIO
from itertools import islice
from pathlib import Path
from typing import Annotated, Literal

from mcp.types import CallToolResult, ToolAnnotations
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field
from typing_extensions import NotRequired, TypedDict

from artifact_io import canonical_json, plan_sha256, publish_packet
from file_inspection import inspection_result, png_bytes
from image_coordinates import NativeInteger
from native_image import MAX_PIXELS, open_pinned_png
from pixel_digest import PIXEL_DIGEST_VERSION, decoded_pixel_sha256

MAX_REGION_PIXELS = MAX_PIXELS
TILE_EDGE = 256
MAX_TILE_PIXELS = TILE_EDGE ** 2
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


class Tile(TypedDict):
    box: Box
    covered_pixels: int
    analyzed_pixels: int
    difference: NotRequired[Difference]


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
    covered_pixels: int
    analyzed_pixels: int
    tiles: list[Tile]
    tolerance: int
    source_stats: Stats
    comparison_stats: NotRequired[Stats]
    difference: NotRequired[Difference]
    components: NotRequired[Components]
    diagnostic: NotRequired[NativePin]
    report: NotRequired[Pin]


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


def count_colors(counts, tile_counts, bands):
    # Keep one integer key per distinct native color in the region-wide count.
    # Only the single-band modes can store samples wider than a byte.
    if bands == 1:
        counts.update({color[0]: count for color, count in tile_counts.items()})
    else:
        counts.update({int.from_bytes(bytes(color), "big"): count for color, count in tile_counts.items()})


def summarize(image, counts, total, limit):
    bands = image.getbands()
    channels = {}
    if total:
        for index, name in enumerate(bands):
            histogram = Counter()
            if len(bands) == 1:
                histogram = counts
            else:
                shift = 8 * (len(bands) - index - 1)
                for color, count in counts.items():
                    histogram[(color >> shift) & 255] += count
            channels[name] = {
                "min": min(histogram), "max": max(histogram),
                "mean": sum(value * count for value, count in histogram.items()) / total,
            }
    # Stable tie order without sorting the entire set of distinct pixels.
    colors = nsmallest(limit, counts.items(), key=lambda item: (-item[1], item[0]))
    return {
        "channels": channels,
        "dominant_colors": [
            {"value": (value,) if len(bands) == 1 else tuple(value.to_bytes(len(bands), "big")), "count": count}
            for value, count in colors
        ],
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
    stack = array("I", [start])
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


def tile_boxes(box):
    left, top, right, bottom = box
    # A narrow region can spend the remaining tile area along its longer axis.
    tile_width = min(TILE_EDGE, right - left)
    tile_height = min(MAX_TILE_PIXELS // tile_width, bottom - top)
    tile_width = min(MAX_TILE_PIXELS // tile_height, right - left)
    for y in range(top, bottom, tile_height):
        for x in range(left, right, tile_width):
            yield x, y, min(x + tile_width, right), min(y + tile_height, bottom)


def analyze_tile(source, comparison, mask, tile, box, bitmap, tolerance, sample_limit):
    left, top, right, bottom = tile
    width, height = right - left, bottom - top
    region_left, region_top, region_right, _ = box
    region_width = region_right - region_left
    source_counts, comparison_counts = Counter(), Counter()
    selected = iter(mask.crop(tile).getdata()) if mask is not None else None
    pairs = samples_in_box(comparison, tile) if comparison is not None else None
    representatives = []
    exact_count, mismatch_count, maximum = 0, 0, None
    min_x, min_y, max_x, max_y = right, bottom, left, top
    for index, value in enumerate(samples_in_box(source, tile)):
        other = next(pairs) if pairs is not None else None
        if selected is not None and not next(selected):
            continue
        source_counts[value] += 1
        if other is None:
            continue
        comparison_counts[other] += 1
        delta = max(abs(first - second) for first, second in zip(value, other)) if value != other else 0
        exact_count += delta != 0
        if maximum is None or delta > maximum:
            maximum = delta
        if delta > tolerance:
            row, column = divmod(index, width)
            x, y = left + column, top + row
            bitmap[(y - region_top) * region_width + x - region_left] = 255
            mismatch_count += 1
            min_x, min_y = min(min_x, x), min(min_y, y)
            max_x, max_y = max(max_x, x), max(max_y, y)
            if len(representatives) < sample_limit:
                representatives.append({"x": x, "y": y, "source": value, "comparison": other, "max_delta": delta})

    total = source_counts.total()
    result = {"box": tile, "covered_pixels": width * height, "analyzed_pixels": total}
    if comparison is not None:
        result["difference"] = {
            "exact_mismatch_count": exact_count, "within_tolerance_count": total - mismatch_count,
            "mismatch_count": mismatch_count, "max_delta": maximum,
            "bbox": (min_x, min_y, max_x + 1, max_y + 1) if mismatch_count else None,
            "samples": representatives,
        }
    return result, source_counts, comparison_counts


def combine_differences(tiles, sample_limit):
    differences = [tile["difference"] for tile in tiles]
    bounds = [difference["bbox"] for difference in differences if difference["bbox"] is not None]
    maxima = (difference["max_delta"] for difference in differences if difference["max_delta"] is not None)
    # A tile can only contribute its first sample_limit points to the global prefix.
    samples = merge(*(difference["samples"] for difference in differences), key=lambda point: (point["y"], point["x"]))
    return {
        "exact_mismatch_count": sum(difference["exact_mismatch_count"] for difference in differences),
        "within_tolerance_count": sum(difference["within_tolerance_count"] for difference in differences),
        "mismatch_count": sum(difference["mismatch_count"] for difference in differences),
        "max_delta": max(maxima, default=None),
        "bbox": (
            min(box[0] for box in bounds), min(box[1] for box in bounds),
            max(box[2] for box in bounds), max(box[3] for box in bounds),
        ) if bounds else None,
        "samples": list(islice(samples, sample_limit)),
    }


def analyze_native_region(source, box=None, *, comparison=None, mask=None, tolerance=0, sample_limit=16,
                          color_limit=8, component_limit=0):
    """Analyze bounded tiles and return report fields plus a region-sized mismatch bitmap."""
    if box is None:
        box = (0, 0, source.width, source.height)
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
    bands = len(source.getbands())
    tiles = []
    for tile in tile_boxes(box):
        result, first_counts, second_counts = analyze_tile(
            source, comparison, mask, tile, box, bitmap, tolerance, sample_limit,
        )
        tiles.append(result)
        count_colors(source_counts, first_counts, bands)
        if comparison is not None:
            count_colors(comparison_counts, second_counts, bands)

    total = sum(tile["analyzed_pixels"] for tile in tiles)
    report = {
        "box": box, "covered_pixels": width * height, "analyzed_pixels": total, "tiles": tiles,
        "tolerance": tolerance, "source_stats": summarize(source, source_counts, total, color_limit),
    }
    if comparison is not None:
        report["comparison_stats"] = summarize(comparison, comparison_counts, total, color_limit)
        report["difference"] = combine_differences(tiles, sample_limit)
        if component_limit:
            # Traverse the shared bitmap in region row order so neither seam breaks connectivity.
            report["components"] = connected_components(bitmap, width, left, top, component_limit)
    return report, bitmap


def write_analysis_packet(root, report, bitmap, *, diagnostic, save_report):
    family = "region-analysis"
    files = {}
    if diagnostic:
        left, top, right, bottom = report["box"]
        image = Image.frombytes("L", (right - left, bottom - top), bytes(bitmap))
        files["mismatches.png"] = png_bytes(image)
    diagnostic_sha256 = sha256(files["mismatches.png"]).hexdigest() if diagnostic else None
    digest = plan_sha256({
        "analysis": report, "diagnostic_sha256": diagnostic_sha256, "save_report": save_report,
    })
    packet_path = f"artifact-packets/{family}/{digest}"
    pins = {}
    if diagnostic:
        with Image.open(BytesIO(files["mismatches.png"]), formats=["PNG"]) as saved:
            pins["diagnostic"] = native_pin(
                {"path": f"{packet_path}/mismatches.png", "sha256": diagnostic_sha256}, saved,
            )
    if save_report:
        encoded = canonical_json({**report, **pins})
        files["analysis.json"] = encoded
        pins["report"] = {"path": f"{packet_path}/analysis.json", "sha256": sha256(encoded).hexdigest()}
    publish_packet(root, family, digest, files, verify_published=True)
    return pins


def register_region_analysis(mcp, root: Path):
    @mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True))
    def analyze_image_region(
        source: ImageRef,
        box: Annotated[Box | None, Field(
            description="Native half-open [left, top, right, bottom] box. Defaults to the entire source.",
        )] = None,
        comparison: ImageRef | None = None,
        mask: ImageRef | None = None,
        tolerance: Annotated[NativeInteger, Field(ge=0, le=65535)] = 0,
        sample_limit: Annotated[NativeInteger, Field(ge=0, le=MAX_SAMPLES)] = 16,
        color_limit: Annotated[NativeInteger, Field(ge=0, le=MAX_COLORS)] = 8,
        component_limit: Annotated[NativeInteger, Field(ge=0, le=MAX_COMPONENTS)] = 0,
        diagnostic: bool = False,
        save_report: bool = False,
    ) -> Annotated[CallToolResult, Analysis]:
        """Measure pinned native PNG samples across the source or a box, with an optional binary mask.

        Supply an aligned comparison in the same native mode for per-pixel differences.
        Components use four neighbors across tile boundaries. Use diagnostic=true or
        save_report=true to save a pinned mismatch PNG or JSON analysis in the job.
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
            if diagnostic or save_report:
                report.update(write_analysis_packet(
                    root, report, bitmap, diagnostic=diagnostic, save_report=save_report,
                ))
        except ValueError as exc:
            return inspection_result({"code": "analysis_blocked", "message": str(exc)}, error=True)
        return inspection_result(report)
