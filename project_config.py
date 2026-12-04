"""Load one operator-owned project and job binding."""

import json
import os
import re
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator

from approval_set import CURRENT_MANIFEST, _check_alias, _checked_directory, _name_key, _path_parts
from artifact_io import _DIRECTORY, _parts, _read_file, _validate_sha256
from artifact_source import _check_evidence_text
from guide_ack import GuideOperation
from project_governance import GovernancePolicy, validate_governance
from project_validation_checks import ARCHIVE_VERSION, FILE_LIMIT, MAX_ENTRIES, MAX_READ_BYTES, path_parts
from publication_identity import AssetIdPolicy

CONFIG_LIMIT = 1024 * 1024
PORTABLE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


def validate_asset_id(asset_id):
    """Accept portable IDs and exact relative PNG IDs used by Asset MCP."""
    if PORTABLE_ID.fullmatch(asset_id):
        return
    if len(asset_id) <= 240 and asset_id.endswith(".png") and all(
        part not in {".", ".."} and re.fullmatch(r"[A-Za-z0-9_.-]+", part)
        for part in asset_id.split("/")
    ):
        return
    raise ValueError("Supply a portable short ID or an exact Asset MCP relative PNG ID.")


class AssetMapping(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    project_path: str
    sha256: str
    authority: str | dict[str, str] | None = None
    authority_scope: str | None = None
    authority_status: str | None = None


class EvidenceBundles(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    qc_root: str
    groups: dict[str, str]
    generated_markdown: StrictBool = False
    automatic: StrictBool | None = None


class ProtectedPreviewPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    max_response_bytes: Annotated[int, Field(strict=True, ge=4096, le=8 * 1024 * 1024)] = 2 * 1024 * 1024
    max_image_blocks: Annotated[int, Field(strict=True, ge=0, le=32)] = 8


class ValidationWorkBudget(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    max_entries: Annotated[int, Field(strict=True, ge=1, le=100_000)] = MAX_ENTRIES
    max_read_bytes: Annotated[int, Field(strict=True, ge=1, le=64 * 1024**3)] = MAX_READ_BYTES
    max_hash_file_bytes: Annotated[int, Field(strict=True, ge=1, le=16 * 1024**3)] = FILE_LIMIT


class ValidationPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    repository: StrictBool = False
    release_roots: list[str] = Field(default_factory=list, max_length=64)
    external_derivatives: dict[str, dict[str, str]] = Field(default_factory=dict)
    legacy_archive_manifest_pins: dict[str, dict[str, str]] = Field(default_factory=dict)
    work_budget: ValidationWorkBudget = Field(default_factory=ValidationWorkBudget)
    source_root: str | None = None
    transport_root: str | None = None


class ConfigFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: str
    job_id: str
    project_root: str
    candidate_dirs: list[str]
    qc_dirs: list[str]
    revision_roots: list[str]
    assets: dict[str, AssetMapping] | None = None
    registry_paths: list[str] = Field(default_factory=list, max_length=128)
    allow_markdown: StrictBool = False
    allow_project_lifecycle: StrictBool = False
    publication_version_token: Literal["legacy", "dotted", "undotted"] = "legacy"
    publication_asset_id_policy: AssetIdPolicy | None = None
    external_release_derivatives: dict[str, dict[str, str]] = Field(default_factory=dict)
    evidence_bundles: EvidenceBundles | None = None
    governance: GovernancePolicy | None = None
    validation: ValidationPolicy | None = None
    protected_preview: ProtectedPreviewPolicy = Field(default_factory=ProtectedPreviewPolicy)
    guide_acknowledgment: dict[GuideOperation, GuideOperation] = Field(default_factory=dict)

    @field_validator("guide_acknowledgment")
    @classmethod
    def canonical_guide_selectors(cls, operations):
        if any(operation != selector for operation, selector in operations.items()):
            raise ValueError("Configure each guarded write with its own canonical tool guide selector.")
        return operations


@dataclass(frozen=True)
class BoundDirectory:
    path: Path
    identity: tuple[int, int]

    @contextmanager
    def open(self):
        """Reopen the original directory without following substituted links."""
        with _absolute_directory(self.path) as fd:
            if _directory_identity(fd) != self.identity:
                raise ValueError("The configured directory changed. Ask the operator to restore the job binding.")
            yield fd


@dataclass(frozen=True)
class ProjectConfig:
    project_id: str
    job_id: str
    project_root: BoundDirectory
    job_root: BoundDirectory
    candidate_dirs: tuple[str, ...]
    qc_dirs: tuple[str, ...]
    revision_roots: tuple[str, ...]
    assets: dict[str, AssetMapping]
    registry_paths: tuple[str, ...] = ()
    allow_markdown: bool = False
    allow_project_lifecycle: bool = False
    publication_version_token: str = "legacy"
    publication_asset_id_policy: AssetIdPolicy | None = None
    external_release_derivatives: dict[str, dict[str, str]] = field(default_factory=dict)
    evidence_bundles: EvidenceBundles | None = None
    governance: GovernancePolicy | None = None
    validation: ValidationPolicy | None = None
    protected_preview: ProtectedPreviewPolicy = field(default_factory=ProtectedPreviewPolicy)
    guide_acknowledgment: dict[GuideOperation, GuideOperation] = field(default_factory=dict)


def _directory_identity(fd):
    info = os.fstat(fd)
    return info.st_dev, info.st_ino


@contextmanager
def _absolute_directory(path):
    fd = os.open("/", _DIRECTORY)
    try:
        with _checked_directory(fd, path.parts[1:]) as child:
            yield child
    finally:
        os.close(fd)


def _control_path(value):
    path = Path(value).absolute()
    if path.anchor != "/" or any(part == ".." for part in path.parts[1:]):
        raise ValueError("Use an unambiguous directory or configuration file path.")
    return path


def _bind_directory(path):
    identities = []
    fd = os.open("/", _DIRECTORY)
    try:
        identities.append(_directory_identity(fd))
        for part in path.parts[1:]:
            _check_alias(fd, part)
            child = os.open(part, _DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
            identities.append(_directory_identity(fd))
    finally:
        os.close(fd)
    return BoundDirectory(path, identities[-1]), set(identities)


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Supply unique JSON keys in the project configuration.")
    return result


def _load_fields(path, model=ConfigFields):
    try:
        with _absolute_directory(path.parent) as fd:
            _check_alias(fd, path.name)
            raw = _read_file(fd, _parts(path.name), CONFIG_LIMIT)
        return model.model_validate(json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object))
    except (OSError, ValueError, RecursionError) as exc:
        raise ValueError("Supply a readable project configuration with the documented JSON fields, without aliases or symlinks.") from exc


def _validate_project_dirs(root_fd, groups):
    spellings = {}
    for group in groups:
        if len(set(group)) != len(group):
            raise ValueError("List each configured directory once per group.")
        for path in group:
            parts = _path_parts(path)
            for index in range(1, len(parts) + 1):
                prefix = tuple(parts[:index])
                normalized = tuple(map(_name_key, prefix))
                if spellings.setdefault(normalized, prefix) != prefix:
                    raise ValueError("Use one spelling for each configured directory and its parents.")
            try:
                with _checked_directory(root_fd, parts):
                    pass
            except FileNotFoundError:
                # Authorized destinations may be created later.
                continue


def _validate_external_derivatives(grants, release_roots, directory_groups):
    directories = [tuple(map(_name_key, _path_parts(path)))
                   for group in directory_groups for path in group]
    files = set()
    parents = set()
    for release, paths in grants.items():
        if release not in release_roots:
            raise ValueError("External derivative grants must name an exact revision_roots entry.")
        for path, digest in paths.items():
            parts = tuple(map(_name_key, _path_parts(path)))
            _validate_sha256(digest)
            for directory in directories:
                depth = min(len(parts), len(directory))
                if parts[:depth] == directory[:depth]:
                    raise ValueError("An external derivative grant overlaps a configured directory.")
            prefixes = {parts[:depth] for depth in range(1, len(parts))}
            if parts in files or parts in parents or prefixes & files:
                raise ValueError("Each external derivative path must belong to one release without aliases or overlaps.")
            files.add(parts)
            parents.update(prefixes)


def load_project_config(config_path, edit_root):
    """Validate operator paths, ids, directory lists and optional asset pins at startup."""
    try:
        config_path = _control_path(config_path)
        fields = _load_fields(config_path)
        if not all(PORTABLE_ID.fullmatch(value) for value in (fields.project_id, fields.job_id)):
            raise ValueError("Use portable project_id and job_id identifiers of 1–64 characters.")
        if not Path(fields.project_root).is_absolute():
            raise ValueError("Supply an absolute project_root directory.")
        project_root, project_ancestors = _bind_directory(_control_path(fields.project_root))
        job_root, job_ancestors = _bind_directory(_control_path(edit_root))
        if project_root.identity in job_ancestors or job_root.identity in project_ancestors:
            raise ValueError("Choose disjoint project and job root directories.")
        _, config_ancestors = _bind_directory(config_path.parent)
        if {project_root.identity, job_root.identity} & config_ancestors:
            raise ValueError("Keep the operator configuration outside both the project and job roots.")

        directory_groups = (fields.candidate_dirs, fields.qc_dirs, fields.revision_roots)
        bundles = fields.evidence_bundles
        if bundles:
            if not any(bundles.qc_root.startswith(qc + "/") for qc in fields.qc_dirs):
                raise ValueError("Choose a dedicated evidence_bundles.qc_root below a configured QC directory.")
            if not 1 <= len(bundles.groups) <= 32 or any(
                not PORTABLE_ID.fullmatch(group) for group in bundles.groups
            ):
                raise ValueError("Configure 1–32 portable evidence group names.")
            group_paths = [[_name_key(part) for part in _path_parts(path)] for path in bundles.groups.values()]
            if len({_name_key(group) for group in bundles.groups}) != len(bundles.groups) or any(
                left[:len(right)] == right
                for index, left in enumerate(group_paths)
                for other, right in enumerate(group_paths) if index != other
            ):
                raise ValueError("Use distinct evidence group names and non-overlapping group directories.")
            directory_groups += ([bundles.qc_root],)
        with project_root.open() as fd:
            _validate_project_dirs(fd, directory_groups)
        if fields.external_release_derivatives and not fields.allow_project_lifecycle:
            raise ValueError("External derivative grants require allow_project_lifecycle.")
        _validate_external_derivatives(fields.external_release_derivatives, fields.revision_roots, directory_groups)
        validation = fields.validation
        if validation:
            releases = validation.release_roots
            if len(set(releases)) != len(releases) or not set(releases).issubset(fields.revision_roots):
                raise ValueError("Validation release grants must be distinct exact revision_roots entries.")
            _validate_external_derivatives(validation.external_derivatives, releases, directory_groups)
            for release, pins in validation.legacy_archive_manifest_pins.items():
                if release not in releases:
                    raise ValueError("Legacy archive manifest pins require an exact validation release grant.")
                for path, digest in pins.items():
                    parts = path_parts(path)
                    if (parts[:-3] != _path_parts(release) or parts[-3:-2] != ["Approved"]
                            or not ARCHIVE_VERSION.fullmatch(parts[-2]) or parts[-1] != CURRENT_MANIFEST):
                        raise ValueError("Pin the exact Approved/<version>/SET_MANIFEST.json under the granted release.")
                    _validate_sha256(digest)
            for value in (validation.source_root, validation.transport_root):
                if value is None:
                    continue
                path = _control_path(value)
                if not Path(value).is_absolute() or any(
                    path.is_relative_to(bound.path) or bound.path.is_relative_to(path)
                    for bound in (project_root, job_root)
                ):
                    raise ValueError("Use absolute source and transport roots disjoint from the project and job.")
        assets = fields.assets or {}
        if len({_name_key(asset_id) for asset_id in assets}) != len(assets):
            raise ValueError("Use distinct asset IDs, including after case normalization.")
        for asset_id, asset in assets.items():
            validate_asset_id(asset_id)
            _path_parts(asset.project_path)
            _validate_sha256(asset.sha256)
            for metadata in (asset.authority, asset.authority_scope, asset.authority_status):
                _check_evidence_text(metadata)
        registry_keys = []
        for path in fields.registry_paths:
            parts = _path_parts(path)
            if PurePosixPath(parts[-1]).suffix not in {".json", ".md"}:
                raise ValueError("Configure project registry paths as JSON or Markdown files.")
            registry_keys.append(tuple(map(_name_key, parts)))
        if len(set(registry_keys)) != len(registry_keys):
            raise ValueError("Configure distinct registry paths with exact spelling.")
        config = ProjectConfig(
            project_id=fields.project_id,
            job_id=fields.job_id,
            project_root=project_root,
            job_root=job_root,
            candidate_dirs=tuple(fields.candidate_dirs),
            qc_dirs=tuple(fields.qc_dirs),
            revision_roots=tuple(fields.revision_roots),
            assets=assets,
            registry_paths=tuple(fields.registry_paths),
            allow_markdown=fields.allow_markdown,
            allow_project_lifecycle=fields.allow_project_lifecycle,
            publication_version_token=fields.publication_version_token,
            publication_asset_id_policy=fields.publication_asset_id_policy,
            external_release_derivatives=fields.external_release_derivatives,
            evidence_bundles=bundles,
            governance=fields.governance,
            validation=validation,
            protected_preview=fields.protected_preview,
            guide_acknowledgment=fields.guide_acknowledgment,
        )
        validate_governance(config)
        return config
    except (OSError, UnicodeError) as exc:
        raise ValueError("Choose readable operator directories without aliases or symlinks.") from exc
