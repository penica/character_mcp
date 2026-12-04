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
from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator
from typing_extensions import NotRequired, TypeAliasType, TypedDict

from artifact_io import read_pinned
from edit_mask_geometry import MAX_COMPACT_WORK, apply_gradient, charge_work, render_curve
from image_coordinates import NativePair, coordinate_schema
from protected_edit import ActionableToolError, ExpectedJobError, load_png

MAX_VERTICES = 4096
PREVIEW_LIMIT = 768
Point = TypeAliasType(
    "Point",
    Annotated[NativePair, coordinate_schema("integer", 2, "Native pixel center [x, y], exactly two integers.")],
)
PolygonPoints = TypeAliasType(
    "PolygonPoints", Annotated[list[Point], Field(min_length=3, max_length=MAX_VERTICES)],
)
StrokePoints = TypeAliasType(
    "StrokePoints", Annotated[list[Point], Field(min_length=2, max_length=MAX_VERTICES)],
)
Opacity = Annotated[StrictInt, Field(ge=0, le=255, description="Use a JSON integer token, such as 128.")]


class Polygon(BaseModel):
    model_config = ConfigDict(extra="forbid")
    polygon: PolygonPoints


class Stroke(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stroke: StrokePoints
    width_px: Annotated[StrictInt, Field(gt=0, description="Use a positive JSON integer token, such as 1.")]


class OpacityPolygon(Polygon):
    opacity: Opacity


class OpacityStroke(Stroke):
    opacity: Opacity


Geometry = TypeAliasType("Geometry", Annotated[list[Polygon | Stroke], Field(max_length=MAX_VERTICES)])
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


MAX_FEATURES = 64
MAX_IMPORT_BYTES = 32 * 1024 * 1024
FeatureID = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")]


class CurveKnot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    point: Point
    width_px: Annotated[StrictInt, Field(ge=1, le=256)]


class QuadraticSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    control: Point
    end: CurveKnot


class CurvedStroke(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: CurveKnot
    segments: Annotated[list[QuadraticSegment], Field(min_length=1, max_length=32)]


class ImportedMask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mask_ref: DefinitionRef


class GradientStop(BaseModel):
    model_config = ConfigDict(extra="forbid")
    position: Annotated[StrictInt, Field(ge=0, le=1000, description="Position in thousandths of the axis.")]
    opacity: Opacity


class DirectionalGradient(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: Point
    end: Point
    stops: Annotated[list[GradientStop], Field(min_length=2, max_length=16)]

    @model_validator(mode="after")
    def check_axis_and_stops(self):
        if self.start == self.end:
            raise ValueError("Gradient start and end must differ.")
        positions = [stop.position for stop in self.stops]
        if positions[0] != 0 or positions[-1] != 1000 or any(a >= b for a, b in zip(positions, positions[1:])):
            raise ValueError("Use strictly increasing gradient positions from 0 to 1000.")
        return self


CompactShape = TypeAliasType("CompactShape", Polygon | Stroke | CurvedStroke | ImportedMask)


class CompactFeatureStyle(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["editable", "exclusion"]
    shape: CompactShape
    feather_px: FeatherWidth = 0
    gradient: DirectionalGradient | None = None

    @model_validator(mode="after")
    def check_exclusion(self):
        if self.role == "exclusion" and (self.feather_px or self.gradient is not None):
            raise ValueError("Exclusion features must be binary. Omit feather and gradient.")
        return self


class CompactFeature(CompactFeatureStyle):
    id: FeatureID


class CompactRecipe(BaseModel):
    model_config = ConfigDict(extra="forbid")
    features: Annotated[list[CompactFeature], Field(min_length=1, max_length=MAX_FEATURES)]

    @model_validator(mode="after")
    def check_features(self):
        if len({feature.id for feature in self.features}) != len(self.features):
            raise ValueError("Give each compact feature a unique ID.")
        if not any(feature.role == "editable" for feature in self.features):
            raise ValueError("Supply at least one editable feature.")
        return self


class CompactRevision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: FeatureID
    replacement: CompactFeatureStyle | None


CompactRevisions = Annotated[list[CompactRevision], Field(min_length=1, max_length=MAX_FEATURES)]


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
    recipe_version: NotRequired[Literal[3]]
    mark_counts: NotRequired[dict[str, int]]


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


def compact_mark_counts(recipe):
    counts = dict(features=len(recipe.features), points=0, gradient_stops=0, imports=0)
    for feature in recipe.features:
        shape = feature.shape
        if isinstance(shape, Polygon):
            counts["points"] += len(shape.polygon)
        elif isinstance(shape, Stroke):
            counts["points"] += len(shape.stroke)
        elif isinstance(shape, CurvedStroke):
            counts["points"] += 1 + 2 * len(shape.segments)
        else:
            counts["imports"] += 1
        if feature.gradient is not None:
            counts["points"] += 2
            counts["gradient_stops"] += len(feature.gradient.stops)
    return counts


def revise_compact(recipe, revisions):
    replacements = {revision.id: revision.replacement for revision in revisions}
    unknown = replacements.keys() - {feature.id for feature in recipe.features}
    if unknown or len(replacements) != len(revisions):
        raise ActionableToolError(
            f"Target each existing compact feature ID at most once. Unknown IDs: {', '.join(sorted(unknown)) or 'none'}."
        )
    features = []
    for feature in recipe.features:
        if feature.id not in replacements:
            features.append(feature)
        elif replacements[feature.id] is not None:
            features.append(CompactFeature(id=feature.id, **replacements[feature.id].model_dump()))
    try:
        return CompactRecipe(features=features)
    except ValueError as exc:
        raise ActionableToolError(str(exc)) from exc


def load_native_l(raw, size, label, *, binary):
    with Image.open(BytesIO(raw), formats=["PNG"]) as image:
        if (image.mode != "L" or image.size != size or raw[24:25] != b"\x08"
                or getattr(image, "n_frames", 1) != 1 or "transparency" in image.info):
            raise ValueError(f"Supply a native single-frame 8-bit L PNG for {label}.")
        pixels = image.copy()
    if binary and any(pixels.histogram()[1:255]):
        raise ValueError(f"Supply a binary PNG with only values 0 and 255 for {label}.")
    return pixels


def compact_support(root, size, feature, work, import_bytes):
    shape = feature.shape
    label = f"feature {feature.id!r}"
    points = []
    if feature.gradient is not None:
        points.extend((feature.gradient.start, feature.gradient.end))
    if isinstance(shape, CurvedStroke):
        points.append(shape.start.point)
        for segment in shape.segments:
            points.extend((segment.control, segment.end.point))
    if any(not (0 <= x < size[0] and 0 <= y < size[1]) for x, y in points):
        raise ValueError(f"{label} has an axis or curve point outside the source.")
    if isinstance(shape, CurvedStroke):
        return render_curve(size, shape, work, label)

    charge_work(work, size, label)
    if isinstance(shape, ImportedMask):
        ref = shape.mask_ref
        raw = read_pinned(root, ref.path, ref.sha256, limit=import_bytes[0])
        import_bytes[0] -= len(raw)
        mask = load_native_l(raw, size, f"{label} ({ref.path})", binary=True)
    else:
        mask = paint_marks(size, [shape], label)
    box = mask.getbbox()
    return (box, mask.crop(box)) if box else (None, None)


def render_compact(root, size, recipe):
    work = [MAX_COMPACT_WORK]
    import_bytes = [MAX_IMPORT_BYTES]
    mask = Image.new("L", size)
    excluded = Image.new("L", size)
    opacity = Image.new("L", size)
    has_exclusions = any(feature.role == "exclusion" for feature in recipe.features)
    has_opacity = any(feature.feather_px or feature.gradient is not None for feature in recipe.features)
    for role in ("exclusion", "editable"):
        for feature in recipe.features:
            if feature.role != role:
                continue
            try:
                box, support = compact_support(root, size, feature, work, import_bytes)
            except (ValueError, OSError, Image.DecompressionBombError) as exc:
                raise ActionableToolError(f"Check compact feature {feature.id!r} and its pinned inputs. {exc}") from exc
            if box is None:
                continue
            if role == "exclusion":
                excluded.paste(255, box, support)
                continue
            support = ImageChops.subtract(support, excluded.crop(box))
            mask.paste(255, box, support)
            if has_opacity:
                weights = support
                if feature.feather_px > 1:
                    weights = feather_opacity(support, MaskRecipe(feather_px=feature.feather_px))
                if feature.gradient is not None:
                    apply_gradient(weights, box[:2], feature.gradient)
                opacity.paste(ImageChops.lighter(opacity.crop(box), weights), box)
    if not mask.getbbox():
        raise ActionableToolError("Leave at least one editable pixel after compact feature exclusions.")
    images = {"mask": mask}
    if has_exclusions:
        images["exclusions"] = excluded
    if has_opacity:
        images["opacity"] = opacity
    return images


def load_prior(root, ref, source_hash, size, *, compact=False):
    try:
        evidence = json.loads(read_pinned(root, ref.path, ref.sha256, limit=2 * 1024 * 1024))
        versions = (3,) if compact else (1, 2)
        if evidence["version"] not in versions or evidence["status"] != "built":
            expected = "version 3" if compact else "version 1 or 2"
            raise ValueError(f"Use {expected} build_edit_mask evidence.")
        if evidence["source_sha256"] != source_hash or evidence["source_dimensions"] != list(size):
            raise ValueError("Use the prior definition with the same source PNG bytes and dimensions.")
        model = CompactRecipe if compact else MaskRecipe
        recipe = model.model_validate(evidence["geometry"])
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


def update_legacy_recipe(recipe, replacements, refinement):
    if refinement is not None:
        updates = {
            name: getattr(refinement, name) for name in refinement.model_fields_set
            if getattr(refinement, name) is not None
        }
        for name in ("add", "subtract"):
            if updates.get(name):
                updates[name] = (getattr(recipe, name) or []) + updates[name]
        replacements.update(updates)
    return recipe.model_copy(update=replacements)


def register_mask_builder(mcp, root: Path):
    @mcp.tool()
    def build_edit_mask(
        source_path: str,
        editable: Geometry | None = None,
        exclusions: Geometry | None = None,
        opacity_marks: OpacityMarks | None = None,
        prior_definition: DefinitionRef | None = None,
        refinement: Refinement | None = None,
        recipe_version: Literal[3] | None = None,
        compact_recipe: CompactRecipe | None = None,
        compact_revisions: CompactRevisions | None = None,
    ) -> Annotated[CallToolResult, MaskResult]:
        """Build a native binary permission mask for protected_edit from integer pixel centers.

        Use the separate optional opacity map for blend weight within permission.

        Supply editable geometry or a pinned prior evidence definition. On revision, supplied
        groups replace inherited groups and empty groups clear them. Apply add then subtract,
        morphology, hard exclusions, inward feather widths, and explicit opacity in that order.
        All effective mark groups together can contain at most 4096 points.
        Set recipe_version to 3 for compact_recipe or to replay a pinned v3 definition.
        Use compact_revisions to replace a feature by ID or remove it with a null replacement.
        Version 3 combines editable binary shapes by union and removes all hard exclusions.
        Per-feature inward feather and directional gradient multiply, then overlap takes the maximum.
        """
        compact = recipe_version == 3
        if compact:
            if any(value is not None for value in (editable, exclusions, opacity_marks, refinement)):
                raise ActionableToolError("Use only compact features with recipe_version 3.")
            if prior_definition is None:
                if compact_recipe is None or compact_revisions is not None:
                    raise ActionableToolError("Supply compact_recipe for a fresh version 3 build.")
            elif compact_recipe is not None:
                raise ActionableToolError("Use compact_revisions to replace or remove named prior features.")
        elif compact_recipe is not None or compact_revisions is not None:
            raise ActionableToolError("Set recipe_version to 3 to use compact features.")

        refined = compact or prior_definition is not None or refinement is not None
        replacements = {
            name: value for name, value in {
                "editable": editable, "exclusions": exclusions, "opacity_marks": opacity_marks,
            }.items() if value is not None
        }
        if not compact and prior_definition is None:
            if editable is None and (refinement is None or not refinement.add):
                raise ActionableToolError("Supply editable marks, refinement.add, or a pinned prior definition.")
            if any(not marks for marks in replacements.values()):
                raise ActionableToolError("Supply nonempty mark groups for a new mask, or omit unused groups.")
        try:
            source, source_hash = load_png(root, source_path, {"RGB", "RGBA"})
        except ExpectedJobError as exc:
            raise ActionableToolError(str(exc)) from exc

        recipe = compact_recipe if compact else MaskRecipe()
        prior_images = None
        if prior_definition is not None:
            recipe, prior_images = load_prior(root, prior_definition, source_hash, source.size, compact=compact)
        if compact:
            if compact_revisions is not None:
                recipe = revise_compact(recipe, compact_revisions)
            mark_counts = compact_mark_counts(recipe)
            count = mark_counts["points"]
        else:
            recipe = update_legacy_recipe(recipe, replacements, refinement)
            count = sum(
                len(mark.polygon if isinstance(mark, Polygon) else mark.stroke)
                for name in ("editable", "exclusions", "opacity_marks", "add", "subtract", "feather_overrides")
                for mark in getattr(recipe, name) or []
            )
        if count > MAX_VERTICES:
            raise ActionableToolError(f"Use at most {MAX_VERTICES} points across all mark groups.")

        images = render_compact(root, source.size, recipe) if compact else render_masks(source.size, recipe)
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
        if compact:
            metadata.update(recipe_version=3, mark_counts=mark_counts)
        geometry = recipe.model_dump(mode="json")
        if not refined:
            geometry = {name: geometry[name] for name in ("editable", "exclusions", "opacity_marks")}
        evidence = {
            "version": 3 if compact else 2 if refined else 1,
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
