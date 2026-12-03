"""Resolve encoded-content identities and exact release registry mappings."""

import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

from approval_set import _json_object, _name_key, _path_parts
from artifact_io import _validate_sha256


class AssetIdPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    scheme: Literal["sha256"]
    prefix: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")]

    def asset_id(self, digest):
        _validate_sha256(digest)
        return self.prefix + digest


def identity_policy(config):
    return config.publication_asset_id_policy if config is not None else None



def require_configured_identity_policy(config, release, predecessors, selected):
    """Recognize legacy content identities without guessing a project policy."""
    if config is None or identity_policy(config) is not None:
        return

    def content_addressed(asset_id, digest):
        return isinstance(asset_id, str) and bool(digest) and asset_id.endswith(digest)

    destinations = {f"{release}/{row['published_filename']}": row["sha256"] for row in selected}
    existing = any(content_addressed(row.get("asset_id"), row["sha256"]) for row in predecessors)
    granted = any(
        content_addressed(asset_id, destinations[path])
        for grant in release_grants(config, release).values()
        for asset_id, paths in grant.rows.items()
        for path in paths if path in destinations
    )
    if existing or granted:
        raise ValueError("Configure publication_asset_id_policy for the content-addressed release before approval.")


def manifest_policy(manifest, config, *, historical=False):
    """Unmarked manifests predate the opt-in policy and remain readable."""
    if "asset_id_policy" not in manifest:
        return None
    policy = AssetIdPolicy.model_validate(manifest["asset_id_policy"])
    if not historical and policy != identity_policy(config):
        raise ValueError("The manifest asset ID policy differs from the configured publication_asset_id_policy.")
    return policy


def require_asset_id(policy, declared, digest, path):
    expected = policy.asset_id(digest)
    if declared != expected:
        raise ValueError(f"{path!r} must use asset ID {expected!r} for its verified encoded SHA-256.")
    return expected


def release_grants(config, release):
    if config.governance is None:
        return {}
    return {target: grant for target, grant in config.governance.release_registries.items()
            if grant.release_root == release}


class MissingRegistryGrant(ValueError):
    """The operator has not granted an exact registry destination."""


def grant_id(grant, target, path, expected=None):
    """Match the exact path and spelling and reject case aliases or competing IDs."""
    matches = [(asset_id, candidate) for asset_id, paths in grant.rows.items() for candidate in paths
               if _name_key(candidate) == _name_key(path)]
    if not matches:
        suffix = f" for asset ID {expected!r}." if expected else " for its predecessor asset ID."
        raise MissingRegistryGrant(f"Grant {path!r} in {target!r}" + suffix)
    granted, spelling = matches[0]
    if (len(matches) != 1 or spelling != path or (expected is not None and granted != expected)
            or any(key != granted and _name_key(key) == _name_key(granted) for key in grant.rows)):
        suffix = f" Use exact asset ID {expected!r}." if expected is not None else ""
        raise ValueError(f"Resolve conflicting registry grants for {path!r} in {target!r}." + suffix)
    return granted


def _reject_constant(value):
    raise ValueError(f"Invalid registry JSON value {value!r}.")


def registry_rows(raw):
    rows = json.loads(raw.decode("utf-8"), object_pairs_hook=_json_object, parse_constant=_reject_constant)
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("Use a JSON registry array of objects.")
    return rows


def registry_member(rows, target, asset_id, path, digest):
    """Resolve conflicts by ID, encoded SHA-256, or destination path together."""
    matches = [row for row in rows
               if (isinstance(row.get("sha256"), str) and row["sha256"].casefold() == digest)
               or (isinstance(row.get("asset_id"), str) and _name_key(row["asset_id"]) == _name_key(asset_id))
               or (isinstance(row.get("relative_path"), str) and _name_key(row["relative_path"]) == _name_key(path))]
    if not matches:
        return None
    row = matches[0]
    location = row.get("relative_path")
    if (len(matches) != 1 or row.get("asset_id") != asset_id or row.get("sha256") != digest
            or not isinstance(location, str)
            or (_name_key(location) == _name_key(path) and location != path)
            or any(other is not row and isinstance(other.get("relative_path"), str)
                   and _name_key(other["relative_path"]) == _name_key(location) for other in rows)):
        raise ValueError(f"Reconcile conflicting ID, SHA-256 or path in {target!r} for {asset_id!r} at {path!r}.")
    return row


APPROVED_REGISTRY_STATES = ("APPROVED", "APPROVED_WITH_LIMITATIONS", "APPROVED_REGIONAL_ONLY")
WORKING_REGISTRY_STATES = ("CANDIDATE", "PROVISIONAL", "QC", "PENDING_APPROVAL")


class MissingRegistryMember(ValueError):
    """No registry row or exact authorization to create it."""


def registry_state(rows, target, grant, member, path, version=None):
    """Return whether registration is current or a permitted transition is pending."""
    asset_id, digest = member["asset_id"], member["sha256"]
    row = registry_member(rows, target, asset_id, path, digest)
    prior = member.get("prior_member") or {}
    same_bytes = prior.get("sha256") == digest
    if row is None:
        if asset_id in grant.new_rows and not same_bytes:
            return "pending"
        raise MissingRegistryMember(f"Register {asset_id!r} in {target!r} or grant a new row at {path!r}.")
    location = row["relative_path"]
    status = row.get("approval_status")
    if (row.get("filename") == _path_parts(location)[-1] and "superseded_by" in row
            and row["superseded_by"] is None
            and all(isinstance(row.get(key), list) for key in
                    ("approved_scope", "approval_evidence", "approved_applications", "supersedes"))):
        if (version is not None and location == path and status in APPROVED_REGISTRY_STATES
                and row.get("version") == version):
            return "current"
        if same_bytes and location == prior.get("published_path") and status in APPROVED_REGISTRY_STATES:
            return "pending"
        if (not same_bytes and status in WORKING_REGISTRY_STATES
                and all(row.get(key) == [] for key in
                        ("approved_scope", "approval_evidence", "approved_applications", "supersedes"))):
            return "pending"
    raise ValueError(f"Reconcile registry path, status and relationships in {target!r} for {asset_id!r} at {path!r}.")


def logical_member_id(member):
    return member.get("member_id", member.get("view", member.get("member")))


def predecessor_record(release, member, archive):
    path = f"{release}/{member['published_filename']}"
    return {
        "published_path": path, **archive["archived_files"][path],
        **({"asset_id": member["asset_id"]} if "asset_id" in member else {}),
    }


def predecessor_grant(grant, target, prior):
    path = prior["archived_path"]
    return {"path": path, "asset_id": grant_id(grant, target, path, prior.get("asset_id"))}


def verify_predecessor(rows, target, member, path, prior, mapping, *, registered):
    old_id = mapping["asset_id"]
    old_path = mapping["path"] if registered else prior["published_path"]
    row = registry_member(rows, target, old_id, old_path, prior["sha256"])
    if row is not None and row["relative_path"] == old_path and row.get("filename") == _path_parts(old_path)[-1]:
        if registered:
            successor = registry_member(rows, target, member["asset_id"], path, member["sha256"])
            if (row.get("approval_status") == "SUPERSEDED" and row.get("superseded_by") == member["asset_id"]
                    and successor is not None and successor.get("supersedes") == [old_id]):
                return
        elif (row.get("approval_status") in APPROVED_REGISTRY_STATES and "superseded_by" in row
              and row["superseded_by"] is None and row.get("approved_scope") and row.get("approval_evidence")
              and not any(isinstance(item.get("relative_path"), str)
                          and _name_key(item["relative_path"]) == _name_key(mapping["path"]) for item in rows)):
            return
    raise ValueError(f"Reconcile predecessor {old_id!r} at {old_path!r} and its release relationship in {target!r}.")
