"""Select bounded native feature geometry and seal its reproducible evidence."""

from array import array
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal

from mcp.types import CallToolResult, ToolAnnotations
from PIL import Image, ImageChops, ImageFilter, ImageOps
from pydantic import BaseModel, ConfigDict, Field
from typing_extensions import NotRequired, TypeAliasType, TypedDict

from artifact_io import canonical_json, publish_packet
from edit_mask import Geometry, Morphology, Point, Refinement, erode, feather_opacity, paint_marks
from file_inspection import inspection_result, png_bytes
from image_coordinates import NativeInteger
from image_region_analysis import Box, ImageRef, NativePin, Pin, flood, native_pin
from native_image import MAX_PIXELS, open_pinned_png
from protected_receipts import Digest, ReceiptPin
from strand_diagnostics import StrandInspection

MAX_STEPS = 16
MAX_SEEDS = 64
MAX_GEOMETRY_POINTS = 4096
Sample = Annotated[NativeInteger, Field(ge=0, le=255)]
Color = TypeAliasType("Color", Annotated[tuple[Sample, ...], Field(min_length=3, max_length=4)])
Area = Annotated[NativeInteger, Field(ge=1, le=MAX_PIXELS)]
Feather = Annotated[NativeInteger, Field(ge=0, le=16)]


class SelectionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EntireROI(SelectionInput):
    kind: Literal["roi"]


class ExactColor(SelectionInput):
    kind: Literal["exact"]
    color: Color


class ColorRange(SelectionInput):
    kind: Literal["range"]
    minimum: Color
    maximum: Color


class ColorDistance(SelectionInput):
    kind: Literal["distance"]
    color: Color
    max_distance: Annotated[NativeInteger, Field(ge=0, le=510)]


class CoverageInspection(SelectionInput):
    roi: ReceiptPin
    outgoing_sha256: Digest
    incoming_sha256: Digest
    suspected_selector: Annotated[
        ExactColor | ColorRange | ColorDistance, Field(discriminator="kind")
    ] | None = None
    strands: StrandInspection | None = None


class AlignedDifference(SelectionInput):
    kind: Literal["difference"]
    comparison: ImageRef
    tolerance: Sample = 0


class AlphaRange(SelectionInput):
    kind: Literal["alpha"]
    minimum: Sample = 1
    maximum: Sample = 255


Predicate = TypeAliasType(
    "Predicate",
    Annotated[
        EntireROI | ExactColor | ColorRange | ColorDistance | AlignedDifference | AlphaRange,
        Field(discriminator="kind"),
    ],
)


class Compose(SelectionInput):
    operation: Literal["union", "intersect", "subtract"]
    selector: Predicate


class Invert(SelectionInput):
    operation: Literal["invert"]


class ManualMarks(SelectionInput):
    operation: Literal["add_marks", "subtract_marks"]
    marks: Geometry


class Seeded(SelectionInput):
    operation: Literal["keep_seeded"]
    seeds: Annotated[list[Point], Field(min_length=1, max_length=MAX_SEEDS)]


class RemoveSmall(SelectionInput):
    operation: Literal["remove_small"]
    minimum_pixels: Area


class FillHoles(SelectionInput):
    operation: Literal["fill_holes"]
    maximum_pixels: Area


Step = Annotated[
    Compose | Invert | ManualMarks | Seeded | RemoveSmall | FillHoles | Morphology,
    Field(discriminator="operation"),
]


class Recipe(TypedDict):
    source: ImageRef
    roi: Geometry
    exclusions: Geometry
    selector: Predicate
    refinements: list[Step]
    feather_px: Feather


class Downstream(TypedDict):
    prepare_donor: dict[str, Pin]
    protected_edit: dict[str, str]


class Handoff(TypedDict, total=False):
    source_feature: Downstream
    donor_feature: Downstream
    review_as_permission: Downstream
    optional_matte: Downstream


class SelectionResult(TypedDict):
    schema_version: Literal["1.0"]
    status: Literal["selected", "empty"]
    count: int
    bbox: Box | None
    inputs: list[NativePin]
    recipe: Recipe
    artifacts: dict[str, NativePin]
    evidence: Pin
    handoff: NotRequired[Handoff]


def predicate_mask(image, selector, comparison=None):
    if isinstance(selector, EntireROI):
        return Image.new("L", image.size, 255)
    if isinstance(selector, AlphaRange):
        if image.mode != "RGBA" or selector.minimum > selector.maximum:
            raise ValueError("Alpha selection requires RGBA and an ordered inclusive alpha range.")
        return image.getchannel("A").point(
            lambda alpha: 255 if selector.minimum <= alpha <= selector.maximum else 0
        )
    if isinstance(selector, AlignedDifference):
        if comparison.size != image.size or comparison.mode != image.mode:
            raise ValueError("Supply an aligned comparison with the source mode and dimensions.")
        bands = iter(ImageChops.difference(image, comparison).split())
        maximum = next(bands)
        for band in bands:
            maximum = ImageChops.lighter(maximum, band)
        return maximum.point(lambda value: 255 if value > selector.tolerance else 0)

    colors = (selector.minimum, selector.maximum) if isinstance(selector, ColorRange) else (selector.color,)
    if len({len(color) for color in colors}) != 1 or len(colors[0]) > len(image.getbands()):
        raise ValueError("Use equally sized RGB or RGBA colors supported by the source.")
    channels = [image.getchannel(band) for band in image.getbands()[:len(colors[0])]]
    if isinstance(selector, ColorDistance):
        maximum_squared = selector.max_distance ** 2
        lookup = [[(value - target) ** 2 for value in range(256)] for target in selector.color]
        values = bytes(
            255 if sum(table[value] for table, value in zip(lookup, pixel)) <= maximum_squared else 0
            for pixel in zip(*(channel.tobytes() for channel in channels))
        )
        return Image.frombytes("L", image.size, values)

    low, high = (colors[0], colors[-1])
    mask = Image.new("L", image.size, 255)
    for channel, minimum, maximum in zip(channels, low, high):
        if minimum > maximum:
            raise ValueError("Order every channel's inclusive range from minimum to maximum.")
        mask = ImageChops.darker(mask, channel.point(lambda v: 255 if minimum <= v <= maximum else 0))
    return mask


def component_step(mask, allowed, step):
    width, height = mask.size
    remaining = bytearray(mask.tobytes())
    result = bytearray(len(remaining))
    if isinstance(step, Seeded):
        for x, y in step.seeds:
            if not (0 <= x < width and 0 <= y < height and mask.getpixel((x, y))):
                raise ValueError("Place every seed on a currently selected native pixel.")
            start = y * width + x
            if remaining[start]:
                for index in flood(remaining, start, width):
                    result[index] = 255
        return Image.frombytes("L", mask.size, bytes(result))

    filling = isinstance(step, FillHoles)
    if filling:
        remaining, result = bytearray(ImageOps.invert(mask).tobytes()), remaining
        domain = allowed.tobytes()
    for start in range(len(remaining)):
        if not remaining[start]:
            continue
        component = flood(remaining, start, width)
        if filling:
            pixels = array("I")
            enclosed = True
            for index in component:
                y, x = divmod(index, width)
                if (not domain[index] or x in (0, width - 1) or y in (0, height - 1)
                        or len(pixels) == step.maximum_pixels):
                    enclosed = False
                    break
                pixels.append(index)
            if enclosed:
                for index in pixels:
                    result[index] = 255
            else:
                for _ in component:
                    pass
        else:
            pixels = array("I")
            for index in component:
                pixels.append(index)
                if len(pixels) == step.minimum_pixels:
                    for keep in pixels:
                        result[keep] = 255
                    for keep in component:
                        result[keep] = 255
                    break
    return Image.frombytes("L", mask.size, bytes(result))


def refine(mask, allowed, step, select):
    operation = step.operation
    if isinstance(step, Compose):
        combine = {
            "union": ImageChops.lighter, "intersect": ImageChops.darker, "subtract": ImageChops.subtract,
        }
        mask = combine[operation](mask, select(step.selector))
    elif isinstance(step, Invert):
        mask = ImageOps.invert(mask)
    elif isinstance(step, ManualMarks):
        marks = paint_marks(mask.size, step.marks, operation)
        combine = ImageChops.lighter if operation == "add_marks" else ImageChops.subtract
        mask = combine(mask, marks)
    elif isinstance(step, Morphology):
        if operation == "erode":
            return erode(mask, step.radius_px)
        for _ in range(step.radius_px):
            mask = ImageChops.darker(mask.filter(ImageFilter.MaxFilter(3)), allowed)
        return mask
    else:
        return component_step(mask, allowed, step)
    return ImageChops.darker(mask, allowed)


def select_feature(root, source, roi, exclusions, selector, refinements, feather_px):
    """Build and verify one deterministic packet from validated tool arguments."""
    marks = [*roi, *exclusions]
    for step in refinements:
        if isinstance(step, ManualMarks):
            marks.extend(step.marks)
    if sum(len(mark.polygon if hasattr(mark, "polygon") else mark.stroke)
           for mark in marks) > MAX_GEOMETRY_POINTS:
        raise ValueError(f"Supply at most {MAX_GEOMETRY_POINTS} total geometry points.")

    input_pins = {}

    def snapshot(ref):
        key = (ref.path, ref.sha256)
        image = open_pinned_png(root, *key)
        if key not in input_pins:
            input_pins[key] = native_pin(ref.model_dump(), image)
        return image

    image = snapshot(source)
    if image.mode not in ("RGB", "RGBA"):
        raise ValueError("Supply a native RGB or RGBA source PNG.")

    def select(predicate):
        comparison = snapshot(predicate.comparison) if isinstance(predicate, AlignedDifference) else None
        return predicate_mask(image, predicate, comparison)

    roi_mask = paint_marks(image.size, roi, "roi")
    excluded = paint_marks(image.size, exclusions, "exclusions")
    allowed = ImageChops.subtract(roi_mask, excluded)
    if not allowed.getbbox():
        raise ValueError("Leave at least one pixel inside the ROI after exclusions.")
    base = mask = ImageChops.darker(select(selector), allowed)
    for step in refinements:
        mask = refine(mask, allowed, step, select)
    rgb = image.convert("RGB")
    overlay = Image.blend(rgb, Image.new("RGB", image.size, "cyan"), 0.45)
    overlay = Image.composite(overlay, rgb, mask)
    overlay.paste("magenta", (0, 0, *image.size), excluded)
    images = {"roi": roi_mask, "exclusions": excluded, "base_selection": base, "mask": mask, "overlay": overlay}
    if feather_px:
        images["matte"] = feather_opacity(mask, Refinement(feather_px=feather_px))
    bbox = mask.getbbox()
    report = {
        "schema_version": "1.0",
        "status": "selected" if bbox else "empty",
        "count": mask.histogram()[255],
        "bbox": bbox,
        "inputs": list(input_pins.values()),
        "recipe": {
            "source": source.model_dump(mode="json"),
            "roi": [mark.model_dump(mode="json") for mark in roi],
            "exclusions": [mark.model_dump(mode="json") for mark in exclusions],
            "selector": selector.model_dump(mode="json"),
            "refinements": [step.model_dump(mode="json") for step in refinements],
            "feather_px": feather_px,
        },
    }
    files = {f"{role}.png": png_bytes(result) for role, result in images.items()}
    pins = {
        role: native_pin({"path": f"{role}.png", "sha256": sha256(files[f"{role}.png"]).hexdigest()}, result)
        for role, result in images.items()
    }
    evidence = canonical_json({**report, "artifacts": pins})
    files["selection.json"] = evidence
    digest = sha256(evidence).hexdigest()
    directory = publish_packet(root, "feature-selection", digest, files, verify_published=True)
    for pin in pins.values():
        pin["path"] = f"{directory}/{pin['path']}"
    return {
        **report, "artifacts": pins,
        "evidence": {"path": f"{directory}/selection.json", "sha256": digest},
        "handoff": handoff_arguments(pins) if bbox else {},
    }


def handoff_arguments(pins):
    def ref(role):
        return {key: pins[role][key] for key in ("path", "sha256")}

    mask, exclusions = ref("mask"), ref("exclusions")
    arguments = {
        "source_feature": {
            "prepare_donor": {"source_feature": mask},
            "protected_edit": {"source_feature_path": mask["path"]},
        },
        "donor_feature": {
            "prepare_donor": {"donor_feature": mask},
            "protected_edit": {"donor_feature_path": mask["path"]},
        },
        "review_as_permission": {
            "prepare_donor": {"permission": mask, "exclusions": exclusions},
            "protected_edit": {"mask_path": mask["path"], "exclusions_path": exclusions["path"]},
        },
    }
    if "matte" in pins:
        matte = ref("matte")
        arguments["optional_matte"] = {
            "prepare_donor": {"matte": matte},
            "protected_edit": {"opacity_path": matte["path"]},
        }
    return arguments


def register_feature_selection(mcp, root: Path):
    @mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True))
    def select_native_feature(
        source: ImageRef,
        roi: Geometry,
        selector: Predicate,
        exclusions: Geometry,
        refinements: Annotated[list[Step], Field(max_length=MAX_STEPS)] | None = None,
        feather_px: Feather = 0,
    ) -> Annotated[CallToolResult, SelectionResult]:
        """Select native RGB/RGBA geometry inside a hand-picked ROI and hard exclusions."""
        try:
            report = select_feature(root, source, roi, exclusions, selector, refinements or [], feather_px)
        except ValueError as exc:
            return inspection_result({"code": "selection_blocked", "message": str(exc)}, error=True)
        except OSError:
            return inspection_result({
                "code": "selection_io_error", "message": "Check the job root and retry the same selection.",
            }, error=True)
        return inspection_result(report)
