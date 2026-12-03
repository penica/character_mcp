#!/usr/bin/env python3
"""Prepare a working batch from a manifest-listed release. Dry-run unless --apply.

The manifest pins bytes; it does not grant authorization. Apply only to the
intended working folder, with no other editors modifying its loose files.

Adapted from Daisy's 09_Utilities/Asset_Management/prepare_candidates.py.
Index references for originals, archives and seeds are relative to the
candidates directory; approved references are relative to the release root.
The index links those bases wherever the OS can express a relative path.
Accept vX.Y or v.X.Y source filenames; new seed filenames always use v.X.Y.
"""

import argparse
from contextlib import ExitStack, contextmanager
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
from types import SimpleNamespace
from typing import Annotated, Literal
from unicodedata import normalize
from zoneinfo import ZoneInfo

from artifact_io import plan_sha256 as reviewed_digest


MANIFEST = "SET_MANIFEST.json"
INDEX = "ARCHIVE_INDEX.json"
COMPLETE = "PREPARE_COMPLETE.json"
ACTIVE = ".prepare_candidates-active.json"
LOCK = ".prepare_candidates.lock"
ZONE = "Europe/Ljubljana"
TIMESTAMP = "%Y-%m-%d-%H-%M"
VERSION = re.compile(r"v\.?(\d+)\.(\d+)", re.ASCII)
VERSION_AT_END = re.compile(r"(?<![A-Za-z0-9])v\.?(\d+)\.(\d+)$", re.ASCII)
VERSION_TOKEN = re.compile(
    r"(?<![A-Za-z0-9])v\.?\d+\.\d+(?![A-Za-z0-9]|\.\d)", re.ASCII
)
SHA = re.compile(r"[0-9a-f]{64}", re.IGNORECASE | re.ASCII)
RESERVED = {
    s.casefold()
    for s in (MANIFEST, INDEX, COMPLETE, "Archive", "_For_Approval", "Approved")
}
NOT_INFERRED = {
    ".md",
    ".txt",
    ".rst",
    ".json",
    ".yaml",
    ".yml",
    ".xmp",
    ".csv",
    ".tsv",
    ".xml",
    ".ini",
    ".toml",
}
APPROVED = {
    "approved",
    "approved_active",
    "active_approved",
    "approved_with_limitations",
    "approved_with_limitations_active",
    "active_approved_with_limitations",
}
BLOCK = 1024 * 1024


class Invalid(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise Invalid(message)


def info(path):
    try:
        return path.lstat()
    except FileNotFoundError:
        return None


def real_dir(path, missing=False):
    for child in (*reversed(path.parents), path):
        st = info(child)
        if st is None and missing:
            continue
        require(
            st is not None
            and stat.S_ISDIR(st.st_mode)
            and not (getattr(st, "st_file_attributes", 0) & 0x400),
            f"expected a real, non-symlink directory: {child}",
        )
    return path


def absolute(path):
    return Path(os.path.abspath(os.path.expanduser(path)))


def name(value):
    require(
        isinstance(value, str)
        and value
        and not value.startswith(".")
        and not value.endswith((".", " "))
        and not any(c in value for c in '/\\:<>"|?*')
        and not any(ord(c) < 32 for c in value)
        and value.casefold() not in RESERVED
        and not re.fullmatch(
            r"(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])", value.split(".")[0]
        ),
        f"expected an unreserved, non-hidden, portable basename: {value!r}",
    )
    return value


def archive_name(value):
    if isinstance(value, str) and value.startswith("._"):
        name(value[2:])
        return value
    return name(value)


def path_key(filename):
    return normalize("NFC", normalize("NFC", filename).casefold())


def no_alias(path):
    if path.parent.is_dir():
        require(
            not any(
                p.name != path.name and path_key(p.name) == path_key(path.name)
                for p in path.parent.iterdir()
            ),
            f"case or Unicode path alias: {path}",
        )


def unique_names(names, label):
    keys = [path_key(n) for n in names]
    require(
        len(keys) == len(set(keys)), f"colliding {label} names (including case aliases)"
    )


def stamp(value):
    require(
        re.fullmatch(r"\d{4}-\d{2}-\d{2}-\d{2}-\d{2}", value, re.ASCII),
        "expected timestamp YYYY-MM-DD-HH-MM",
    )
    datetime.strptime(value, TIMESTAMP)
    return value


def checksum(value):
    require(
        isinstance(value, str) and SHA.fullmatch(value), "expected SHA-256 hex digest"
    )
    return value.lower()


def signature(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


@contextmanager
def opened(path):
    real_dir(path.parent)
    no_alias(path)
    st = info(path)
    require(
        st is not None
        and stat.S_ISREG(st.st_mode)
        and not (getattr(st, "st_file_attributes", 0) & 0x400),
        f"expected a regular, non-symlink file: {path}",
    )
    flags = (
        os.O_RDONLY
        | getattr(os, "O_BINARY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
    )
    with os.fdopen(os.open(path, flags), "rb") as f:
        require(
            signature(os.fstat(f.fileno())) == signature(st),
            f"file changed while opening: {path}",
        )
        yield f, st
        now = info(path)
        require(
            now is not None
            and signature(now) == signature(os.fstat(f.fileno())) == signature(st),
            f"file changed while reading: {path}",
        )


def fingerprint(path, out=None):
    digest = sha256()
    with opened(path) as (f, st):
        while data := f.read(BLOCK):
            digest.update(data)
            if out is not None:
                out.write(data)
    return digest.hexdigest(), st.st_size, st


def check_file(path, digest, size=None):
    current, n, st = fingerprint(path)
    require(
        current == digest and (size is None or n == size),
        f"SHA-256 or size mismatch: {path}",
    )
    return st


def parse_json(raw):
    def unique(pairs):
        obj = {}
        for k, v in pairs:
            require(k not in obj, f"duplicate JSON key: {k}")
            obj[k] = v
        return obj

    def reject_constant(value):
        raise Invalid(f"invalid JSON constant: {value}")

    return json.loads(
        raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=reject_constant
    )


def read_json(path):
    with opened(path) as (f, _):
        raw = f.read()
    return parse_json(raw), sha256(raw).hexdigest()


def json_bytes(value):
    return (
        json.dumps(value, indent=2, allow_nan=False, ensure_ascii=True) + "\n"
    ).encode()


def sync_directory(path):
    # Windows has no equivalent portable directory fsync. Files are flushed on both.
    if os.name == "posix":
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def create_working_directory(path):
    missing = []
    current = path
    while info(current) is None:
        missing.append(current)
        current = current.parent
    real_dir(current)
    for directory in reversed(missing):
        no_alias(directory)
        directory.mkdir(exist_ok=True)
        real_dir(directory)
        sync_directory(directory.parent)


def publish(path, writer):
    """Publish a complete file exclusively, never replacing an existing entry."""
    real_dir(path.parent)
    no_alias(path)
    fd, temp = tempfile.mkstemp(prefix=".prepare_candidates-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            writer(out)
            out.flush()
            os.fsync(out.fileno())
        os.link(temp, path)
        sync_directory(path.parent)
    finally:
        os.unlink(temp)


def publish_json(path, value):
    payload = json_bytes(value)
    publish(path, lambda out: out.write(payload))
    digest = sha256(payload).hexdigest()
    check_file(path, digest)
    return digest


def copy_verified(src, dst, digest, size):
    def copy(out):
        got, count, _ = fingerprint(src, out)
        require(
            (got, count) == (digest, size),
            f"copy source no longer matches journal: {src}",
        )

    publish(dst, copy)
    check_file(dst, digest, size)


@contextmanager
def apply_lock(directory):
    path = directory / LOCK
    real_dir(directory)
    no_alias(path)
    st = info(path)
    require(st is None or stat.S_ISREG(st.st_mode), f"not a regular lock file: {path}")
    flags = (
        os.O_RDWR
        | getattr(os, "O_BINARY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
    )
    try:
        # Do not use O_CREAT with an existing path; exclusive creation handles races.
        fd = os.open(path, flags | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        fd = os.open(path, flags)
    try:
        now = info(path)
        require(
            now is not None
            and stat.S_ISREG(now.st_mode)
            and os.path.samestat(now, os.fstat(fd))
            and not (getattr(now, "st_file_attributes", 0) & 0x400),
            f"unsafe lock file: {path}",
        )
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise Invalid(
                f"cannot acquire candidate apply lock (busy or unsupported): {path}"
            ) from exc
        yield
    finally:
        os.close(fd)  # OS releases the lock on exit or crash; keep the lock inode.


def parse_mappings(items):
    mappings = {}
    for item in items:
        original, sep, seed = item.partition("=")
        require(sep, "--map requires PUBLISHED=SEED")
        original, seed = name(original), name(seed)
        require(original not in mappings, f"duplicate mapping for {original}")
        mappings[original] = seed
    return mappings


def relative_release_root(release, candidates):
    try:
        return Path(os.path.relpath(release, candidates)).as_posix()
    except ValueError:  # Windows paths on different drives have no relative link.
        return None


def release_seeds(release, candidates, mappings, project_root=None):
    real_dir(release)
    for parent in path_ancestors(release, project_root):
        require(
            not protected_path(parent) and info(parent / INDEX) is None,
            f"release root is inside a protected review or archive: {parent}",
        )
    manifest_path = release / MANIFEST
    manifest, manifest_hash = read_json(manifest_path)
    require(isinstance(manifest, dict), "manifest must be a JSON object")
    version = VERSION.fullmatch(str(manifest.get("release_version", "")))
    require(version, "release_version must have form vX.Y or v.X.Y")
    v = tuple(map(int, version.groups()))
    next_version = f"v{v[0]}.{v[1] + 1}"
    filename_version = f"v.{v[0]}.{v[1] + 1}"
    approval = manifest.get("approval", {})
    require(isinstance(approval, dict), "approval must be an object when present")
    for record in (manifest, approval):
        for field in ("status", "approval_status"):
            status = record.get(field)
            require(
                status is None or str(status).casefold() in APPROVED,
                f"manifest explicitly has an unsupported approval status: {status!r}",
            )
        require(
            record.get("active") is not False and record.get("is_active") is not False,
            "manifest explicitly marks the release inactive",
        )
    members = manifest.get("members")
    require(
        isinstance(members, list)
        and members
        and all(isinstance(m, dict) for m in members),
        "manifest members must be a nonempty array of objects",
    )
    filenames = [name(m.get("published_filename")) for m in members]
    unique_names(filenames, "published")
    require(
        not (mappings.keys() - set(filenames)),
        f"mapping keys are not manifest members: {sorted(mappings.keys() - set(filenames))}",
    )
    seeds = []
    identities = [info(manifest_path)]
    for m, original in zip(members, filenames):
        digest = checksum(m.get("sha256"))
        if "release_version" in m:
            mv = VERSION.fullmatch(str(m["release_version"]))
            require(
                mv and tuple(map(int, mv.groups())) == v,
                f"conflicting member release version: {original}",
            )
        if original in mappings:
            seed = mappings[original]
        else:
            # Accept either source marker, but always give new seeds the canonical dotted marker.
            suffix = Path(original).suffix
            stem = original[: -len(suffix)] if suffix else original
            hit = VERSION_AT_END.search(stem)
            if not hit and suffix == "." + str(v[1]):
                stem, suffix = original, ""
                hit = VERSION_AT_END.search(stem)
            require(
                hit and tuple(map(int, hit.groups())) == v,
                f"cannot safely bump {original!r}; use --map {original}=SEED (target token {filename_version})",
            )
            seed = name(stem[: hit.start()] + filename_version + suffix)
        require(
            VERSION_TOKEN.findall(seed) == [filename_version],
            f"seed {seed!r} must contain exactly the canonical version token {filename_version}; check --map",
        )
        src = release / original
        st = check_file(src, digest)
        identities.append(st)
        seeds.append(
            {
                "published_filename": original,
                "seed_filename": seed,
                "source_path": original,
                "seed_path": seed,
                "sha256": digest,
                "bytes": st.st_size,
            }
        )
    unique_names([r["seed_filename"] for r in seeds], "seed")
    base = {
        "schema_version": 1,
        "tool": "prepare_candidates",
        "timezone": ZONE,
        "release_version": f"v{v[0]}.{v[1]}",
        "candidate_version": next_version,
        "candidate_filename_version": filename_version,
        "path_bases": {
            "candidates": "ARCHIVE_INDEX.json parent directory / ../..",
            "release": "resolve release_root_from_candidates against candidates; if null, supply the release root separately",
            "archive_path, files.source_path, files.archived_path, seeds.seed_path": "candidates",
            "release_manifest_path, seeds.source_path": "release",
        },
        "release_root_from_candidates": relative_release_root(release, candidates),
        "release_manifest_path": MANIFEST,
        "release_manifest_sha256": manifest_hash,
        "seeds": seeds,
    }
    return base, identities


def extensions(values):
    ext = {("." + s.lstrip(".")).casefold() for s in values}
    require(
        all(re.fullmatch(r"\.[a-z0-9][a-z0-9_-]*", s) for s in ext),
        "expected a simple extension, e.g. .png",
    )
    return ext


def archive_record(filename, digest, size, archive_path):
    r = {
        "filename": filename,
        "source_path": filename,
        "source_sha256": digest,
        "archived_path": (Path(archive_path) / filename).as_posix(),
        "bytes": size,
    }
    if filename.startswith("._"):
        r["apple_double_for"] = filename[2:]
    return r


def loose_files(args, candidates, seeds):
    if args.no_archive:
        return []
    # Include links in the inventory so a selected link is rejected, not followed.
    loose = (
        {
            p.name: p
            for p in candidates.iterdir()
            if not p.name.startswith(".") and not stat.S_ISDIR(p.lstat().st_mode)
        }
        if candidates.exists()
        else {}
    )
    explicit = {name(n) for n in args.archive_name or ()}
    ext = (
        extensions(args.archive_ext)
        if args.archive_ext
        else {Path(r["published_filename"]).suffix.casefold() for r in seeds}
        - NOT_INFERRED
        - {""}
    )
    side = (
        set() if args.no_sidecars else extensions(args.sidecar_ext or (".json", ".xmp"))
    )
    require(
        not (explicit - loose.keys()),
        f"missing requested loose archive files: {sorted(explicit - loose.keys())}",
    )
    selected = explicit or {
        n
        for n in loose
        if Path(n).suffix.casefold() in ext and n.casefold() not in RESERVED
    }
    owners = {}
    for n in loose:
        p = Path(n)
        if p.suffix.casefold() not in side | NOT_INFERRED or n in selected:
            owners.setdefault(path_key(p.stem), set()).add(n)
    sidecar_keys = set()
    for n in selected:
        stem = Path(n).stem
        sidecar_keys.update(path_key(n + s) for s in side)
        if owners.get(path_key(stem), set()) == {n}:
            sidecar_keys.update(path_key(stem + s) for s in side)
    group = selected | {
        n for n in loose if path_key(n) in sidecar_keys and n.casefold() not in RESERVED
    }
    # Finder AppleDouble stays with its exact selected asset, not with unrelated hidden files.
    group |= {"._" + n for n in selected if info(candidates / ("._" + n)) is not None}
    return [candidates / archive_name(n) for n in sorted(group)]


def no_source_overlap(st, identities, path):
    require(
        not any(os.path.samestat(st, other) for other in identities),
        f"candidate overlaps release source or manifest: {path}",
    )


def plan_new(args, base, identities, candidates, folder):
    occupied = (
        {path_key(p.name) for p in candidates.iterdir()}
        if candidates.exists()
        else set()
    )
    for row in base["seeds"]:
        require(
            path_key(row["seed_filename"]) not in occupied,
            f"seed destination already exists: {candidates / row['seed_path']}",
        )
    require(
        info(folder) is None,
        f"archive timestamp already exists: {folder}; wait for a new minute",
    )
    archive_path = folder.relative_to(candidates).as_posix()
    files = []
    for p in loose_files(args, candidates, base["seeds"]):
        digest, size, st = fingerprint(p)
        no_source_overlap(st, identities, p)
        files.append(archive_record(p.name, digest, size, archive_path))
    unique_names([r["filename"] for r in files], "archive")
    return {
        **base,
        "timestamp_local": folder.name,
        "archive_path": archive_path,
        "files": files,
    }


def check_pending(plan, base, identities, candidates, folder, active_hash):
    archive_path = folder.relative_to(candidates).as_posix()
    header = {**base, "timestamp_local": folder.name, "archive_path": archive_path}
    require(
        isinstance(plan, dict) and all(plan.get(k) == v for k, v in header.items()),
        "pending batch does not match these release bytes, paths, or --map options",
    )
    require(
        isinstance(plan.get("files"), list)
        and all(isinstance(r, dict) for r in plan["files"]),
        "invalid journal archive rows",
    )
    names = [archive_name(r.get("filename")) for r in plan["files"]]
    names_set = set(names)
    require(
        all(n[2:] in names_set for n in names if n.startswith("._")),
        "journal AppleDouble has no archived mate",
    )
    unique_names(names, "archive")
    unique_names(names + [r["seed_filename"] for r in base["seeds"]], "working")
    real_dir(folder, missing=True)
    if info(folder) is not None:
        if info(folder / INDEX) is None:
            require(
                not any(folder.iterdir()),
                f"interrupted archive has no index and is not empty: {folder}",
            )
        else:
            check_file(folder / INDEX, active_hash)
    completion = folder / COMPLETE
    if info(completion) is not None:
        require(
            read_json(completion)[0] == {"archive_index_sha256": active_hash},
            f"invalid completion marker: {completion}",
        )
    live_names = {}
    for p in candidates.iterdir():
        live_names.setdefault(path_key(p.name), []).append(p.name)
    for n in names + [r["seed_filename"] for r in base["seeds"]]:
        require(
            live_names.get(path_key(n), [n]) == [n],
            f"name-alias collision in working folder: {n}",
        )
    for n, r in zip(names, plan["files"]):
        size = r.get("bytes")
        digest = checksum(r.get("source_sha256"))
        require(
            type(size) is int
            and size >= 0
            and r == archive_record(n, digest, size, archive_path),
            f"invalid or escaping archive row: {n}",
        )
        old, archived = candidates / n, folder / n
        require(
            info(old) is not None or info(archived) is not None,
            f"original and archive both missing: {n}",
        )
        if info(old) is not None:
            no_source_overlap(check_file(old, digest, size), identities, old)
        if info(archived) is not None:
            check_file(archived, digest, size)
    for r in base["seeds"]:
        p = candidates / r["seed_path"]
        if info(p) is not None:
            no_source_overlap(check_file(p, r["sha256"], r["bytes"]), identities, p)
    return plan


def protected_path(path):
    return path_key(path.name) in {"_for_approval", "archive"} or (
        path_key(path.parent.name) == "approved"
        and VERSION.fullmatch(path.name.lower())
    )


def path_ancestors(path, stop):
    for ancestor in (path, *path.parents):
        yield ancestor
        if ancestor == stop:
            break


def check_locations(release, candidates, folder, active, project_root=None):
    require(
        not release.is_relative_to(candidates),
        "candidates cannot equal or contain the release root",
    )
    real_dir(candidates, missing=True)
    real_dir(folder, missing=True)
    no_alias(folder.parent)
    no_alias(folder)
    no_alias(active)
    no_alias(folder / INDEX)
    no_alias(folder / COMPLETE)
    no_alias(candidates / MANIFEST)
    require(
        info(candidates / MANIFEST) is None,
        f"working folder is itself a release: {candidates}",
    )
    require(
        candidates.name.casefold() != "approved",
        f"working folder cannot be an approved asset directory: {candidates}",
    )
    for parent in path_ancestors(candidates, project_root):
        require(
            not protected_path(parent) and info(parent / INDEX) is None,
            f"working folder is inside a protected review or archive: {parent}",
        )


def snapshot(args, release, candidates, folder, active):
    check_locations(release, candidates, folder, active)
    base, identities = release_seeds(
        release, candidates, parse_mappings(args.map or ())
    )
    if info(active) is None:
        require(
            args.resume is None,
            "no interrupted batch to resume in this candidates directory",
        )
        return plan_new(args, base, identities, candidates, folder), None
    plan, journal_hash = read_json(active)
    require(
        isinstance(plan, dict) and isinstance(plan.get("timestamp_local"), str),
        "invalid active journal",
    )
    require(
        "request" not in plan,
        "interrupted MCP batch; use its reviewed write arguments with action=resume",
    )
    pending = stamp(plan["timestamp_local"])
    require(
        args.resume == pending,
        f"interrupted batch {pending}; repeat the same release/candidates/mappings with --resume {pending}",
    )
    return check_pending(
        plan, base, identities, candidates, folder, journal_hash
    ), journal_hash


def execute(plan, journal_hash, release, candidates, folder, active):
    if journal_hash is None:
        folder.parent.mkdir(exist_ok=True)
        sync_directory(folder.parent.parent)
        journal_hash = publish_json(active, plan)
    if info(folder) is None:
        no_alias(folder)
        folder.mkdir()
        sync_directory(folder.parent)
    real_dir(folder)
    index = folder / INDEX
    no_alias(index)
    if info(index) is None:
        os.link(active, index)
        sync_directory(folder)
    check_file(index, journal_hash)
    check_file(release / plan["release_manifest_path"], plan["release_manifest_sha256"])
    for r in plan["files"]:
        old, dst = candidates / r["source_path"], candidates / r["archived_path"]
        if info(dst) is None:
            copy_verified(old, dst, r["source_sha256"], r["bytes"])
        else:
            check_file(dst, r["source_sha256"], r["bytes"])
    check_file(index, journal_hash)
    for r in plan["files"]:
        check_file(candidates / r["archived_path"], r["source_sha256"], r["bytes"])
    # A prior attempt may have stopped just after an exclusive link or mkdir.
    sync_directory(folder)
    sync_directory(folder.parent)
    sync_directory(candidates)
    # All archive bytes and the immutable path/hash index are durable before unlinking any original.
    for r in plan["files"]:
        old, dst = candidates / r["source_path"], candidates / r["archived_path"]
        if info(old) is not None:
            archived = check_file(dst, r["source_sha256"], r["bytes"])
            original = check_file(old, r["source_sha256"], r["bytes"])
            live = info(old)
            live_archive = info(dst)
            require(
                live is not None and signature(live) == signature(original),
                f"original changed before removal: {old}",
            )
            require(
                live_archive is not None
                and signature(live_archive) == signature(archived),
                f"archive changed before original removal: {dst}",
            )
            old.unlink()
            sync_directory(old.parent)
    for r in plan["seeds"]:
        src, dst = release / r["source_path"], candidates / r["seed_path"]
        if info(dst) is None:
            copy_verified(src, dst, r["sha256"], r["bytes"])
        else:
            check_file(dst, r["sha256"], r["bytes"])
    check_file(release / plan["release_manifest_path"], plan["release_manifest_sha256"])
    for row in plan["seeds"]:
        check_file(release / row["source_path"], row["sha256"], row["bytes"])
        check_file(candidates / row["seed_path"], row["sha256"], row["bytes"])
    for row in plan["files"]:
        check_file(
            candidates / row["archived_path"], row["source_sha256"], row["bytes"]
        )
    sync_directory(candidates)
    check_file(index, journal_hash)
    completion = folder / COMPLETE
    marker = {"archive_index_sha256": journal_hash}
    if info(completion) is None:
        publish_json(completion, marker)
    else:
        require(
            read_json(completion)[0] == marker,
            f"invalid completion marker: {completion}",
        )
    sync_directory(folder)
    check_file(active, journal_hash)
    active.unlink()
    sync_directory(active.parent)
    return journal_hash


def project_path(root, value):
    real_dir(root)
    if value == ".":
        return root
    require(
        isinstance(value, str)
        and all(part not in {"", ".", ".."} for part in value.split("/"))
        and not any(char in value for char in "\\:")
        and not any(ord(char) < 32 or ord(char) == 127 for char in value),
        "supply a safe project-relative directory path",
    )
    path = root
    for part in value.split("/"):
        path = path / part
        no_alias(path)
        real_dir(path, missing=True)
    return path


def project_relative(root, path):
    return path.relative_to(root).as_posix()


def check_receipt_paths(plan, candidates, folder):
    archive_path = folder.relative_to(candidates).as_posix()
    require(
        plan.get("archive_path") == archive_path
        and plan.get("release_manifest_path") == MANIFEST,
        "receipt has incorrect archive or manifest paths",
    )
    checksum(plan.get("release_manifest_sha256"))
    require(
        plan.get("tool") == "prepare_candidates"
        and plan.get("schema_version") == 1
        and all(
            isinstance(plan.get(field), str) and VERSION.fullmatch(plan[field])
            for field in (
                "release_version",
                "candidate_version",
                "candidate_filename_version",
            )
        ),
        "receipt has invalid schema or version fields",
    )
    files = plan.get("files")
    seeds = plan.get("seeds")
    require(
        isinstance(files, list)
        and all(isinstance(row, dict) for row in files)
        and isinstance(seeds, list)
        and seeds
        and all(isinstance(row, dict) for row in seeds),
        "receipt must list archive files and manifest seeds",
    )
    for row in files:
        filename = archive_name(row.get("filename"))
        digest = checksum(row.get("source_sha256"))
        size = row.get("bytes")
        require(
            type(size) is int
            and size >= 0
            and row == archive_record(filename, digest, size, archive_path),
            f"receipt has an invalid or escaping archive row: {filename}",
        )
    for row in seeds:
        source = name(row.get("published_filename"))
        seed = name(row.get("seed_filename"))
        digest = checksum(row.get("sha256"))
        size = row.get("bytes")
        require(
            type(size) is int
            and size >= 0
            and row
            == {
                "published_filename": source,
                "seed_filename": seed,
                "source_path": source,
                "seed_path": seed,
                "sha256": digest,
                "bytes": size,
            },
            f"receipt has an invalid or escaping seed row: {seed}",
        )
    unique_names([row["published_filename"] for row in seeds], "receipt source")
    unique_names(
        [row["filename"] for row in files] + [row["seed_filename"] for row in seeds],
        "receipt working",
    )


def batch_result(root, plan, release, candidates, folder, status):
    digest = reviewed_digest(plan)

    def relative(path):
        return project_relative(root, path)

    result = {
        "status": status,
        "archive_timestamp": plan["timestamp_local"],
        "plan_sha256": digest,
        "release_root": relative(release),
        "candidates_path": relative(candidates),
        "release_manifest_path": relative(release / MANIFEST),
        "release_manifest_sha256": plan["release_manifest_sha256"],
        "release_version": plan["release_version"],
        "candidate_version": plan["candidate_version"],
        "candidate_filename_version": plan["candidate_filename_version"],
        "archive_path": relative(folder),
        "archive_index_path": relative(folder / INDEX),
        "files": [
            {
                **row,
                "source_path": relative(candidates / row["source_path"]),
                "archived_path": relative(candidates / row["archived_path"]),
            }
            for row in plan["files"]
        ],
        "seeds": [
            {
                **row,
                "source_path": relative(release / row["source_path"]),
                "seed_path": relative(candidates / row["seed_path"]),
            }
            for row in plan["seeds"]
        ],
        "archive_count": len(plan["files"]),
        "seed_count": len(plan["seeds"]),
    }
    if "project_id" in plan["request"]:
        result["project_id"] = plan["request"]["project_id"]
    if status != "completed":
        result["write_arguments"] = {
            **{key: value for key, value in plan["request"].items() if key != "project_scope"},
            "execution": "write",
            "action": "resume" if status == "resume_required" else "prepare",
            "archive_timestamp": plan["timestamp_local"],
            "expected_plan_sha256": digest,
        }
    return result


def completed_result(root, plan, index_hash, release, candidates, folder):
    result = batch_result(root, plan, release, candidates, folder, "completed")
    drift = []

    def verify(path, digest, size=None):
        try:
            check_file(root / path, digest, size)
        except (Invalid, OSError):
            drift.append(path)
            return 0
        return 1

    verified_archives = sum(
        verify(row["archived_path"], row["source_sha256"], row["bytes"])
        for row in result["files"]
    )
    for row in result["files"]:
        if info(root / row["source_path"]) is not None:
            drift.append(row["source_path"])
    verified_seeds = sum(
        verify(row["seed_path"], row["sha256"], row["bytes"]) for row in result["seeds"]
    )
    verified_sources = sum(
        verify(row["source_path"], row["sha256"], row["bytes"])
        for row in result["seeds"]
    )
    verified_manifest = bool(
        verify(result["release_manifest_path"], result["release_manifest_sha256"])
    )
    return {
        **result,
        "archive_index_sha256": index_hash,
        "verified_archive_count": verified_archives,
        "verified_seed_count": verified_seeds,
        "verified_source_count": verified_sources,
        "verified_manifest": verified_manifest,
        "verification": "completed_with_drift" if drift else "verified",
        "drift_paths": drift,
    }


def select_options(
    mappings,
    archive_extensions,
    archive_names,
    no_archive,
    sidecar_extensions,
    no_sidecars,
):
    require(
        sum((archive_extensions is not None, archive_names is not None, no_archive))
        <= 1,
        "choose only one of archive_extensions, archive_names, or no_archive",
    )
    require(
        not (sidecar_extensions is not None and no_sidecars),
        "choose either sidecar_extensions or no_sidecars",
    )
    for values in (archive_extensions, archive_names, sidecar_extensions):
        require(
            values is None or bool(values),
            "omit unused selector lists instead of supplying an empty list",
        )
    mapping = {name(source): name(seed) for source, seed in (mappings or {}).items()}
    selected_names = sorted(name(value) for value in (archive_names or ()))
    unique_names(selected_names, "archive selector")
    return {
        "mappings": mapping,
        "archive_extensions": sorted(extensions(archive_extensions))
        if archive_extensions
        else None,
        "archive_names": selected_names or None,
        "no_archive": no_archive,
        "sidecar_extensions": sorted(extensions(sidecar_extensions))
        if sidecar_extensions
        else None,
        "no_sidecars": no_sidecars,
    }


def run_preparation(
    root, request, execution, action, archive_timestamp, expected_plan_sha256
):
    release = project_path(root, request["release_root"])
    working = request["candidates_path"]
    candidates = project_path(
        root,
        working
        if working is not None
        else project_relative(root, release / "Candidates"),
    )
    request = {
        **request,
        "release_root": project_relative(root, release),
        "candidates_path": project_relative(root, candidates),
    }
    require(
        action in {"prepare", "resume"} and execution in {"plan", "write"},
        "invalid action or execution",
    )
    if execution == "write" or action == "resume":
        require(
            archive_timestamp is not None and expected_plan_sha256 is not None,
            "supply the reviewed archive_timestamp and expected_plan_sha256",
        )
    else:
        require(
            archive_timestamp is None and expected_plan_sha256 is None,
            "omit archive_timestamp and expected_plan_sha256 for a fresh plan",
        )
    expected = (
        checksum(expected_plan_sha256) if expected_plan_sha256 is not None else None
    )
    when = (
        stamp(archive_timestamp)
        if archive_timestamp is not None
        else datetime.now(ZoneInfo(ZONE)).strftime(TIMESTAMP)
    )
    folder = candidates / "Archive" / when
    active = folder.parent / ACTIVE
    options = SimpleNamespace(
        archive_ext=request["archive_extensions"],
        archive_name=request["archive_names"],
        sidecar_ext=request["sidecar_extensions"],
        no_archive=request["no_archive"],
        no_sidecars=request["no_sidecars"],
    )

    def process(write):
        check_locations(release, candidates, folder, active, root)
        completion = folder / COMPLETE
        index = folder / INDEX
        if expected is not None and info(completion) is not None:
            plan, index_hash = read_json(index)
            require(
                isinstance(plan, dict)
                and plan.get("request") == request
                and plan.get("timestamp_local") == when
                and reviewed_digest(plan) == expected,
                f"completed receipt does not match the reviewed batch: {index}",
            )
            require(
                read_json(completion)[0] == {"archive_index_sha256": index_hash},
                f"invalid completion marker: {completion}",
            )
            # The digest is caller-supplied. Independently validate persisted paths.
            check_receipt_paths(plan, candidates, folder)
            if write and info(active) is not None:
                _, journal_hash = read_json(active)
                if journal_hash == index_hash:
                    sync_directory(folder)
                    active.unlink()
                    sync_directory(active.parent)
            return completed_result(root, plan, index_hash, release, candidates, folder)

        if info(active) is not None:
            plan, journal_hash = read_json(active)
            require(
                expected is not None
                and isinstance(plan, dict)
                and plan.get("request") == request
                and plan.get("timestamp_local") == when
                and reviewed_digest(plan) == expected,
                f"interrupted batch has a different identity: {active}; use its original reviewed arguments",
            )
            base, identities = release_seeds(
                release, candidates, request["mappings"], root
            )
            check_pending(plan, base, identities, candidates, folder, journal_hash)
            if not write or action == "prepare":
                return batch_result(
                    root, plan, release, candidates, folder, "resume_required"
                )
        else:
            require(
                expected is None or info(index) is None,
                f"archive index has neither a completion marker nor an active journal: {index}",
            )
            require(
                action != "resume",
                f"no matching interrupted batch or completed receipt: {folder}",
            )
            base, identities = release_seeds(
                release, candidates, request["mappings"], root
            )
            plan = {
                **plan_new(options, base, identities, candidates, folder),
                "request": request,
            }
            journal_hash = None
            if not write:
                return batch_result(root, plan, release, candidates, folder, "planned")
            require(
                reviewed_digest(plan) == expected,
                "reviewed plan is stale; run a new plan and review its inputs",
            )

        index_hash = execute(plan, journal_hash, release, candidates, folder, active)
        return completed_result(root, plan, index_hash, release, candidates, folder)

    if execution == "plan":
        return process(False)
    check_locations(release, candidates, folder, active, root)
    if info(candidates) is None:
        # Validate before creating a working directory solely to hold the lock.
        preview = process(False)
        require(
            preview["plan_sha256"] == expected,
            "reviewed plan is stale; run a new plan and review its inputs",
        )
        create_working_directory(candidates)
    with apply_lock(candidates):
        return process(True)


def run_project_preparation(config, request, execution, action, archive_timestamp, expected_plan_sha256):
    from project_export import ProjectLockBusy, project_directory_lock

    with ExitStack() as stack:
        try:
            project_fd = stack.enter_context(config.project_root.open())
            if execution == "write":
                stack.enter_context(project_directory_lock(project_fd))
        except ProjectLockBusy as exc:
            raise Invalid(str(exc)) from exc
        except (OSError, ValueError) as exc:
            raise Invalid("Ask the operator to restore the bound project directory and check locking support.") from exc
        return run_preparation(
            config.project_root.path, request, execution, action, archive_timestamp, expected_plan_sha256
        )


def register_prepare_candidates(mcp, root, *, config=None):
    """Register manifest-backed candidate preparation under the configured job root."""
    # The CLI does not need the MCP SDK.
    from anyio.to_thread import run_sync

    from mcp.types import CallToolResult, TextContent
    from typing_extensions import NotRequired, TypedDict

    from discovery import binding_blocker
    from protected_edit import ActionableToolError

    class PrepareCandidatesResult(TypedDict):
        status: Literal["planned", "resume_required", "completed", "blocked"]
        blockers: NotRequired[list[dict[str, object]]]
        archive_timestamp: NotRequired[str]
        plan_sha256: NotRequired[str]
        project_id: NotRequired[str]
        release_root: NotRequired[str]
        candidates_path: NotRequired[str]
        release_manifest_path: NotRequired[str]
        release_manifest_sha256: NotRequired[str]
        release_version: NotRequired[str]
        candidate_version: NotRequired[str]
        candidate_filename_version: NotRequired[str]
        archive_path: NotRequired[str]
        archive_index_path: NotRequired[str]
        files: NotRequired[list[dict[str, object]]]
        seeds: NotRequired[list[dict[str, object]]]
        archive_count: NotRequired[int]
        seed_count: NotRequired[int]
        write_arguments: NotRequired[dict[str, object]]
        archive_index_sha256: NotRequired[str]
        verified_archive_count: NotRequired[int]
        verified_seed_count: NotRequired[int]
        verified_source_count: NotRequired[int]
        verified_manifest: NotRequired[bool]
        verification: NotRequired[Literal["verified", "completed_with_drift"]]
        drift_paths: NotRequired[list[str]]

    root = Path(root).absolute()

    @mcp.tool()
    async def prepare_candidates(
        release_root: str,
        candidates_path: str | None = None,
        execution: Literal["plan", "write"] = "plan",
        action: Literal["prepare", "resume"] = "prepare",
        mappings: dict[str, str] | None = None,
        archive_extensions: list[str] | None = None,
        archive_names: list[str] | None = None,
        no_archive: bool = False,
        sidecar_extensions: list[str] | None = None,
        no_sidecars: bool = False,
        archive_timestamp: str | None = None,
        expected_plan_sha256: str | None = None,
        project_id: str | None = None,
        candidates_root: str | None = None,
    ) -> Annotated[CallToolResult, PrepareCandidatesResult]:
        """Archive working candidates and seed the next minor batch from a pinned active release.

        Review the plan before passing its write_arguments unchanged. If a
        retry returns resume_required, use its write_arguments to resume.
        Check completion verification before using seeds[i].seed_path and sha256.
        Supply the project_id and authorized project-relative directories from
        get_context for a bound project. When project_id is omitted, paths are
        relative to the job root. Supply at most one working-folder override.
        """
        active_root = root
        try:
            if project_id is not None:
                if config is None or project_id != config.project_id:
                    message = (
                        "Project preparation requires an operator project configuration."
                        if config is None else "Supply the project_id assigned to this server."
                    )
                    return CallToolResult(
                        content=[TextContent(type="text", text=message)],
                        structured_content={"status": "blocked", "blockers": [binding_blocker(message)]},
                        is_error=True,
                    )
                active_root = config.project_root.path
            require(
                candidates_path is None or candidates_root is None,
                "Supply only one of candidates_path and candidates_root.",
            )
            require(candidates_root is None or project_id is not None, "Supply project_id with candidates_root.")
            if candidates_root is not None:
                candidates_path = candidates_root
            options = select_options(
                mappings,
                archive_extensions,
                archive_names,
                no_archive,
                sidecar_extensions,
                no_sidecars,
            )
            request = {
                "release_root": release_root,
                "candidates_path": candidates_path,
                **options,
            }
            if project_id is not None:
                require(release_root in config.revision_roots, "Use an exact authorized revision_roots entry.")
                if candidates_path is None:
                    candidates_path = f"{release_root}/Candidates"
                require(candidates_path in config.candidate_dirs, "Use an exact authorized candidate_dirs entry.")
                # Bind the reviewed request to this directory without recording a host path.
                request.update(
                    project_id=project_id,
                    project_scope=reviewed_digest({"directory_identity": config.project_root.identity}),
                    candidates_path=candidates_path,
                )
                return await run_sync(
                    run_project_preparation, config, request, execution, action, archive_timestamp, expected_plan_sha256,
                )
            return await run_sync(
                run_preparation,
                root,
                request,
                execution,
                action,
                archive_timestamp,
                expected_plan_sha256,
            )
        except Invalid as exc:
            message = str(exc).replace(f"{active_root}{os.sep}", "").replace(str(active_root), ".")
            raise ActionableToolError(message) from exc
        except (UnicodeError, ValueError, RecursionError) as exc:
            raise ActionableToolError(
                "Check the archive timestamp and the manifest or journal JSON."
            ) from exc
        except OSError as exc:
            paths = [
                project_relative(active_root, Path(path))
                for path in (exc.filename, exc.filename2)
                if path and Path(path).is_relative_to(active_root)
            ]
            location = f" ({', '.join(paths)})" if paths else ""
            raise ActionableToolError(
                f"Check file access, storage space, and existing entries under the project root{location}. "
                "Retry the same reviewed write to check for an interrupted batch."
            ) from exc


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--release-root", required=True, help=f"approved folder containing {MANIFEST}"
    )
    p.add_argument(
        "--candidates",
        help="working folder (explicit paths relative to CWD; default: release-root/Candidates)",
    )
    p.add_argument(
        "--map",
        action="append",
        metavar="PUBLISHED=SEED",
        help="override a seed basename, e.g. raw.glb=wearable_v.1.2.glb; target must carry the canonical next v.X.Y token; repeatable",
    )
    archive = p.add_mutually_exclusive_group()
    archive.add_argument(
        "--archive-ext",
        action="append",
        metavar=".EXT",
        help="loose asset extension to archive; repeatable; default: inferred non-document member extensions",
    )
    archive.add_argument(
        "--archive-name",
        action="append",
        metavar="NAME",
        help="archive only these exact loose asset basenames plus associated sidecars; repeatable",
    )
    archive.add_argument(
        "--no-archive",
        action="store_true",
        help="leave prior loose files alone (seed collision checks still apply)",
    )
    sidecars = p.add_mutually_exclusive_group()
    sidecars.add_argument(
        "--sidecar-ext",
        action="append",
        metavar=".EXT",
        help="sidecar extension; repeatable; default: .json and .xmp (full-name or unambiguous stem match)",
    )
    sidecars.add_argument(
        "--no-sidecars",
        action="store_true",
        help="leave ordinary sidecars in place; exact AppleDouble mates still travel with the asset",
    )
    p.add_argument(
        "--resume",
        metavar="YYYY-MM-DD-HH-MM",
        help="resume an interrupted batch using the same release, candidates and mappings",
    )
    p.add_argument(
        "--apply",
        action="store_true",
        help="perform this operation (default: read-only JSON dry run)",
    )
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        release = real_dir(absolute(args.release_root))
        candidates = (
            absolute(args.candidates) if args.candidates else release / "Candidates"
        )
        require(
            not release.is_relative_to(candidates),
            "candidates cannot equal or contain the release root",
        )
        when = (
            stamp(args.resume)
            if args.resume is not None
            else datetime.now(ZoneInfo(ZONE)).strftime(TIMESTAMP)
        )
        folder = candidates / "Archive" / when
        active = folder.parent / ACTIVE
        plan, journal_hash = snapshot(args, release, candidates, folder, active)
        result = {
            "status": "DRY_RUN",
            "resuming": journal_hash is not None,
            "locations": {
                "candidates": str(candidates),
                "release": str(release),
                "archive_index": str(folder / INDEX),
            },
            **plan,
        }
        if args.apply:
            create_working_directory(candidates)
            real_dir(candidates)
            with apply_lock(candidates):
                require(
                    snapshot(args, release, candidates, folder, active)
                    == (plan, journal_hash),
                    "working files changed after preflight; run a new preflight",
                )
                final_hash = execute(
                    plan, journal_hash, release, candidates, folder, active
                )
            result.update(status="COMPLETE", archive_index_sha256=final_hash)
        sys.stdout.write(json_bytes(result).decode())
        return 0
    except (
        OSError,
        ValueError,
        TypeError,
        NotImplementedError,
        RecursionError,
        KeyError,
    ) as exc:
        print(f"prepare_candidates: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
