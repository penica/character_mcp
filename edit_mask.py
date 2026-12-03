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
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from typing_extensions import NotRequired, TypedDict

from artifact_io import read_pinned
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


Geometry = Annotated[list[Polygon | Stroke], Field(max_length=MAX_VERTICES)]
OpacityMarks = Annotated[list[OpacityPolygon | OpacityStroke], Field(max_length=MAX_VERTICES)]
FeatherWidth = Annotated[StrictInt, Field(ge=0, le=32)]


class FeatherPolygon(Polygon):
    feather_px: FeatherWidth


class FeatherStroke(Stroke):
    feather_px: FeatherWidth


class Morphology(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation: Literal["dilate", "erode"]
    radius_px: Annotated[StrictInt, Field(ge=1, le=8)]


class Refinement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    add: Geometry | None = None
    subtract: Geometry | None = None
    morphology: Annotated[list[Morphology], Field(max_length=4)] | None = None
    feather_px: FeatherWidth | None = None
    feather_overrides: Annotated[
        list[FeatherPolygon | FeatherStroke], Field(max_length=MAX_VERTICES)
    ] | None = None


class DefinitionRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str
    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class MaskRecipe(Refinement):
    editable: Geometry | None = None
    exclusions: Geometry | None = None
    opacity_marks: OpacityMarks | None = None


class PinnedEvidence(TypedDict):
    path: str
    sha256: str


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
    definition_ref: NotRequired[PinnedEvidence]
    difference_path: NotRequired[str]
    difference_sha256: NotRequired[str]
    difference_legend: NotRequired[dict[str, str]]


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


def paint_marks(size, marks, group, *, initial=None, value_field="opacity"):
    image = Image.new("L", size) if initial is None else initial
    draw = ImageDraw.Draw(image)
    width, height = size
    for index, mark in enumerate(marks):
        label = f"{group}[{index}]"
        polygon = isinstance(mark, Polygon)
        points = mark.polygon if polygon else mark.stroke
        if any(not (0 <= x < width and 0 <= y < height) for x, y in points):
            raise ActionableToolError(f"{label} has a point outside the {width} × {height} source.")
        value = getattr(mark, value_field, 255)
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


def erode(image, radius):
    padded = ImageOps.expand(image, border=radius, fill=0)
    filtered = padded
    for _ in range(radius):
        filtered = filtered.filter(ImageFilter.MinFilter(3))
    return filtered.crop((radius, radius, image.width + radius, image.height + radius))


def feather_opacity(permission, recipe):
    widths = paint_marks(
        permission.size, recipe.feather_overrides or [], "feather_overrides",
        initial=Image.new("L", permission.size, recipe.feather_px or 0),
        value_field="feather_px",
    )
    opacity = permission.copy()
    interior = permission
    for distance in range(1, widths.getextrema()[1]):
        inner = erode(interior, 1)
        ring = ImageChops.subtract(interior, inner)
        if not ring.getbbox():
            break
        weights = widths.point(lambda width: min(255, 255 * distance // max(1, width)))
        opacity.paste(weights, mask=ring)
        interior = inner
    return opacity


def render_masks(size, recipe):
    permission = paint_marks(size, recipe.editable or [], "editable")
    for group, operation in (("add", ImageChops.lighter), ("subtract", ImageChops.subtract)):
        marks = getattr(recipe, group)
        if marks:
            permission = operation(permission, paint_marks(size, marks, group))
    for step in recipe.morphology or []:
        if step.operation == "erode":
            permission = erode(permission, step.radius_px)
        else:
            for _ in range(step.radius_px):
                permission = permission.filter(ImageFilter.MaxFilter(3))
    images = {}
    if recipe.exclusions:
        excluded = paint_marks(size, recipe.exclusions, "exclusions")
        permission = ImageChops.subtract(permission, excluded)
        images["exclusions"] = excluded
    if not permission.getbbox():
        raise ActionableToolError("Leave at least one editable pixel after geometry and exclusions.")
    images["mask"] = permission

    if recipe.feather_px or recipe.feather_overrides or recipe.opacity_marks:
        opacity = None
        if recipe.feather_px or recipe.feather_overrides:
            opacity = feather_opacity(permission, recipe)
        if recipe.opacity_marks:
            opacity = paint_marks(size, recipe.opacity_marks, "opacity_marks", initial=opacity)
        images["opacity"] = ImageChops.multiply(opacity, permission)
    return images


def load_prior(root, ref, source_hash, size):
    try:
        evidence = json.loads(read_pinned(root, ref.path, ref.sha256, limit=2 * 1024 * 1024))
        if evidence["version"] not in (1, 2) or evidence["status"] != "built":
            raise ValueError("Use version 1 or 2 build_edit_mask evidence.")
        if evidence["source_sha256"] != source_hash or evidence["source_dimensions"] != list(size):
            raise ValueError("Use the prior definition with the same source PNG bytes and dimensions.")
        recipe = MaskRecipe.model_validate(evidence["geometry"])
        parent = Path(ref.path).parent
        images = {}
        for role in ("mask", "exclusions", "opacity"):
            if role != "mask" and role not in evidence["artifacts"]:
                continue
            artifact = evidence["artifacts"][role]
            filename = f"{role}.png"
            if artifact["filename"] != filename:
                raise ValueError(f"Restore the original {filename} beside the definition.")
            raw = read_pinned(root, (parent / filename).as_posix(), artifact["sha256"])
            with Image.open(BytesIO(raw), formats=["PNG"]) as image:
                if (image.mode != "L" or image.size != size or raw[24:25] != b"\x08"
                        or getattr(image, "n_frames", 1) != 1 or "transparency" in image.info):
                    raise ValueError(f"Restore the native L-mode {filename}.")
                images[role] = image.copy()
            if role != "opacity" and any(images[role].histogram()[1:255]):
                raise ValueError(f"Restore the original binary {filename}.")
        return recipe, images
    except (ValueError, KeyError, TypeError, OSError, Image.DecompressionBombError) as exc:
        raise ActionableToolError(f"Check the pinned prior mask definition and its artifacts. {exc}") from exc


DIFFERENCE_COLORS = {
    "permission_added": "green",
    "permission_removed": "red",
    "opacity_changed": "yellow",
    "exclusions_changed": "magenta",
}


def difference_overlay(source, prior, current):
    old_mask, mask = prior["mask"], current["mask"]
    added = ImageChops.subtract(mask, old_mask)
    removed = ImageChops.subtract(old_mask, mask)
    common = ImageChops.multiply(old_mask, mask)
    opacity = ImageChops.difference(prior.get("opacity", old_mask), current.get("opacity", mask))
    opacity = ImageChops.multiply(opacity, common).point(lambda value: 255 if value else 0)
    empty = Image.new("L", source.size)
    exclusions = ImageChops.difference(prior.get("exclusions", empty), current.get("exclusions", empty))
    overlay = source.convert("RGBA")
    regions = dict(zip(DIFFERENCE_COLORS, (added, removed, opacity, exclusions)))
    for role, region in reversed(regions.items()):
        overlay.paste(DIFFERENCE_COLORS[role], mask=region)
    return overlay, {role: region.histogram()[255] for role, region in regions.items()}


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
            raw = path.read_bytes()
            with Image.open(BytesIO(raw), formats=["PNG"]) as reopened:
                if (reopened.mode != image.mode or reopened.size != image.size
                        or reopened.tobytes() != image.tobytes()):
                    raise ActionableToolError(f"Saved {role} did not match the rendered pixels. Retry the build.")
            digest = sha256(raw).hexdigest()
            evidence["artifacts"][role] = {"filename": filename, "sha256": digest}
            response[f"{role}_path"] = f"{job_name}/{filename}"
            response[f"{role}_sha256"] = digest
        report = (json.dumps(evidence, indent=2, sort_keys=True) + "\n").encode()
        report_path = staged / "evidence.json"
        report_path.write_bytes(report)
        if report_path.read_bytes() != report:
            raise ActionableToolError("Saved evidence did not match the definition. Retry the build.")
        staged.rename(root / job_name)
    return {
        **response,
        "evidence_path": f"{job_name}/evidence.json",
        "evidence_sha256": sha256(report).hexdigest(),
    }


def png_content(image):
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return MCPImage(data=buffer.getvalue(), format="png").to_image_content()


def register_mask_builder(mcp, root: Path):
    @mcp.tool()
    def build_edit_mask(
        source_path: str,
        editable: Geometry | None = None,
        exclusions: Geometry | None = None,
        opacity_marks: OpacityMarks | None = None,
        prior_definition: DefinitionRef | None = None,
        refinement: Refinement | None = None,
    ) -> Annotated[CallToolResult, MaskResult]:
        """Build a native binary edit mask and optional separate opacity from integer pixel centers.

        Supply editable geometry or a pinned prior evidence definition. On revision, supplied
        groups replace inherited groups and empty groups clear them. Apply add then subtract,
        morphology, hard exclusions, inward feather widths, and explicit opacity in that order.
        All effective mark groups together can contain at most 4096 points.
        """
        replacements = {
            name: value for name, value in {
                "editable": editable, "exclusions": exclusions, "opacity_marks": opacity_marks,
            }.items() if value is not None
        }
        refined = prior_definition is not None or refinement is not None
        if prior_definition is None:
            if editable is None and (refinement is None or not refinement.add):
                raise ActionableToolError("Supply editable marks, refinement.add, or a pinned prior definition.")
            if any(not marks for marks in replacements.values()):
                raise ActionableToolError("Supply nonempty mark groups for a new mask, or omit unused groups.")
        try:
            source, source_hash = load_png(root, source_path, {"RGB", "RGBA"})
        except ExpectedJobError as exc:
            raise ActionableToolError(str(exc)) from exc

        recipe = MaskRecipe()
        prior_images = None
        if prior_definition is not None:
            recipe, prior_images = load_prior(root, prior_definition, source_hash, source.size)
        if refinement is not None:
            updates = {
                name: getattr(refinement, name) for name in refinement.model_fields_set
                if getattr(refinement, name) is not None
            }
            for name in ("add", "subtract"):
                if updates.get(name):
                    updates[name] = (getattr(recipe, name) or []) + updates[name]
            replacements.update(updates)
        recipe = recipe.model_copy(update=replacements)
        count = sum(
            len(mark.polygon if isinstance(mark, Polygon) else mark.stroke)
            for name in ("editable", "exclusions", "opacity_marks", "add", "subtract", "feather_overrides")
            for mark in getattr(recipe, name) or []
        )
        if count > MAX_VERTICES:
            raise ActionableToolError(f"Use at most {MAX_VERTICES} points across all mark groups.")

        images = render_masks(source.size, recipe)
        permission = images["mask"]
        overlay = source.convert("RGBA")
        overlay.paste((0, 255, 255, 255), mask=permission.point(lambda value: value // 2))
        if "exclusions" in images:
            overlay.paste((255, 0, 255, 255), mask=images["exclusions"].point(lambda value: value // 2))
        images["overlay"] = overlay
        preview = overlay.copy()
        preview.thumbnail((PREVIEW_LIMIT, PREVIEW_LIMIT))
        image_content = [png_content(preview)]

        metadata = {
            "status": "built",
            "source_path": source_path,
            "source_sha256": source_hash,
            "source_dimensions": list(source.size),
            "overlay_legend": {"editable": "cyan", "exclusions": "magenta"},
        }
        geometry = recipe.model_dump(mode="json")
        if not refined:
            geometry = {name: geometry[name] for name in ("editable", "exclusions", "opacity_marks")}
        evidence = {
            "version": 2 if refined else 1,
            **metadata,
            "coordinate_convention": "Native integer pixel centers [x, y], origin at the upper left.",
            "geometry": geometry,
            "artifacts": {},
        }
        if prior_images is not None:
            images["difference"], counts = difference_overlay(source, prior_images, images)
            if max(source.size) <= PREVIEW_LIMIT:
                image_content.append(png_content(images["difference"]))
            metadata["difference_legend"] = DIFFERENCE_COLORS
            evidence.update(
                prior_definition=prior_definition.model_dump(),
                difference_legend=DIFFERENCE_COLORS,
                difference_counts=counts,
            )
        if refined:
            evidence["verification"] = {"saved_png_pixels_match": True, "opacity_outside_permission": 0}
            opacity = images.get("opacity")
            if opacity is not None and ImageChops.multiply(opacity, ImageChops.invert(permission)).getbbox():
                raise ActionableToolError("Generated opacity extends outside effective permission. Retry the build.")
        try:
            metadata.update(save_job(root, images, evidence))
        except OSError as exc:
            raise ActionableToolError("Check free space and write access to the configured edit root.") from exc
        if refined:
            metadata["definition_ref"] = {"path": metadata["evidence_path"], "sha256": metadata["evidence_sha256"]}
        return CallToolResult(
            content=[TextContent(type="text", text=json.dumps(metadata)), *image_content],
            structured_content=metadata,
        )
