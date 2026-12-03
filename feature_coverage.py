"""Measure native feature geometry independently of compositing and pixel changes."""

from typing import Literal

from PIL import Image, ImageChops
from typing_extensions import TypedDict

CoverageCondition = Literal[
    "incoming_outside_effective_permission",
    "incoming_over_exclusions",
    "outgoing_outside_permission",
    "outgoing_blocked_by_exclusions",
    "absent_effective_replacement",
    "partial_effective_replacement",
    "old_only",
    "unresolved_old_only",
    "preservation_intersects_edit",
    "preservation_changed",
]

# Paint in this order, with later colors taking priority at overlapping pixels.
COVERAGE_COLORS = {
    "absent_effective_replacement": "#ffff00",
    "old_only": "#ff6688",
    "partial_effective_replacement": "#00d8ff",
    "unresolved_old_only": "#e84778",
    "restored_old_only": "#33bbaa",
    "incoming_outside_effective_permission": "#ffa500",
    "incoming_over_exclusions": "#ff00ff",
    "outgoing_outside_permission": "#ff3030",
    "outgoing_blocked_by_exclusions": "#bf55ff",
    "preservation_intersects_edit": "#50e050",
    "preservation_changed": "#ffffff",
}


class CoverageRegion(TypedDict):
    pixels: int
    bbox: tuple[int, int, int, int] | None


class FeatureCoverage(TypedDict):
    version: Literal[1]
    regions: dict[str, CoverageRegion]
    warnings: list[CoverageCondition]
    required_clear: list[CoverageCondition]
    failures: list[CoverageCondition]


def region_summary(mask):
    return {"pixels": mask.histogram()[255], "bbox": mask.getbbox()}


def measure_coverage(source, donor_feature, permission, exclusions, editable, preservation,
                     alpha, opacity, base, result, required_clear, restoration=None):
    intersect = ImageChops.darker
    subtract = ImageChops.subtract
    outgoing = subtract(source, preservation)

    nonzero_weight = editable
    full_weight = editable
    # The compositor multiplies these factors without quantizing their product.
    for factor in (alpha, opacity):
        if factor is not None:
            nonzero_weight = intersect(nonzero_weight, factor.point(lambda v: 255 if v else 0))
            full_weight = intersect(full_weight, factor.point(lambda v: 255 if v == 255 else 0))

    changed = Image.new("L", base.size)
    for channel in ImageChops.difference(base, result).split():
        changed = ImageChops.lighter(changed, channel)
    changed = changed.point(lambda v: 255 if v else 0)

    old_only = subtract(outgoing, donor_feature)
    replacement = intersect(intersect(outgoing, donor_feature), nonzero_weight)
    if restoration is not None:
        restored = intersect(intersect(old_only, restoration), full_weight)
        replacement = ImageChops.lighter(replacement, restored)
    diagnostics = {
        "incoming_outside_effective_permission": subtract(donor_feature, editable),
        "incoming_over_exclusions": intersect(donor_feature, exclusions),
        "outgoing_outside_permission": subtract(outgoing, permission),
        "outgoing_blocked_by_exclusions": intersect(intersect(outgoing, permission), exclusions),
        "absent_effective_replacement": subtract(outgoing, replacement),
        "partial_effective_replacement": subtract(replacement, full_weight),
        "old_only": old_only,
        "preservation_intersects_edit": intersect(preservation, nonzero_weight),
        "preservation_changed": intersect(preservation, changed),
    }
    if restoration is not None:
        diagnostics["unresolved_old_only"] = subtract(old_only, restored)
    regions = {
        "S": source, "D": donor_feature, "P": permission, "E": exclusions,
        "W": nonzero_weight, "K": preservation, "effective_permission": editable,
        "full_weight": full_weight, "changed": changed, **diagnostics,
    }
    if restoration is not None:
        regions["restored_old_only"] = restored
    summaries = {name: region_summary(mask) for name, mask in regions.items()}
    warnings = [name for name in diagnostics if summaries[name]["pixels"]
                and (name != "old_only" or restoration is None)]
    report = {
        "version": 1, "regions": summaries, "warnings": warnings, "required_clear": required_clear,
        "failures": [name for name in required_clear if summaries[name]["pixels"]],
    }
    return report, regions


def coverage_overlay(base, regions):
    overlay = base.convert("RGBA")
    for name, color in COVERAGE_COLORS.items():
        if name in regions:
            overlay.paste(color, mask=regions[name])
    return overlay
