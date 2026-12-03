"""A native synthetic r02 edit with a hand-authored RGBA oracle."""

from hashlib import sha256
from io import BytesIO
from struct import pack

from PIL import Image, PngImagePlugin

from validation_fixture import _json, _release, _write

SIZE = (20, 16)
BACKGROUND = (20, 40, 60, 255)
OUTGOING = (60, 100, 140, 255)
INCOMING = (220, 180, 100, 255)
NECK = (170, 125, 95, 193)
CLOTHING = (91, 62, 112, 255)


def rectangle(left, top, right, bottom):
    return {(x, y) for y in range(top, bottom) for x in range(left, right)}


def polygon(left, top, right, bottom):
    return {"polygon": [[left, top], [right, top], [right, bottom], [left, bottom]]}


def png(root, name, image, *, srgb=False, conflicting=False):
    metadata = PngImagePlugin.PngInfo()
    if srgb:
        metadata.add(b"sRGB", b"\0")
    if conflicting:
        metadata.add(b"gAMA", pack(">I", 100000))
    encoded = BytesIO()
    image.save(encoded, format="PNG", pnginfo=metadata)
    return _write(root, f"r02/{name}.png", encoded.getvalue())


def paint(image, points, sample):
    for point in points:
        image.putpixel(point, sample)


def mask(points):
    image = Image.new("L", SIZE)
    paint(image, points, 255)
    return image


def provision_r02_fixture(staging, final, run_id):
    job, project = staging / "job", staging / "project"
    opening = rectangle(8, 6, 10, 8)
    crown = rectangle(5, 3, 14, 10) - opening
    outgoing_strand = {(4, 5), (3, 5), (3, 6)}
    incoming_strand = {(14, 5), (15, 5), (16, 5), (16, 6)}
    neck = rectangle(7, 10, 12, 12)
    clothing = rectangle(4, 12, 15, 16)
    partial = (8, 4)

    base = Image.new("RGBA", SIZE, BACKGROUND)
    paint(base, crown | outgoing_strand, OUTGOING)
    paint(base, neck, NECK)
    paint(base, clothing, CLOTHING)
    base.putpixel(partial, (60, 100, 140, 203))

    donor = Image.new("RGBA", SIZE, (220, 180, 100, 0))
    paint(donor, crown | incoming_strand | neck | clothing, INCOMING)
    donor.putpixel(partial, (220, 180, 100, 128))

    # Assemble the intended scene directly, with literal stored samples for
    # the rounding case. No mask, normalization, donor or edit code is used.
    expected = Image.new("RGBA", SIZE, BACKGROUND)
    paint(expected, crown | incoming_strand, INCOMING)
    paint(expected, neck, NECK)
    paint(expected, clothing, CLOTHING)
    expected.putpixel(partial, (140, 140, 120, 203))
    pixel_sha256 = sha256(
        b"character-mcp-pixels-v1\0RGBA\0" + pack(">II", *SIZE) + expected.tobytes()
    ).hexdigest()

    inputs = {
        "base": png(job, "base", base, srgb=True),
        "donor": png(job, "donor-untagged", donor),
        "conflicting": png(job, "donor-conflicting", donor, srgb=True, conflicting=True),
        "external_restoration": png(job, "external-restoration", mask(outgoing_strand)),
        "inspection_roi": png(job, "inspection-roi", mask(rectangle(0, 0, *SIZE))),
        "neck": png(job, "neck", mask(neck)),
        "clothing": png(job, "clothing", mask(clothing)),
    }
    oracle = {
        "ref": png(job, "expected", expected, srgb=True),
        "pixel_sha256": pixel_sha256,
        "box": [0, 0, *SIZE],
        "changed_rgb_pixels": 66,
        "changed_alpha_pixels": 0,
        "restored_pixels": 3,
        "initial_clipped_pixels": 3,
        "initial_clipped_box": [15, 5, 17, 7],
        "initial_clipped_mask": [255, 255, 0, 255],
        "source_feature_pixels": 62,
        "donor_feature_pixels": 63,
        "samples": {
            name: {"xy": list(point), "rgba": list(expected.getpixel(point))}
            for name, point in {
                "background": (1, 1), "opening": (8, 6), "restored_strand": (3, 6),
                "incoming_strand": (16, 6), "partial_alpha": partial, "neck": (8, 10),
                "clothing": (8, 12),
            }.items()
        },
    }
    release = _release(project, "Synthetic Release", "Synthetic Release/Candidates", ["back", "front"], base)
    untouched = [
        {"root": "project", "path": ref["path"], "sha256": ref["sha256"]}
        for ref in [release["active_manifest"], *release["members"], release["old_candidate"],
                    *release["sidecars"], *release["untouched"]]
    ]
    untouched.append({"root": "job", **_json(job, "unrelated.json", {"keep": "job sentinel"})})
    exclusions = [polygon(7, 10, 11, 11), polygon(4, 12, 14, 15)]
    fixture = {
        "fixture_mode": "r02", "schema_version": 1, "run_id": run_id, "inputs": inputs,
        "oracle": oracle, "untouched": untouched, "release_root": release["release_root"],
        "candidate_destination": "Synthetic Release/Candidates/back_v.1.1-r02.png",
        "calls": {
            "normalize": {"source": inputs["donor"], "target": inputs["base"], "source_assumption": "srgb"},
            "initial_mask": {
                "source_path": inputs["base"]["path"], "editable": [polygon(2, 2, 14, 14)],
                "exclusions": exclusions,
            },
            "refine_mask": {
                "source_path": inputs["base"]["path"],
                "refinement": {"add": [polygon(15, 4, 17, 7)], "feather_px": 3},
            },
            "outgoing_selection": {
                "source": inputs["base"], "roi": [polygon(2, 2, 17, 14)], "exclusions": exclusions,
                "selector": {"kind": "exact", "color": list(OUTGOING[:3])},
            },
            "incoming_selection": {
                "roi": [polygon(2, 2, 17, 14)], "exclusions": exclusions,
                "selector": {"kind": "alpha", "minimum": 1}, "feather_px": 2,
            },
            "prepare": {
                "base": inputs["base"], "restoration": "solid_color", "solid_color": "#14283C",
                "external_restoration": inputs["external_restoration"], "strict": True,
            },
            "coverage_inspection": {
                "roi": inputs["inspection_roi"],
                "suspected_selector": {"kind": "exact", "color": list(OUTGOING[:3])},
            },
            "required_clear": [
                "incoming_outside_effective_permission", "incoming_over_exclusions", "unresolved_old_only",
            ],
            "review_boxes": [[2, 3, 17, 9], [6, 8, 13, 14]],
        },
    }
    _json(staging, "fixture.json", fixture)
    _json(staging, "project.json", {
        "project_id": f"r02-{run_id}", "job_id": f"job-{run_id}",
        "project_root": str(final / "project"),
        "candidate_dirs": ["Synthetic Release/Candidates"], "qc_dirs": ["QC"],
        "revision_roots": ["Synthetic Release"],
        "evidence_bundles": {
            "qc_root": "QC/Bundles", "automatic": True, "generated_markdown": True,
            "groups": {
                "sources": "Sources", "masks": "Masks", "donor": "Donor",
                "protected": "Protected_Edit", "verification": "Verification", "records": "Records",
            },
        },
    })
