"""Pinned artifact packets for operator-configured Linux mailboxes."""

import ctypes
import errno
import hashlib
import json
import os
import re
import shutil
import stat
import uuid
from contextlib import contextmanager

SCHEMA = "mcp-artifact-transfer/v1"
MAX_PACKET_BYTES = 64 * 1024 * 1024
MAX_MANIFEST_BYTES = 1024 * 1024
MAX_ARTIFACTS = 1024
MAX_JSON_DEPTH = 32

_MANIFEST_KEYS = {
    "schema", "transfer_id", "source_service", "source_build", "source_workspace",
    "destination", "artifacts", "metadata",
}
_DESTINATION_KEYS = {
    "character": {"service", "project_id", "job_id"},
    "blender": {"service", "workspace_id"},
}
_ARTIFACT_KEYS = {"name", "sha256", "size_bytes", "role", "metadata"}
_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,254}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_RENAME_NOREPLACE = 1


class PacketError(ValueError):
    """The packet or its requested pin is invalid."""


class PacketConflict(PacketError):
    """The UUID is already occupied by an incompatible packet or entry."""


def _validate_json(value, depth=0):
    if depth > MAX_JSON_DEPTH:
        raise PacketError("JSON nesting exceeds the transport limit")
    if type(value) is dict:
        for key, child in value.items():
            if type(key) is not str:
                raise PacketError("JSON object keys must be strings")
            _validate_json(child, depth + 1)
    elif type(value) is list:
        for child in value:
            _validate_json(child, depth + 1)
    elif type(value) not in (str, int, float, bool, type(None)):
        raise PacketError("expected a JSON value")


def canonical(value) -> bytes:
    """Encode a JSON value as sorted, compact, strict UTF-8 bytes."""
    _validate_json(value)
    try:
        return json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False,
        ).encode("utf-8")
    except (ValueError, OverflowError) as exc:
        raise PacketError("cannot encode canonical JSON") from exc


def digest(data: bytes) -> str:
    """Return a lowercase SHA-256 pin."""
    return hashlib.sha256(data).hexdigest()


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise PacketError("duplicate JSON object key")
        result[key] = value
    return result


def _decode_manifest(raw):
    try:
        manifest = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    except PacketError:
        raise
    except (ValueError, RecursionError) as exc:
        raise PacketError("invalid manifest JSON") from exc
    if canonical(manifest) != raw:
        raise PacketError("manifest must use canonical JSON")
    return manifest


def _validate_uuid(value):
    try:
        if type(value) is str and str(uuid.UUID(value)) == value:
            return
    except ValueError:
        pass
    raise PacketError("expected a canonical lowercase transfer UUID")


def _validate_pin(value):
    if type(value) is not str or not _SHA256.fullmatch(value):
        raise PacketError("expected a lowercase SHA-256 pin")


def _require_keys(value, keys, label):
    if type(value) is not dict or value.keys() != keys:
        raise PacketError(f"invalid {label} fields")


def _require_string(value, label):
    if type(value) is not str or not value:
        raise PacketError(f"{label} must be a nonempty string")


def _validate_manifest(manifest, transfer_id, manifest_size):
    _require_keys(manifest, _MANIFEST_KEYS, "manifest")
    if manifest["schema"] != SCHEMA or manifest["transfer_id"] != transfer_id:
        raise PacketError("manifest schema or transfer UUID does not match")
    for field in ("source_service", "source_build", "source_workspace"):
        _require_string(manifest[field], field)
    source = manifest["source_service"]
    if source not in _DESTINATION_KEYS:
        raise PacketError("invalid source service")
    target = "character" if source == "blender" else "blender"
    destination = manifest["destination"]
    _require_keys(destination, _DESTINATION_KEYS[target], "destination")
    if destination["service"] != target:
        raise PacketError("destination service does not match source direction")
    for field, value in destination.items():
        _require_string(value, field)
    if type(manifest["metadata"]) is not dict:
        raise PacketError("manifest metadata must be an object")

    artifacts = manifest["artifacts"]
    if type(artifacts) is not list or len(artifacts) > MAX_ARTIFACTS:
        raise PacketError("invalid artifact list or artifact count exceeds the limit")
    names = set()
    total = manifest_size
    for artifact in artifacts:
        _require_keys(artifact, _ARTIFACT_KEYS, "artifact")
        name = artifact["name"]
        if type(name) is not str or not _NAME.fullmatch(name) or name.endswith("."):
            raise PacketError("invalid artifact basename")
        if name in names:
            raise PacketError("duplicate artifact basename")
        names.add(name)
        _validate_pin(artifact["sha256"])
        _require_string(artifact["role"], "artifact role")
        if type(artifact["metadata"]) is not dict:
            raise PacketError("artifact metadata must be an object")
        size = artifact["size_bytes"]
        if type(size) is not int or size < 0:
            raise PacketError("artifact size must be a nonnegative integer")
        total += size
        if total > MAX_PACKET_BYTES:
            raise PacketError("packet exceeds the byte limit")
    return names, total


@contextmanager
def _directory(name, parent_fd=None):
    fd = os.open(name, _DIRECTORY_FLAGS, dir_fd=parent_fd)
    try:
        yield fd
    finally:
        os.close(fd)


@contextmanager
def _mailbox(root):
    if type(root) is int:
        if root < 0:
            raise PacketError("mailbox directory descriptor must be open")
        with _directory(".", root) as fd:
            yield fd
        return

    # Open each component relative to a pinned directory, including the operator root.
    path = os.fsdecode(root)
    if not path or ".." in path.split("/"):
        raise PacketError("mailbox path must be nonempty and cannot contain parent traversal")
    components = os.path.abspath(path).split("/")
    flags = os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open("/", flags)
    try:
        for part in filter(None, components):
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        with _directory(".", fd) as root_fd:
            yield root_fd
    finally:
        os.close(fd)


def _require_entries(fd, expected):
    missing = expected.copy()
    with os.scandir(fd) as entries:
        for entry in entries:
            if entry.name not in missing:
                raise PacketError("unexpected entry in packet directory")
            missing.remove(entry.name)
    if missing:
        raise PacketError("required packet entry is missing")


def _read_file(parent_fd, name, limit, exact_size=None):
    # O_PATH inspects the actual inode without opening a device or waiting on a FIFO.
    path_fd = os.open(name, os.O_PATH | os.O_NOFOLLOW, dir_fd=parent_fd)
    try:
        before = os.fstat(path_fd)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
            raise PacketError("packet members must be single-link regular files")
        if before.st_size > limit or (exact_size is not None and before.st_size != exact_size):
            raise PacketError("packet member has an invalid size")
        with open(f"/proc/self/fd/{path_fd}", "rb", buffering=0) as stream:
            # Read at most the initial size plus one regardless of concurrent growth.
            data = stream.read(before.st_size + 1)
            after = os.fstat(stream.fileno())
        if len(data) != before.st_size or (
            before.st_size, before.st_mtime_ns, before.st_ctime_ns, before.st_nlink
        ) != (after.st_size, after.st_mtime_ns, after.st_ctime_ns, after.st_nlink):
            raise PacketError("packet member changed while reading")
        return data
    finally:
        os.close(path_fd)


def _verify_payload(artifact, data):
    if len(data) != artifact["size_bytes"] or digest(data) != artifact["sha256"]:
        raise PacketError(f"artifact size or SHA-256 mismatch: {artifact['name']}")


def _verify_packet(packet_fd, transfer_id, manifest_sha256, *, collect=False):
    _require_entries(packet_fd, {"manifest.json", "files"})
    raw = _read_file(packet_fd, "manifest.json", MAX_MANIFEST_BYTES)
    if digest(raw) != manifest_sha256:
        raise PacketError("manifest SHA-256 mismatch")
    manifest = _decode_manifest(raw)
    names, _ = _validate_manifest(manifest, transfer_id, len(raw))
    files = {}
    with _directory("files", packet_fd) as files_fd:
        _require_entries(files_fd, names)
        for artifact in manifest["artifacts"]:
            name = artifact["name"]
            size = artifact["size_bytes"]
            data = _read_file(files_fd, name, size, exact_size=size)
            _verify_payload(artifact, data)
            if collect:
                files[name] = data
    return manifest, files


def read_packet(root, transfer_id: str, expected_manifest_sha256: str) -> tuple[dict, dict[str, bytes]]:
    """Read an exactly pinned packet from a trusted mailbox path or directory descriptor."""
    _validate_uuid(transfer_id)
    _validate_pin(expected_manifest_sha256)
    with _mailbox(root) as root_fd, _directory(transfer_id, root_fd) as packet_fd:
        return _verify_packet(packet_fd, transfer_id, expected_manifest_sha256, collect=True)


def _write_file(parent_fd, name, data):
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o640,
                 dir_fd=parent_fd)
    with os.fdopen(fd, "wb") as stream:
        os.fchmod(fd, 0o640)
        stream.write(data)
        stream.flush()
        os.fsync(fd)


def _publish(root_fd, stage, transfer_id):
    # POSIX rename can replace an empty destination directory. Linux provides
    # a no-replace operation that also protects against noncooperating writers.
    libc = ctypes.CDLL(None, use_errno=True)
    try:
        rename = libc.renameat2
    except AttributeError as exc:
        raise OSError(errno.ENOSYS, "renameat2 is required for packet publication") from exc
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(root_fd, stage.encode("ascii"), root_fd, transfer_id.encode("ascii"),
              _RENAME_NOREPLACE) != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), transfer_id)


def _verify_retry(root_fd, transfer_id, manifest_sha256):
    try:
        with _directory(transfer_id, root_fd) as packet_fd:
            _verify_packet(packet_fd, transfer_id, manifest_sha256)
    except (PacketError, FileNotFoundError, NotADirectoryError) as exc:
        raise PacketConflict(f"transfer UUID already occupied: {transfer_id}") from exc
    os.fsync(root_fd)


def _seal(root_fd, transfer_id, manifest_sha256, raw, files, total):
    try:
        os.stat(transfer_id, dir_fd=root_fd, follow_symlinks=False)
    except FileNotFoundError:
        pass
    else:
        _verify_retry(root_fd, transfer_id, manifest_sha256)
        return

    storage = os.fstatvfs(root_fd)
    if total > storage.f_bavail * storage.f_frsize:
        raise OSError(errno.ENOSPC, "insufficient mailbox space for packet")

    stage = f".stage-{uuid.uuid4()}"
    os.mkdir(stage, mode=0o700, dir_fd=root_fd)
    published = False
    try:
        with _directory(stage, root_fd) as stage_fd:
            os.mkdir("files", mode=0o750, dir_fd=stage_fd)
            with _directory("files", stage_fd) as files_fd:
                for name, data in files.items():
                    _write_file(files_fd, name, data)
                # Retain an operator-inherited setgid bit for the shared group.
                os.fchmod(files_fd, 0o750 | (os.fstat(files_fd).st_mode & stat.S_ISGID))
                os.fsync(files_fd)
            _write_file(stage_fd, "manifest.json", raw)
            _verify_packet(stage_fd, transfer_id, manifest_sha256)
            os.fchmod(stage_fd, 0o750 | (os.fstat(stage_fd).st_mode & stat.S_ISGID))
            os.fsync(stage_fd)
        try:
            _publish(root_fd, stage, transfer_id)
        except FileExistsError:
            _verify_retry(root_fd, transfer_id, manifest_sha256)
        else:
            published = True
            os.fsync(root_fd)
    finally:
        if not published:
            shutil.rmtree(stage, dir_fd=root_fd)


def seal_packet(root, manifest: dict, files: dict[str, bytes]) -> dict[str, str]:
    """Publish a durable packet or verify an identical retry and return its pins."""
    if type(manifest) is not dict:
        raise PacketError("manifest must be an object")
    transfer_id = manifest.get("transfer_id")
    _validate_uuid(transfer_id)
    raw = canonical(manifest)
    if len(raw) > MAX_MANIFEST_BYTES:
        raise PacketError("manifest exceeds the byte limit")
    snapshot = _decode_manifest(raw)
    names, total = _validate_manifest(snapshot, transfer_id, len(raw))
    if type(files) is not dict:
        raise PacketError("files must be a dict of artifact bytes")
    files = files.copy()
    if files.keys() != names:
        raise PacketError("file names must match the manifest")
    for artifact in snapshot["artifacts"]:
        data = files[artifact["name"]]
        if type(data) is not bytes:
            raise PacketError("artifact payloads must be bytes")
        _verify_payload(artifact, data)

    manifest_sha256 = digest(raw)
    with _mailbox(root) as root_fd:
        _seal(root_fd, transfer_id, manifest_sha256, raw, files, total)
    return {"transfer_id": transfer_id, "manifest_sha256": manifest_sha256}
