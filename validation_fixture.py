"""Generate disposable, pinned synthetic inputs for one validation run."""

from hashlib import sha256
import json
from pathlib import Path
from shutil import copytree

from PIL import Image

from approval_set import OVERVIEW_NAME, _render_overview
from pilot_validation_fixture import provision_pilot_fixture
from structure_control_validation_fixture import provision_structure_control_fixture

SIZE = (11, 9)
BASE_RGB = (24, 48, 72)
PATCH_RGB = (200, 80, 16)
RELEASE = "Test Set"
FIRST = "First Set"
PROP = "Props/Travel Kit"
PROP_WORK = "Working/Travel Kit"
EXTERNAL = "External Overview Set"
QC = "QC"


def _write(root, path, value):
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(value)
    return {"path": path, "sha256": sha256(value).hexdigest()}


def _json(root, path, value):
    return _write(root, path, (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode())


def _png(root, path, image):
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    image.save(file, format="PNG")
    return {"path": path, "sha256": sha256(file.read_bytes()).hexdigest()}


def _release(project, path, work, names, base, *, overview=False):
    members = []
    for index, name in enumerate(names):
        filename = f"{name}_v.1.1.png"
        image = base if index == 0 else Image.new("RGB", SIZE, (80, 40 * index, 30))
        pin = _png(project, f"{path}/{filename}", image)
        members.append({
            **pin, "member_id": name, "published_filename": filename,
            "source_revision": "r01",
        })
    manifest = {
        "status": "approved_active", "release_version": "v1.1",
        "members": [{key: value for key, value in row.items() if key != "path"} for row in members],
    }
    prior_overview = None
    if overview:
        prior_overview = _png(project, f"{path}/prior_overview.png", base)
        manifest["overview"] = {
            "published_filename": "prior_overview.png", "sha256": prior_overview["sha256"],
        }
    active = _json(project, f"{path}/SET_MANIFEST.json", manifest)
    old = _png(project, f"{work}/old_v.1.1-r03.png", base)
    sidecars = [
        _json(project, old["path"] + ".json", {"revision": "r03"}),
        _write(project, f"{work}/._old_v.1.1-r03.png", b"Synthetic AppleDouble sidecar\n"),
    ]
    untouched = [
        _write(project, f"{work}/notes.md", b"# Unrelated candidate notes\n"),
        _write(project, f"{work}/_For_Approval/previous-review/notes.txt", b"Retain this review\n"),
    ]
    return {
        "release_root": path, "candidates_root": work, "active_manifest": active,
        "members": members, "prior_overview": prior_overview, "old_candidate": old,
        "sidecars": sidecars, "untouched": untouched,
    }


def _external_overview_fixture(project, base):
    candidates = f"{EXTERNAL}/Candidates"
    prior_member = _png(project, f"{EXTERNAL}/badge_v.1.1.png", base)
    prior_overview = _png(project, "Turnarounds/overview-v1.1.png", base.resize((22, 18)))
    active = _json(project, f"{EXTERNAL}/SET_MANIFEST.json", {
        "status": "approved_active",
        "release_version": "v1.1",
        "members": [{
            "member_id": "badge", "published_filename": "badge_v.1.1.png",
            "source_revision": "r01", "sha256": prior_member["sha256"],
        }],
        "derived_overview": prior_overview,
    })
    candidate = _png(project, f"{candidates}/badge_v.1.2-r02.png", Image.new("RGB", SIZE, PATCH_RGB))
    panels = [{"member_id": "badge", "label": "Badge"}]
    # Precompute the grant with the same renderer used to seal the review on this build.
    # The published destination stays vacant until the approved write.
    overview_bytes, _ = _render_overview(panels, {"badge": (project / candidate["path"]).read_bytes()})
    return {
        "active_manifest": active,
        "prior_member": prior_member,
        "prior_overview": prior_overview,
        "candidate": candidate,
        "review": {
            "release_root": EXTERNAL, "release_version": "v1.2",
            "expected_current_manifest_sha256": active["sha256"],
            "expected_member_ids": ["badge"],
            "selection": [{
                "member_id": "badge", "source_path": candidate["path"], "sha256": candidate["sha256"],
                "source_revision": "r02", "published_filename": "badge_v.1.2.png",
            }],
            "overview": panels,
        },
        "replacement": {
            "role": "overview", "review_path": OVERVIEW_NAME,
            "published_path": "Turnarounds/overview-v1.2.png",
            "sha256": sha256(overview_bytes).hexdigest(),
        },
    }


def _pixel_fixtures(project, job):
    base = Image.new("RGB", SIZE, BASE_RGB)
    rgba = Image.new("RGBA", SIZE)
    rgba.putdata([(*BASE_RGB, (x * 19 + y * 11) % 256) for y in range(9) for x in range(11)])
    donor_pixels = [(*PATCH_RGB, alpha) for alpha in (255, 128, 0, 64, 255, 255)]
    donor = Image.new("RGBA", (3, 2))
    donor.putdata(donor_pixels)
    placed = Image.new("RGBA", SIZE)
    placed.paste(donor, (4, 3))
    mask = Image.new("L", SIZE, 0)
    mask.putpixel((4, 3), 255)
    mask.putpixel((5, 3), 255)
    exclusion = Image.new("L", SIZE, 0)
    exclusion.putpixel((5, 3), 255)
    opacity = Image.new("L", SIZE, 0)
    opacity.putpixel((4, 3), 128)
    opacity.putpixel((5, 3), 255)
    # The replay recipe copies patch RGB under binary permission regardless of patch alpha.
    expected = Image.frombytes("RGB", SIZE, bytes(
        channel
        for y in range(9) for x in range(11)
        for channel in (PATCH_RGB if y == 3 and x in (4, 5) else BASE_RGB)
    ))
    padded = Image.new("RGBA", (6, 4))
    padded.paste((12, 144, 216, 255), (1, 1, 5, 3))
    replay = {
        "task_id": "validation-masked-rgb",
        "recipe_id": "masked_rgb_commit_v1", "check_kind": "offline_fixture",
        "base_ref": _png(job, "fixtures/base.png", base),
        "patch_ref": _png(job, "fixtures/placed_patch.png", placed),
        "mask_ref": _png(job, "fixtures/permission.png", mask),
        "expected_ref": _png(job, "fixtures/expected.png", expected),
        "frozen_from_row": 4, "expected_permission_pixels": 2, "expected_changed_pixels": 2,
    }
    refs = [
        _png(project, "Originals/reference-a.png", donor),
        _png(project, "Originals/reference-b.png", Image.new("RGB", (4, 3), (12, 144, 216))),
    ]
    return base, {
        "references": refs, "rgba_base": _png(job, "fixtures/base_rgba.png", rgba),
        "exclusion": _png(job, "fixtures/exclusion.png", exclusion),
        "opacity": _png(job, "fixtures/opacity.png", opacity),
        "offline_replay": replay,
        "padded_reference": _png(job, "fixtures/padded_reference.png", padded),
        "expected_pixels": {
            "placement_box": [4, 3, 7, 5],
            "placement_rgba_rows": [donor_pixels[:3], donor_pixels[3:]],
            "padded_placement": {
                "source_canvas_size": [6, 4], "source_content_box": [1, 1, 5, 3],
                "crop_box": [4, 3, 6, 4],
                "samples": {"4,3": [12, 144, 216, 255], "5,3": [12, 144, 216, 255], "6,3": [0, 0, 0, 0]},
            },
            "replay_pixel_sha256": sha256(expected.tobytes()).hexdigest(),
            "replay_changed": {"4,3": PATCH_RGB, "5,3": PATCH_RGB},
            "protected_edit_with_exclusion_and_opacity": {
                "4,3": [112, 64, 44], "5,3": BASE_RGB, "0,0": BASE_RGB,
                "rgba_alpha_4,3": 109, "rgba_alpha_5,3": 128,
            },
        },
    }


def provision_fixture(
    staging: Path, final: Path, run_id: str, *,
    include_external_overview: bool = False, include_structure_control: bool = False,
):
    """Populate staging with disjoint job and project trees, ready for one rename."""
    project = staging / "project"
    job = staging / "job"
    base, fixtures = _pixel_fixtures(project, job)
    release = _release(project, RELEASE, f"{RELEASE}/Candidates", ("front", "rear"), base, overview=True)
    prop = _release(project, PROP, PROP_WORK, ("case", "strap", "latch"), base)
    first = _png(project, f"{FIRST}/Candidates/emblem_v.1.0-r01.png", base)
    copytree(project / RELEASE, job / RELEASE)
    prompt = _write(job, "fixtures/prompt.txt", "Synthetic validation: a blue square — no real character.\n".encode())
    graph = _json(job, "fixtures/api_graph.json", {
        "1": {"class_type": "LoadImage", "inputs": {"image": "seed.png"}},
        "2": {"class_type": "LoadImage", "inputs": {"image": "reference-a.png"}},
        "3": {"class_type": "LoadImage", "inputs": {"image": "reference-b.png"}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": "Fixture prompt", "clip": ["8", 1]}},
        "5": {"class_type": "PreviewImage", "inputs": {"images": ["1", 0]}},
        "6": {"class_type": "PreviewImage", "inputs": {"images": ["2", 0]}},
        "7": {"class_type": "PreviewImage", "inputs": {"images": ["3", 0]}},
        "8": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "inert-placeholder.safetensors"}},
    })
    selection = [
        {
            "member_id": "front", "source_revision": "r02",
            "source_path": f"{RELEASE}/Candidates/front_v.1.2-r02.png",
            "published_filename": "front_v.1.2.png",
        },
        {
            "member_id": "rear", "source_path": release["members"][1]["path"],
            "sha256": release["members"][1]["sha256"], "source_revision": "r01",
            "published_filename": "rear_v.1.2.png", "carry_forward": True,
        },
    ]
    fixture = {
        "schema_version": "1.0", "run_id": run_id, **fixtures,
        "pilot": provision_pilot_fixture(project, job, _png, _json),
        "asset_refs": {"travel_kit_case": {"asset_id": "props/case.png", **prop["members"][0]}},
        "packet": {
            "prompt_ref": prompt, "workflow_ref": graph,
            "prompt_binding": {"node_id": "4", "input_key": "text"},
            "expected_roles": ["prepared-seed", "reference-a", "reference-b"],
            "image_bindings": [{"node_id": str(index), "input_key": "image"} for index in range(1, 4)],
        },
        "lifecycle": {
            "root": "project", "release": release, "prop_release": prop,
            "job_fixture_copy": {"root": "job", "active_manifest": release["active_manifest"]},
            "mixed_review": {
                "release_root": RELEASE, "release_version": "v1.2",
                "expected_current_manifest_sha256": release["active_manifest"]["sha256"],
                "expected_member_ids": ["front", "rear"], "selection": selection,
                "overview": [{"member_id": row["member_id"], "label": row["member_id"]} for row in selection],
            },
            "first_review": {
                "release_root": FIRST, "release_version": "v1.0", "expected_member_ids": ["emblem"],
                "selection": [{
                    "member_id": "emblem", "source_path": first["path"], "sha256": first["sha256"],
                    "source_revision": "r01", "published_filename": "emblem_v.1.0.png",
                }],
            },
            "mixed_review_candidate_pin": "Use the verified export destination_sha256 for selection[0].sha256.",
        },
        "negative_requests": {
            "wrong_binding": {"project_id": "wrong-project", "job_id": "wrong-job"},
            "wrong_sha256": "0" * 64, "missing_path": "fixtures/missing.png",
            "unsafe_paths": ["../fixture.json", "/fixtures/base.png", "fixtures/../fixtures/base.png"],
        },
    }
    config = {
        "project_id": f"validation-{run_id}", "job_id": f"job-{run_id}",
        "project_root": str(final / "project"),
        "candidate_dirs": [f"{RELEASE}/Candidates", f"{FIRST}/Candidates", PROP_WORK],
        "qc_dirs": [QC], "revision_roots": [RELEASE, PROP],
        "evidence_bundles": {
            "qc_root": f"{QC}/Bundles", "groups": {"review": "Review"}, "generated_markdown": True,
        },
        "assets": {
            "props/case.png": {
                "project_path": prop["members"][0]["path"], "sha256": prop["members"][0]["sha256"],
            },
        },
    }
    if include_external_overview:
        external = _external_overview_fixture(project, base)
        fixture["lifecycle"]["external_overview"] = external
        config["candidate_dirs"].append(f"{EXTERNAL}/Candidates")
        config["revision_roots"].append(EXTERNAL)
        config["allow_project_lifecycle"] = True
        config["external_release_derivatives"] = {
            EXTERNAL: {
                external["prior_overview"]["path"]: external["prior_overview"]["sha256"],
                external["replacement"]["published_path"]: external["replacement"]["sha256"],
            },
        }
    if include_structure_control:
        fixture["structure_control"] = provision_structure_control_fixture(job, run_id, _png)
    _json(staging, "fixture.json", fixture)
    _json(staging, "project.json", config)
