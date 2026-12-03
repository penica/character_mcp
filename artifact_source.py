"""Source inventory, native observation crops, and display contact sheets."""

import hashlib
import re
from collections import defaultdict
from io import BytesIO
from pathlib import Path
from typing import Annotated, Literal

from PIL import Image
from PIL import __version__ as PILLOW_VERSION
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StringConstraints
from typing_extensions import NotRequired, TypedDict

from artifact_io import canonical_json, plan_sha256, publish_packet, read_pinned

_TOOL = "artifact_source_packet"
_FAMILY = "source"
_FORMATS = ("PNG", "JPEG", "WEBP")
_MAX_PIXELS = 32 * 1024 * 1024
_MAX_ITEMS = 128
_IDENTIFIER = r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}"
_PRIVATE_TEXT = re.compile(
    r"(?:^|[\s(\"'=])(?:/|~[/\\]|[A-Za-z]:[/\\]|\\\\)"
    r"|(?:password|secret|api[_ -]?key|token)\s*[:=]"
    r"|\bbearer\s+\S+|://[^\s/]+@",
    re.IGNORECASE,
)
Identifier = Annotated[str, StringConstraints(pattern=f"^{_IDENTIFIER}$")]


class SourceRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str
    sha256: str
    role: str | None = None
    authority: str | dict[str, str] | None = None
    authority_scope: str | None = None
    authority_status: str | None = None


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    feature_id: str
    piece_id: str
    view: str
    source_path: str | None = None
    box: tuple[StrictInt, StrictInt, StrictInt, StrictInt] | None = Field(
        default=None, description="Native half-open [left, top, right, bottom] box in original pixels."
    )
    purpose: str
    certainty: Literal["observed", "inferred", "unknown"]
    limitations: str | list[str]


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _check_evidence_text(value):
    if isinstance(value, str):
        if len(value) > 4096 or _PRIVATE_TEXT.search(value):
            raise ValueError("Supply concise evidence text without host paths or credentials.")
    elif isinstance(value, list):
        if len(value) > _MAX_ITEMS:
            raise ValueError("Supply fewer evidence text entries.")
        for item in value:
            _check_evidence_text(item)
    elif isinstance(value, dict):
        if len(value) > _MAX_ITEMS:
            raise ValueError("Supply fewer authority fields.")
        for key, item in value.items():
            if re.fullmatch(r".*(?:password|secret|token|credential|api[_ -]?key).*", key, re.I):
                raise ValueError("Supply authority fields without credentials.")
            _check_evidence_text(key)
            _check_evidence_text(item)


def _ref_record(ref):
    record = ref.model_dump(exclude_none=True)
    for key in ("role", "authority", "authority_scope", "authority_status"):
        _check_evidence_text(record.get(key))
    return record


def _decode_original(data):
    try:
        with Image.open(BytesIO(data), formats=list(_FORMATS)) as encoded:
            if encoded.width * encoded.height > _MAX_PIXELS:
                raise ValueError("Select an original within the decoded pixel limit.")
            if getattr(encoded, "n_frames", 1) != 1:
                raise ValueError("Select a single-frame original.")
            encoded.load()
            profile = encoded.info.get("icc_profile")
            exif = encoded.getexif()
            orientation = exif.get(274)
            palette = None
            pixels = encoded.copy()
            if encoded.mode == "P":
                transparency = "transparency" in encoded.info or encoded.palette.mode == "RGBA"
                palette = {
                    "mode": encoded.palette.mode,
                    "entries": len(encoded.getpalette(encoded.palette.mode)) // len(encoded.palette.mode),
                    "has_transparency": transparency,
                }
                pixels = encoded.convert("RGBA" if transparency else "RGB")
            elif "transparency" in encoded.info and encoded.mode in {"1", "L", "RGB"}:
                pixels = encoded.convert("RGBA")
            inventory = {
                "format": encoded.format,
                "mode": encoded.mode,
                "size": list(encoded.size),
                "pixel_mode": pixels.mode,
                "pixel_sha256": _hash(pixels.tobytes()),
                "palette": palette,
                "icc_profile": {"bytes": len(profile), "sha256": _hash(profile)} if profile else None,
                "exif": {
                    "tags": sorted(exif.keys()),
                    "orientation": orientation if type(orientation) is int and 1 <= orientation <= 8 else None,
                },
            }
    except (OSError, SyntaxError, TypeError, Image.DecompressionBombError) as exc:
        raise ValueError("Select a readable PNG, JPEG, or WebP original.") from exc
    return pixels, inventory


def _encode_pixels(image, packet_files, path, image_format):
    # Drop source metadata while preserving the decoded samples.
    clean = Image.frombytes(image.mode, image.size, image.tobytes())
    buffer = BytesIO()
    clean.save(buffer, format=image_format)
    data = buffer.getvalue()
    with Image.open(BytesIO(data)) as reopened:
        if reopened.mode != clean.mode or reopened.size != clean.size or reopened.tobytes() != clean.tobytes():
            raise ValueError("The encoded artifact did not preserve the decoded pixels.")
        pixel_digest = _hash(reopened.tobytes())
    packet_files[path] = data
    return {
        "path": path,
        "format": image_format,
        "mode": clean.mode,
        "size": list(clean.size),
        "sha256": _hash(data),
        "pixel_sha256": pixel_digest,
    }


def _read_sources(root, originals, vendor_evidence):
    inventory = []
    images = {}
    groups = defaultdict(list)
    decoded_pixels = 0
    for ref in sorted(originals, key=lambda ref: ref.path):
        if ref.path in images:
            raise ValueError("Supply each original path once.")
        record = _ref_record(ref)
        data = read_pinned(root, ref.path, ref.sha256)
        pixels, metadata = _decode_original(data)
        decoded_pixels += pixels.width * pixels.height
        if decoded_pixels > _MAX_PIXELS:
            raise ValueError("Select fewer originals to stay within the packet decoded pixel limit.")
        images[ref.path] = pixels
        inventory.append({**record, **metadata, "bytes": len(data)})
        groups[ref.sha256].append(ref.path)

    vendor = []
    vendor_paths = set()
    for ref in sorted(vendor_evidence, key=lambda ref: ref.path):
        if ref.path in vendor_paths:
            raise ValueError("Supply each vendor evidence path once.")
        record = _ref_record(ref)
        vendor.append({**record, "bytes": len(read_pinned(root, ref.path, ref.sha256))})
        vendor_paths.add(ref.path)

    duplicates = [
        {"sha256": digest, "paths": paths}
        for digest, paths in sorted(groups.items()) if len(paths) > 1
    ]
    return images, inventory, vendor, duplicates


def _observation_crop(observation, images):
    source_path, box = observation.source_path, observation.box
    if source_path is None and box is None and observation.certainty == "unknown":
        return None
    if source_path not in images or box is None:
        raise ValueError("Supply an original source_path and native box for each supported observation.")
    image = images[source_path]
    left, top, right, bottom = box
    if not (0 <= left < right <= image.width and 0 <= top < bottom <= image.height):
        raise ValueError("Supply a nonempty native box within its source image.")
    return image.crop(box)


def _make_artifacts(observations, piece_ids, images):
    rows = []
    crops = []
    files = {}
    crop_pixels = 0
    thumbnails = []
    for index, obs in enumerate(observations, start=1):
        if obs.piece_id not in piece_ids:
            raise ValueError("Choose an observation piece_id from the supplied piece_ids.")
        if not obs.feature_id.strip():
            raise ValueError("Supply a feature_id for every observation.")
        for value in (obs.feature_id, obs.view, obs.purpose, obs.limitations):
            _check_evidence_text(value)
        row = {**obs.model_dump(mode="json"), "crop_path": None}
        crop = _observation_crop(obs, images)
        if crop is not None:
            crop_pixels += crop.width * crop.height
            if crop_pixels > _MAX_PIXELS:
                raise ValueError("Select smaller or fewer observation boxes to stay within the crop pixel limit.")
            image_format, extension = ("TIFF", "tiff") if crop.mode == "CMYK" else ("PNG", "png")
            row["crop_path"] = f"crops/{index:03d}.{extension}"
            crops.append(_encode_pixels(crop, files, row["crop_path"], image_format))
            display = crop.convert("RGBA")
            scale = min(160 / display.width, 160 / display.height, 1)
            tile = display.resize(
                (max(1, round(display.width * scale)), max(1, round(display.height * scale))),
                Image.Resampling.LANCZOS,
            )
            thumbnails.append((index, row["crop_path"], tile))
        rows.append(row)
    if not thumbnails:
        return rows, files, {"crops": crops, "contact_sheet": None}

    columns = min(4, len(thumbnails))
    cell = 176
    sheet = Image.new("RGB", (columns * cell, ((len(thumbnails) + columns - 1) // columns) * cell), "#e8e8e8")
    panels = []
    for panel_index, (row_index, path, tile) in enumerate(thumbnails):
        x, y = panel_index % columns * cell, panel_index // columns * cell
        left, top = x + (cell - tile.width) // 2, y + (cell - tile.height) // 2
        sheet.paste(tile, (left, top), tile)
        panels.append({
            "observation_index": row_index,
            "crop_path": path,
            "panel_box": [x, y, x + cell, y + cell],
            "image_box": [left, top, left + tile.width, top + tile.height],
        })
    contact = _encode_pixels(sheet, files, "contact-sheet.png", "PNG")
    return rows, files, {"crops": crops, "contact_sheet": {**contact, "panels": panels, "derived_display": True}}


def _source_result(task_id, schema_version, status, *, blockers=None):
    return {
        "task_id": task_id,
        "schema_version": schema_version,
        "status": status,
        "plan_sha256": None,
        "inputs": {},
        "artifacts": {},
        "metrics": {},
        "warnings": [],
        "blockers": blockers or [],
    }


class SourcePacketResult(TypedDict):
    task_id: str
    schema_version: Literal["1.0"]
    status: Literal["planned", "written", "blocked"]
    plan_sha256: str | None
    inputs: dict[str, object]
    artifacts: dict[str, object]
    metrics: dict[str, object]
    warnings: list[str]
    blockers: list[str]
    observations: NotRequired[list[dict[str, object]]]
    versions: NotRequired[dict[str, str]]
    packet_path: NotRequired[str]


def register_source_packet(mcp, root: Path):
    @mcp.tool(structured_output=True)
    def artifact_source_packet(
        task_id: Identifier,
        originals: list[SourceRef],
        piece_ids: list[str],
        observations: list[Observation],
        vendor_evidence: list[SourceRef] | None = None,
        schema_version: Literal["1.0"] = "1.0",
        execution: Literal["plan", "write"] = "plan",
        expected_plan_sha256: str | None = None,
    ) -> SourcePacketResult:
        """Inventory SHA-256-pinned job-root originals and make native half-open observation crops.

        Plan is read-only. Write requires the plan digest. The contact sheet is a
        derived display artifact. See the artifact_source_packet guide."""
        result = _source_result(task_id, schema_version, "planned")
        try:
            vendor_evidence = vendor_evidence or []
            if not originals or not piece_ids or any(
                len(items) > _MAX_ITEMS for items in (originals, piece_ids, observations, vendor_evidence)
            ):
                raise ValueError("Supply originals and piece_ids, with at most 128 entries per input list.")
            if len(set(piece_ids)) != len(piece_ids) or any(not item.strip() for item in piece_ids):
                raise ValueError("Supply nonempty, distinct piece_ids.")
            _check_evidence_text(piece_ids)
            images, inventory, vendor, duplicates = _read_sources(root, originals, vendor_evidence)
            rows, files, artifacts = _make_artifacts(observations, set(piece_ids), images)
        except ValueError as exc:
            return _source_result(task_id, schema_version, "blocked", blockers=[str(exc)])
        except OSError:
            return _source_result(task_id, schema_version, "blocked", blockers=["Check the source image encoding."])

        result.update(
            inputs={"originals": inventory, "vendor_evidence": vendor, "piece_ids": sorted(piece_ids)},
            artifacts={**artifacts, "evidence_path": "evidence.json"},
            metrics={
                "original_count": len(inventory),
                "observation_count": len(rows),
                "crop_count": len(artifacts["crops"]),
                "exact_duplicate_groups": duplicates,
            },
            observations=rows,
            versions={"tool": _TOOL, "recipe": "source_native_v1", "encoder": f"Pillow/{PILLOW_VERSION}"},
        )
        digest = plan_sha256({key: value for key, value in result.items() if key != "plan_sha256"})
        result["plan_sha256"] = digest
        packet_path = f"artifact-packets/{_FAMILY}/{digest}"
        result["packet_path"] = packet_path
        result["artifacts"]["evidence_path"] = f"{packet_path}/evidence.json"
        for crop in artifacts["crops"]:
            crop["path"] = f"{packet_path}/{crop['path']}"
        for row in rows:
            if row["crop_path"] is not None:
                row["crop_path"] = f"{packet_path}/{row['crop_path']}"
        contact = artifacts["contact_sheet"]
        if contact is not None:
            contact["path"] = f"{packet_path}/{contact['path']}"
            for panel in contact["panels"]:
                panel["crop_path"] = f"{packet_path}/{panel['crop_path']}"
        files["evidence.json"] = canonical_json(result)
        if execution == "write":
            if expected_plan_sha256 != digest:
                result["status"] = "blocked"
                result["blockers"] = ["Supply the matching expected_plan_sha256 from a fresh plan."]
            else:
                try:
                    result["packet_path"] = publish_packet(root, _FAMILY, digest, files)
                except ValueError as exc:
                    result["status"] = "blocked"
                    result["blockers"] = [str(exc)]
                else:
                    result["status"] = "written"
        return result

    return artifact_source_packet
