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
from urllib.parse import unquote, urlsplit
import zipfile
import zlib

from PIL import Image

from approval_set import _json_object
from artifact_io import _read_file, _validate_sha256, _parts, hash_snapshot, _directory, SnapshotTooLarge

MAX_FINDINGS = 200
MAX_ENTRIES = 20_000
MAX_READ_BYTES = 2 * 1024**3
TEXT_LIMIT = 4 * 1024**2
FILE_LIMIT = 256 * 1024**2
PNG_LIMIT = 64 * 1024**2
PIXEL_LIMIT = 32 * 1024**2
DATA_ERRORS = (
    OSError, ValueError, TypeError, KeyError, SyntaxError, RecursionError, OverflowError,
    csv.Error, Image.DecompressionBombError, zipfile.BadZipFile, zlib.error, NotImplementedError,
)
CHECKSUM = "SHA256SUMS.txt"
REGISTRY = "MASTER_ASSET_REGISTRY.json"
RECONSTRUCTION = "99_Reconstruction/Reconstruction_Manifest.json"
SKIP_TREES = {".git", ".venv", "__pycache__", "asset-mcp", "agent-events-mcp"}
CHECKSUM_EXCLUSIONS = {CHECKSUM, "Daisy_Reconstruction_Review.zip", "events_mcp_handover.md"}
RELATIONSHIPS = ("parent_assets", "derived_assets", "supersedes", "related_assets", "development_dependencies")


class BudgetExhausted(Exception):
    pass


class Budget:
    def __init__(self):
        self.entries = 0
        self.bytes = 0

    def entry(self):
        self.entries += 1
        if self.entries > MAX_ENTRIES:
            raise BudgetExhausted

    def read(self, size):
        if self.bytes + size > MAX_READ_BYTES:
            raise BudgetExhausted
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

    def _limit(self, limit):
        remaining = MAX_READ_BYTES - self.budget.bytes
        if remaining <= 0:
            raise BudgetExhausted
        return min(limit, remaining)

    def raw(self, path, limit=TEXT_LIMIT):
        self.budget.entry()
        try:
            raw = _read_file(self.fd, path_parts(path), self._limit(limit))
        except SnapshotTooLarge:
            if self._limit(limit) < limit:
                raise BudgetExhausted from None
            raise
        self.budget.read(len(raw))
        return raw

    def json(self, path):
        return json_value(self.raw(path))

    def digest(self, path, expected, size=None):
        self.budget.entry()
        _validate_sha256(expected)
        try:
            actual, length, _ = hash_snapshot(self.fd, path_parts(path), self._limit(FILE_LIMIT))
        except SnapshotTooLarge:
            if self._limit(FILE_LIMIT) < FILE_LIMIT:
                raise BudgetExhausted from None
            raise
        self.budget.read(length)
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
    for link in re.findall(r"(?<!!)\[[^\]\n]+\]\(([^\n]+?)\)", text):
        url = urlsplit(link.strip().strip("<>"))
        if url.path and not url.scheme and not url.netloc:
            yield unquote(url.path)


def check_content(reader, report, files, directories, historical):
    suffixes = {".json": "json_syntax", ".py": "python_syntax", ".md": "markdown_links"}
    for check in suffixes.values():
        report.check(check)
    for path in sorted(files):
        suffix = PurePosixPath(path).suffix.lower()
        check = suffixes.get(suffix)
        if check is None:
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
                    if relative not in files and relative not in directories:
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
    historical = set()
    by_id = {row["asset_id"]: row for _, row in valid}
    for line, row in valid:
        path = row["relative_path"]
        status = row.get("approval_status")

        def verify_asset():
            path_parts(path)
            if any(duplicates[key][row[key]] > 1 for key in keys):
                report.add(check, path, "duplicate_asset_identity")
            size = row.get("file_size_bytes")
            if type(size) is not int or size < 0:
                raise ValueError("Invalid asset length.")
            digest = row["sha256"]
            reader.digest(path, digest, size)
            if path.lower().endswith(".png"):
                image = reader.png(path, digest)
                if image.size != (row.get("width"), row.get("height")):
                    report.add(check, path, "asset_dimensions_mismatch")
            if path.lower().endswith(".zip"):
                verify_zip(reader, path, digest)
            for field in RELATIONSHIPS:
                refs = row.get(field, [])
                if not isinstance(refs, list) or any(not isinstance(ref, str) or ref not in by_id for ref in refs):
                    report.add(check, path, "unresolved_asset_relationship", detail=field)
            companion = row.get("companion_documentation", [])
            if not isinstance(companion, list) or any(not isinstance(ref, str) or ref not in files for ref in companion):
                report.add(check, path, "missing_companion_document")
            if status in ("HISTORICAL", "SUPERSEDED"):
                historical.add(path)

        attempt(report, check, path if path in files else REGISTRY, "invalid_asset_record_or_payload",
                verify_asset, detail=line)
    return historical


def verify_zip(reader, path, digest):
    data = reader.raw(path, PNG_LIMIT)
    if sha256(data).hexdigest() != digest:
        raise ValueError("ZIP pin mismatch.")
    with zipfile.ZipFile(BytesIO(data)) as archive:
        members = archive.infolist()
        if len(members) > MAX_ENTRIES or sum(item.file_size for item in members) > FILE_LIMIT:
            raise SnapshotTooLarge("ZIP exceeds CRC validation limits.")
        for item in members:
            reader.budget.entry()
            if item.flag_bits & 1:
                raise ValueError("Encrypted ZIP member.")
            with archive.open(item) as stream:
                while block := stream.read(1024 * 1024):
                    reader.budget.read(len(block))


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
    check_content(reader, report, files, directories, historical)
    check_checksums(reader, report, files)
    check_reconstruction(reader, report, files, directories)
    check_originals(reader, report, "source", policy.source_root)
    check_originals(reader, report, "transport", policy.transport_root)
    report.add("live_dependencies", None, "runtime_dependencies_unchecked", "unavailable")
