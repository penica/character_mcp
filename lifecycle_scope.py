"""Path authorization for approval and publication on an opted-in project."""

from contextlib import contextmanager, nullcontext
import os
import re

from approval_set import REVIEW_MANIFEST, _name_key, _path_parts
from artifact_io import _DIRECTORY
from project_export import project_directory_lock


def project_scope(config, project_id, release_root):
    if project_id is None:
        return None
    if config is None or not config.allow_project_lifecycle or project_id != config.project_id:
        raise ValueError("Use the configured project_id on an endpoint authorized for project lifecycle calls.")
    if release_root not in config.revision_roots:
        raise ValueError("Use an exact authorized revision_roots entry.")
    return config


@contextmanager
def open_lifecycle_root(root, scope, execution):
    if scope is not None:
        with scope.project_root.open() as fd:
            with project_directory_lock(fd) if execution == "write" else nullcontext():
                yield fd
    else:
        fd = os.open(root, _DIRECTORY)
        try:
            yield fd
        finally:
            os.close(fd)


def authorize_working(scope, working):
    if "/".join(working) not in scope.candidate_dirs:
        raise ValueError("Use an exact authorized candidate_dirs entry for project review.")


def authorize_review(scope, path, version):
    parts = _path_parts(path)
    if (len(parts) < 5 or parts[-4:-2] != ["_For_Approval", version]
            or not re.fullmatch(r"[0-9a-f]{64}", parts[-2]) or parts[-1] != REVIEW_MANIFEST):
        raise ValueError("Use a sealed review manifest under an authorized candidate directory.")
    authorize_working(scope, parts[:-4])


def authorize_release_file(scope, release, path):
    parts = _path_parts(path)
    if parts[:len(release)] != release or len(parts) <= len(release):
        raise ValueError(f"Lifecycle file {path!r} must be inside the authorized release directory.")
    keys = list(map(_name_key, parts))
    other_roots = (*scope.candidate_dirs, *scope.qc_dirs, *scope.revision_roots)
    for folder in other_roots:
        prefix = _path_parts(folder)
        if prefix == release:
            continue
        shared_depth = min(len(keys), len(prefix))
        if keys[:shared_depth] == list(map(_name_key, prefix[:shared_depth])):
            raise ValueError(f"Lifecycle file {path!r} overlaps a separately configured directory.")


def authorize_publication_file(scope, release, path, digest):
    parts = _path_parts(path)
    if parts[:len(release)] == release:
        authorize_release_file(scope, release, path)
        return
    grants = scope.external_release_derivatives.get("/".join(release), {})
    if path not in grants:
        raise ValueError(
            f"Lifecycle file {path!r} must be inside the authorized release directory "
            "or explicitly configured as an external derivative for this release."
        )
    if grants[path] != digest:
        raise ValueError(f"The operator-authorized external derivative SHA-256 differs for {path!r}.")
