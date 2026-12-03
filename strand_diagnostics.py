"""Opt-in native diagnostics for protected composites and donor preparation."""

from typing import Annotated

from PIL import Image, ImageChops, ImageFilter, ImageOps
from pydantic import BaseModel, ConfigDict, Field

from feature_coverage import pinned_region
from image_coordinates import NativePair
from pixel_digest import decoded_pixel_sha256
from protected_receipts import ReceiptPin

SelectedPixels = Annotated[list[NativePair], Field(max_length=32)]
MAX_SUGGESTED_PIXELS = 32
STRAND_INTENT_ROLES = ("deliberate_blend", "intentional_breaks")
STRAND_FINDINGS = (
    "incoming_zero_weight", "deliberate_partial_blend", "unclassified_partial_blend",
    "abrupt_termination", "one_pixel_gap", "suspected_background_contamination",
    "incoming_permission_additions", "outgoing_repair_needs_restoration",
)


class StrandInspection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    samples: SelectedPixels = Field(default_factory=list)
    deliberate_blend: ReceiptPin | None = None
    intentional_breaks: ReceiptPin | None = None


def validate_samples(samples, image, roi=None):
    if len(set(samples)) != len(samples):
        raise ValueError("Select distinct native sample coordinates.")
    for x, y in samples:
        if not (0 <= x < image.width and 0 <= y < image.height) or (
            roi is not None and not roi.getpixel((x, y))
        ):
            raise ValueError("Select sample coordinates inside the native canvas and inspection ROI.")


def first_pixels(mask, limit):
    bounds = mask.getbbox()
    if bounds is None:
        return []
    left, top, right, bottom = bounds
    points = []
    for y in range(top, bottom):
        row = mask.crop((left, y, right, y + 1)).tobytes()
        offset = row.find(b"\xff")
        while offset != -1:
            points.append((left + offset, y))
            if len(points) == limit:
                return points
            offset = row.find(b"\xff", offset + 1)
    return points


def continuity(incoming, visible, interior):
    """Use zero-padding for native 8-neighbor counts and opposite-pair gaps."""
    padded = ImageOps.expand(visible, border=1)
    count = Image.new("L", visible.size)
    bridge = Image.new("L", visible.size)
    for dx, dy in ((1, 0), (0, 1), (1, 1), (1, -1)):
        left, top = 1 + dx, 1 + dy
        forward = padded.crop((left, top, left + visible.width, top + visible.height))
        left, top = 1 - dx, 1 - dy
        backward = padded.crop((left, top, left + visible.width, top + visible.height))
        for neighbor in (forward, backward):
            count = ImageChops.add(count, neighbor.point([0] * 255 + [1]))
        bridge = ImageChops.lighter(bridge, ImageChops.darker(forward, backward))
    missing = ImageChops.subtract(incoming, visible)
    near_missing = missing.filter(ImageFilter.MaxFilter(3))
    tips = ImageChops.darker(visible, count.point([255, 255] + [0] * 254))
    tips = ImageChops.darker(tips, near_missing)
    gap = ImageChops.subtract(bridge, visible)
    return {"abrupt_termination": ImageChops.darker(interior, tips),
            "one_pixel_gap": ImageChops.darker(interior, gap)}


def matching_factor_pairs(factors):
    """Require identical decoded factor maps with evidence of two actual stages."""
    identities = {}
    pairs = []
    for name, image in factors.items():
        digest = decoded_pixel_sha256(image)
        pairs.extend((previous, name) for previous in identities.get(digest, ()))
        identities.setdefault(digest, []).append(name)
    return pairs


def repeated_at(point, factors, pairs):
    return [pair for pair in pairs if 0 < factors[pair[0]].getpixel(point) < 255]


def weight_records(samples, base, donor, result, regions, weight, factors, pairs, masks):
    alpha, opacity = factors.get("applied_alpha"), factors.get("opacity")
    records = []
    for point in samples:
        numerator = weight.getpixel(point)
        records.append({
            "point": point, "base": base.getpixel(point), "donor": donor.getpixel(point),
            "proposed": result.getpixel(point),
            "permission": regions["P"].getpixel(point),
            "hard_exclusion": regions["E"].getpixel(point),
            "effective_permission": regions["effective_permission"].getpixel(point),
            "stored_donor_alpha": donor.getpixel(point)[3] if donor.mode == "RGBA" else None,
            "applied_alpha": alpha.getpixel(point) if alpha is not None else None,
            "opacity": opacity.getpixel(point) if opacity is not None else None,
            "matte": None,
            "restored_old_only": bool(regions["restored_old_only"].getpixel(point))
            if "restored_old_only" in regions else False,
            "weight": {"numerator": numerator, "denominator": 65025},
            "findings": [name for name, mask in masks.items() if mask.getpixel(point)],
            "repeated_attenuation": repeated_at(point, factors, pairs) if numerator else [],
        })
    return records


def diagnose_strands(options, roi, intent, regions, independent_masks, weight, base, donor, result,
                     alpha, opacity):
    validate_samples(options.samples, base, roi)
    intersect, subtract = ImageChops.darker, ImageChops.subtract
    blank = Image.new("L", base.size)
    deliberate = intent.get("deliberate_blend", blank)
    breaks = intent.get("intentional_breaks", blank)
    incoming = regions["D"]
    visible = intersect(incoming, regions["W"])
    partial = subtract(visible, regions["full_weight"])
    verified = {
        "incoming_zero_weight": intersect(roi, subtract(incoming, visible)),
        "deliberate_partial_blend": intersect(roi, intersect(partial, deliberate)),
        "unclassified_partial_blend": intersect(roi, subtract(partial, deliberate)),
    }
    # Keep ROI edges and declared breaks out of topology warnings.
    padded = ImageOps.expand(roi, border=1)
    interior = padded.filter(ImageFilter.MinFilter(3)).crop((1, 1, roi.width + 1, roi.height + 1))
    interior = subtract(interior, breaks.filter(ImageFilter.MaxFilter(3)))
    heuristic = continuity(incoming, visible, interior)
    if "color_remnants" in independent_masks:
        heuristic["suspected_background_contamination"] = intersect(
            independent_masks["background_drift"], independent_masks["color_remnants"],
        )

    guarded = ImageChops.lighter(breaks, ImageChops.lighter(regions["E"], regions["K"]))
    repair = {
        "incoming_permission_additions": subtract(independent_masks["incoming_clipping"],
                                                  ImageChops.lighter(guarded, regions["P"])),
        "outgoing_repair_needs_restoration": intersect(
            independent_masks["unresolved_outgoing"], subtract(roi, ImageChops.lighter(guarded, regions["P"])),
        ),
    }
    masks = {**independent_masks, **verified, **heuristic, **repair}
    factors = {name: image for name, image in {"applied_alpha": alpha, "opacity": opacity}.items()
               if image is not None}
    pairs = matching_factor_pairs(factors) if options.samples else []
    return {
        "version": 1,
        "verified": {name: pinned_region(mask) for name, mask in verified.items()},
        "heuristic": {name: pinned_region(mask) for name, mask in heuristic.items()},
        "suggested_permission_additions": {
            name: {**pinned_region(mask), "points": first_pixels(mask, MAX_SUGGESTED_PIXELS)}
            for name, mask in repair.items()
        },
        "matching_applied_factors": [
            {"factors": pair, "pixel_sha256": decoded_pixel_sha256(factors[pair[0]])} for pair in pairs
        ],
        "samples": weight_records(options.samples, base, donor, result, regions, weight, factors, pairs, masks),
    }, masks
