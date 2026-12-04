"""Read explicitly named Blender workspace export catalogs."""

from contextlib import contextmanager
import json
import os
import re
import stat

from exchange_transport import MAX_ARTIFACTS, MAX_MANIFEST_BYTES, MAX_PACKET_BYTES, canonical, digest

SAFE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}")
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
CATALOG = "exchange-source.json"
ROLES = {
    "beauty", "clay", "studio", "reference", "transparent", "alpha", "float_depth",
    "relative_depth", "camera_normals", "world_normals", "object_segmentation",
    "material_segmentation", "silhouette", "regional_mask_proposal", "protection_mask_proposal",
    "exclusion_mask_proposal", "garment_coverage", "hair_coverage", "occlusion_mask",
    "camera", "pose", "pose_conditioning", "structural_manifest", "scene",
}
EXTENSIONS = {".png", ".json", ".raw", ".f32le", ".f64le", ".u32le"}


def basename(name):
    if not isinstance(name, str) or not SAFE.fullmatch(name) or name.endswith("."):
        raise ValueError("Use a portable logical filename or source ID.")
    return name


@contextmanager
def directory(root, source_id):
    root_fd = os.open(root, DIRECTORY)
    try:
        view_fd = os.open(basename(source_id), DIRECTORY, dir_fd=root_fd)
        try:
            yield view_fd
        finally:
            os.close(view_fd)
    finally:
        os.close(root_fd)


def read_regular(fd, name, limit):
    path = os.open(basename(name), os.O_NOFOLLOW | os.O_PATH, dir_fd=fd)
    try:
        before = os.fstat(path)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > limit:
            raise ValueError("Use a regular single-link workspace artifact within the byte limit.")
        with open(f"/proc/self/fd/{path}", "rb") as stream:
            data = stream.read(before.st_size + 1)
            after = os.fstat(stream.fileno())
        if len(data) != before.st_size or before.st_mtime_ns != after.st_mtime_ns or before.st_ctime_ns != after.st_ctime_ns:
            raise ValueError("Workspace artifact changed during read. Refresh its exact source pin.")
        return data
    finally:
        os.close(path)


def source_catalog(root, source_id):
    """Read a producer-authored catalog from one approved export directory."""
    with directory(root, source_id) as fd:
        raw = read_regular(fd, CATALOG, MAX_MANIFEST_BYTES)
    catalog = json.loads(raw)
    if not isinstance(catalog, dict) or catalog.keys() != {"metadata", "artifacts"} or canonical(catalog) != raw:
        raise ValueError("Use a canonical workspace export catalog.")
    if not isinstance(catalog["metadata"], dict) or not isinstance(catalog["artifacts"], list):
        raise ValueError("Provide metadata and an ordered artifact array in the workspace catalog.")
    rows = catalog["artifacts"]
    if not 1 <= len(rows) <= MAX_ARTIFACTS:
        raise ValueError("Workspace catalog has an unsupported artifact count.")
    names = set()
    for row in rows:
        if not isinstance(row, dict) or row.keys() != {"name", "role", "sha256", "size_bytes", "metadata"}:
            raise ValueError("Workspace catalog artifact fields are invalid.")
        name = basename(row["name"])
        if (name in names or "." not in name or "." + name.rsplit(".", 1)[1] not in EXTENSIONS
                or not isinstance(row["role"], str) or row["role"] not in ROLES
                or not isinstance(row["metadata"], dict)
                or not isinstance(row["sha256"], str) or not re.fullmatch(r"[a-f0-9]{64}", row["sha256"])
                or type(row["size_bytes"]) is not int or not 1 <= row["size_bytes"] <= MAX_PACKET_BYTES):
            raise ValueError("Workspace catalog contains an invalid role, format, duplicate name or pin.")
        names.add(name)
    return catalog, digest(raw)


def selected_sources(root, source_id, expected_catalog_sha256, selected=None):
    """Revalidate catalog and payload pins and return ordered bytes for one view."""
    catalog, pin = source_catalog(root, source_id)
    if pin != expected_catalog_sha256:
        raise ValueError("Workspace catalog changed. Discover and plan with its new pin.")
    by_name = {row["name"]: row for row in catalog["artifacts"]}
    names = list(by_name) if selected is None else selected
    if not names or len(set(names)) != len(names) or any(name not in by_name for name in names):
        raise ValueError("Select distinct advertised artifact names in the desired order.")
    rows = [by_name[name] for name in names]
    if sum(row["size_bytes"] for row in rows) > MAX_PACKET_BYTES:
        raise ValueError("This selection exceeds the transport budget. Split it into smaller packets.")
    outputs = {}
    with directory(root, source_id) as fd:
        for row in rows:
            name = row["name"]
            data = read_regular(fd, name, row["size_bytes"])
            if len(data) != row["size_bytes"] or digest(data) != row["sha256"]:
                raise ValueError(f"Exact hash or size changed for workspace artifact {name}.")
            outputs[name] = data
    return rows, outputs, catalog["metadata"]


def list_sources(root, offset, limit):
    """List bounded metadata for producer-catalogued sources under the authorized root."""
    if type(offset) is not int or type(limit) is not int or not 0 <= offset <= 4096 or not 1 <= limit <= 64:
        raise ValueError("Use a source offset from 0 to 4096 and a page size from 1 to 64.")
    names = []
    with os.scandir(root) as entries:
        for index, entry in enumerate(entries):
            if index >= 4096:
                raise ValueError("The export directory exceeds its inventory limit. Use a scoped export directory.")
            if SAFE.fullmatch(entry.name) and entry.is_dir(follow_symlinks=False):
                names.append(entry.name)
    rows = []
    for name in sorted(names):
        try:
            catalog, pin = source_catalog(root, name)
        except (OSError, ValueError):
            continue
        rows.append({"source_id": name, "catalog_sha256": pin, "metadata": catalog["metadata"],
                     "artifact_count": len(catalog["artifacts"]),
                     "size_bytes": sum(item["size_bytes"] for item in catalog["artifacts"])})
    return {"sources": rows[offset:offset + limit], "total": len(rows),
            "next_offset": offset + limit if offset + limit < len(rows) else None}


def make_catalog_packet(config, transfer_id, source_id, source_pin, selected):
    rows, data, source_metadata = selected_sources(config.workspace_exports, source_id, source_pin, selected)
    manifest = {
        "schema": "mcp-artifact-transfer/v1", "transfer_id": transfer_id, "source_service": "blender",
        "source_build": config.source_build, "source_workspace": config.workspace_id,
        "destination": config.destination, "artifacts": rows,
        "metadata": {**source_metadata, "workspace_source_id": source_id, "catalog_sha256": source_pin},
    }
    if len(canonical(manifest)) + sum(map(len, data.values())) > MAX_PACKET_BYTES:
        raise ValueError("Transfer manifest and sources exceed 64 MiB. Select smaller groups.")
    return manifest, data
