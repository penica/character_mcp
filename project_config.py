"""Load one operator-owned project and job binding."""

import json
import os
import re
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict, StrictBool

from approval_set import _check_alias, _checked_directory, _name_key, _path_parts
from artifact_io import _DIRECTORY, _parts, _read_file, _validate_sha256
from artifact_source import _check_evidence_text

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


class ConfigFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: str
    job_id: str
    project_root: str
    candidate_dirs: list[str]
    qc_dirs: list[str]
    revision_roots: list[str]
    assets: dict[str, AssetMapping] | None = None
    allow_markdown: StrictBool = False
    allow_project_lifecycle: StrictBool = False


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
    allow_markdown: bool = False
    allow_project_lifecycle: bool = False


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


def _load_fields(path):
    try:
        with _absolute_directory(path.parent) as fd:
            _check_alias(fd, path.name)
            raw = _read_file(fd, _parts(path.name), CONFIG_LIMIT)
        return ConfigFields.model_validate(json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object))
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
        with project_root.open() as fd:
            _validate_project_dirs(fd, directory_groups)
        assets = fields.assets or {}
        if len({_name_key(asset_id) for asset_id in assets}) != len(assets):
            raise ValueError("Use distinct asset IDs, including after case normalization.")
        for asset_id, asset in assets.items():
            validate_asset_id(asset_id)
            _path_parts(asset.project_path)
            _validate_sha256(asset.sha256)
            for metadata in (asset.authority, asset.authority_scope, asset.authority_status):
                _check_evidence_text(metadata)
        return ProjectConfig(
            project_id=fields.project_id,
            job_id=fields.job_id,
            project_root=project_root,
            job_root=job_root,
            candidate_dirs=tuple(fields.candidate_dirs),
            qc_dirs=tuple(fields.qc_dirs),
            revision_roots=tuple(fields.revision_roots),
            assets=assets,
            allow_markdown=fields.allow_markdown,
            allow_project_lifecycle=fields.allow_project_lifecycle,
        )
    except (OSError, UnicodeError) as exc:
        raise ValueError("Choose readable operator directories without aliases or symlinks.") from exc
