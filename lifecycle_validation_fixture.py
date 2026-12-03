"""Generate exact, isolated project inputs and grants for gate 6 acceptance."""

from hashlib import sha256
from io import BytesIO

from PIL import Image, ImageDraw

from validation_fixture import _json, _png, _write

ASSET_PREFIX = "fixture-sha256-"
TURNAROUND = ("front", "front-right", "right", "rear-right", "rear", "rear-left", "left", "front-left")
KIT = ("case", "strap", "latch")


def _member_image(index, revision, size):
    image = Image.new("RGB", size, (25 + index * 24, 55 + revision * 35, 100))
    ImageDraw.Draw(image).rectangle((4 + index, 5 + revision, 21 + index, 24), fill=(240, 225, 160))
    return image


def _strip(images, member_ids):
    # Build the expected bytes and panel layout independently of the approval renderer.
    width, height = images[0].size
    strip = Image.new("RGB", (width * len(member_ids), height))
    panels = []
    for index, (member_id, image) in enumerate(zip(member_ids, images, strict=True)):
        left = index * width
        strip.paste(image, (left, 0))
        panels.append({"member_id": member_id, "box_xyxy": [left, 0, left + width, height]})
    encoded = BytesIO()
    strip.save(encoded, format="PNG")
    return encoded.getvalue(), panels


def _row(asset_id, pin, version=None):
    return {
        "asset_id": asset_id, "relative_path": pin["path"], "filename": pin["path"].split("/")[-1],
        "sha256": pin["sha256"], "version": version,
        "approval_status": "APPROVED" if version else "CANDIDATE",
        "approved_scope": ["seed fixture"] if version else [],
        "approval_evidence": [{"record": "seed fixture"}] if version else [],
        "approved_applications": [], "supersedes": [], "superseded_by": None,
        "fixture_metadata": {"preserve": True},
    }


def _set(staging, config, name, members, *, prior, panel_count):
    project = staging / "project"
    release = f"Releases/{name}"
    candidates = f"{release}/Candidates"
    version = "v1.2" if prior else "v1.0"
    token = version.replace("v", "v.", 1)
    size = (48, 32) if prior else (36, 28)
    old_members, old_images, images = [], [], []
    selection, registry, transitions, rows, new_rows = [], [], [], {}, {}
    for index, member in enumerate(members):
        old_name = f"{member}_v.1.1.png"
        carry = prior and index % 3 == 2
        identical = prior and index == 1
        same_bytes = carry or identical
        if prior:
            old_image = _member_image(index, 1, size)
            old_pin = _png(project, f"{release}/{old_name}", old_image)
            old_id = ASSET_PREFIX + old_pin["sha256"] if same_bytes else f"{name}-{member}-original"
            old_members.append({"member_id": member, "published_filename": old_name, "asset_id": old_id,
                                "sha256": old_pin["sha256"], "source_revision": "r01",
                                "unknown_prior_evidence": {"stale": True}, "angle_degrees": index * 45})
            old_images.append(old_image)
            registry.append(_row(old_id, old_pin, "v1.1"))
        revision = 1 if same_bytes else 2 + index % 2
        image = _member_image(index, revision, size)
        images.append(image)
        filename = f"{member}_{token}.png"
        destination = f"{release}/{filename}"
        source = old_pin if carry else _png(project, f"{candidates}/{member}_{token}-r0{revision}.png", image)
        selection.append({"member_id": member, "source_path": source["path"], "sha256": source["sha256"],
                          "source_revision": f"r0{revision}", "published_filename": filename,
                          "carry_forward": carry})
        asset_id = ASSET_PREFIX + source["sha256"]
        rows[asset_id] = [destination]
        transition = {"member": {"asset_id": asset_id, "artifact": {"path": destination, "sha256": source["sha256"]}}}
        if not same_bytes:
            if not prior and index == 0:
                new_rows[asset_id] = {"category": "fixture", "companion_documentation": [f"Docs/{name}-status.md"]}
            else:
                registry.append(_row(asset_id, source))
            if prior:
                archive_path = f"{release}/Approved/v1.1/{old_name}"
                rows[old_id] = [archive_path]
                transition["previous"] = {"asset_id": old_id, "artifact": {**old_pin, "path": archive_path}}
        transitions.append(transition)

    ordered = list(members[:panel_count])
    old_manifest, old_strip = None, None
    if prior:
        old_bytes, old_panels = _strip(old_images[:panel_count], ordered)
        old_strip = {**_write(project, f"Overviews/{name}-v.1.1.png", old_bytes), "panels": old_panels}
        old_manifest = _json(project, f"{release}/SET_MANIFEST.json", {
            "schema_version": 1, "status": "approved_active", "release_root": release,
            "release_version": "v1.1", "members": old_members,
            "derived_files": [{"published_path": old_strip["path"], "sha256": old_strip["sha256"],
                               "role": "native overview", "panels": old_strip["panels"]}],
        })
    strip_bytes, strip_panels = _strip(images[:panel_count], ordered)
    strip = {"path": f"Overviews/{name}-{token}.png", "sha256": sha256(strip_bytes).hexdigest(),
             "panels": strip_panels}
    grants = {pin["path"]: pin["sha256"] for pin in (old_strip, strip) if pin is not None}
    config["candidate_dirs"].append(candidates)
    config["revision_roots"].append(release)
    config["external_release_derivatives"][release] = grants

    registry_pin = _json(project, f"Docs/{name}-registry.json", [*registry, {"unrelated": "preserve"}])
    status_pin = _write(project, f"Docs/{name}-status.md",
                        b"# Status\n\n## Publication\n\nPending.\n\n## Independent validation\n\nPending.\n")
    policy = config["governance"]
    policy["targets"]["record_release_transition"].append(registry_pin["path"])
    policy["targets"]["update_markdown_section"].append(status_pin["path"])
    policy["release_registries"][registry_pin["path"]] = {"release_root": release, "rows": rows, "new_rows": new_rows}
    policy["markdown_sections"][status_pin["path"]] = ["Publication"]

    ids = {key: config[key] for key in ("project_id", "job_id")}
    return {
        "stage": {**ids, "inputs": [
            {"role": row["member_id"], "project_path": row["source_path"], "expected_sha256": row["sha256"]}
            for row in selection
        ]},
        "review": {
            "project_id": ids["project_id"], "release_root": release, "candidates_path": candidates,
            "release_version": version, "expected_member_ids": list(members), "selection": selection,
            "expected_current_manifest_sha256": old_manifest["sha256"] if old_manifest else None,
            "overview": [{"member_id": member, "label": member} for member in members],
            "native_overview_member_ids": ordered,
        },
        "review_sheet_groups": [list(members[start:start + 4]) for start in range(0, len(members), 4)],
        "publication_kind": "supersession" if prior else "first",
        "prior_manifest": old_manifest, "prior_overview": old_strip,
        "expected_native_overview": strip, "registry": registry_pin, "status": status_pin,
        "registry_transitions": transitions,
        "validation": {"project_id": ids["project_id"], "scope": {"mode": "release", "release_root": release},
                       "persist": True},
    }


def provision_lifecycle_fixture(staging, final, run_id):
    """Provision two synthetic releases with independent version sequences."""
    (staging / "job").mkdir()
    config = {
        "project_id": f"lifecycle-{run_id}", "job_id": f"job-{run_id}",
        "project_root": str(final / "project"), "candidate_dirs": [], "qc_dirs": [], "revision_roots": [],
        "allow_project_lifecycle": True, "publication_version_token": "dotted",
        "external_release_derivatives": {},
        "publication_asset_id_policy": {"scheme": "sha256", "prefix": ASSET_PREFIX},
        "governance": {"targets": {"record_release_transition": [], "update_markdown_section": []},
                       "release_registries": {}, "markdown_sections": {}},
    }
    sets = {
        "turnaround": _set(staging, config, "Turnaround", TURNAROUND, prior=True, panel_count=7),
        "kit": _set(staging, config, "Kit", KIT, prior=False, panel_count=2),
    }
    config["validation"] = {
        "release_roots": config["revision_roots"], "external_derivatives": config["external_release_derivatives"],
    }
    _json(staging, "fixture.json", {
        "schema_version": "1.0", "fixture_mode": "lifecycle", "run_id": run_id, "sets": sets,
    })
    _json(staging, "project.json", config)
