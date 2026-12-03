"""Pinned snapshots and sealed packet publication for artifact tools."""

import ctypes
import errno
import fcntl
import hashlib
import json
import os
import re
import shutil
import stat
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

_SHA256 = re.compile(r"[0-9a-f]{64}")
_DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_SEAL = ".seal.json"


def _parts(path):
    if not isinstance(path, str):
        raise ValueError("Supply a root-relative file path.")
    parts = path.split("/")
    if (
        any(part in {"", ".", ".."} for part in parts)
        or any(ord(char) < 32 or ord(char) == 127 for char in path)
        or "\\" in path
        or ":" in path
    ):
        raise ValueError("Supply a safe root-relative file path.")
    return parts


def _validate_sha256(digest):
    if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
        raise ValueError("Supply a lower-case SHA-256 digest.")


@contextmanager
def _directory(root_fd, parts, *, create=False, durable=False):
    fd = os.dup(root_fd)
    try:
        for part in parts:
            if create:
                try:
                    os.mkdir(part, mode=0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            if durable:
                os.fsync(fd)
            child_fd = os.open(part, _DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child_fd
        yield fd
    finally:
        os.close(fd)


def _identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


class SnapshotTooLarge(ValueError):
    """The file exceeded the snapshot byte budget."""


class SnapshotChanged(ValueError):
    """The file changed while the snapshot was being read."""


@contextmanager
def _snapshot_stream(root_fd, parts, limit, *, reserve=None):
    """Reserve snapshot bytes before I/O and recheck the path for budgeted reads."""
    with _directory(root_fd, parts[:-1]) as parent:
        if not stat.S_ISREG(os.stat(parts[-1], dir_fd=parent, follow_symlinks=False).st_mode):
            raise ValueError("Select a regular file without symbolic links.")
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        with os.fdopen(fd, "rb", buffering=0 if reserve is not None else -1) as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode):
                raise ValueError("Select a regular file without symbolic links.")
            if before.st_size > limit:
                raise SnapshotTooLarge("Select an input within the file size limit.")
            if reserve is not None:
                reserve(before.st_size)
            yield stream, before.st_size
            after = os.fstat(stream.fileno())
            if stream.tell() > limit:
                raise SnapshotTooLarge("Select an input within the file size limit.")
            if stream.tell() != before.st_size or _identity(before) != _identity(after):
                raise SnapshotChanged("The file changed during the read. Pin it again once stable.")
            if reserve is not None:
                with _directory(root_fd, parts[:-1]) as reopened:
                    named = os.stat(parts[-1], dir_fd=reopened, follow_symlinks=False)
                    if _identity(before) != _identity(named):
                        raise SnapshotChanged("The file was replaced during the read. Pin it again once stable.")


def _read_file(root_fd, parts, limit, *, reserve=None):
    with _snapshot_stream(root_fd, parts, limit, reserve=reserve) as (stream, size):
        return stream.read(size if reserve is not None else limit + 1)


def hash_snapshot(root_fd, parts, limit, *, prefix_bytes=0, reserve=None):
    """Hash a bounded snapshot in blocks and retain only the requested prefix."""
    digest = hashlib.sha256()
    with _snapshot_stream(root_fd, parts, limit, reserve=reserve) as (stream, size):
        prefix = stream.read(max(0, min(prefix_bytes, size)))
        digest.update(prefix)
        remaining = (size if reserve is not None else limit + 1) - len(prefix)
        while remaining and (block := stream.read(min(remaining, 1024 * 1024))):
            digest.update(block)
            remaining -= len(block)
    return digest.hexdigest(), size, prefix


def read_pinned(root, path, expected_sha256, limit=32 * 1024 * 1024) -> bytes:
    """Return one bounded snapshot of a regular file after verifying its pin."""
    parts = _parts(path)
    _validate_sha256(expected_sha256)
    if type(limit) is not int or limit < 0:
        raise ValueError("Supply a nonnegative byte limit.")
    try:
        root_fd = os.dup(root) if isinstance(root, int) else os.open(root, _DIRECTORY)
        try:
            data = _read_file(root_fd, parts, limit)
        finally:
            os.close(root_fd)
    except OSError as exc:
        raise ValueError("Select a readable regular file under the job root without symbolic links.") from exc
    if hashlib.sha256(data).hexdigest() != expected_sha256:
        raise ValueError("The input SHA-256 does not match. Supply the intended file and pin.")
    return data


def canonical_json(value) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def plan_sha256(value) -> str:
    return hashlib.sha256(canonical_json(value)).hexdigest()


def _packet_entries(fd, prefix=""):
    entries = set()
    for name in os.listdir(fd):
        path = f"{prefix}{name}"
        mode = os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode
        if stat.S_ISDIR(mode):
            with _directory(fd, [name]) as child:
                entries.update(_packet_entries(child, f"{path}/"))
            entries.add(f"{path}/")
        elif stat.S_ISREG(mode):
            entries.add(path)
        else:
            raise ValueError("An existing packet contains a nonregular entry.")
    return entries


def _verify_packet(parent, name, files, expected_entries):
    try:
        with _directory(parent, [name]) as fd:
            if _packet_entries(fd) != expected_entries:
                raise ValueError("Packet entries differ.")
            for path, data in files.items():
                if _read_file(fd, _parts(path), len(data)) != data:
                    raise ValueError("Packet contents differ.")
    except (OSError, ValueError) as exc:
        raise ValueError("The packet conflicts with existing files. Inspect the packet before retrying.") from exc


def _rename_new(parent, temporary, name):
    # Linux renameat2 provides atomic publication without replacing even an empty directory.
    rename = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
    if rename is None:
        raise OSError(errno.ENOSYS, "Atomic no-replace rename unavailable")
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(parent, os.fsencode(temporary), parent, os.fsencode(name), 1) != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


def publish_packet(root, family, digest, files, *, verify_published=False, durable=False) -> str:
    """Publish or reuse a verified packet under a root path or an open root fd."""
    _validate_sha256(digest)
    if len(_parts(family)) != 1 or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", family):
        raise ValueError("Supply a portable packet family identifier.")
    files = dict(files)
    directories = set()
    for path, data in files.items():
        parts = _parts(path)
        if parts[0] == _SEAL or not isinstance(data, bytes):
            raise ValueError("Supply packet paths and byte contents without reserved names.")
        directories.update("/".join(parts[:index]) for index in range(1, len(parts)))
    if directories.intersection(files):
        raise ValueError("Packet file and directory paths conflict.")
    files[_SEAL] = canonical_json({
        "plan_sha256": digest,
        "files": {path: hashlib.sha256(data).hexdigest() for path, data in files.items()},
    })
    entries = set(files) | {f"{path}/" for path in directories}
    parent_parts = ["artifact-packets", family]
    try:
        root_fd = os.dup(root) if isinstance(root, int) else os.open(Path(root), _DIRECTORY)
        try:
            with _directory(root_fd, parent_parts, create=True, durable=durable) as parent:
                if durable:
                    fcntl.flock(parent, fcntl.LOCK_EX)
                _publish(parent, digest, files, entries, verify_published=verify_published, durable=durable)
                if durable:
                    os.fsync(parent)
        finally:
            os.close(root_fd)
    except OSError as exc:
        if exc.errno in {errno.ENOSYS, errno.EOPNOTSUPP, errno.EINVAL}:
            raise ValueError("Use a job root supporting atomic no-replace directory rename.") from exc
        raise ValueError("Check packet directory access, storage space, and symbolic links.") from exc
    return "/".join([*parent_parts, digest])


def _publish(parent, digest, files, entries, *, verify_published, durable):
    try:
        os.stat(digest, dir_fd=parent, follow_symlinks=False)
    except FileNotFoundError:
        pass
    else:
        _verify_packet(parent, digest, files, entries)
        return

    temporary = f".pending-{digest if durable else uuid4().hex}"
    if durable:
        try:
            shutil.rmtree(temporary, dir_fd=parent)
        except FileNotFoundError:
            pass
    os.mkdir(temporary, mode=0o700, dir_fd=parent)
    try:
        with _directory(parent, [temporary]) as pending:
            for path, data in files.items():
                parts = _parts(path)
                with _directory(pending, parts[:-1], create=True, durable=durable) as folder:
                    fd = os.open(
                        parts[-1], os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                        0o600, dir_fd=folder,
                    )
                    with os.fdopen(fd, "wb") as stream:
                        stream.write(data)
                        if durable:
                            stream.flush()
                            os.fsync(stream.fileno())
                    if durable:
                        os.fsync(folder)
            _verify_packet(parent, temporary, files, entries)
        try:
            _rename_new(parent, temporary, digest)
        except FileExistsError:
            _verify_packet(parent, digest, files, entries)
        else:
            if verify_published:
                _verify_packet(parent, digest, files, entries)
    finally:
        try:
            shutil.rmtree(temporary, dir_fd=parent)
        except FileNotFoundError:
            pass
