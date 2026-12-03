"""Reopen release payloads and archives without invoking lifecycle writers."""

from hashlib import sha256
from pathlib import PurePosixPath

from PIL import Image

from approval_set import CURRENT_MANIFEST, OWNER_DECISION_DIR, _basename, _path_parts
from artifact_io import _validate_sha256
from lifecycle_scope import authorize_release_file
from native_image import NATIVE_MODES
from project_governance import MAX_DOCUMENT
from project_owner_decision import DECISION_LIMIT, DecisionRef, _decision_name, verify_publication_decision
from project_validation_checks import (
    ARCHIVE_VERSION, BudgetExhausted, DATA_ERRORS, TEXT_LIMIT, attempt, json_value, verify_zip,
)
from publication_identity import (
    MissingRegistryGrant,
    MissingRegistryMember,
    logical_member_id,
    manifest_policy,
    predecessor_grant,
    predecessor_record,
    registry_rows,
    registry_state,
    release_grants,
    release_registry_mapping,
    require_asset_id,
    verify_manifest_registry_review,
    verify_predecessor,
)
from publish_approved_set import ARCHIVE_INDEX, _archive_spec, _prior_files, _root_binding

MAX_ARCHIVES = 32
MAX_RELEASE_FILES = 512
MAX_PANELS = 32
DERIVATIVE_KEYS = ("overview", "derived_overview", "package")


def objects(manifest):
    for row in manifest.get("derived_files", []):
        yield row, row["published_path"]
    for key in DERIVATIVE_KEYS:
        row = manifest.get(key)
        if row is not None:
            yield row, row.get("path")


def release_manifest(reader, path, release, expected=None):
    raw = reader.raw(path, TEXT_LIMIT)
    digest = sha256(raw).hexdigest()
    if expected is not None:
        _validate_sha256(expected)
        if digest != expected:
            raise ValueError("Archived manifest pin mismatch.")
    manifest = json_value(raw)
    if not isinstance(manifest, dict) or manifest.get("release_root", release) != release:
        raise ValueError("Manifest belongs to a different release.")
    if "schema_version" in manifest and (
        type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1
    ):
        raise ValueError("Unsupported release manifest version.")
    parts = _path_parts(release)
    version, members, pins = _prior_files(manifest, parts, [])
    if len(pins) > MAX_RELEASE_FILES:
        raise ValueError("Too many release files.")
    names = {}
    for member in members:
        name = member["published_filename"]
        for key in ("member_id", "angle_degrees"):
            if key in member:
                identity = member[key]
                if (type(identity) not in (str, int) or (key, identity) in names):
                    raise ValueError("Ambiguous release member identity.")
                names[key, identity] = name
    return manifest, version, members, pins, digest


def verify_payloads(reader, report, config, release, state, check, archive=None):
    manifest, _, members, pins, _ = state
    parts = _path_parts(release)
    locations = {}
    member_paths = {f"{release}/{row['published_filename']}": row for row in members}
    verified = set()
    for path, digest in sorted(pins.items()):
        location = archive[path]["archived_path"] if archive is not None else path
        try:
            if archive is not None or path.startswith(release + "/"):
                authorize_release_file(config, parts, location)
            elif path in member_paths or config.validation.external_derivatives.get(release, {}).get(path) != digest:
                raise ValueError("Missing validation derivative grant.")
        except ValueError:
            report.add(check, f"{release}/{CURRENT_MANIFEST}", "ungranted_payload")
            continue
        locations[path] = location
        row = member_paths.get(path, {})

        def verify():
            size = row.get("size_bytes")
            if size is not None and (type(size) is not int or size < 0):
                raise ValueError("Invalid member size.")
            reader.digest(location, digest, size)
            suffix = PurePosixPath(location).suffix.lower()
            if suffix == ".png":
                image = reader.png(location, digest)
                if ("width" in row or "height" in row) and image.size != (row.get("width"), row.get("height")):
                    raise ValueError("Member dimensions differ.")
            elif suffix == ".zip":
                verify_zip(reader, location, digest)
            return True

        if attempt(report, check, location, "payload_invalid_or_mismatched", verify):
            verified.add(path)

    verify_identities(reader, report, config, release, state, verified, locations, historical=archive is not None)

    panel_check = "archive_panels" if archive is not None else "release_panels"
    report.check(panel_check)
    for row, path in objects(manifest):
        if path is None:
            path = f"{release}/{_basename(row.get('published_filename'))}"
        panels = row.get("panels")
        if panels is None:
            if row.get("role") in {"native_strip", "native_overview", "overview"}:
                report.add(panel_check, locations.get(path), "panel_metadata_unavailable", "unavailable")
            continue
        if path not in verified:
            report.add(panel_check, locations.get(path), "derivative_unverified", "unavailable")
            continue
        attempt(report, panel_check, locations[path], "invalid_derivative_panels",
                lambda: verify_panels(reader, report, panel_check, row, path, release, members, locations, pins, verified))


def verify_identities(reader, report, config, release, state, verified, locations, *, historical):
    manifest, version, members, _, manifest_pin = state
    grants = {} if historical else release_grants(config, release)
    if "asset_id_policy" not in manifest:
        if any(grant.manifest_new_rows for grant in grants.values()):
            report.add("release_asset_identity", f"{release}/{CURRENT_MANIFEST}", "asset_id_policy_mismatch")
        return
    check = "archive_asset_identity" if historical else "release_asset_identity"
    manifest_path = f"{release}/{CURRENT_MANIFEST}"
    report.check(check)
    try:
        policy = manifest_policy(manifest, config, historical=historical)
    except ValueError as exc:
        report.add(check, manifest_path, "asset_id_policy_mismatch", detail=str(exc))
        return
    seen = set()
    registries = {}
    member_paths = {f"{release}/{row['published_filename']}" for row in members}
    for target, grant in grants.items():
        if version == grant.manifest_release_version and not grant.manifest_new_rows.keys() <= member_paths:
            report.add(check, target, "registry_grant_missing",
                       detail="The active release is missing configured manifest-backed member destinations.")
        rows = attempt(report, check, target, "registry_unreadable", lambda: registry_rows(reader.raw(target, MAX_DOCUMENT)))
        if rows is not None:
            registries[target] = grant, rows
    decision = None
    for member in members:
        path = f"{release}/{member['published_filename']}"
        if path not in verified:
            continue
        report.checked(check)
        try:
            asset_id = require_asset_id(policy, member.get("asset_id"), member["sha256"], path)
            if asset_id in seen:
                raise ValueError(f"Duplicate asset ID {asset_id!r} at {path!r}.")
            seen.add(asset_id)
            if member.get("prior_member") is not None and manifest.get("supersedes") is None:
                raise ValueError(f"{path!r} has predecessor evidence without a release archive.")
        except ValueError as exc:
            report.add(check, locations[path], "invalid_asset_identity", detail=str(exc))
            continue
        for target, (grant, rows) in registries.items():
            try:
                mapping = release_registry_mapping(grant, target, manifest, member, path, policy)
                evidence = None
                if "manifest_new_row" in mapping:
                    if decision is None:
                        ref = DecisionRef.model_validate(manifest.get("decision_ref"))
                        decision_path = f"{release}/{OWNER_DECISION_DIR}/{_decision_name(ref.request_id)}"
                        decision = verify_publication_decision(
                            reader.raw(decision_path, DECISION_LIMIT), config.project_id, release, ref,
                        )
                        if decision["publication_intent"]["policy"]["root_binding_sha256"] != _root_binding(
                            reader.fd, config.project_root.path,
                        ):
                            decision = None
                            raise ValueError("The owner decision belongs to a different project directory binding.")
                    if decision["attestation"] != manifest.get("approval"):
                        raise ValueError("The manifest approval differs from the pinned owner decision.")
                    verify_manifest_registry_review(decision["publication_intent"], target, manifest, member, path, mapping)
                    evidence = {"relative_path": manifest_path, "manifest_sha256": manifest_pin, "record": version,
                                "statement": decision["attestation"]["scope"]}
                status = registry_state(rows, target, grant, member, path, version, manifest_evidence=evidence)
                prior = member.get("prior_member")
                if prior:
                    archived = manifest["supersedes"]["archived_files"][prior["published_path"]]
                    if archived != {"archived_path": prior["archived_path"], "sha256": prior["sha256"]}:
                        raise ValueError(f"{path!r} has a predecessor pin that differs from its release archive.")
                if prior and prior["sha256"] != member["sha256"]:
                    mapping = predecessor_grant(grant, target, prior)
                    verify_predecessor(rows, target, member, path, prior, mapping, registered=status == "current")
            except MissingRegistryGrant as exc:
                report.add(check, path, "registry_grant_missing", detail=str(exc))
                continue
            except MissingRegistryMember as exc:
                report.add(check, path, "registry_registration_missing", detail=str(exc))
                continue
            except (OSError, ValueError, KeyError, TypeError) as exc:
                report.add(check, path, "registry_identity_conflict", detail=str(exc))
                continue
            if status == "pending":
                report.add(check, path, "registry_registration_pending", "warning", detail=target)


def verify_panels(reader, report, check, row, path, release, members, locations, pins, verified):
    panels = row["panels"]
    if (not isinstance(panels, list) or not 1 <= len(panels) <= MAX_PANELS
            or any(not isinstance(panel, dict) for panel in panels)):
        raise ValueError("Invalid panel collection.")
    overview = reader.png(locations[path], pins[path])
    if ("width" in row or "height" in row) and overview.size != (row.get("width"), row.get("height")):
        raise ValueError("Derivative dimensions differ.")
    occupied = []
    used_names = set()
    for i, panel in enumerate(panels):
        def compare():
            identity = ("published_filename", "member_id", "angle_degrees")
            if not any(key in panel for key in identity):
                raise ValueError("Panel requires a member identity.")
            matches = [
                item for item in members
                if all(key not in panel or panel[key] == item.get(key) for key in identity)
            ]
            if len(matches) != 1:
                raise ValueError("Panel source identity is missing or ambiguous.")
            name = matches[0]["published_filename"]
            source = f"{release}/{name}"
            if name in used_names:
                raise ValueError("Duplicate panel member.")
            used_names.add(name)
            if panel.get("sha256", pins[source]) != pins[source]:
                raise ValueError("Panel source pin differs.")
            if source not in verified:
                report.add(check, locations[path], "panel_source_unverified", "unavailable", detail=i)
                return
            member = reader.png(locations[source], pins[source])
            box = panel.get("box_xyxy")
            if box is None and "panel_order_degrees" in row:
                if (row["panel_order_degrees"] != [item.get("angle_degrees") for item in panels]
                        or overview.size != (member.width * len(panels), member.height)):
                    raise ValueError("Invalid native strip layout.")
                box = [i * member.width, 0, (i + 1) * member.width, member.height]
            if not isinstance(box, list) or len(box) != 4 or any(type(value) is not int for value in box):
                raise ValueError("Supply exact half-open panel coordinates.")
            x0, y0, x1, y1 = box
            if not (0 <= x0 < x1 <= overview.width and 0 <= y0 < y1 <= overview.height):
                raise ValueError("Panel lies outside the derivative.")
            if any(x0 < bx1 and bx0 < x1 and y0 < by1 and by0 < y1 for bx0, by0, bx1, by1 in occupied):
                raise ValueError("Panel boxes overlap.")
            occupied.append(box)
            panel_image = overview.crop(box)
            resampling = row.get("resampling", "none")
            if resampling == "LANCZOS":
                member = member.resize(panel_image.size, Image.Resampling.LANCZOS)
            elif resampling not in ("none", None):
                report.add(check, locations[path], "unsupported_panel_resampling", "unavailable", detail=i)
                return
            if (member.mode not in NATIVE_MODES or member.mode != panel_image.mode or member.size != panel_image.size
                    or member.info.get("icc_profile") != overview.info.get("icc_profile")
                    or member.info.get("transparency") != overview.info.get("transparency")
                    or member.tobytes() != panel_image.tobytes()):
                raise ValueError("Reopened panel differs from its member.")

        attempt(report, check, locations[path], "panel_content_or_geometry_mismatch", compare, detail=i)


def archive_pointer(release, pointer):
    version = pointer if isinstance(pointer, str) else pointer["release_version"]
    if not isinstance(version, str) or not ARCHIVE_VERSION.fullmatch(version):
        raise ValueError("Malformed archived release version.")
    folder = f"{release}/Approved/{version}"
    path = f"{folder}/{CURRENT_MANIFEST}"
    if isinstance(pointer, dict) and (
        pointer.get("archive_path", folder) != folder or pointer.get("archived_manifest_path", path) != path
    ):
        raise ValueError("Archived path escapes its declared release and version.")
    return version, folder, path


def verify_archive(reader, report, config, release, pointer, seen, successor):
    check = "release_archive"
    active_path = f"{release}/{CURRENT_MANIFEST}"
    parts = _path_parts(release)
    version, folder, path = archive_pointer(release, pointer)
    if version in seen:
        raise ValueError("Archive chain contains a repeated version.")
    seen.add(version)
    authorize_release_file(config, parts, folder)
    authorize_release_file(config, parts, path)
    declared = pointer if isinstance(pointer, dict) else {}
    expected = declared.get("archived_manifest_sha256")
    grant = config.validation.legacy_archive_manifest_pins.get(release, {}).get(path)
    rows = declared.get("archived_files")
    if expected is not None and grant is not None and expected != grant:
        report.add(check, path, "archive_manifest_pin_conflict")
        return None
    if expected is None and not isinstance(rows, dict):
        expected = grant
    if expected is None:
        report.add(check, path, "archive_manifest_pin_unavailable", "unavailable")
    if isinstance(rows, list) and expected is None:
        # Some Daisy releases predate manifests. Reopen their explicitly pinned files.
        locations = set()
        for row in rows:
            reader.budget.entry()
            location = f"{folder}/{_basename(row['filename'])}"
            if row["archived_path"] != location or location in locations:
                raise ValueError("Invalid legacy archived file location.")
            authorize_release_file(config, parts, location)
            locations.add(location)
            attempt(report, check, location, "legacy_archived_payload_mismatch",
                    lambda: reader.digest(location, row["sha256"]))
        # An archived manifest, if present, still provides additional member evidence.
        try:
            reader.raw(path)
        except FileNotFoundError:
            return None
    archived = attempt(report, check, path, "archived_manifest_invalid",
                       lambda: release_manifest(reader, path, release, expected))
    if archived is None:
        return None
    if archived[1] != version:
        raise ValueError("Archive version differs from archived manifest.")
    calculated = _archive_spec(parts, version, archived[3], archived[4])
    if "asset_id_policy" in successor:
        for member in successor["members"]:
            matches = [prior for prior in archived[2] if logical_member_id(prior) == logical_member_id(member)]
            expected_prior = predecessor_record(release, matches[0], calculated) if len(matches) == 1 else None
            if len(matches) > 1 or member.get("prior_member") != expected_prior:
                report.add(check, path, "archive_member_identity_mismatch", detail=member["published_filename"])
    archived_files = calculated["archived_files"]
    if isinstance(rows, dict):
        for key in calculated:
            if declared.get(key) != calculated[key]:
                report.add(check, path, "archive_inventory_mismatch", detail=key)
        index_path = f"{folder}/{ARCHIVE_INDEX}"
        authorize_release_file(config, parts, index_path)

        def verify_index():
            index = reader.json(index_path)
            if not isinstance(index, dict):
                raise ValueError("Archive index must be an object.")
            _validate_sha256(index.pop("plan_sha256"))
            if index != calculated:
                raise ValueError("Archive index differs from its independently derived layout.")
            expected_files = {path, index_path} | {row["archived_path"] for row in archived_files.values()}
            expected_dirs = {
                parent.as_posix() for file in expected_files for parent in PurePosixPath(file).parents
                if parent.as_posix().startswith(folder + "/")
            }
            for entry, kind in reader.entries(folder):
                if (kind == "file" and entry in expected_files
                        or kind == "directory" and entry in expected_dirs):
                    continue
                report.add(check, index_path, "unexpected_archive_entry")

        attempt(report, check, index_path, "archive_index_invalid", verify_index)
    elif isinstance(rows, list):
        expected_rows = {(row["archived_path"], row["sha256"]) for row in archived_files.values()}
        observed = set()
        for row in rows:
            reader.budget.entry()
            observed.add((row["archived_path"], row["sha256"]))
        if expected_rows != observed or len(rows) != len(observed):
            report.add(check, active_path, "legacy_archive_inventory_mismatch", detail=version)
    elif rows is not None:
        report.add(check, active_path, "invalid_archive_inventory", detail=version)
    verify_payloads(reader, report, config, release, archived, check, archive=archived_files)
    return archived[0]


def release_checks(reader, report, config, release):
    check = "active_release"
    path = f"{release}/{CURRENT_MANIFEST}"

    def open_active():
        authorize_release_file(config, _path_parts(release), path)
        return release_manifest(reader, path, release)

    active = attempt(report, check, path, "active_manifest_invalid", open_active)
    if active is None:
        report.add("release_panels", path, "active_manifest_unverified", "unavailable")
        report.add("release_archive", path, "active_manifest_unverified", "unavailable")
        return
    verify_payloads(reader, report, config, release, active, check)
    report.check("release_archive")
    successor = active[0]
    seen = {active[1]}
    while successor is not None and (pointer := successor.get("supersedes")) is not None:
        if len(seen) > MAX_ARCHIVES:
            report.add("release_archive", path, "archive_chain_limit", "unavailable")
            break
        successor = attempt(report, "release_archive", path, "invalid_archive_pointer",
                            lambda: verify_archive(reader, report, config, release, pointer, seen, successor))
    try:
        if sha256(reader.raw(path)).hexdigest() != active[4]:
            report.add(check, path, "active_manifest_changed", "unavailable")
    except BudgetExhausted as exc:
        report.add(check, path, "check_budget_exhausted", "unavailable", detail=str(exc))
        raise
    except DATA_ERRORS:
        report.add(check, path, "active_manifest_reread_failed", "unavailable")
