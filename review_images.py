"""Generate same-scale review sheets and exact PNG pixel evidence."""

from hashlib import sha256
from io import BytesIO
import json
from math import ceil, isqrt
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from uuid import uuid4

from mcp.server.mcpserver import Image as MCPImage
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent
from PIL import Image, ImageChops, ImageDraw
from pydantic import Field
from typing_extensions import NotRequired, TypedDict

from artifact_io import publish_packet
from image_coordinates import NativeBox, NativeInteger, NativePair, coordinate_schema
from pixel_digest import PIXEL_DIGEST_VERSION, decoded_pixel_sha256
from protected_edit import load_mask, load_png

PANEL_LIMIT = 768
PREVIEW_LIMIT = 512
HEADER_HEIGHT = 24
PANEL_GAP = 8
MIN_LABEL_WIDTH = 52
MAX_SHEET_EDGE = 4096
MAX_SHEET_PIXELS = 8_000_000
MAX_PACKET_BYTES = 128 * 1024 * 1024


Box = tuple[int, int, int, int]
CropBox = Annotated[
    NativeBox,
    Field(description="Exactly four native integers [left, top, right, bottom], with exclusive right and bottom edges."),
]


class ReviewFile(TypedDict):
    path: str
    sha256: str


class ImageFile(ReviewFile):
    size: tuple[int, int]
    mode: Literal["L", "RGB", "RGBA"]
    pixel_sha256: str
    pixel_digest_version: Literal["character-mcp-pixels-v1"]


Label = Annotated[str, Field(min_length=1, max_length=48, pattern=r"^[^\x00-\x1f\x7f]+$")]
Layout = Literal["side_by_side", "grid"]
View = Literal[
    "overlay", "difference", "amplified_difference", "change", "permission",
    "exclusions", "alpha", "background_deviation",
]
ImageOutput = (
    Literal["preview", "none", "comparison", "panels"]
    | View
    | Annotated[str, Field(pattern=r"^(?:native|detail|defect)-[1-8]$")]
)
Channel = Annotated[NativeInteger, Field(ge=0, le=255)]


class PanelRequest(TypedDict):
    label: Label
    path: str


class NativeCropRequest(PanelRequest):
    box: CropBox


class BackgroundRequest(TypedDict):
    mask_path: str
    rgba: Annotated[
        tuple[Channel, Channel, Channel, Channel],
        coordinate_schema("integer", 4, "Four RGBA channels from 0 to 255."),
    ]


class DefectBox(TypedDict):
    label: Label
    box: CropBox


class Presentation(TypedDict, total=False):
    native_scale: bool
    sheet_size: NativePair
    overlay_opacity: Annotated[float, Field(ge=0, le=1)]
    difference_gain: Annotated[NativeInteger, Field(ge=1, le=32)]
    magnification: Annotated[NativeInteger, Field(ge=1, le=16)]
    grid: bool
    rulers: bool
    defect_boxes: Annotated[list[DefectBox], Field(max_length=8)]


class LabeledImage(ImageFile):
    label: str


class PanelPlacement(TypedDict):
    label: str
    path: str
    box: Box


class ReviewInputs(TypedDict):
    base: ImageFile
    result: ImageFile
    mask: NotRequired[ImageFile]
    panels: NotRequired[list[LabeledImage]]
    native_crops: NotRequired[list[LabeledImage]]
    protected_masks: NotRequired[dict[str, ImageFile]]
    exclusions: NotRequired[ImageFile]
    background: NotRequired[ImageFile]


class UnavailableCounts(TypedDict):
    available: Literal[False]
    reason: Literal["dimension_mismatch"]


class PixelCounts(TypedDict):
    available: Literal[True]
    total_pixels: int
    changed_pixels: int
    unchanged_pixels: int
    changed_alpha_pixels: int
    changed_pixels_inside: NotRequired[int]
    changed_pixels_outside: NotRequired[int]


class PanelBoxes(TypedDict):
    base: Box
    result: Box


class DisplayArtifact(ImageFile):
    scale: float


class Comparison(DisplayArtifact):
    panel_boxes: PanelBoxes


class CropComparison(Comparison):
    box: Box


class DetailComparison(CropComparison):
    label: str


class OrderedComparison(DisplayArtifact):
    layout: Layout
    panels: list[PanelPlacement]


class NativeCrop(DisplayArtifact):
    label: str
    source_path: str
    box: Box


class ViolationCheck(TypedDict):
    checked_pixels: int
    violation_pixels: int
    violation_box: Box | None


class ExactChecks(TypedDict):
    passed: bool
    unavailable: NotRequired[Literal["dimension_mismatch"]]
    expected_size: NotRequired[tuple[int, int]]
    dimensions_match: NotRequired[bool]
    protected_masks: NotRequired[dict[str, ViolationCheck]]
    outside_permission: NotRequired[ViolationCheck]
    exclusions: NotRequired[ViolationCheck]
    alpha: NotRequired[ViolationCheck]
    background: NotRequired[ViolationCheck]
    expected_background_rgba: NotRequired[tuple[int, int, int, int]]


class ReviewArtifacts(TypedDict):
    comparison: Comparison
    crops: list[CropComparison]
    evidence_path: str
    panels: NotRequired[OrderedComparison]
    native_crops: NotRequired[list[NativeCrop]]
    views: NotRequired[dict[View, DisplayArtifact]]
    defects: NotRequired[list[DetailComparison]]
    details: NotRequired[list[DetailComparison]]


class ReviewResult(TypedDict):
    status: Literal["complete"]
    inputs: ReviewInputs
    verification: PixelCounts | UnavailableCounts
    artifacts: ReviewArtifacts
    checks: NotRequired[ExactChecks]
    image_output: NotRequired[ImageOutput]
    presentation: NotRequired[Presentation]
    artifact_id: NotRequired[str]
    evidence: NotRequired[ReviewFile]


def metadata(path, digest, image):
    return {
        "path": path, "sha256": digest, "size": list(image.size), "mode": image.mode,
        "pixel_sha256": decoded_pixel_sha256(image), "pixel_digest_version": PIXEL_DIGEST_VERSION,
    }


def save_image(image, path, scale=1.0, **png_options):
    image.save(path, format="PNG", **png_options)
    with Image.open(path) as saved:
        return {
            **metadata(f"{path.parent.name}/{path.name}", sha256(path.read_bytes()).hexdigest(), saved),
            "scale": scale,
        }


def differences(base, result):
    # RGB inputs have implicit opaque alpha. Compare stored colors even under zero alpha.
    red, green, blue, alpha = ImageChops.difference(
        base.convert("RGBA"), result.convert("RGBA")
    ).split()
    return Image.merge("RGB", (red, green, blue)), alpha


def any_difference(rgb, alpha):
    red, green, blue = rgb.split()
    return ImageChops.lighter(ImageChops.lighter(red, green), ImageChops.lighter(blue, alpha))


def pixel_counts(base, changed, alpha, mask):
    if changed is None:
        return {"available": False, "reason": "dimension_mismatch"}

    total = base.width * base.height
    changed_count = total - changed.histogram()[0]
    counts = {
        "available": True,
        "total_pixels": total,
        "changed_pixels": changed_count,
        "unchanged_pixels": total - changed_count,
        "changed_alpha_pixels": total - alpha.histogram()[0],
    }
    if mask is not None:
        protected = ImageChops.multiply(changed, ImageChops.invert(mask))
        outside = total - protected.histogram()[0]
        counts.update(
            changed_pixels_inside=changed_count - outside,
            changed_pixels_outside=outside,
        )
    return counts


def sheet_scale(images, columns, rows, label_width, presentation, *, magnification=None, rulers=False):
    width, height = presentation.get("sheet_size", (MAX_SHEET_EDGE, MAX_SHEET_EDGE))
    cell_width = (width - (columns - 1) * PANEL_GAP) // columns
    cell_height = (height - (rows - 1) * PANEL_GAP) // rows - HEADER_HEIGHT - (10 if rulers else 0)
    gutter = 36 if rulers else 0
    if cell_width < max(label_width, gutter + 1) or cell_height <= 0:
        raise ToolError("Increase sheet_size to fit labels and at least one pixel per panel.")
    widest = max(image.width for image in images)
    tallest = max(image.height for image in images)
    if magnification is not None or presentation.get("native_scale"):
        scale = magnification or 1
        if widest * scale + gutter > cell_width or tallest * scale > cell_height:
            raise ToolError("Increase sheet_size or use smaller crops or lower magnification to fit at the requested scale.")
        return scale
    return min(1.0, PANEL_LIMIT / max(widest, tallest), cell_width / widest, cell_height / tallest)


def render_panel(image, scale, sampling):
    panel = image.convert("RGBA")
    size = tuple(max(1, round(length * scale)) for length in image.size)
    return panel if panel.size == size else panel.resize(size, sampling)


def new_sheet(size, presentation):
    if presentation is not None and size[0] * size[1] > MAX_SHEET_PIXELS:
        raise ToolError("Use a smaller sheet_size or smaller crops to stay within 8,000,000 sheet pixels.")
    return Image.new("RGBA", size, (32, 32, 32, 255))


def annotate_detail(sheet, x, y, panel, origin, scale, grid, rulers):
    draw = ImageDraw.Draw(sheet)
    if grid:
        # Draw on pixel boundaries, leaving the interior of each enlarged sample visible.
        for offset in range(scale, panel.width, scale):
            draw.line((x + offset, y, x + offset, y + panel.height - 1), fill=(120, 120, 120, 255))
        for offset in range(scale, panel.height, scale):
            draw.line((x, y + offset, x + panel.width - 1, y + offset), fill=(120, 120, 120, 255))
    if rulers:
        stride = max(1, ceil(40 / scale))
        for offset in range(0, panel.width, stride * scale):
            label = str(origin[0] + offset // scale)
            if offset == 0 or offset + draw.textlength(label) <= panel.width:
                draw.text((x + offset, y - 12), label, fill="white")
        for offset in range(0, panel.height, stride * scale):
            draw.text((x - 34, y + offset), str(origin[1] + offset // scale), fill="white")


def save_pair(base, result, path, presentation=None, *, detail_origin=None, **png_options):
    detail = detail_origin is not None
    rulers = detail and presentation.get("rulers", False)
    gutter = 36 if rulers else 0
    scale = (
        min(1.0, PANEL_LIMIT / max(*base.size, *result.size)) if presentation is None else
        sheet_scale(
            (base, result), 2, 1, MIN_LABEL_WIDTH, presentation,
            magnification=presentation.get("magnification", 4) if detail else None, rulers=rulers,
        )
    )
    sampling = Image.Resampling.NEAREST if detail else Image.Resampling.LANCZOS
    panels = [render_panel(image, scale, sampling) for image in (base, result)]
    result_x = max(MIN_LABEL_WIDTH, panels[0].width + gutter) + PANEL_GAP
    sheet = new_sheet(
        (result_x + max(MIN_LABEL_WIDTH, panels[1].width + gutter),
         HEADER_HEIGHT + max(panel.height for panel in panels) + (10 if rulers else 0)),
        presentation,
    )
    draw = ImageDraw.Draw(sheet)
    boxes = {}
    for label, x, panel in zip(("Base", "Result"), (0, result_x), panels):
        draw.text((x, 0 if rulers else 4), label, fill="white")
        x += gutter
        sheet.paste(panel, (x, HEADER_HEIGHT))
        if detail:
            annotate_detail(
                sheet, x, HEADER_HEIGHT, panel, detail_origin, scale,
                presentation.get("grid", False), rulers,
            )
        boxes[label.lower()] = [x, HEADER_HEIGHT, x + panel.width, HEADER_HEIGHT + panel.height]
    return {**save_image(sheet, path, scale, **png_options), "panel_boxes": boxes}


def bounded_box(image, box):
    left, top, right, bottom = box
    if not (0 <= left < right <= image.width and 0 <= top < bottom <= image.height):
        raise ToolError(f"Supply a nonempty native crop within its image ({image.width} × {image.height}).")


def save_ordered_panels(panels, layout, path, presentation=None):
    images = [image for _, image in panels]
    columns = len(panels) if layout == "side_by_side" else isqrt(len(panels) - 1) + 1
    rows = ceil(len(panels) / columns)
    draw = ImageDraw.Draw(Image.new("L", (1, 1)))
    label_width = max(ceil(draw.textlength(request["label"])) + 4 for request, _ in panels)
    scale = (
        min(1.0, PANEL_LIMIT / max(max(image.size) for image in images)) if presentation is None else
        sheet_scale(images, columns, rows, label_width, presentation)
    )
    rendered = [render_panel(image, scale, Image.Resampling.LANCZOS) for image in images]
    cell_width = max(max(panel.width for panel in rendered), label_width)
    cell_height = HEADER_HEIGHT + max(panel.height for panel in rendered)
    sheet = new_sheet(
        (columns * (cell_width + PANEL_GAP) - PANEL_GAP, rows * (cell_height + PANEL_GAP) - PANEL_GAP),
        presentation,
    )
    draw = ImageDraw.Draw(sheet)
    placements = []
    for index, ((request, _), panel) in enumerate(zip(panels, rendered)):
        row, column = divmod(index, columns)
        x = column * (cell_width + PANEL_GAP)
        y = row * (cell_height + PANEL_GAP)
        draw.text((x, y + 4), request["label"], fill="white")
        sheet.paste(panel, (x, y + HEADER_HEIGHT))
        placements.append({
            **request, "box": [x, y + HEADER_HEIGHT, x + panel.width, y + HEADER_HEIGHT + panel.height],
        })
    return {**save_image(sheet, path, scale), "layout": layout, "panels": placements}


def violations(delta, region=None):
    if region is not None:
        delta = ImageChops.multiply(delta, region)
    box = delta.getbbox()
    total = delta.width * delta.height
    return {
        "checked_pixels": total if region is None else region.histogram()[255],
        "violation_pixels": total - delta.histogram()[0],
        "violation_box": list(box) if box is not None else None,
    }


def exact_checks(result, changed, alpha, permission, protections, exclusions, background,
                 expected_size, require_unchanged_alpha):
    checks = {"passed": True}
    if expected_size is not None:
        checks.update(expected_size=list(expected_size), dimensions_match=result.size == expected_size)
        checks["passed"] = checks["dimensions_match"]
    if changed is None:
        if protections or any(item is not None for item in (exclusions, background, permission)) or require_unchanged_alpha:
            checks.update(passed=False, unavailable="dimension_mismatch")
        return checks, None
    if protections:
        checks["protected_masks"] = {name: violations(changed, mask) for name, mask in protections.items()}
    checks_by_region = {
        "outside_permission": ImageChops.invert(permission) if permission is not None else None,
        "exclusions": exclusions,
    }
    for name, mask in checks_by_region.items():
        if mask is not None:
            checks[name] = violations(changed, mask)
    if require_unchanged_alpha:
        checks["alpha"] = violations(alpha)
    deviation = None
    if background is not None:
        mask, color = background
        rgb_delta, alpha_delta = differences(Image.new("RGBA", result.size, color), result)
        deviation = ImageChops.multiply(any_difference(rgb_delta, alpha_delta), mask)
        checks["background"] = violations(deviation, mask)
        checks["expected_background_rgba"] = list(color)
    metrics = [
        checks[key] for key in ("outside_permission", "exclusions", "alpha", "background") if key in checks
    ]
    metrics.extend(checks.get("protected_masks", {}).values())
    checks["passed"] = checks["passed"] and all(metric["violation_pixels"] == 0 for metric in metrics)
    return checks, deviation


def save_views(views, staged, base, result, permission, exclusions, deviation, rgb, alpha, changed,
               presentation):
    opacity = presentation.get("overlay_opacity", 0.5)
    gain = presentation.get("difference_gain", 8)
    artifacts = {}
    binary = [0] + [255] * 255
    for view in views:
        if view == "overlay":
            layer = result.convert("RGBA")
            layer.putalpha(layer.getchannel("A").point([int(value * opacity + 0.5) for value in range(256)]))
            diagnostic = Image.alpha_composite(base.convert("RGBA"), layer)
        elif view in {"difference", "amplified_difference"}:
            diagnostic = Image.merge("RGB", tuple(ImageChops.lighter(channel, alpha) for channel in rgb.split()))
            if view == "amplified_difference":
                diagnostic = diagnostic.point([min(255, value * gain) for value in range(256)] * 3)
        elif view == "change":
            diagnostic = changed.point(binary)
        elif view == "permission":
            diagnostic = permission
        elif view == "exclusions":
            diagnostic = exclusions
        elif view == "alpha":
            diagnostic = alpha
        else:
            diagnostic = deviation.point(binary)
        artifacts[view] = save_image(diagnostic, staged / f"{view}.png")
    return artifacts


def preview_image(path):
    with Image.open(path) as preview:
        preview.thumbnail((PREVIEW_LIMIT, PREVIEW_LIMIT), Image.Resampling.LANCZOS)
        buffer = BytesIO()
        preview.save(buffer, format="PNG")
    return buffer.getvalue()


def publish_review(root, staged, evidence):
    artifacts = evidence["artifacts"]
    images = [
        artifacts["comparison"], *artifacts["crops"], *artifacts.get("native_crops", ()),
        *artifacts.get("views", {}).values(), *artifacts.get("defects", ()), *artifacts.get("details", ()),
    ]
    if "panels" in artifacts:
        images.append(artifacts["panels"])
    image_paths = [staged / Path(image["path"]).name for image in images]
    if sum(path.stat().st_size for path in image_paths) > MAX_PACKET_BYTES:
        raise ToolError("Request fewer or smaller review artifacts to stay within the 128 MiB packet limit.")

    # The report template includes source and artifact pins without the final path
    # prefix, so the packet can be named before the final report is encoded.
    artifact_id = sha256(json.dumps(evidence, indent=2).encode()).hexdigest()
    prefix = f"artifact-packets/image-review/{artifact_id}"
    evidence["artifact_id"] = artifact_id
    artifacts["evidence_path"] = f"{prefix}/evidence.json"
    files = {}
    for image, path in zip(images, image_paths):
        image["path"] = f"{prefix}/{path.name}"
        files[path.name] = path.read_bytes()
    report = json.dumps(evidence, indent=2)
    files["evidence.json"] = (report + "\n").encode()
    publish_packet(root, "image-review", artifact_id, files, verify_published=True)
    evidence["evidence"] = {
        "path": artifacts["evidence_path"], "sha256": sha256(files["evidence.json"]).hexdigest(),
    }


def register_review(mcp, root: Path):
    @mcp.tool()
    def review_images(
        base_path: str,
        result_path: str,
        crop_boxes: list[CropBox] | None = None,
        mask_path: str | None = None,
        panels: Annotated[list[PanelRequest], Field(min_length=1, max_length=7)] | None = None,
        native_crops: Annotated[list[NativeCropRequest], Field(max_length=8)] | None = None,
        layout: Layout = "side_by_side",
        views: Annotated[list[View], Field(max_length=8)] | None = None,
        image_output: ImageOutput = "preview",
        protected_masks: Annotated[dict[Label, str], Field(max_length=8)] | None = None,
        exclusions_path: str | None = None,
        background: BackgroundRequest | None = None,
        expected_size: NativePair | None = None,
        require_unchanged_alpha: bool = False,
        presentation: Presentation | None = None,
    ) -> Annotated[CallToolResult, ReviewResult]:
        """Compare existing root-relative PNGs with same-scale panels, exact mask counts and native crops.

        Crop boxes are half-open in native pixels. White mask_path pixels permit changes.
        White protected, exclusion and background mask pixels select checked regions.
        image_output selects preview, none, comparison, panels, a view name or
        native-N, defect-N or detail-N. Presentation enables replayable packets
        and optional native-scale sheets and magnified boundary comparisons.
        """
        views = list(dict.fromkeys(views or ()))
        settings = presentation or {}
        defects = settings.get("defect_boxes", [])
        detail_requests = list(defects)
        show_details = "magnification" in settings or settings.get("grid") or settings.get("rulers")
        if show_details:
            detail_requests = [
                *({"box": box, "label": f"Crop {index}"} for index, box in enumerate(crop_boxes or (), start=1)),
                *defects,
            ]
        if presentation is not None:
            if len(crop_boxes or ()) > 8 or len(detail_requests) > 8:
                raise ToolError("Supply at most eight comparison crops and eight combined boundary details.")
            if not all(1 <= edge <= MAX_SHEET_EDGE for edge in settings.get("sheet_size", (1, 1))):
                raise ToolError("Supply sheet_size width and height from 1 to 4096.")
            if settings.get("grid") and settings.get("magnification", 4) < 2:
                raise ToolError("Use magnification of at least two with the pixel grid.")
            if show_details and not detail_requests:
                raise ToolError("Supply crop_boxes or defect_boxes for boundary details.")
        if expected_size is not None and min(expected_size) <= 0:
            raise ToolError("Supply positive width and height in expected_size.")
        if layout == "grid" and panels is None:
            panels = [{"label": "Base", "path": base_path}, {"label": "Result", "path": result_path}]
        if panels and len({panel["label"] for panel in panels}) != len(panels):
            raise ToolError("Supply unique panel labels.")
        options = {"none", "preview", "comparison", *views}
        if panels:
            options.add("panels")
        options.update(f"native-{index}" for index in range(1, len(native_crops or ()) + 1))
        options.update(f"defect-{index}" for index in range(1, len(defects) + 1))
        options.update(f"detail-{index}" for index in range(1, len(detail_requests) + 1))
        if image_output not in options:
            raise ToolError("Select image_output from the requested review artifacts, preview or none.")

        sources = {}
        source_pixels = 0

        def read_image(path):
            nonlocal source_pixels
            if path not in sources:
                image, digest = load_png(root, path, {"RGB", "RGBA"})
                source_pixels += image.width * image.height
                if source_pixels > 33_554_432:
                    raise ToolError("Use at most 33,554,432 decoded input image pixels per review.")
                sources[path] = image, metadata(path, digest, image)
            return sources[path]

        def read_mask(path):
            image, digest = load_mask(root, path, base.size)
            return image, metadata(path, digest, image)

        inputs = {}
        mask = exclusions = background_region = None
        protections = {}
        try:
            base, inputs["base"] = read_image(base_path)
            result, inputs["result"] = read_image(result_path)
            if mask_path is not None:
                mask, inputs["mask"] = read_mask(mask_path)
            if panels:
                panel_images = [(entry, read_image(entry["path"])[0]) for entry in panels]
                inputs["panels"] = [
                    {**read_image(entry["path"])[1], "label": entry["label"]} for entry in panels
                ]
            crop_images = []
            for entry in native_crops or ():
                image, source = read_image(entry["path"])
                bounded_box(image, entry["box"])
                crop_images.append((entry, image))
                inputs.setdefault("native_crops", []).append({**source, "label": entry["label"]})
            if protected_masks:
                inputs["protected_masks"] = {}
                for name, path in protected_masks.items():
                    protections[name], inputs["protected_masks"][name] = read_mask(path)
            if exclusions_path is not None:
                exclusions, inputs["exclusions"] = read_mask(exclusions_path)
            if background is not None:
                region, inputs["background"] = read_mask(background["mask_path"])
                background_region = (region, background["rgba"])
        except ValueError as exc:
            raise ToolError(str(exc)) from exc

        width = min(base.width, result.width)
        height = min(base.height, result.height)
        for left, top, right, bottom in [*(crop_boxes or ()), *(entry["box"] for entry in defects)]:
            if not (0 <= left < right <= width and 0 <= top < bottom <= height):
                raise ToolError(f"Supply nonempty crop boxes within both images ({width} × {height}).")
        required = {"permission": mask, "exclusions": exclusions, "background_deviation": background_region}
        for view in views:
            if view in required and required[view] is None:
                raise ToolError(f"Supply the associated mask or background expectation for the {view} view.")
            if view not in {"permission", "exclusions"} and base.size != result.size:
                raise ToolError(f"Use same-size, aligned base and result images for the {view} view.")

        rgb = alpha = changed = deviation = checks = None
        if base.size == result.size:
            rgb, alpha = differences(base, result)
            changed = any_difference(rgb, alpha)
        verification = pixel_counts(base, changed, alpha, mask)
        if protections or exclusions_path is not None or background or expected_size or require_unchanged_alpha or mask is not None:
            checks, deviation = exact_checks(
                result, changed, alpha, mask, protections, exclusions, background_region,
                expected_size, require_unchanged_alpha,
            )
        job_name = "review" if presentation is not None else f"character-mcp-review-{uuid4().hex}"
        try:
            with TemporaryDirectory(prefix=".character-mcp-", dir=root) as temporary:
                staged = Path(temporary) / job_name
                staged.mkdir(mode=0o700)
                comparison_path = staged / "comparison.png"
                artifacts = {
                    "comparison": save_pair(base, result, comparison_path, presentation),
                    "crops": [],
                    "evidence_path": f"{job_name}/evidence.json",
                }
                for index, box in enumerate(crop_boxes or (), start=1):
                    crop = save_pair(base.crop(box), result.crop(box), staged / f"crop-{index}.png", presentation)
                    artifacts["crops"].append({**crop, "box": list(box)})
                if panels:
                    artifacts["panels"] = save_ordered_panels(panel_images, layout, staged / "panels.png", presentation)
                if native_crops:
                    artifacts["native_crops"] = []
                    for index, (entry, image) in enumerate(crop_images, start=1):
                        crop = save_image(image.crop(entry["box"]), staged / f"native-{index}.png")
                        artifacts["native_crops"].append({
                            **crop, "label": entry["label"], "source_path": entry["path"], "box": list(entry["box"]),
                        })
                for key, name, requests in (
                    ("defects", "defect", defects), ("details", "detail", detail_requests),
                ):
                    if requests:
                        artifacts[key] = []
                    for index, entry in enumerate(requests, start=1):
                        box = entry["box"]
                        crop = save_pair(
                            base.crop(box), result.crop(box), staged / f"{name}-{index}.png", presentation,
                            detail_origin=box[:2] if key == "details" else None,
                        )
                        artifacts[key].append({**crop, "label": entry["label"], "box": list(box)})
                if views:
                    artifacts["views"] = save_views(
                        views, staged, base, result, mask, exclusions, deviation, rgb, alpha, changed, settings,
                    )
                evidence = {"status": "complete", "inputs": inputs, "verification": verification, "artifacts": artifacts}
                if checks is not None:
                    evidence["checks"] = checks
                content = []
                if image_output != "preview":
                    evidence["image_output"] = image_output
                if image_output == "preview":
                    content.append(MCPImage(data=preview_image(comparison_path), format="png").to_image_content())
                elif image_output != "none":
                    selected = staged / f"{image_output}.png"
                    if selected.stat().st_size > 8 * 1024 * 1024:
                        raise ToolError("Select a smaller native crop, preview or none for PNGs over 8 MiB.")
                    content.append(MCPImage(data=selected.read_bytes(), format="png").to_image_content())
                if presentation is None:
                    report = json.dumps(evidence, indent=2)
                    (staged / "evidence.json").write_text(report + "\n", encoding="utf-8")
                    staged.rename(root / job_name)
                else:
                    evidence["presentation"] = presentation
                    publish_review(root, staged, evidence)
                    report = json.dumps(evidence, indent=2)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        except OSError as exc:
            raise ToolError("Check free space and write access to the configured review root.") from exc

        return CallToolResult(
            content=[TextContent(type="text", text=report), *content],
            structured_content=evidence,
        )
