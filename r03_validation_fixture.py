"""Generate disposable full-resolution r03 inputs and an independent pixel oracle."""

from hashlib import sha256
from io import BytesIO
from struct import pack

from PIL import Image, PngImagePlugin

from validation_fixture import _json, _release, _write

SIZE = (1024, 1536)
CANVAS = (0, 0, *SIZE)
SKY = (20, 40, 60, 255)
OLD = (60, 100, 140, 255)
NEW = (220, 180, 100, 255)
NECK = (100, 80, 60, 193)
CLOTHING = (91, 62, 112, 255)

CROWN = (384, 384, 640, 640)
OPENING = (480, 480, 500, 500)
OUTGOING = (369, 510, 384, 512)
INCOMING_BODY = (640, 509, 652, 514)
INCOMING_TIP = (652, 510, 655, 513)
DETACHED = (658, 511, 660, 512)
MISSED = (369, 510, 372, 512)
CLIPPED = INCOMING_TIP
NECK_BOX = (448, 640, 576, 720)
NECK_EXCLUSION = (448, 649, 576, 720)
CLOTHING_BOX = (320, 720, 704, 900)
PARTIAL = (512, 512)

OPACITY_LEVELS = (0, 32, 64, 96, 128, 160, 192, 224, 255)
# Stored oracle values calculated from the specified colors and integer blend
# weights, with destination alpha retained. The renderer below paints these
# directly, independently of any mask, donor preparation, or compositor.
NECK_ORACLE = (
    NECK, (115, 93, 65, 193), (130, 105, 70, 193), (145, 118, 75, 193),
    (160, 130, 80, 193), (175, 143, 85, 193), (190, 155, 90, 193),
    (205, 168, 95, 193), (220, 180, 100, 193),
)


def _png(root, name, image, *, srgb=False):
    data = BytesIO()
    metadata = PngImagePlugin.PngInfo()
    if srgb:
        metadata.add(b"sRGB", b"\0")
    image.save(data, format="PNG", pnginfo=metadata)
    return _write(root, f"r03/{name}.png", data.getvalue())


def _mask(*boxes):
    mask = Image.new("L", SIZE)
    for box in boxes:
        mask.paste(255, box)
    return mask


def _scene(donor=False):
    image = Image.new("RGBA", SIZE, (0, 0, 0, 0) if donor else SKY)
    hair = NEW if donor else OLD
    image.paste(hair, CROWN)
    image.paste(image.getpixel((0, 0)), OPENING)
    if donor:
        for box in (INCOMING_BODY, INCOMING_TIP, DETACHED):
            image.paste(hair, box)
    else:
        image.paste(hair, OUTGOING)
    image.paste(NEW if donor else NECK, NECK_BOX)
    image.paste(NEW if donor else CLOTHING, CLOTHING_BOX)
    image.putpixel(PARTIAL, (*hair[:3], 128 if donor else 203))
    return image


def _expected():
    image = Image.new("RGBA", SIZE, SKY)
    for box in (CROWN, INCOMING_BODY, INCOMING_TIP, DETACHED):
        image.paste(NEW, box)
    image.paste(SKY, OPENING)
    image.paste(NECK, NECK_BOX)
    image.paste(CLOTHING, CLOTHING_BOX)
    # Alpha 128 and editable opacity 128 give weight 16384/65025.
    image.putpixel(PARTIAL, (100, 120, 130, 203))
    for row, color in enumerate(NECK_ORACLE, 640):
        image.paste(color, (448, row, 576, row + 1))
    return image


def _bundle_members(job, expected):
    members = []
    for row in range(8):
        for column in range(8):
            left, top = column * 128, row * 192
            box = (left, top, left + 128, top + 192)
            name = f"tile-{row}-{column}"
            members.append({
                "role": name, "box": box, "ref": _png(job, f"bundle/{name}", expected.crop(box)),
                "destination": f"QC/Bundles/r03/Verification/{name}.png",
            })
    return members


def _feature(name, box, **options):
    left, top, right, bottom = box
    return {"id": name, "role": "editable", "shape": {
        "polygon": [(left, top), (right - 1, top), (right - 1, bottom - 1), (left, bottom - 1)],
    }, **options}


def _import(name, ref, role="editable", **options):
    return {"id": name, "role": role, "shape": {"mask_ref": ref}, **options}


def _mask_recipe(inputs, job):
    partial = (PARTIAL[0], PARTIAL[1], PARTIAL[0] + 1, PARTIAL[1] + 1)
    crown = _mask(CROWN)
    crown.paste(0, partial)
    partial_gradient = {"start": PARTIAL, "end": (513, 512), "stops": [
        {"position": 0, "opacity": 128}, {"position": 1000, "opacity": 128},
    ]}
    features = [
        _import("crown", _png(job, "crown-without-partial", crown)),
        _import("partial", inputs["deliberate_blend"], gradient=partial_gradient),
        _feature("outgoing", OUTGOING), _feature("incoming", INCOMING_BODY),
        _import("detached", _png(job, "detached", _mask(DETACHED))),
        _feature("neck", (448, 640, 576, 649), gradient={
            "start": (448, 640), "end": (448, 648),
            "stops": [{"position": row * 125, "opacity": value} for row, value in enumerate(OPACITY_LEVELS)],
        }),
        _import("hard-exclusions", inputs["exclusions"], "exclusion"),
        _feature("tip", (650, 510, 652, 513)),
    ]
    # The initial recipe omits the tip. A named replacement expands the same
    # stable feature from the existing body to cover the full taper.
    return {"recipe_version": 3, "compact_recipe": {"features": features}}


def _governance_fixture(project, release):
    candidate = "Synthetic Release/Candidates/back_v.1.2-r03.png"
    qc = "QC/r03/proof.png"
    paths = {
        "register_candidate": "Synthetic Release/Candidates/REVIEW.md",
        "register_qc": "QC/r03/REVIEW.md",
        "development_status": "Development/Status.md",
        "decision": "Decisions/Log.md",
        "update_registry": "Registry.json",
    }
    historical = release["old_candidate"]
    row = {
        "asset_id": "prior-fixture", "relative_path": historical["path"], "sha256": historical["sha256"],
        "approval_status": "CANDIDATE", "approved_scope": [], "approval_evidence": [],
        "approved_applications": [], "known_limitations": ["Historical working reference."],
    }
    seeds = {
        kind: (_json(project, path, [row]) if kind == "update_registry" else
               _write(project, path, b"# Synthetic fixture governance record\n"))
        for kind, path in paths.items()
    }
    return {
        "candidate_destination": candidate, "qc_destination": qc, "seeds": seeds,
        "registry_artifact": historical,
    }, {
        "targets": {kind: [path] for kind, path in paths.items()},
        "candidate_files": [candidate, historical["path"]], "qc_files": [qc],
        "registry_rows": {paths["update_registry"]: {row["asset_id"]: historical["path"]}},
    }


def provision_r03_fixture(staging, final, run_id):
    """Populate one isolated job and project without invoking any workflow tools."""
    job, project = staging / "job", staging / "project"
    base, donor, expected = _scene(), _scene(donor=True), _expected()
    permission = _mask(CROWN, OUTGOING, INCOMING_BODY, INCOMING_TIP, DETACHED, NECK_BOX)
    permission.paste(0, OPENING)
    initial_permission = permission.copy()
    initial_permission.paste(0, CLIPPED)
    opacity = _mask(CROWN, INCOMING_BODY, INCOMING_TIP, DETACHED)
    opacity.paste(0, OPENING)
    opacity.putpixel(PARTIAL, 128)
    for row, value in enumerate(OPACITY_LEVELS, 640):
        opacity.paste(value, (448, row, 576, row + 1))
    donor_padded = Image.new("RGBA", (1040, 1560))
    donor_padded.paste(donor, (8, 12))
    refs = {
        "base": _png(project, "references/base", base, srgb=True),
        "primary": _png(project, "references/donor-padded", donor_padded),
        "secondary": _png(project, "references/secondary", base.crop((352, 352, 672, 672)), srgb=True),
    }
    inputs = {
        "initial_permission": _png(job, "initial-permission", initial_permission),
        "initial_restoration": _png(job, "initial-restoration", _mask((372, 510, 384, 512))),
        "final_permission": _png(job, "final-permission", permission),
        "restoration": _png(job, "restoration", _mask(OUTGOING)),
        "opacity": _png(job, "opacity", opacity),
        "exclusions": _png(job, "exclusions", _mask(OPENING, NECK_EXCLUSION, CLOTHING_BOX)),
        "roi": _png(job, "roi", _mask(CANVAS)),
        "masked_roi": _png(job, "masked-roi", _mask((0, 0, 512, 1536))),
    }
    for name, mask in {
        "source_feature": _mask(CROWN, OUTGOING),
        "donor_feature": _mask(CROWN, INCOMING_BODY, INCOMING_TIP, DETACHED, (448, 640, 576, 649)),
        "deliberate_blend": _mask((512, 512, 513, 513)),
        "intentional_breaks": _mask((655, 509, 658, 514)),
        "duplicate_factor": donor.getchannel("A"),
    }.items():
        if name in {"source_feature", "donor_feature"}:
            mask.paste(0, OPENING)
        inputs[name] = _png(job, name, mask)
    probe = expected.copy()
    probe.paste((21, 40, 60, 255), (511, 1023, 513, 1025))
    probe.putpixel((800, 1100), (27, 40, 60, 255))
    inputs["comparison_probe"] = _png(job, "comparison-probe", probe, srgb=True)
    inputs["aligned_donor_control"] = _png(job, "aligned-donor-control", donor)

    oracle = {
        "ref": _png(job, "expected", expected, srgb=True),
        "pixel_sha256": sha256(
            b"character-mcp-pixels-v1\0RGBA\0" + pack(">II", *SIZE) + expected.tobytes()
        ).hexdigest(),
        "box": CANVAS, "covered_pixels": 1572864,
        # Crown less its opening, plus both incoming groups, restoration, and
        # eight nonzero rows of the 128-pixel neck ramp.
        "changed_rgb_pixels": 65536 - 400 + 60 + 9 + 2 + 30 + 8 * 128,
        "changed_box": (369, 384, 660, 649), "max_channel_difference": 200,
        "changed_alpha_pixels": 0, "changed_exclusion_pixels": 0, "changed_pixels_outside": 0,
        "restored_pixels": 30,
        "initial_omissions": {"incoming": {"pixels": 9, "box": CLIPPED},
                              "outgoing": {"pixels": 6, "box": MISSED}},
        "tolerance_probe": {
            "exact": 5, "over_tolerance_one": 1, "max_channel_difference": 7,
            "bbox": (511, 1023, 801, 1101),
            "components": [{"pixels": 4, "box": (511, 1023, 513, 1025)},
                           {"pixels": 1, "box": (800, 1100, 801, 1101)}],
            "masked_covered": 786432, "masked_exact": 2, "masked_over_tolerance_one": 0,
            "masked_max_channel_difference": 1, "masked_bbox": (511, 1023, 512, 1025),
        },
        "samples": {
            name: {"xy": xy, "rgba": expected.getpixel(xy)}
            for name, xy in {
                "origin": (0, 0), "bottom_right": (1023, 1535), "opening": (480, 480),
                "restored_tip": (369, 510), "incoming_tip": (654, 512),
                "intentional_gap": (656, 511), "detached": (658, 511), "partial_alpha": PARTIAL,
                "neck_zero": (512, 640), "neck_half": (512, 644), "neck_full": (512, 648),
                "neck_excluded": (512, 649), "clothing_excluded": (512, 720),
            }.items()
        },
    }
    release = _release(project, "Synthetic Release", "Synthetic Release/Candidates", ("back", "front"), base)
    governance, governance_policy = _governance_fixture(project, release)
    untouched = [
        {"root": "project", **ref}
        for ref in [release["active_manifest"], *release["members"], release["old_candidate"],
                    *release["sidecars"], *release["untouched"], *refs.values()]
    ]
    untouched.append({"root": "job", **_json(job, "unrelated.json", {"keep": "job sentinel"})})
    rejection_text = "SYNTHETIC TEST DECISION: reject the initial fixture edit with clipped strands."
    rejection = _write(job, "r03/synthetic-rejection.md", (rejection_text + "\n").encode())
    _json(staging, "fixture.json", {
        "fixture_mode": "r03", "schema_version": 1, "run_id": run_id, "inputs": inputs,
        "project_refs": refs, "oracle": oracle, "untouched": untouched, "governance": governance,
        "synthetic_rejection": {"instruction": rejection_text, "evidence": {"root": "job", **rejection}},
        "release_root": release["release_root"],
        "geometry": {
            "crown": CROWN, "opening": OPENING, "outgoing": OUTGOING,
            "incoming": [INCOMING_BODY, INCOMING_TIP],
            "detached": DETACHED, "neck_opacity_band": (448, 640, 576, 649),
            "neck_opacity_levels": OPACITY_LEVELS, "neck_exclusion": NECK_EXCLUSION,
            "clothing_exclusion": CLOTHING_BOX, "partial_opacity": {"xy": PARTIAL, "value": 128},
        },
        "bundle": {"members": _bundle_members(job, expected), "minimum_members": 64},
        "calls": {
            "compact_mask": _mask_recipe(inputs, job),
            "compact_revisions": [{
                "id": "tip",
                "replacement": {key: value for key, value in _feature("tip", (650, 510, 655, 513)).items()
                                if key != "id"},
            }],
            "stage": {
                "project_id": f"r03-{run_id}", "job_id": f"job-{run_id}",
                "inputs": [{"role": role, "project_path": ref["path"], "expected_sha256": ref["sha256"]}
                           for role, ref in refs.items()],
            },
            "alignment_geometry": {
                "target_width": SIZE[0], "target_height": SIZE[1],
                "placement": {
                    "crop_box": CANVAS, "source_canvas_size": donor_padded.size,
                    "source_content_box": (8, 12, 1032, 1548),
                },
            },
            "inspect_oracle": {
                "root": "job", "path": oracle["ref"]["path"], "expected_sha256": oracle["ref"]["sha256"],
                "preview": False, "pixels": [sample["xy"] for sample in oracle["samples"].values()],
            },
        },
    })
    _json(staging, "project.json", {
        "project_id": f"r03-{run_id}", "job_id": f"job-{run_id}", "project_root": str(final / "project"),
        "candidate_dirs": ["Synthetic Release/Candidates"], "qc_dirs": ["QC"],
        "revision_roots": ["Synthetic Release"],
        "governance": governance_policy,
        "protected_preview": {"max_response_bytes": 23000, "max_image_blocks": 1},
        "evidence_bundles": {
            "qc_root": "QC/Bundles", "automatic": True, "generated_markdown": True,
            "groups": {
                "sources": "Sources", "masks": "Masks", "donor": "Donor",
                "protected": "Protected_Edit", "verification": "Verification", "records": "Records",
            },
        },
    })
