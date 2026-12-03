"""Build native permission masks and opacity maps from hand-picked image geometry."""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from uuid import uuid4

from mcp.server.mcpserver import Image as MCPImage
from mcp.types import CallToolResult, TextContent
from PIL import Image, ImageChops, ImageDraw
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from typing_extensions import NotRequired, TypedDict

from image_coordinates import NativeInteger
from protected_edit import ActionableToolError, ExpectedJobError, load_png

MAX_VERTICES = 4096
PREVIEW_LIMIT = 768
Point = Annotated[tuple[NativeInteger, NativeInteger], Field(description="Native pixel center [x, y].")]
Opacity = Annotated[StrictInt, Field(ge=0, le=255, description="Use a JSON integer token, such as 128.")]


class Polygon(BaseModel):
    model_config = ConfigDict(extra="forbid")
    polygon: Annotated[list[Point], Field(min_length=3, max_length=MAX_VERTICES)]


class Stroke(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stroke: Annotated[list[Point], Field(min_length=2, max_length=MAX_VERTICES)]
    width_px: Annotated[StrictInt, Field(gt=0, description="Use a positive JSON integer token, such as 1.")]


class OpacityPolygon(Polygon):
    opacity: Opacity


class OpacityStroke(Stroke):
    opacity: Opacity


class MaskLegend(TypedDict):
    editable: Literal["cyan"]
    exclusions: Literal["magenta"]


class MaskResult(TypedDict):
    status: Literal["built"]
    source_path: str
    source_sha256: str
    source_dimensions: tuple[int, int]
    overlay_legend: MaskLegend
    mask_path: str
    mask_sha256: str
    exclusions_path: NotRequired[str]
    exclusions_sha256: NotRequired[str]
    opacity_path: NotRequired[str]
    opacity_sha256: NotRequired[str]
    overlay_path: str
    overlay_sha256: str
    evidence_path: str
    evidence_sha256: str


def orientation(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def intersects(a, b, c, d):
    for axis in (0, 1):
        if (max(a[axis], b[axis]) < min(c[axis], d[axis])
                or max(c[axis], d[axis]) < min(a[axis], b[axis])):
            return False
    return (orientation(a, b, c) * orientation(a, b, d) <= 0
            and orientation(c, d, a) * orientation(c, d, b) <= 0)


def validate_polygon(points, label):
    if len(set(points)) != len(points):
        raise ActionableToolError(f"{label} repeats a vertex. Supply each polygon vertex once.")
    edges = list(zip(points, points[1:] + points[:1]))
    if sum(x * v - y * u for (x, y), (u, v) in edges) == 0:
        raise ActionableToolError(f"{label} has zero area. Supply a simple polygon enclosing pixels.")
    for index, (a, b) in enumerate(edges):
        c = edges[(index + 1) % len(edges)][1]
        if (orientation(a, b, c) == 0
                and (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1]) < 0):
            raise ActionableToolError(f"{label} doubles back. Supply a simple polygon.")
        for other in range(index + 2, len(edges) - (index == 0)):
            if intersects(a, b, *edges[other]):
                raise ActionableToolError(f"{label} intersects itself. Supply a simple polygon.")


def paint_marks(size, marks, group):
    image = Image.new("L", size)
    draw = ImageDraw.Draw(image)
    width, height = size
    for index, mark in enumerate(marks):
        label = f"{group}[{index}]"
        polygon = isinstance(mark, Polygon)
        points = mark.polygon if polygon else mark.stroke
        if any(not (0 <= x < width and 0 <= y < height) for x, y in points):
            raise ActionableToolError(f"{label} has a point outside the {width} × {height} source.")
        value = getattr(mark, "opacity", 255)
        if polygon:
            vertices = points[:-1] if points[0] == points[-1] else points
            validate_polygon(vertices, label)
            draw.polygon(vertices, fill=value)
            continue

        stroke_width = mark.width_px
        # A disk this wide spans the entire canvas from any in-bounds point.
        if stroke_width >= 2 * (width + height) + 1:
            image.paste(value, (0, 0, width, height))
            continue
        if stroke_width == 1:
            draw.line(points, fill=value)
            continue
        for start, end in zip(points, points[1:]):
            draw.line(sorted((start, end)), fill=value, width=stroke_width)
        before = (stroke_width - 1) // 2
        after = stroke_width // 2
        for x, y in points:
            draw.ellipse((x - before, y - before, x + after, y + after), fill=value)
    return image


def save_job(root, images, evidence):
    job_name = f"character-mcp-mask-{uuid4().hex}"
    with TemporaryDirectory(prefix=".character-mcp-", dir=root) as temporary:
        staged = Path(temporary) / job_name
        staged.mkdir(mode=0o700)
        response = {}
        for role, image in images.items():
            filename = f"{role}.png"
            path = staged / filename
            image.save(path, format="PNG")
            digest = sha256(path.read_bytes()).hexdigest()
            evidence["artifacts"][role] = {"filename": filename, "sha256": digest}
            response[f"{role}_path"] = f"{job_name}/{filename}"
            response[f"{role}_sha256"] = digest
        report = (json.dumps(evidence, indent=2, sort_keys=True) + "\n").encode()
        (staged / "evidence.json").write_bytes(report)
        staged.rename(root / job_name)
    return {
        **response,
        "evidence_path": f"{job_name}/evidence.json",
        "evidence_sha256": sha256(report).hexdigest(),
    }


def register_mask_builder(mcp, root: Path):
    @mcp.tool()
    def build_edit_mask(
        source_path: str,
        editable: Annotated[list[Polygon | Stroke], Field(min_length=1, max_length=MAX_VERTICES)],
        exclusions: Annotated[list[Polygon | Stroke], Field(min_length=1, max_length=MAX_VERTICES)] | None = None,
        opacity_marks: Annotated[
            list[OpacityPolygon | OpacityStroke], Field(min_length=1, max_length=MAX_VERTICES)
        ] | None = None,
    ) -> Annotated[CallToolResult, MaskResult]:
        """Build a native PNG edit mask from integer pixel centers measured from the upper left.

        Supply polygons or round-ended strokes with width_px. Optional exclusions remove
        permission. Optional opacity marks start from zero and paint in order inside permission.
        Omit unused groups. All groups together can contain at most 4096 points.
        """
        groups = {"editable": editable, "exclusions": exclusions, "opacity_marks": opacity_marks}
        count = sum(
            len(mark.polygon if isinstance(mark, Polygon) else mark.stroke)
            for marks in groups.values() if marks is not None
            for mark in marks
        )
        if count > MAX_VERTICES:
            raise ActionableToolError(f"Use at most {MAX_VERTICES} points across all mark groups.")
        try:
            source, source_hash = load_png(root, source_path, {"RGB", "RGBA"})
        except ExpectedJobError as exc:
            raise ActionableToolError(str(exc)) from exc

        permission = paint_marks(source.size, editable, "editable")
        images = {"mask": permission}
        if exclusions is not None:
            excluded = paint_marks(source.size, exclusions, "exclusions")
            permission = ImageChops.subtract(permission, excluded)
            images.update(mask=permission, exclusions=excluded)
        if not permission.getbbox():
            raise ActionableToolError("Leave at least one editable pixel after subtracting exclusions.")
        if opacity_marks is not None:
            opacity = paint_marks(source.size, opacity_marks, "opacity_marks")
            images["opacity"] = ImageChops.multiply(opacity, permission)

        overlay = source.convert("RGBA")
        overlay.paste((0, 255, 255, 255), mask=permission.point(lambda value: value // 2))
        if exclusions is not None:
            overlay.paste((255, 0, 255, 255), mask=excluded.point(lambda value: value // 2))
        images["overlay"] = overlay
        preview = overlay.copy()
        preview.thumbnail((PREVIEW_LIMIT, PREVIEW_LIMIT))
        buffer = BytesIO()
        preview.save(buffer, format="PNG")
        preview_content = MCPImage(data=buffer.getvalue(), format="png").to_image_content()

        metadata = {
            "status": "built",
            "source_path": source_path,
            "source_sha256": source_hash,
            "source_dimensions": list(source.size),
            "overlay_legend": {"editable": "cyan", "exclusions": "magenta"},
        }
        evidence = {
            "version": 1,
            **metadata,
            "coordinate_convention": "Native integer pixel centers [x, y], origin at the upper left.",
            "geometry": {
                name: [mark.model_dump(mode="json") for mark in marks] if marks is not None else None
                for name, marks in groups.items()
            },
            "artifacts": {},
        }
        try:
            metadata.update(save_job(root, images, evidence))
        except OSError as exc:
            raise ActionableToolError("Check free space and write access to the configured edit root.") from exc
        return CallToolResult(
            content=[TextContent(type="text", text=json.dumps(metadata)), preview_content],
            structured_content=metadata,
        )
