"""Pinned native geometry measurements and deterministic multi-view cards."""

from hashlib import sha256
from itertools import combinations
from math import ceil, hypot
from typing import Annotated, Literal

from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, ToolAnnotations
from PIL import Image, ImageChops, ImageDraw, ImageOps, ImageStat
from pydantic import BaseModel, ConfigDict, Field

from artifact_io import canonical_json, plan_sha256, publish_packet
from file_inspection import inspection_result, png_bytes
from image_coordinates import NativeBox, NativeInteger, NativePair
from image_region_analysis import ImageRef
from native_overview import assemble_native_overview, verify_native_overview
from png_snapshot import decode_png, read_pinned_png
from protected_edit import ExpectedJobError, read_edit_mask
from qc_appearance import appearance, require_srgb
from qc_geometry import BINARY, boundary_distance, canny, contour, overlap, scanline_segments
from review_images import (
    HEADER_HEIGHT,
    PANEL_GAP,
    any_difference,
    bounded_box,
    differences,
    exact_checks,
    new_sheet,
    render_panel,
    sheet_scale,
    violations,
)

MAX_VIEWS = 8
MAX_INPUT_PIXELS = 32 * 1024 * 1024
MAX_METRIC_PIXELS = 8 * 1024 * 1024
MAX_EDGE = 4096
MAX_SCANLINE_SEGMENTS = 8192
MAX_PACKET_BYTES = 64 * 1024 * 1024
MAX_CARD_PIXELS = 8_000_000
MAX_CARD_LANDMARKS = 8
Byte = Annotated[NativeInteger, Field(ge=0, le=255)]
Label = Annotated[str, Field(pattern=r"^[ -~]+$", min_length=1, max_length=40)]
Threshold = Annotated[float, Field(gt=0, le=1443)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Landmark(Input):
    label: Label
    reference: NativePair
    candidate: NativePair


class Scanline(Input):
    axis: Literal["row", "column"]
    index: NativeInteger


class Background(Input):
    mask: ImageRef
    rgba: tuple[Byte, Byte, Byte, Byte]


class Canny(Input):
    sigma: Annotated[float, Field(ge=0, le=5)] = 1.0
    low: Threshold = 40
    high: Threshold = 100


class View(Input):
    label: Label
    reference: ImageRef
    candidate: ImageRef
    landmarks: Annotated[list[Landmark], Field(max_length=32)] = Field(default_factory=list)


class Comparison(View):
    reference_mask: ImageRef | None = None
    candidate_mask: ImageRef | None = None
    appearance_mask: ImageRef | None = None
    crop: NativeBox | None = None
    scanlines: Annotated[list[Scanline], Field(max_length=16)] = Field(default_factory=list)
    background: Background | None = None


class Card(Input):
    layout: Literal["regional", "eight_view"] = "regional"
    crop: NativeBox | None = None
    title: Label = "Geometry review"
    sheet_size: tuple[
        Annotated[NativeInteger, Field(ge=128, le=4096)], Annotated[NativeInteger, Field(ge=128, le=4096)]
    ] = (2048, 2048)
    sampling: Literal["nearest", "lanczos"] = "nearest"
    native_scale: bool = False
    mirror_duplicate_threshold: Annotated[float, Field(ge=0, le=255)] = 2.0


class Snapshots:
    def __init__(self, root):
        self.root = root
        self.images = {}
        self.pixels = 0

    def load(self, ref):
        key = (ref.path, ref.sha256)
        if key not in self.images:
            data = read_pinned_png(self.root, *key)
            with decode_png(data) as (image, header):
                self.pixels += image.width * image.height
                if max(image.size) > MAX_EDGE or self.pixels > MAX_INPUT_PIXELS:
                    raise ValueError("Use images within 4096 pixels per edge and 32 Mi decoded input pixels.")
                self.images[key] = image.copy(), header
        return self.images[key]

    def picture(self, ref):
        image, header = self.load(ref)
        if image.mode not in {"RGB", "RGBA"} or header["bit_depth"] != 8 or "transparency" in image.info:
            raise ValueError("Use 8-bit RGB or RGBA PNGs with opaque RGB or an explicit alpha channel.")
        return image, header

    def mask(self, ref, size):
        def load(path, modes):
            image, header = self.load(ref)
            if image.mode not in modes or header["bit_depth"] != 8 or "transparency" in image.info:
                raise ValueError(f"{path}: use an 8-bit grayscale PNG mask without a transparency key.")
            return image, ref.sha256

        return read_edit_mask(load, ref.path, size)[0]


def validate_views(views):
    if len({v.label for v in views}) != len(views):
        raise ValueError("Supply unique view labels.")


def pair(snapshots, view, crop):
    reference, reference_header = snapshots.picture(view.reference)
    candidate, candidate_header = snapshots.picture(view.candidate)
    if reference.size != candidate.size:
        raise ValueError(f"{view.label}: align both images on the same native canvas.")
    box = crop if crop is not None else (0, 0, *reference.size)
    bounded_box(reference, box)
    return reference, candidate, box, reference_header, candidate_header


def landmark_evidence(view, size, box):
    if len({entry.label for entry in view.landmarks}) != len(view.landmarks):
        raise ValueError(f"{view.label}: supply unique landmark labels.")
    evidence = []
    left, top, right, bottom = box
    for entry in view.landmarks:
        if any(not (0 <= x < size[0] and 0 <= y < size[1]) for x, y in (entry.reference, entry.candidate)):
            raise ValueError(f"{view.label}: keep landmarks within the native canvas.")
        rx, ry = entry.reference
        cx, cy = entry.candidate
        evidence.append({
            **entry.model_dump(), "delta_xy_px": [cx-rx, cy-ry], "distance_px": hypot(cx-rx, cy-ry),
            "reference_in_crop": left <= rx < right and top <= ry < bottom,
            "candidate_in_crop": left <= cx < right and top <= cy < bottom,
        })
    return evidence


def silhouette(snapshots, ref, image, alpha_threshold):
    if ref is not None:
        return snapshots.mask(ref, image.size)
    if image.mode != "RGBA":
        raise ValueError("Supply a pinned binary silhouette mask for each RGB picture.")
    return image.getchannel("A").point([0] * alpha_threshold + [255] * (256 - alpha_threshold))


def edge_overlay(reference, candidate):
    return Image.merge("RGBA", (reference, candidate, candidate, ImageChops.lighter(reference, candidate)))


def scanlines_for(view, box, reference, candidate, remaining):
    result = []
    left, top, right, bottom = box
    for line in view.scanlines:
        start, stop, offset = (top, bottom, left) if line.axis == "row" else (left, right, top)
        if not start <= line.index < stop:
            raise ValueError(f"{view.label}: scanline index must land within the measurement crop.")
        first = scanline_segments(reference, line.axis, line.index - start, offset)
        second = scanline_segments(candidate, line.axis, line.index - start, offset)
        remaining -= len(first) + len(second)
        if remaining < 0:
            raise ValueError("Use fewer scanlines or a tighter crop to stay within 8192 returned segments.")
        result.append({**line.model_dump(), "reference": first, "candidate": second})
    return result, remaining


def image_evidence(reference, candidate):
    rgb, alpha = differences(reference, candidate)
    delta = any_difference(rgb, alpha)
    visible = ImageChops.lighter(reference.getchannel("A"), candidate.getchannel("A")).point(BINARY)
    count = visible.histogram()[255]
    return {
        "exact_rgba": violations(delta),
        "visible_union_pixels": count,
        "visible_mean_max_channel_delta": ImageStat.Stat(delta, visible).mean[0] if count else None,
    }


def similarity(reference, candidate, threshold):
    if reference.size != candidate.size:
        return {"status": "unavailable", "reason": "canvas_size_mismatch"}
    mirror = ImageOps.mirror(reference)
    direct = image_evidence(reference, candidate)
    reflected = image_evidence(mirror, candidate)
    self_reflection = image_evidence(reference, mirror)
    direct_error, reflected_error = direct["visible_mean_max_channel_delta"], reflected["visible_mean_max_channel_delta"]
    asymmetry = self_reflection["visible_mean_max_channel_delta"]
    if direct_error is None or asymmetry is None:
        assessment = "insufficient_visible_evidence"
    elif direct_error <= threshold and reflected_error <= threshold:
        assessment = "ambiguous_direct_and_reflected"
    elif reflected_error <= threshold and asymmetry <= threshold:
        assessment = "ambiguous_reference_symmetry"
    elif reflected_error <= threshold:
        assessment = "consistent_with_horizontal_mirror"
    elif direct_error <= threshold:
        assessment = "consistent_with_duplicate"
    else:
        assessment = "no_match_at_threshold"
    return {
        "status": "measured", "assessment": assessment, "threshold": threshold,
        "direct": direct, "horizontal_reflection": reflected, "reference_self_reflection_mean_max_channel_delta": asymmetry,
        "uncertainty": "Pixel evidence on aligned canvases. Pose, view identity and provenance require review.",
    }


def publish(root, family, report, files):
    if sum(map(len, files.values())) > MAX_PACKET_BYTES:
        raise ValueError("Use smaller crops or fewer overlays to keep the QC packet within 64 MiB.")
    artifact_hashes = {name: sha256(data).hexdigest() for name, data in files.items()}
    packet_id = plan_sha256({"report": report, "artifacts": artifact_hashes})
    prefix = f"artifact-packets/{family}/{packet_id}"
    report["artifacts"] = {
        name: {"path": f"{prefix}/{name}", "sha256": digest} for name, digest in artifact_hashes.items()
    }
    encoded = canonical_json(report)
    publish_packet(root, family, packet_id, {**files, "evidence.json": encoded}, verify_published=True)
    return {**report, "evidence": {"path": f"{prefix}/evidence.json", "sha256": sha256(encoded).hexdigest()}}


def compare(root, views, *, alpha_threshold, edge_settings, measure_appearance, assume_srgb, overlays,
            save_maps=False):
    validate_views(views)
    if edge_settings is not None and edge_settings.low > edge_settings.high:
        raise ValueError("Set the Canny low threshold at or below high.")
    snapshots = Snapshots(root)
    files = {}
    report = {
        "schema_version": 1, "alpha_threshold": alpha_threshold,
        "canny": edge_settings.model_dump() if edge_settings else None,
        "measure_appearance": measure_appearance, "assume_srgb": assume_srgb, "views": [],
    }
    pixels = 0
    remaining_segments = MAX_SCANLINE_SEGMENTS
    for index, view in enumerate(views, 1):
        reference, candidate, box, first_header, second_header = pair(snapshots, view, view.crop)
        size = reference.size
        left, top, right, bottom = box
        pixels += (right - left) * (bottom - top)
        if view.background is not None:
            pixels += reference.width * reference.height
        if pixels > MAX_METRIC_PIXELS:
            raise ValueError("Use fewer views or smaller crops within the 8 Mi measured pixel budget.")
        mask_a = silhouette(snapshots, view.reference_mask, reference, alpha_threshold)
        mask_b = silhouette(snapshots, view.candidate_mask, candidate, alpha_threshold)
        a, b = mask_a.crop(box), mask_b.crop(box)
        first, second = reference.crop(box).convert("RGBA"), candidate.crop(box).convert("RGBA")
        # Include the one-pixel neighborhood so a crop does not create a false contour.
        halo_left, halo_top = max(0, left-1), max(0, top-1)
        halo = (halo_left, halo_top, min(size[0], right+1), min(size[1], bottom+1))
        interior = (left-halo_left, top-halo_top, right-halo_left, bottom-halo_top)
        ac, bc = (contour(mask.crop(halo)).crop(interior) for mask in (mask_a, mask_b))
        lines, remaining_segments = scanlines_for(view, box, a, b, remaining_segments)
        result = {
            "inputs": view.model_dump(), "canvas_size": size, "crop": box,
            "silhouette": overlap(a, b), "contour": overlap(ac, bc), "boundary": boundary_distance(ac, bc),
            "landmarks": landmark_evidence(view, size, box), "scanlines": lines,
        }
        report["views"].append(result)
        output = {"silhouette": (a, b), "contour": (ac, bc)}
        if edge_settings is not None:
            settings = edge_settings.model_dump()
            edges = tuple(
                canny(ImageChops.multiply(image.convert("L"), mask), **settings)
                for image, mask in ((first, a), (second, b))
            )
            result["canny"] = {**overlap(*edges), "boundary": boundary_distance(*edges)}
            output["canny"] = edges
        if view.appearance_mask is not None and not measure_appearance:
            raise ValueError("Enable measure_appearance when supplying an appearance mask.")
        if measure_appearance:
            require_srgb(first_header, assume_srgb)
            require_srgb(second_header, assume_srgb)
            both_opaque = ImageChops.darker(first.getchannel("A"), second.getchannel("A")).point([0]*255 + [255])
            selection = ImageChops.multiply(both_opaque, ImageChops.multiply(a, b))
            if view.appearance_mask:
                selection = ImageChops.multiply(selection, snapshots.mask(view.appearance_mask, size).crop(box))
            result["appearance"], heat = appearance(first, second, selection)
            if overlays and heat is not None:
                files[f"{index:02}-rgb-delta.png"] = png_bytes(heat)
        if view.background is not None:
            region = snapshots.mask(view.background.mask, size)
            rgb, alpha = differences(reference, candidate)
            result["background"], deviation = exact_checks(
                candidate, any_difference(rgb, alpha), alpha, None, None, None,
                (region, view.background.rgba), None, False,
            )
            if overlays:
                files[f"{index:02}-background-mismatch.png"] = png_bytes(deviation.point(BINARY))
        for name, (ref_map, cand_map) in output.items():
            if overlays:
                files[f"{index:02}-{name}.png"] = png_bytes(edge_overlay(ref_map, cand_map))
            if save_maps:
                files[f"{index:02}-reference-{name}.png"] = png_bytes(ref_map)
                files[f"{index:02}-candidate-{name}.png"] = png_bytes(cand_map)
    if overlays:
        report["overlay_legend"] = {
            "silhouette_contour_canny": {"red": "reference only", "cyan": "candidate only", "white": "overlap"},
            "rgb_delta": "Opacity encodes maximum absolute RGB channel error within the appearance selection.",
            "background_mismatch": "White denotes a failed native RGBA equality check across the full canvas.",
        }
    return publish(root, "geometry-comparison", report, files) if files else report


def card_cell(image, label, size, scale, sampling, side, box, landmarks):
    cell = new_sheet(size, {})
    draw = ImageDraw.Draw(cell)
    draw.text((4, 4), label, fill="white")
    panel = render_panel(image, scale, sampling)
    cell.alpha_composite(panel, (0, HEADER_HEIGHT))
    color = "#ff7777" if side == "reference" else "#66eeff"
    for number, item in enumerate(landmarks, 1):
        if not item[f"{side}_in_crop"]:
            continue
        x, y = item[side]
        x = min(panel.width - 1, int((x - box[0] + 0.5) * panel.width / image.width))
        y = HEADER_HEIGHT + min(panel.height - 1, int((y - box[1] + 0.5) * panel.height / image.height))
        draw.ellipse((x - 3, y - 3, x + 3, y + 3), outline=color, width=2)
        draw.text((x + 4, y - 5), str(number), fill=color, stroke_width=1, stroke_fill="black")
    return cell, (0, HEADER_HEIGHT, panel.width, HEADER_HEIGHT + panel.height)


def build_card(root, views, options):
    validate_views(views)
    if options.layout == "eight_view" and len(views) != MAX_VIEWS:
        raise ValueError("Supply exactly eight ordered views for the eight_view card.")
    snapshots = Snapshots(root)
    panels = []
    reports = []
    candidates = []
    inspection_pixels = 0
    for view in views:
        if len(view.landmarks) > MAX_CARD_LANDMARKS:
            raise ValueError("Supply at most eight landmark pins per card view.")
        reference, candidate, box, _, _ = pair(snapshots, view, options.crop)
        inspection_pixels += reference.width * reference.height
        if inspection_pixels > MAX_METRIC_PIXELS:
            raise ValueError("Use fewer or smaller native canvases within the 8 Mi card comparison pixel budget.")
        reference, candidate = reference.convert("RGBA"), candidate.convert("RGBA")
        landmarks = landmark_evidence(view, reference.size, box)
        reports.append({
            "label": view.label, "reference": view.reference.model_dump(), "candidate": view.candidate.model_dump(),
            "crop": box, "landmarks": landmarks,
            "orientation": similarity(reference, candidate, options.mirror_duplicate_threshold),
            "panels": [],
        })
        candidates.append(candidate)
        for side, image in (("reference", reference), ("candidate", candidate)):
            panels.append((side, image.crop(box)))
    columns = 4 if options.layout == "eight_view" else 2
    rows = len(panels) // columns
    heading = "Red: reference pins | Cyan: candidate pins | Matching numbers: corresponding landmarks"
    draw = ImageDraw.Draw(Image.new("L", (1, 1)))
    labels = [f"{view.label} / {side}" for view in views for side in ("reference", "candidate")]
    label_width = ceil(max(map(draw.textlength, labels))) + 8
    footer = HEADER_HEIGHT * 2
    gap = PANEL_GAP
    max_width, max_height = options.sheet_size
    if max_width < ceil(max(draw.textlength(heading), draw.textlength(options.title))) + 8:
        raise ValueError("Increase sheet width to fit the title and landmark legend.")
    scale = sheet_scale(
        [image for _, image in panels], columns, rows, label_width,
        {"sheet_size": (max_width, max_height - footer), "native_scale": options.native_scale},
    )
    panel_width = max(max(1, round(image.width * scale)) for _, image in panels)
    panel_height = max(max(1, round(image.height * scale)) for _, image in panels)
    cell_width = max(label_width, panel_width)
    cell_height = HEADER_HEIGHT + panel_height
    width = max(
        columns * (cell_width + gap) - gap, ceil(max(draw.textlength(heading), draw.textlength(options.title))) + 8,
    )
    height = rows * (cell_height + gap) - gap + footer
    if width > max_width or height > max_height or width * height > MAX_CARD_PIXELS:
        raise ValueError("Use a smaller crop or a sheet_size that fits the review card pixel limits.")
    sheet = new_sheet((width, height), {})
    draw = ImageDraw.Draw(sheet)
    draw.text((4, 4), options.title, fill="white")
    sampling = Image.Resampling.NEAREST if options.sampling == "nearest" else Image.Resampling.LANCZOS
    strips = []
    for row in range(rows):
        native = []
        for column in range(columns):
            index = row * columns + column
            side, panel = panels[index]
            entry = reports[index // 2]
            label = labels[index]
            cell, rect = card_cell(
                panel, label, (cell_width + gap, cell_height), scale, sampling,
                side, entry["crop"], entry["landmarks"],
            )
            x, y = column * (cell_width + gap), HEADER_HEIGHT + row * (cell_height + gap)
            a, b, c, d = rect
            entry["panels"].append({
                "side": side, "label": label, "source": entry[side], "sheet_box": [x+a, y+b, x+c, y+d],
                "rendered_scale_xy": [(c-a) / panel.width, (d-b) / panel.height],
            })
            data = png_bytes(cell)
            native.append(({"member_id": label, "review_copy_path": None, "sha256": sha256(data).hexdigest()}, data))
        strip = assemble_native_overview(native)
        verification = verify_native_overview(strip, native)
        with decode_png(strip) as (rendered, _):
            y = HEADER_HEIGHT + row * (cell_height + gap)
            sheet.paste(rendered.crop((0, 0, rendered.width-gap, rendered.height)), (0, y))
        strips.append(verification["panels"])
    draw.text((4, height - HEADER_HEIGHT + 4), heading, fill="white")
    cross_checks = [
        {"reference_view": views[a].label, "candidate_view": views[b].label,
         **similarity(candidates[a], candidates[b], options.mirror_duplicate_threshold)}
        for a, b in combinations(range(len(views)), 2)
    ]
    report = {
        "schema_version": 1, "presentation": options.model_dump(), "legend": heading, "views": reports,
        "common_scale": scale, "sheet_size": sheet.size, "verified_row_panels": strips,
        "candidate_pair_checks": cross_checks,
    }
    return publish(root, "geometry-review-card", report, {"card.png": png_bytes(sheet)})


def register_geometry_review(mcp, root):
    annotations = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True)

    @mcp.tool(annotations=annotations)
    def compare_native_views(
        views: Annotated[list[Comparison], Field(min_length=1, max_length=MAX_VIEWS)],
        alpha_threshold: Annotated[NativeInteger, Field(ge=1, le=255)] = 128,
        canny_settings: Canny | None = None,
        measure_appearance: bool = False,
        assume_srgb: bool = False,
        overlays: bool = False,
        save_maps: bool = False,
    ) -> CallToolResult:
        """Measure ordered pinned image pairs for native silhouette, boundary and appearance differences.

        Supply aligned job PNGs, optional native binary masks, crop, landmarks, scanlines and exact
        background expectation. Enable Canny, appearance, diagnostic overlays or pinned
        single-channel binary map exports as needed.
        """
        try:
            return inspection_result(compare(
                root, views, alpha_threshold=alpha_threshold, edge_settings=canny_settings,
                measure_appearance=measure_appearance, assume_srgb=assume_srgb, overlays=overlays, save_maps=save_maps,
            ))
        except (ValueError, ExpectedJobError, ToolError, OSError) as exc:
            return inspection_result({"code": "comparison_blocked", "message": str(exc)}, error=True)

    @mcp.tool(annotations=annotations)
    def build_review_card(
        views: Annotated[list[View], Field(min_length=1, max_length=MAX_VIEWS)],
        presentation: Card | None = None,
    ) -> CallToolResult:
        """Save a same-scale card for pinned reference and candidate views in caller order.

        Supply a common native crop and optional corresponding landmark pins. Set eight_view
        for exactly eight pairs. Review direct, mirrored and cross-candidate pixel evidence.
        """
        try:
            return inspection_result(build_card(root, views, presentation or Card()))
        except (ValueError, ExpectedJobError, ToolError, OSError) as exc:
            return inspection_result({"code": "review_card_blocked", "message": str(exc)}, error=True)
