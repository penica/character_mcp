"""Static project checks adapted from Daisy's read-only repository validator."""

import ast
from collections import Counter
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import stat
import struct
from urllib.parse import unquote
import zipfile
import zlib

from PIL import Image

from approval_set import _json_object
from artifact_io import (
    SnapshotTooLarge, _directory, _parts, _read_file, _snapshot_stream, _validate_sha256, hash_snapshot,
)

MAX_FINDINGS = 200
MAX_ENTRIES = 20_000
MAX_READ_BYTES = 2 * 1024**3
TEXT_LIMIT = 4 * 1024**2
FILE_LIMIT = 256 * 1024**2
ARCHIVE_VERSION = re.compile(r"v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)")
PNG_LIMIT = 64 * 1024**2
PIXEL_LIMIT = 32 * 1024**2
DATA_ERRORS = (
    OSError, ValueError, TypeError, KeyError, SyntaxError, RecursionError, OverflowError,
    csv.Error, struct.error, Image.DecompressionBombError, zipfile.BadZipFile, zlib.error, NotImplementedError,
)
CHECKSUM = "SHA256SUMS.txt"
REGISTRY = "MASTER_ASSET_REGISTRY.json"
RECONSTRUCTION = "99_Reconstruction/Reconstruction_Manifest.json"
SKIP_TREES = {".git", ".venv", "__pycache__", "asset-mcp", "agent-events-mcp"}
CHECKSUM_EXCLUSIONS = {CHECKSUM, "Daisy_Reconstruction_Review.zip", "events_mcp_handover.md"}
CONTENT_SKIP_DIRS = {"Staging", "Assemblies", "__pycache__"}
RELEASE_SKIP_DIRS = CONTENT_SKIP_DIRS | {"Candidates", "QC", "Archive", "Source_Products"}
RELATIONSHIPS = ("parent_assets", "derived_assets", "supersedes", "related_assets", "development_dependencies")


class BudgetExhausted(Exception):
    pass


class Budget:
    def __init__(self, limits):
        self.limits = limits
        self.entries = 0
        self.bytes = 0

    def entry(self):
        if self.entries >= self.limits.max_entries:
            raise BudgetExhausted("max_entries")
        self.entries += 1

    def read(self, size):
        if self.bytes + size > self.limits.max_read_bytes:
            raise BudgetExhausted("max_read_bytes")
        self.bytes += size


def path_parts(path):
    parts = _parts(path)
    if len(parts) > 48 or len(path.encode("utf-8")) > 1024:
        raise ValueError("Path exceeds the validation limit.")
    return parts


def _constant(_value):
    raise ValueError("Nonfinite JSON constant.")


def json_value(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_json_object, parse_constant=_constant)


class Reader:
    def __init__(self, fd, budget):
        self.fd = fd
        self.budget = budget

    def raw(self, path, limit=TEXT_LIMIT):
        self.budget.entry()
        return _read_file(self.fd, path_parts(path), limit, reserve=self.budget.read)

    def json(self, path):
        return json_value(self.raw(path))

    def digest(self, path, expected, size=None):
        self.budget.entry()
        _validate_sha256(expected)
        actual, length, _ = hash_snapshot(
            self.fd, path_parts(path), self.budget.limits.max_hash_file_bytes, reserve=self.budget.read,
        )
        if actual != expected or (size is not None and length != size):
            raise ValueError("Payload pin mismatch.")

    def png(self, path, expected=None):
        raw = self.raw(path, PNG_LIMIT)
        if expected is not None:
            _validate_sha256(expected)
            if sha256(raw).hexdigest() != expected:
                raise ValueError("PNG pin mismatch.")
        with Image.open(BytesIO(raw), formats=["PNG"]) as image:
            if image.width * image.height > PIXEL_LIMIT or image.is_animated:
                raise SnapshotTooLarge("PNG exceeds native validation limits.")
            self.budget.read(image.width * image.height * 4)
            image.verify()
        with Image.open(BytesIO(raw), formats=["PNG"]) as image:
            image.load()
            return image.copy()

    def excluded_link_exists(self, path):
        """Check excluded in-root targets without traversing their contents."""
        try:
            parts = path_parts(path)
            if not SKIP_TREES.intersection(parts):
                return False
            self.budget.entry()
            with _directory(self.fd, parts[:-1]) as parent:
                mode = os.stat(parts[-1], dir_fd=parent, follow_symlinks=False).st_mode
            return stat.S_ISREG(mode) or stat.S_ISDIR(mode)
        except (OSError, ValueError):
            return False

    def entries(self, prefix="", *, skip=()):
        """Yield regular files, directories and unsupported entries without following links."""
        def walk(fd, base):
            with os.scandir(fd) as stream:
                names = []
                for item in stream:
                    self.budget.entry()
                    if item.name not in skip:
                        names.append(item.name)
            for name in sorted(names):
                path = base + name
                try:
                    path_parts(path)
                    mode = os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode
                except (OSError, ValueError, UnicodeError):
                    yield base.rstrip("/") or None, "unsafe"
                    continue
                if stat.S_ISDIR(mode):
                    yield path, "directory"
                    with _directory(fd, [name]) as child:
                        yield from walk(child, path + "/")
                else:
                    yield path, "file" if stat.S_ISREG(mode) else "unsafe"

        with _directory(self.fd, path_parts(prefix) if prefix else []) as fd:
            yield from walk(fd, prefix + "/" if prefix else "")


def attempt(report, check, path, code, fn, *, root="project", missing="error", detail=None):
    report.checked(check)
    try:
        return fn()
    except BudgetExhausted as exc:
        report.add(check, path, "check_budget_exhausted", "unavailable", root=root, detail=str(exc))
        raise
    except SnapshotTooLarge:
        report.add(check, path, "input_exceeds_limit", "unavailable", root=root, detail=detail)
    except FileNotFoundError:
        report.add(check, path, code, missing, root=root, detail=detail)
    except DATA_ERRORS:
        report.add(check, path, code, root=root, detail=detail)
    return None


def markdown_targets(text):
    text = re.sub(r"^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?^ {0,3}\1[ \t]*$", "", text, flags=re.M | re.S)
    text = re.sub(r"(`+)[^\n]*?\1", "", text)
    for link in re.findall(r"(?<!!)\[[^\]]+\]\(([^\n]+?)\)", text):
        target = unquote(link.split("#", 1)[0].strip("<>"))
        if target and not re.match(r"^\w+://", target) and not target.startswith("mailto:"):
            yield target


def check_content(reader, report, files, directories, historical):
    suffixes = {".json": "json_syntax", ".py": "python_syntax", ".md": "markdown_links"}
    for check in suffixes.values():
        report.check(check)
    for path in sorted(files):
        suffix = PurePosixPath(path).suffix.lower()
        check = suffixes.get(suffix)
        if check is None or (
            check == "markdown_links" and CONTENT_SKIP_DIRS.intersection(PurePosixPath(path).parts[:-1])
        ):
            continue

        def inspect():
            raw = reader.raw(path)
            if PurePosixPath(path).name.startswith("._") and raw.startswith(b"\x00\x05\x16\x07"):
                return
            if suffix == ".json":
                json_value(raw)
            elif suffix == ".py":
                ast.parse(raw, filename=path)
            else:
                for index, target in enumerate(markdown_targets(raw.decode("utf-8")), 1):
                    relative = posixpath.normpath(posixpath.join(posixpath.dirname(path), target))
                    if (relative not in files and relative not in directories
                            and not reader.excluded_link_exists(relative)):
                        report.add(check, path, "broken_local_link", "warning" if path in historical else "error",
                                   detail=index)

        attempt(report, check, path, "invalid_content", inspect)


def check_checksums(reader, report, files):
    check = "checksum_inventory"
    eligible = files - CHECKSUM_EXCLUSIONS
    rows = attempt(report, check, CHECKSUM, "checksum_inventory_unreadable",
                   lambda: reader.raw(CHECKSUM).decode("utf-8").splitlines(), missing="unavailable")
    if rows is None:
        return
    seen = set()
    for line, row in enumerate(rows, 1):
        reader.budget.entry()
        try:
            digest, path = row.split("  ", 1)
            _validate_sha256(digest)
            path_parts(path)
        except DATA_ERRORS:
            report.add(check, CHECKSUM, "invalid_checksum_row", detail=line)
            continue
        if path in seen:
            report.add(check, path, "duplicate_checksum_row", detail=line)
        elif path not in eligible:
            report.add(check, path, "excluded_or_missing_checksum_path")
        else:
            attempt(report, check, path, "checksum_payload_mismatch", lambda: reader.digest(path, digest))
        seen.add(path)
    for path in sorted(eligible - seen):
        report.add(check, path, "checksum_path_omitted")


def _registry_rows(raw, budget):
    if not isinstance(raw, list):
        raise ValueError("Expected registry rows.")
    for row in raw:
        budget.entry()
        if not isinstance(row, dict):
            raise ValueError("Expected an asset object.")
    return raw


def check_registry(reader, report, files):
    check = "asset_registry"
    rows = attempt(report, check, REGISTRY, "asset_registry_unreadable",
                   lambda: _registry_rows(reader.json(REGISTRY), reader.budget), missing="unavailable")
    if rows is None:
        return set()
    keys = ("asset_id", "relative_path", "sha256")
    valid = []
    for line, row in enumerate(rows, 1):
        if not all(isinstance(row.get(key), str) and row[key] for key in keys):
            report.add(check, REGISTRY, "invalid_asset_identity", detail=line)
            continue
        valid.append((line, row))
    duplicates = {key: Counter(row[key] for _, row in valid) for key in keys}
    historical = {
        row["relative_path"] for _, row in valid if row.get("approval_status") in ("HISTORICAL", "SUPERSEDED")
    }
    by_id = {row["asset_id"]: row for _, row in valid}
    for line, row in valid:
        path = row["relative_path"]

        def verify_asset():
            path_parts(path)
            if any(duplicates[key][row[key]] > 1 for key in keys):
                report.add(check, path, "duplicate_asset_identity")
            size = row.get("file_size_bytes")
            if type(size) is not int or size < 0:
                raise ValueError("Invalid asset length.")
            digest = row["sha256"]
            lower_path = path.lower()
            if lower_path.endswith(".zip"):
                verify_zip(reader, path, digest, size)
            else:
                reader.digest(path, digest, size)
            if lower_path.endswith(".png"):
                image = reader.png(path, digest)
                if image.size != (row.get("width"), row.get("height")):
                    report.add(check, path, "asset_dimensions_mismatch")
            for field in RELATIONSHIPS:
                refs = row.get(field, [])
                if not isinstance(refs, list) or any(not isinstance(ref, str) or ref not in by_id for ref in refs):
                    report.add(check, path, "unresolved_asset_relationship", detail=field)
            companion = row.get("companion_documentation", [])
            if not isinstance(companion, list) or any(not isinstance(ref, str) or ref not in files for ref in companion):
                report.add(check, path, "missing_companion_document")

        attempt(report, check, path if path in files else REGISTRY, "invalid_asset_record_or_payload",
                verify_asset, detail=line)
    return historical


class ZipSnapshot:
    """Expose the initial extent and bound ZipFile's central-directory read."""

    def __init__(self, stream, size, budget):
        self.stream = stream
        self.size = size
        self.budget = budget

    def tell(self):
        return self.stream.tell()

    def seek(self, offset, whence=os.SEEK_SET):
        if whence == os.SEEK_END:
            return self.stream.seek(self.size + offset)
        return self.stream.seek(offset, whence)

    def read(self, size=-1):
        remaining = max(0, self.size - self.tell())
        size = remaining if size < 0 else min(size, remaining)
        if size > TEXT_LIMIT:
            raise SnapshotTooLarge("ZIP metadata exceeds the read limit.")
        self.budget.read(size)
        return self.stream.read(size)

    def seekable(self):
        return True


def verify_zip(reader, path, digest, size=None):
    _validate_sha256(digest)
    reader.budget.entry()
    limit = reader.budget.limits.max_hash_file_bytes
    with _snapshot_stream(reader.fd, path_parts(path), limit, reserve=reader.budget.read) as (stream, length):
        actual = sha256()
        remaining = length
        while remaining and (block := stream.read(min(remaining, 1024 * 1024))):
            actual.update(block)
            remaining -= len(block)
        if remaining or (size is not None and length != size) or actual.hexdigest() != digest:
            raise ValueError("ZIP payload pin mismatch.")
        with zipfile.ZipFile(ZipSnapshot(stream, length, reader.budget)) as archive:
            members = archive.infolist()
            expanded = sum(item.file_size for item in members)
            if len(members) > MAX_ENTRIES or expanded > limit:
                raise SnapshotTooLarge("ZIP exceeds CRC validation limits.")
            reader.budget.read(expanded)
            for item in members:
                reader.budget.entry()
                if item.flag_bits & 1:
                    raise ValueError("Encrypted ZIP member.")
                if item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    raise SnapshotTooLarge("ZIP compression method is outside bounded verification.")
                with archive.open(item) as member:
                    remaining = item.file_size
                    while block := member.read(1024 * 1024):
                        remaining -= len(block)
                    if remaining:
                        raise ValueError("ZIP member length mismatch.")
        stream.seek(length)


def compatibility_documents(reader, report, files):
    """Classify both ends of a documented alias after verifying both payload pins."""
    aliases = {}
    for path in sorted(files):
        relative = PurePosixPath(path)
        if relative.name != "SET_MANIFEST.json" or RELEASE_SKIP_DIRS.intersection(relative.parts[:-1]):
            continue

        def inspect():
            doc = reader.json(path)
            if not isinstance(doc, dict):
                raise ValueError("Expected release manifest object.")
            prior = doc.get("supersedes")
            if not isinstance(prior, dict):
                return
            rows = prior.get("archived_files", [])
            if isinstance(rows, dict):
                rows = rows.values()
            elif not isinstance(rows, list):
                raise ValueError("Expected archived file records.")
            for row in rows:
                reader.budget.entry()
                if not isinstance(row, dict):
                    raise ValueError("Expected archived file object.")
                if "compatibility_copy_path" not in row:
                    continue
                approval = doc.get("approval", {})
                approved = isinstance(approval, dict) and (
                    (approval.get("approval_status") == "APPROVED" and approval.get("scope"))
                    or (doc.get("status") == "approved_active" and doc.get("scope") and approval.get("reply_exact"))
                )
                if not approved:
                    raise ValueError("Compatibility copy manifest lacks approval and scope.")
                alias, target, digest = row["compatibility_copy_path"], row["archived_path"], row["sha256"]
                if alias == target or (alias in aliases and aliases[alias] != (target, digest)):
                    raise ValueError("Invalid or conflicting compatibility copy.")
                for key in (alias, target):
                    if key not in files:
                        raise ValueError("Compatibility copy endpoint is absent.")
                    reader.digest(key, digest)
                aliases[alias] = (target, digest)

        attempt(report, "compatibility_documents", path, "invalid_compatibility_copy", inspect)
    return set(aliases) | {target for target, _ in aliases.values()}


def check_reconstruction(reader, report, files, directories):
    check = "reconstruction_paths"
    if RECONSTRUCTION not in files:
        report.add(check, RECONSTRUCTION, "reconstruction_manifest_unavailable", "unavailable")
        return
    record = attempt(report, check, RECONSTRUCTION, "reconstruction_manifest_unreadable",
                     lambda: reader.json(RECONSTRUCTION))
    if not isinstance(record, dict):
        report.add(check, RECONSTRUCTION, "invalid_reconstruction_manifest")
        return
    for field, present in (("required_documents", files), ("required_directories", directories)):
        paths = record.get(field)
        if not isinstance(paths, list):
            report.add(check, RECONSTRUCTION, "invalid_required_path_list", detail=field)
            continue
        for line, path in enumerate(paths, 1):
            reader.budget.entry()
            if not isinstance(path, str) or path not in present:
                report.add(check, RECONSTRUCTION, "missing_required_path", detail=f"{field}:{line}")


def check_originals(reader, report, kind, configured):
    from project_config import _absolute_directory

    check = f"{kind}_inventory"
    path = f"99_Reconstruction/{kind.upper()}_INVENTORY.tsv"
    if configured is None:
        report.add(check, path, "root_not_configured", "unavailable")
        return
    try:
        with _absolute_directory(Path(configured)) as fd:
            external = Reader(fd, reader.budget)
            attempt(report, check, path, "inventory_unreadable",
                    lambda: verify_inventory(reader, external, report, check, kind, path), missing="unavailable")
    except DATA_ERRORS:
        report.add(check, None, "root_unavailable", "unavailable", root=kind)


def verify_inventory(reader, external, report, check, kind, path):
    table = csv.DictReader(StringIO(reader.raw(path).decode("utf-8")), delimiter="\t", strict=True)
    names = table.fieldnames
    required = {"source_path", "size", "sha256"}
    if not names or len(set(names)) != len(names) or not required.issubset(names):
        raise ValueError("Missing or duplicate inventory columns.")
    seen = set()
    for row in table:
        reader.budget.entry()
        try:
            key = row["source_path"]
            path_parts(key)
            size = int(row["size"])
            digest = row["sha256"]
            _validate_sha256(digest)
            if size < 0 or key in seen or None in row:
                raise ValueError("Invalid inventory row.")
        except DATA_ERRORS:
            report.add(check, path, "invalid_inventory_row", detail=table.line_num)
            continue
        seen.add(key)
        attempt(report, check, key, "original_missing_or_mismatched",
                lambda: external.digest(key, digest, size), root=kind, missing="unavailable")
    if kind == "source":
        for key, entry_type in external.entries():
            if entry_type == "unsafe" or (entry_type == "file" and key not in seen):
                report.add(check, key, "unexpected_source_entry", root=kind)


def repository_checks(reader, report, policy):
    dependencies = (("source", policy.source_root), ("transport", policy.transport_root))
    for kind, configured in dependencies:
        if configured is None:
            check_originals(reader, report, kind, configured)
    report.add("live_dependencies", None, "runtime_dependencies_unchecked", "unavailable",
               detail="Live model, node, media and runtime compatibility checks require a live environment.")
    files, directories = set(), {"."}
    report.check("filesystem_inventory")
    for path, kind in reader.entries(skip=SKIP_TREES):
        report.checked("filesystem_inventory")
        if kind == "file":
            files.add(path)
        elif kind == "directory":
            directories.add(path)
        else:
            report.add("filesystem_inventory", path, "unsupported_entry")
    historical = check_registry(reader, report, files)
    historical.update(compatibility_documents(reader, report, files))
    check_content(reader, report, files, directories, historical)
    check_checksums(reader, report, files)
    check_reconstruction(reader, report, files, directories)
    for kind, configured in dependencies:
        if configured is not None:
            check_originals(reader, report, kind, configured)
