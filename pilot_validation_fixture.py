"""Synthetic Travel Kit repair inputs and independent acceptance oracles."""

from hashlib import sha256
from struct import pack

from PIL import Image

SIZE = (7, 5)
BACKDROP = (20, 40, 60)
OLD = (100, 80, 60)
NEW = (200, 120, 20)
CONTAMINATION = (240, 16, 192)
LATCH = (8, 160, 96, 91)
OUTSIDE = (32, 96, 160, 0)
OLD_FEATURE = {(x, 2) for x in range(1, 6)}
DONOR_FEATURE = {(2, 2), (3, 2)}
RESTORE = OLD_FEATURE - DONOR_FEATURE
EXCLUDED = {(3, 1)}
PERMISSION = (OLD_FEATURE - {(5, 2)}) | EXCLUDED | {(4, 1)}


def _image(mode, fill, overrides):
    image = Image.new(mode, SIZE, fill)
    for point, value in overrides.items():
        image.putpixel(point, value)
    return image


def _mask(points):
    return _image("L", 0, dict.fromkeys(points, 255))


def _expected_pixels(image, samples, changed_rgb):
    raw = image.tobytes()
    # Construct the public digest without calling the production digest helper.
    framed = b"character-mcp-pixels-v1\0RGBA\0" + pack(">II", *image.size) + raw
    return {
        "samples": {f"{x},{y}": image.getpixel((x, y)) for x, y in samples},
        "raw_pixel_sha256": sha256(raw).hexdigest(),
        "decoded_pixel_sha256": sha256(framed).hexdigest(),
        "changed_rgb_pixels": changed_rgb,
        "changed_off_mask_pixels": 0,
        "changed_exclusion_pixels": 0,
        "changed_alpha_pixels": 0,
    }


def provision_pilot_fixture(project, job, write_png, write_json):
    """Add inputs under new paths, using the existing fixture pin writers."""
    fixed = {(0, 0): OUTSIDE, (3, 1): LATCH}
    background = (*BACKDROP, 203)
    base = _image("RGBA", background, {
        **fixed, **dict.fromkeys(OLD_FEATURE, (*OLD, 177)),
    })
    raw_donor = _image("RGBA", (0, 0, 0, 0), {
        (2, 2): (*NEW, 255), (3, 2): (*NEW, 128),
        (1, 2): (*CONTAMINATION, 255), (3, 1): (*CONTAMINATION, 255),
        (4, 1): (*CONTAMINATION, 255), (4, 2): (*CONTAMINATION, 255),
    })
    # Hand-authored stand-in for the future donor preparation contract.
    prepared = _image("RGBA", (0, 0, 0, 0), {
        (2, 2): (*NEW, 255), (3, 2): (*NEW, 128),
        **dict.fromkeys(RESTORE, (*BACKDROP, 255)),
    })
    # Expected samples are authored independently of the compositor and inputs.
    initial_values = {
        (0, 0): (32, 96, 160, 0), (3, 1): (8, 160, 96, 91),
        (1, 2): (20, 40, 60, 177), (2, 2): (200, 120, 20, 177),
        (3, 2): (125, 90, 50, 177), (4, 2): (20, 40, 60, 177),
        (5, 2): (100, 80, 60, 177),
    }
    preview = _image("RGBA", (20, 40, 60, 203), initial_values)
    restored = _image("RGBA", (20, 40, 60, 203), {**initial_values, (5, 2): (20, 40, 60, 177)})
    samples = ((0, 0), (3, 1), (4, 1), *((x, 2) for x in range(1, 6)))
    images = {
        "base": base,
        "raw_donor": raw_donor,
        "prepared_input": prepared,
        "source_feature": _mask(OLD_FEATURE),
        "donor_feature": _mask(DONOR_FEATURE),
        "deliberate_preservation": _mask(set()),
        "permission": _mask(PERMISSION),
        "refined_permission": _mask(PERMISSION | {(5, 2)}),
        "exclusion": _mask(EXCLUDED),
        "restoration_region": _mask(RESTORE),
        "opacity": _image("L", 255, {(3, 2): 128}),
        "expected_initial": preview,
        "expected_restored": restored,
    }
    expectations = {
        "digest_version": "character-mcp-pixels-v1",
        "initial": _expected_pixels(preview, samples, 4),
        "restored": _expected_pixels(restored, samples, 5),
        "coverage": {
            "incoming_outside_effective_permission": {"pixels": 0, "bbox": None},
            "outgoing_outside_permission": {"pixels": 1, "bbox": [5, 2, 6, 3]},
            "old_only": {"pixels": 3, "bbox": [1, 2, 6, 3]},
            "old_only_points": [[1, 2], [4, 2], [5, 2]],
        },
        "refinement": {"changed_points": [[5, 2]], "bbox": [5, 2, 6, 3]},
        "contaminated_backdrop": {"samples": {"4,1": [*CONTAMINATION, 255]}},
        "flat_backdrop_rgb": BACKDROP,
    }
    return {
        "size": SIZE,
        "project_base": write_png(project, "Originals/Travel Kit/case-repair.png", base),
        "job": {name: write_png(job, f"fixtures/pilot/{name}.png", image)
                for name, image in images.items()},
        "expectations": expectations,
        "expectations_ref": write_json(job, "fixtures/pilot/expectations.json", expectations),
    }
