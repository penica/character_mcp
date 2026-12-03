"""Generate same-scale review sheets and exact PNG pixel evidence."""

from hashlib import sha256
from io import BytesIO
import json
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

from image_coordinates import NativeInteger
from pixel_digest import PIXEL_DIGEST_VERSION, decoded_pixel_sha256
from protected_edit import load_mask, load_png

PANEL_LIMIT = 768
PREVIEW_LIMIT = 512
HEADER_HEIGHT = 24
PANEL_GAP = 8
MIN_LABEL_WIDTH = 52


Box = tuple[int, int, int, int]
CropBox = Annotated[
    tuple[NativeInteger, NativeInteger, NativeInteger, NativeInteger],
    Field(description="Native [left, top, right, bottom], with exclusive right and bottom edges."),
]


class ReviewFile(TypedDict):
    path: str
    sha256: str
    pixel_digest_version: str
    pixel_sha256: str


class ReviewedImage(ReviewFile):
    size: tuple[int, int]
    mode: Literal["RGB", "RGBA"]


class ReviewInputs(TypedDict):
    base: ReviewedImage
    result: ReviewedImage
    mask: NotRequired[ReviewFile]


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


class Comparison(ReviewFile):
    size: tuple[int, int]
    mode: Literal["RGBA"]
    scale: float
    panel_boxes: PanelBoxes


class CropComparison(Comparison):
    box: Box


class ReviewArtifacts(TypedDict):
    comparison: Comparison
    crops: list[CropComparison]
    evidence_path: str


class ReviewResult(TypedDict):
    status: Literal["complete"]
    inputs: ReviewInputs
    verification: PixelCounts | UnavailableCounts
    artifacts: ReviewArtifacts


def pixel_counts(base, result, mask):
    if base.size != result.size:
        return {"available": False, "reason": "dimension_mismatch"}

    # RGB inputs have implicit opaque alpha. Compare stored colors even under zero alpha.
    red, green, blue, alpha = ImageChops.difference(
        base.convert("RGBA"), result.convert("RGBA")
    ).split()
    rgb = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    changed = ImageChops.lighter(rgb, alpha)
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


def _decoded_pin(image):
    return {"pixel_digest_version": PIXEL_DIGEST_VERSION, "pixel_sha256": decoded_pixel_sha256(image)}


def save_pair(base, result, path):
    scale = min(1.0, PANEL_LIMIT / max(*base.size, *result.size))
    panels = [
        image.convert("RGBA").resize(
            tuple(max(1, round(length * scale)) for length in image.size),
            Image.Resampling.LANCZOS,
        )
        for image in (base, result)
    ]
    result_x = max(MIN_LABEL_WIDTH, panels[0].width) + PANEL_GAP
    sheet = Image.new(
        "RGBA",
        (
            result_x + max(MIN_LABEL_WIDTH, panels[1].width),
            HEADER_HEIGHT + max(panel.height for panel in panels),
        ),
        (32, 32, 32, 255),
    )
    draw = ImageDraw.Draw(sheet)
    boxes = {}
    for label, x, panel in zip(("Base", "Result"), (0, result_x), panels):
        draw.text((x, 4), label, fill="white")
        sheet.paste(panel, (x, HEADER_HEIGHT))
        boxes[label.lower()] = [x, HEADER_HEIGHT, x + panel.width, HEADER_HEIGHT + panel.height]
    sheet.save(path, format="PNG")
    return {
        "scale": scale, "panel_boxes": boxes, "size": list(sheet.size), "mode": sheet.mode,
        "sha256": sha256(path.read_bytes()).hexdigest(), **_decoded_pin(sheet),
    }


def register_review(mcp, root: Path):
    @mcp.tool()
    def review_images(
        base_path: str,
        result_path: str,
        crop_boxes: list[CropBox] | None = None,
        mask_path: str | None = None,
    ) -> Annotated[CallToolResult, ReviewResult]:
        """Review root-relative PNGs with same-scale panels and exact pixel counts.

        Crop boxes use native pixels with exclusive right and bottom edges and must fit
        both images. White mask pixels permit changes, and the mask fits the base.
        The response includes a reduced comparison preview and paths to the saved artifacts.
        """
        mask = None
        try:
            base, base_hash = load_png(root, base_path, {"RGB", "RGBA"})
            result, result_hash = load_png(root, result_path, {"RGB", "RGBA"})
            if mask_path is not None:
                mask, mask_hash = load_mask(root, mask_path, base.size)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        inputs = {
            "base": {
                "path": base_path, "sha256": base_hash, "size": list(base.size),
                "mode": base.mode, **_decoded_pin(base),
            },
            "result": {
                "path": result_path, "sha256": result_hash, "size": list(result.size),
                "mode": result.mode, **_decoded_pin(result),
            },
        }
        if mask is not None:
            inputs["mask"] = {"path": mask_path, "sha256": mask_hash, **_decoded_pin(mask)}

        width = min(base.width, result.width)
        height = min(base.height, result.height)
        for left, top, right, bottom in crop_boxes or ():
            if not (0 <= left < right <= width and 0 <= top < bottom <= height):
                raise ToolError(f"Supply nonempty crop boxes within both images ({width} × {height}).")

        verification = pixel_counts(base, result, mask)
        job_name = f"character-mcp-review-{uuid4().hex}"
        try:
            with TemporaryDirectory(prefix=".character-mcp-", dir=root) as temporary:
                staged = Path(temporary) / job_name
                staged.mkdir(mode=0o700)
                comparison_path = staged / "comparison.png"
                comparison = save_pair(base, result, comparison_path)
                comparison["path"] = f"{job_name}/comparison.png"
                with Image.open(comparison_path) as preview:
                    preview.thumbnail((PREVIEW_LIMIT, PREVIEW_LIMIT), Image.Resampling.LANCZOS)
                    buffer = BytesIO()
                    preview.save(buffer, format="PNG")
                preview_content = MCPImage(data=buffer.getvalue(), format="png").to_image_content()
                crops = []
                for index, box in enumerate(crop_boxes or (), start=1):
                    name = f"crop-{index}.png"
                    crop = save_pair(base.crop(box), result.crop(box), staged / name)
                    crop.update(path=f"{job_name}/{name}", box=list(box))
                    crops.append(crop)
                evidence = {
                    "status": "complete",
                    "inputs": inputs,
                    "verification": verification,
                    "artifacts": {
                        "comparison": comparison,
                        "crops": crops,
                        "evidence_path": f"{job_name}/evidence.json",
                    },
                }
                report = json.dumps(evidence, indent=2)
                (staged / "evidence.json").write_text(report + "\n", encoding="utf-8")
                staged.rename(root / job_name)
        except OSError as exc:
            raise ToolError("Check free space and write access to the configured review root.") from exc

        return CallToolResult(
            content=[TextContent(type="text", text=report), preview_content],
            structured_content=evidence,
        )
