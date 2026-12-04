"""Byte-preserving patches for controlled project documents."""

import json
import os
import re
import stat
from hashlib import sha256

from approval_set import VERSION, _check_alias, _checked_directory, _name_key, _path_parts
from artifact_io import _read_file, hash_snapshot
from png_snapshot import MAX_HEADER_BYTES, png_header
from project_governance import (
    MAX_ARTIFACT,
    MAX_DOCUMENT,
    MAX_SCOPED_DOCUMENT_BYTES,
    AppendMarkdownText,
    ChecksumUpdate,
    CompletedPublication,
    CreateMarkdown,
    CreateScopedMarkdown,
    HistoricalMapping,
    PublicationApproval,
    PublicationStatus,
    ReleaseTransition,
    UpdateSection,
    _inline,
    _reject_json_constant,
    _unique_pairs,
)
from project_owner_decision import DecisionAttestation, DecisionRef
from publication_identity import (
    APPROVED_REGISTRY_STATES,
    WORKING_REGISTRY_STATES,
    grant_id,
    logical_member_id,
    predecessor_record,
    manifest_policy,
    registry_member,
    registry_state,
    release_registry_mapping,
    require_asset_id,
    verify_manifest_registry_review,
    verify_registry_companions,
)

DECODER = json.JSONDecoder(object_pairs_hook=_unique_pairs, parse_constant=_reject_json_constant)
HEADING = re.compile(r"(#{1,6})(?:[ \t]+(.*))?$")
FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
CHECKSUM = re.compile(rb"([0-9a-fA-F]{64})( [ *])(.+)")


def _newline(document):
    return "\r\n" if "\r\n" in document and "\n" not in document.replace("\r\n", "") else "\n"


def _section(before, operation):
    document = before.decode("utf-8")
    headings = []
    offset = 0
    fence = None
    entry_start = None
    for line in document.splitlines(keepends=True):
        text = line.rstrip("\r\n")
        marker = FENCE.fullmatch(text)
        if fence:
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                fence = None
        elif marker:
            fence = marker[1]
        elif re.fullmatch(r"<!-- governance-entry: [a-f0-9]{64} -->", text):
            if entry_start is not None:
                raise ValueError("Resolve consecutive governance entry markers.")
            entry_start = offset
        elif ("<" in text or text.startswith((">", "\t"))
              or re.match(r" {1,3}#{1,6}(?:[ \t]|$)", text)
              or re.fullmatch(r" {0,3}(?:=+|-+)[ \t]*", text)):
            raise ValueError("Use unindented ATX sections without raw HTML, blockquotes or Setext headings.")
        elif heading := HEADING.fullmatch(text):
            label = re.sub(r"(?:^|[ \t]+)#+$", "", (heading[2] or "").rstrip()).strip()
            headings.append((label, len(heading[1]), entry_start if entry_start is not None else offset,
                             offset + len(line), entry_start is not None))
            entry_start = None
        elif entry_start is not None:
            raise ValueError("Keep the governance entry marker immediately before its heading.")
        offset += len(line)
    matches = [index for index, row in enumerate(headings) if _name_key(row[0]) == _name_key(operation.heading)]
    if fence or entry_start is not None or len(matches) != 1 or headings[matches[0]][0] != operation.heading:
        raise ValueError("Resolve a missing, differently spelled or ambiguous Markdown heading and close open fences.")
    index = matches[0]
    _, level, _, start, protected = headings[index]
    if protected:
        raise ValueError("Preserve recorded governance entries. Append a new decision instead.")
    following = headings[index + 1:]
    if following and following[0][1] > level:
        raise ValueError("The section has child headings. Grant and update a leaf section instead.")
    end = following[0][2] if following else len(document)
    newline = _newline(document)
    prefix = "" if document[:start].endswith("\n") else newline
    body = newline.join(_inline(line) for line in operation.body.splitlines())
    replacement = prefix + newline + body + newline + (newline if following else "")
    return (document[:start] + replacement + document[end:]).encode(), {
        "heading": operation.heading, "before": document[start:end], "after": replacement,
    }


# Reserve the structured append markers and recognizable legacy records even
# inside code or comments. Protect the tail because the last entry has no end marker.
IMMUTABLE_RECORD = re.compile(
    rb"<!--\s*(?:governance[-_](?:entry|registration)|publication[-_](?:approval|status))\s*:"
    rb"|^[ \t]*(?:D-[0-9]+[ \t]*:|#{1,6}[ \t]+(?:development decision|published release "
    rb"(?:approval|status)|owner (?:decision|approval)|approval history|historical decisions)\b)",
    re.I | re.M,
)


def _immutable_tail(document):
    match = IMMUTABLE_RECORD.search(document)
    if match is None:
        return None
    start = document.rfind(b"\n", 0, match.start()) + 1
    # Include the separating blank lines so a patch cannot join a marker or
    # heading to the preceding paragraph.
    while document.endswith((b"\n\n", b"\n\r\n"), 0, start):
        start -= 2 if document.endswith(b"\r\n", 0, start) else 1
    if start:
        start -= 2 if document.endswith(b"\r\n", 0, start) else 1
    return document[start:]


def _working_prefix(document, tail):
    if tail is None:
        return
    prefix = document[:-len(tail)]
    if b"<" in prefix:
        raise ValueError("Keep the prefix before immutable records free of raw HTML.")
    fence = None
    for line in prefix.decode().split("\n"):
        marker = FENCE.fullmatch(line.rstrip("\r"))
        if marker and fence is None:
            fence = marker[1]
        elif marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
            fence = None
    if fence:
        raise ValueError("Keep immutable governance entries outside fenced code.")


def scoped_markdown_change(before, operation):
    original = b"" if before is None else before
    if len(original) > MAX_SCOPED_DOCUMENT_BYTES:
        raise ValueError("The Markdown document exceeds the scoped byte limit.")
    original.decode("utf-8")
    if isinstance(operation, CreateScopedMarkdown):
        if before is not None:
            raise ValueError("Use scoped creation only for an absent document.")
        start = end = 0
        inserted = operation.content.encode()
        if sha256(inserted).hexdigest() != operation.content_sha256:
            raise ValueError("The supplied content SHA-256 differs from the exact UTF-8 bytes.")
    else:
        anchor = operation.anchor.encode()
        start = original.find(anchor)
        if start < 0 or original.find(anchor, start + 1) >= 0:
            raise ValueError("Use an exact anchor that occurs once in the document (including overlapping matches).")
        end = start + len(anchor)
        if isinstance(operation, AppendMarkdownText):
            start = end
            inserted = operation.content.encode()
        else:
            inserted = operation.replacement.encode()
    after = original[:start] + inserted + original[end:]
    if len(after) > MAX_SCOPED_DOCUMENT_BYTES:
        raise ValueError("The proposed Markdown document exceeds the scoped byte limit.")
    if any(re.search(rb"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]|\r(?!\n)", data) for data in (original, after)):
        raise ValueError("Use UTF-8 Markdown with LF or CRLF line endings and no control bytes.")
    tail = _immutable_tail(original)
    if (tail != _immutable_tail(after)
            or (tail is not None and (end > len(original) - len(tail) or start >= len(original) - len(tail)))):
        raise ValueError("Preserve immutable governance records. Use the existing typed decision or publication append.")
    _working_prefix(after, tail)
    return after, {
        "start_byte": start, "end_byte": end, "inserted_bytes": len(inserted),
        "removed_sha256": sha256(original[start:end]).hexdigest(),
        "inserted_sha256": sha256(inserted).hexdigest(),
    }


def _open_evidence(root, path):
    return _checked_directory(root, _path_parts(path)[:-1])


def _evidence(root, path, digest, *, json_document=False, png=False):
    name = _path_parts(path)[-1]
    try:
        return _read_evidence(root, path, name, digest, json_document, png)
    except OSError as exc:
        raise ValueError(f"Evidence is unavailable at {path!r}. Restore the pinned file and retry.") from exc


def _read_evidence(root, path, name, digest, json_document, png):
    with _open_evidence(root, path) as folder:
        _check_alias(folder, name)
        info = os.stat(name, dir_fd=folder, follow_symlinks=False)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError(f"Use a regular unlinked evidence file at {path!r}.")
        actual, size, prefix = hash_snapshot(
            folder, [name], MAX_ARTIFACT, prefix_bytes=MAX_HEADER_BYTES if png else 0,
        )
        if actual != digest:
            raise ValueError(f"Evidence changed at {path!r}. Restore the pin or review a fresh plan.")
        if json_document:
            raw = _read_file(folder, [name], MAX_DOCUMENT)
            if sha256(raw).hexdigest() != digest:
                raise ValueError(f"Evidence changed at {path!r}. Reopen and pin it again.")
            parsed = DECODER.decode(raw.decode().lstrip(" \t\r\n"))
            if not isinstance(parsed, dict):
                raise ValueError(f"Expected a JSON object at {path!r}.")
            return parsed
    if png:
        header = png_header(prefix, byte_count=size)
        return {"file_size_bytes": size, "width": header["width"], "height": header["height"]}
    return size


def _array(document):
    rows = DECODER.decode(document.lstrip(" \t\r\n"))
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("Use a JSON array of records.")
    cursor = document.index("[") + 1
    spans = []
    for _ in rows:
        while document[cursor] in " \t\r\n,":
            cursor += 1
        start = cursor
        _, cursor = DECODER.raw_decode(document, start)
        spans.append((start, cursor))
    return rows, spans


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True)


def _append_row(document, spans, row):
    index = spans[-1][1] if spans else document.index("[") + 1
    return document[:index] + ("," if spans else "") + _newline(document) + _json(row) + document[index:]


def _patch_fields(document, start, updates):
    """Replace only the JSON value tokens of changed fields."""
    cursor = start + 1
    edits = []
    while True:
        while document[cursor] in " \t\r\n,":
            cursor += 1
        if document[cursor] == "}":
            break
        key, cursor = DECODER.raw_decode(document, cursor)
        while document[cursor] in " \t\r\n:":
            cursor += 1
        value_start = cursor
        old, cursor = DECODER.raw_decode(document, cursor)
        if key in updates and old != updates[key]:
            value = updates[key]
            if key == "approval_evidence" and old and value[:-1] == old:
                original = document[value_start:cursor]
                end = len(original[:-1].rstrip(" \t\r\n"))
                edits.append((value_start + end, value_start + end, "," + _json(value[-1])))
            else:
                edits.append((value_start, cursor, _json(value)))
    return edits


def _history(root, before, operation):
    document = before.decode("utf-8")
    rows, spans = _array(document)
    for row in rows:
        if (not isinstance(row.get("source_path"), str) or not isinstance(row.get("archived_path"), str)
                or not re.fullmatch(r"[a-f0-9]{64}", str(row.get("source_sha256")))):
            raise ValueError("Use a historical mapping array with source_path, source_sha256 and archived_path.")
        if (_name_key(row["source_path"]) == _name_key(operation.source_path)
                and row["source_sha256"] == operation.source_sha256):
            raise ValueError("This historical source path and hash are already recorded. Retry the original write.")
    _evidence(root, operation.archived_path, operation.source_sha256)
    row = operation.model_dump(exclude={"target", "kind"})
    return _append_row(document, spans, row).encode(), {"append_record": row}


def _checksum(root, before, operation, *, retire=False, verify=False):
    document = before.decode("utf-8")
    path = operation.artifact.path
    matches = []
    offset = 0
    for line in before.splitlines(keepends=True):
        text = line.rstrip(b"\r\n")
        match = CHECKSUM.fullmatch(text)
        if match and _name_key(match[3].decode()) == _name_key(path):
            matches.append((offset, match[1].decode().lower(), match[3].decode(), len(line)))
        elif not match:
            unparsed = re.fullmatch(rb"[^ \t]+[ \t]+\*?(.+)", text)
            if unparsed and _name_key(unparsed[1].decode()) == _name_key(path):
                raise ValueError("Repair the malformed checksum entry for the exact artifact path.")
        offset += len(line)
    previous = operation.artifact.sha256 if retire or verify else operation.previous_sha256
    proposed = None if retire else operation.artifact.sha256
    if len(matches) > 1 or (matches and matches[0][2] != path):
        raise ValueError("Resolve duplicate or case-aliased checksum entries for the exact path.")
    if (matches[0][1] if matches else None) != previous:
        raise ValueError("The selected checksum entry differs. Inspect the inventory and use the exact previous pin.")
    if retire:
        start, _, _, length = matches[0]
        return before[:start] + before[start + length:], {"path": path, "before": previous, "after": None}
    _evidence(root, path, proposed)
    if verify:
        return before, {"path": path, "sha256": proposed}
    if matches:
        start = matches[0][0]
        after = before[:start] + proposed.encode() + before[start + 64:]
    else:
        newline = _newline(document)
        separator = newline if before and not before.endswith(b"\n") else ""
        after = before + f"{separator}{proposed}  {path}{newline}".encode()
    return after, {"path": path, "before": previous, "after": proposed}


def verify_checksum(root, before, operation):
    return _checksum(root, before, operation, verify=True)[1]


def _member_at(manifest, filename, digest):
    members = manifest.get("members")
    if not isinstance(members, list) or not all(isinstance(row, dict) for row in members):
        raise ValueError("Use a publication manifest with member records.")
    matches = [row for row in members if isinstance(row.get("published_filename"), str)
               and _name_key(row["published_filename"]) == _name_key(filename)]
    if (len(matches) != 1 or matches[0]["published_filename"] != filename
            or matches[0].get("sha256") != digest or not isinstance(matches[0].get("member_id"), str)):
        raise ValueError("The artifact must match exactly one published manifest member.")
    member_id = matches[0]["member_id"]
    if sum(row.get("member_id") == member_id for row in members) != 1:
        raise ValueError("Resolve duplicate published member identities in the active manifest.")
    return matches[0]


def _published_transition(root, operation, grant, config):
    release = operation.manifest.path.rsplit("/", 1)[0]
    active = _evidence(root, operation.manifest.path, operation.manifest.sha256, json_document=True)
    artifact = operation.member.artifact
    filename = artifact.path.removeprefix(release + "/")
    approval = active.get("approval")
    version = active.get("release_version")
    if (active.get("schema_version") != 1 or active.get("status") != "approved_active"
            or active.get("release_root") != release or "/" in filename
            or not isinstance(version, str) or not version
            or not isinstance(approval, dict) or not isinstance(approval.get("scope"), str)
            or not approval["scope"].strip()):
        raise ValueError("Supply the pinned active v1 publication manifest with recorded owner scope.")
    if "decision_ref" in active:
        decision = DecisionAttestation.model_validate(approval)
        reference = DecisionRef.model_validate(active["decision_ref"])
        if (decision.decision != "approve" or decision.scope not in {"release", "release_and_derivatives"}
                or not re.fullmatch(r"[0-9a-f]{64}", reference.sha256)):
            raise ValueError("Use a publication manifest with a pinned release approval.")
    elif (not isinstance(approval.get("limitations"), list)
          or not all(isinstance(item, str) for item in approval["limitations"])):
        raise ValueError("The inline approval must declare a limitations list.")
    member = _member_at(active, filename, artifact.sha256)
    member_id = member["member_id"]
    _evidence(root, artifact.path, artifact.sha256)
    policy = manifest_policy(active, config)
    if artifact.path in grant.manifest_new_rows:
        from publish_approved_set import read_completed_publication

        if not policy:
            raise ValueError("The active manifest must declare the configured asset ID policy.")
        mapping = release_registry_mapping(grant, operation.target, active, member, artifact.path, policy)
        if operation.member.asset_id != mapping["asset_id"]:
            raise ValueError("Use the configured asset ID derived from the verified published PNG SHA-256.")
        intent = read_completed_publication(root, config, operation.manifest, operation.publication_plan_sha256)
        _publication_decision(root, intent)
        verify_manifest_registry_review(
            intent["publication_review"], operation.target, active, member, artifact.path, mapping,
        )
        return active, None
    if policy:
        expected = require_asset_id(policy, member.get("asset_id"), artifact.sha256, artifact.path)
        grant_id(grant, operation.target, artifact.path, expected)
        if operation.member.asset_id != expected:
            raise ValueError(f"Use published asset ID {expected!r} for {artifact.path!r}.")
    archive = active.get("supersedes")
    if archive is None:
        if operation.previous or (policy and member.get("prior_member") is not None):
            raise ValueError("The publication manifest has no previous release.")
        return active, None
    if not isinstance(archive, dict) or not isinstance(archive.get("archived_files"), dict):
        raise ValueError("The publication manifest must identify its archived prior release.")
    archive_base = archive.get("archive_path")
    manifest_path = archive.get("archived_manifest_path")
    if (not isinstance(archive_base, str) or not archive_base.startswith(f"{release}/Approved/")
            or manifest_path != f"{archive_base}/SET_MANIFEST.json"):
        raise ValueError("Use the archive declared under the configured release root.")
    old_manifest = _evidence(root, manifest_path, archive.get("archived_manifest_sha256"), json_document=True)
    old_members = old_manifest.get("members")
    if not isinstance(old_members, list) or not all(isinstance(row, dict) for row in old_members):
        raise ValueError("The archived manifest must identify its prior members.")
    matches = [row for row in old_members if logical_member_id(row) == member_id]
    if not matches and operation.previous is None:
        if policy and member.get("prior_member") is not None:
            raise ValueError("The published predecessor evidence has no matching archived member.")
        return active, None
    if len(matches) != 1:
        raise ValueError("Resolve the exact previous member identity in the archived manifest.")
    old = matches[0]
    old_name = old.get("published_filename", old.get("filename"))
    if not isinstance(old_name, str) or len(_path_parts(old_name)) != 1:
        raise ValueError("The prior member must declare its original filename.")
    old_path = f"{release}/{old_name}"
    archived = archive["archived_files"].get(old_path)
    if not isinstance(archived, dict) or archived.get("sha256") != old.get("sha256"):
        raise ValueError("The publication archive does not resolve the prior member pin.")
    archive_path = archived.get("archived_path")
    if not isinstance(archive_path, str) or not archive_path.startswith(archive_base + "/"):
        raise ValueError("The previous artifact must resolve inside its declared release archive.")
    _evidence(root, archive_path, archived["sha256"])
    if policy and member.get("prior_member") != predecessor_record(release, {**old, "published_filename": old_name}, archive):
        raise ValueError("The published predecessor evidence differs from the exact archived member.")
    if old["sha256"] == artifact.sha256:
        if operation.previous:
            raise ValueError("Identical encoded bytes update the same canonical asset row. Omit previous.")
        return active, old_path
    if (not operation.previous
            or (operation.previous.artifact.path, operation.previous.artifact.sha256) != (archive_path, old["sha256"])):
        raise ValueError(f"Supply the exact prior registry asset ID and archive pin at {archive_path!r}.")
    if policy:
        historical = manifest_policy(old_manifest, config, historical=True)
        old_id = old.get("asset_id")
        if historical:
            old_id = require_asset_id(historical, old_id, old["sha256"], archive_path)
        expected = grant_id(grant, operation.target, archive_path, old_id)
        if operation.previous.asset_id != expected:
            raise ValueError(f"Use predecessor asset ID {expected!r} at {archive_path!r}.")
    return active, old_path


def _registry(root, before, operation, grant, config):
    active, old_path = _published_transition(root, operation, grant, config)
    document = before.decode("utf-8")
    rows, spans = _array(document)
    required = {"asset_id", "filename", "relative_path", "sha256", "version", "approval_status",
                "approved_scope", "approval_evidence", "approved_applications", "supersedes", "superseded_by"}

    def find(member, *, allow_missing=False):
        if "asset_id_policy" in active:
            match = registry_member(rows, operation.target, member.asset_id, member.artifact.path,
                                    member.artifact.sha256)
            indices = [index for index, row in enumerate(rows) if row is match]
        else:
            indices = [index for index, row in enumerate(rows)
                       if (isinstance(row.get("asset_id"), str)
                           and _name_key(row["asset_id"]) == _name_key(member.asset_id))
                       or row.get("sha256") == member.artifact.sha256]
        if not indices and allow_missing:
            return None, None
        if len(indices) != 1:
            raise ValueError(f"Use one existing canonical registry row for {member.asset_id!r}.")
        index = indices[0]
        row = rows[index]
        if (not required <= row.keys() or row["asset_id"] != member.asset_id or row["sha256"] != member.artifact.sha256
                or not isinstance(row["relative_path"], str)
                or row["filename"] != _path_parts(row["relative_path"])[-1]
                or any(not isinstance(row[key], list) for key in
                       ("approved_scope", "approval_evidence", "approved_applications", "supersedes"))
                or row["superseded_by"] is not None):
            raise ValueError(f"Resolve the exact registry schema, identity and relationship for {member.asset_id!r}.")
        return index, row

    artifact = operation.member.artifact
    path = artifact.path
    prior_path = None if old_path is None or operation.previous else old_path
    new_grant = grant.manifest_new_rows.get(path)
    if new_grant:
        registry_state(rows, operation.target, grant, {
            "asset_id": operation.member.asset_id, "sha256": artifact.sha256,
        }, path)
    else:
        new_grant = grant.new_rows.get(operation.member.asset_id)
    index, row = find(operation.member, allow_missing=new_grant is not None and prior_path is None)
    if row is None:
        row = _new_row(root, operation.member, new_grant, active["approval"].get("limitations", []))
    existing_approval = row["approval_status"] in APPROVED_REGISTRY_STATES
    if prior_path:
        if not existing_approval or row["relative_path"] != prior_path:
            raise ValueError("Carry-forward must use the existing approved row at its prior published path.")
    elif (row["approval_status"] not in WORKING_REGISTRY_STATES
          or any(row[key] for key in ("approved_scope", "approval_evidence", "approved_applications", "supersedes"))):
        raise ValueError("Use an existing working successor row with empty approval and relationship fields.")
    approval = active["approval"]
    applications = active.get("intended_applications", [])
    if not isinstance(applications, list) or not all(isinstance(value, str) for value in applications):
        raise ValueError("The manifest's intended applications must be a string array.")
    evidence = {"relative_path": operation.manifest.path, "manifest_sha256": operation.manifest.sha256,
                "record": active["release_version"], "statement": approval["scope"]}
    updated = {
        "filename": _path_parts(path)[-1], "relative_path": path, "version": active["release_version"],
        "approval_status": (row["approval_status"] if prior_path
                            else "APPROVED_WITH_LIMITATIONS" if approval.get("limitations") else "APPROVED"),
        "approved_scope": [approval["scope"]],
        "approval_evidence": [*row["approval_evidence"], evidence],
        "approved_applications": applications,
    }
    patches = {index: updated} if index is not None else {}
    if operation.previous:
        previous_index, previous = find(operation.previous)
        archived_path = operation.previous.artifact.path
        if (previous_index == index or previous["relative_path"] != old_path or not previous["approved_scope"]
                or not previous["approval_evidence"]
                or previous["approval_status"] not in APPROVED_REGISTRY_STATES
                or operation.member.asset_id in previous["supersedes"]):
            raise ValueError("Use distinct canonical successor and previously approved predecessor rows.")
        patches[previous_index] = {
            "relative_path": archived_path, "filename": _path_parts(archived_path)[-1],
            "approval_status": "SUPERSEDED", "superseded_by": operation.member.asset_id,
        }
        updated["supersedes"] = [operation.previous.asset_id]
    moving = set(patches)
    paths = [_name_key(changes["relative_path"]) for changes in patches.values()]
    if index is None:
        paths.append(_name_key(path))
    if len(set(paths)) != len(paths) or any(
        _name_key(other["relative_path"]) in paths for position, other in enumerate(rows)
        if position not in moving and isinstance(other.get("relative_path"), str)
    ):
        raise ValueError("A registry destination already belongs to another record.")
    edits = []
    changes = {}
    for position, updates in patches.items():
        edits.extend(_patch_fields(document, spans[position][0], updates))
        changes[rows[position]["asset_id"]] = {
            key: {"before": rows[position][key], "after": value}
            for key, value in updates.items() if rows[position][key] != value
        }
    for start, end, value in sorted(edits, reverse=True):
        document = document[:start] + value + document[end:]
    change = {"registry_patch": changes}
    if index is None:
        published_row = {**row, **updated}
        _, patched_spans = _array(document)
        document = _append_row(document, patched_spans, published_row)
        change["append_record"] = published_row
    return document.encode(), change


def _new_row(root, member, grant, limitations):
    artifact = member.artifact
    if not artifact.path.lower().endswith(".png"):
        raise ValueError("A new canonical registry row requires a published PNG.")
    verify_registry_companions(root, grant.companion_documentation)
    filename = _path_parts(artifact.path)[-1]
    row = {
        "asset_id": member.asset_id, "sha256": artifact.sha256, "category": grant.category,
        "approval_status": "CANDIDATE", "original_filenames": [filename],
        "known_limitations": limitations, "superseded_by": None,
        "companion_documentation": grant.companion_documentation,
        **_evidence(root, artifact.path, artifact.sha256, png=True),
    }
    for field in ("approved_scope", "approval_evidence", "approved_applications", "related_assets", "parent_assets",
                  "derived_assets", "supersedes", "development_dependencies", "source_paths", "source_archives"):
        row[field] = []
    return row


def _publication_decision(root, intent):
    from project_owner_decision import require_publication_decision

    manifest = intent["manifest"]
    spec = intent["arguments"]
    ref = spec.get("decision_ref")
    if not ref or manifest.get("decision_ref") != ref:
        raise ValueError("Use a completed publication backed by a pinned owner decision.")
    reference = DecisionRef.model_validate(ref)
    release_root = spec["release_root"]
    with _checked_directory(root, _path_parts(release_root)) as release:
        decision = require_publication_decision(
            release, spec["project_id"], release_root, reference, intent["publication_review"],
        )
    attestation = decision["attestation"]
    if attestation != manifest.get("approval"):
        raise ValueError("The active manifest approval differs from the pinned owner decision.")
    return reference, attestation


def _publication_approval(root, before, operation, intent):
    reference, attestation = _publication_decision(root, intent)
    manifest = intent["manifest"]
    release_root = intent["arguments"]["release_root"]
    original = before.decode("utf-8")
    marker = f"<!-- publication-approval: {operation.manifest.sha256} -->"
    if marker in original.splitlines():
        raise ValueError("This publication is already recorded. Retry the original write.")
    fields = {
        "Release root": release_root,
        "Release version": manifest["release_version"],
        "Manifest path": operation.manifest.path,
        "Manifest SHA-256": operation.manifest.sha256,
        "Publication plan SHA-256": operation.publication_plan_sha256,
        "Owner decision ID": reference.request_id,
        "Owner decision SHA-256": reference.sha256,
        "Evidence mode": attestation["mode"],
        "Decision": attestation["decision"],
        "Owner": attestation["owner"],
        "Date": attestation["date"],
        "Scope": attestation["scope"],
        "Instruction": attestation["instruction"],
    }
    entry = _newline(original).join([
        "", "", marker, "## Published release approval", "",
        *(f"- {label}: {_inline(value)}" for label, value in fields.items()), "",
    ])
    return before + entry.encode(), {"append": entry}


def _publication_status(root, before, operation, intent):
    _publication_decision(root, intent)
    release_root = intent["arguments"]["release_root"]
    version = intent["arguments"].get("release_version")
    manifest = intent["manifest"]
    review = intent["publication_review"]
    if (not isinstance(version, str) or not VERSION.fullmatch(version)
            or any(source.get("release_root") != release_root or source.get("release_version") != version
                   for source in (manifest, review["inputs"]))
            or review.get("manifest_path") != operation.manifest.path):
        raise ValueError("Use the exact release root, version and manifest from the approved publication intent.")
    original = before.decode("utf-8")
    marker = f"<!-- publication-status: {operation.manifest.sha256} -->"
    if marker in original.splitlines():
        raise ValueError("This publication status is already recorded. Retry the original write.")
    fields = {
        "Release root": release_root,
        "Release version": version,
        "Manifest path": operation.manifest.path,
        "Manifest SHA-256": operation.manifest.sha256,
        "Publication plan SHA-256": operation.publication_plan_sha256,
        "Publication receipt path": operation.receipt.path,
        "Publication receipt SHA-256": operation.receipt.sha256,
    }
    entry = _newline(original).join([
        "", "", marker, "## Published release status", "",
        *(f"- {label}: {_inline(value)}" for label, value in fields.items()), "",
    ])
    return before + entry.encode(), {"append": entry}


def _retired_checksum(root, before, operation, intent):
    from publish_approved_set import ARCHIVE_INDEX, _archive_layout

    path, digest = operation.artifact.path, operation.artifact.sha256
    archive = intent["archive"]
    row = archive["archived_files"].get(path) if archive else None
    if not row or row["sha256"] != digest or path in intent["files"]:
        raise ValueError("Use an exact retired path and old SHA-256 from this completed publication.")
    base, pins, _ = _archive_layout(archive, operation.publication_plan_sha256)
    _evidence(root, "/".join([*base, ARCHIVE_INDEX]), pins[ARCHIVE_INDEX])
    _evidence(root, archive["archived_manifest_path"], archive["archived_manifest_sha256"])
    _evidence(root, row["archived_path"], digest)
    try:
        with _open_evidence(root, path) as folder:
            name = _path_parts(path)[-1]
            _check_alias(folder, name)
            os.stat(name, dir_fd=folder, follow_symlinks=False)
    except FileNotFoundError:
        return _checksum(root, before, operation, retire=True)
    raise ValueError("The retired path is occupied. Inspect the release before changing its inventory.")


def document_change(root, before, operation, grant, *, config):
    if isinstance(operation, CompletedPublication):
        from publish_approved_set import read_completed_publication

        receipt_pin = operation.receipt if isinstance(operation, PublicationStatus) else None
        intent = read_completed_publication(
            root, config, operation.manifest, operation.publication_plan_sha256, receipt_pin=receipt_pin,
        )
        if isinstance(operation, PublicationApproval):
            return _publication_approval(root, before, operation, intent)
        if isinstance(operation, PublicationStatus):
            return _publication_status(root, before, operation, intent)
        return _retired_checksum(root, before, operation, intent)
    if isinstance(operation, CreateMarkdown):
        if before is not None:
            raise ValueError("The Markdown target already exists. Retry the original write if applicable.")
        return operation.content.encode(), {"create": operation.content}
    if isinstance(operation, UpdateSection):
        return _section(before, operation)
    if isinstance(operation, HistoricalMapping):
        return _history(root, before, operation)
    if isinstance(operation, ChecksumUpdate):
        return _checksum(root, before, operation)
    if isinstance(operation, ReleaseTransition):
        return _registry(root, before, operation, grant, config)
    raise ValueError("Unsupported controlled document operation.")
