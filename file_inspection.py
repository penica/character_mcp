"""Read-only, bounded inspection of files in an operator-bound project or job."""

from base64 import b64encode
from contextlib import ExitStack, contextmanager
from errno import ELOOP, ENOTDIR
from hashlib import sha256
from io import BytesIO
import json
from pathlib import PurePosixPath
from typing import Annotated, Literal

from mcp.types import CallToolResult, ImageContent, TextContent, ToolAnnotations
from PIL import Image
from pydantic import Field, JsonValue
from typing_extensions import NotRequired, TypedDict

from approval_set import _basename, _check_alias, _checked_directory, _path_parts
from artifact_io import SnapshotChanged, SnapshotTooLarge, _parts, _read_file, _validate_sha256, hash_snapshot
from image_coordinates import NativeBox, NativeInteger, NativePair
from pixel_digest import PIXEL_DIGEST_VERSION, decoded_pixel_sha256
from png_snapshot import (
    MAX_BYTES, MAX_HASH_BYTES, MAX_HEADER_BYTES, MAX_PIXELS, NATIVE_MODES, InspectionError,
    PNGHeader, Profile, decode_png, png_header,
)
from prepare_candidates import COMPLETE, INDEX, archive_record, parse_json, stamp

MAX_TEXT_BYTES = 1024 * 1024
MAX_JSON_PAGE_BYTES = 240 * 1024
MAX_PAGED_JSON_BYTES = 8 * 1024 * 1024
MAX_SAMPLES = 64
PREVIEW_SIDE = 512
MAX_PREVIEW_BYTES = 2 * 1024 * 1024
MAX_MAGNIFICATION = 16
FILE_TYPES = {".png": "png", ".json": "json", ".md": "markdown"}


class PixelPin(TypedDict):
    pixel_digest_version: Literal["character-mcp-pixels-v1"]
    pixel_sha256: str


class PixelSample(TypedDict):
    x: int
    y: int
    value: int | tuple[int, ...]


class ImageMetadata(PixelPin):
    mode: str
    width: int
    height: int
    has_alpha: bool
    has_alpha_channel: bool
    has_transparency_metadata: bool
    icc_profile: Profile | None
    samples: list[PixelSample]
    png_header: PNGHeader


class PreviewMetadata(PixelPin):
    kind: Literal["full", "crop"]
    box: tuple[int, int, int, int]
    origin: tuple[int, int]
    width: int
    height: int
    mode: str
    magnification: int
    reduced: bool
    sha256: str


class InspectionResult(TypedDict):
    schema_version: Literal["1.0"]
    root: Literal["job", "project"]
    path: str
    file_type: Literal["png", "json", "markdown", "archive_sidecar", "checksum_inventory"]
    sha256: str
    byte_count: int
    mode: NotRequired[Literal["decoded", "header", "hash"]]
    png_header: NotRequired[PNGHeader]
    notices: NotRequired[list[str]]
    image: NotRequired[ImageMetadata]
    preview: NotRequired[PreviewMetadata]
    json: NotRequired[JsonValue]
    json_page: NotRequired[dict[str, int | str | None]]
    markdown: NotRequired[str]
    markdown_page: NotRequired[dict[str, int | None]]
    text: NotRequired[str]


def check_png(image):
    if image.is_animated or image.width * image.height > MAX_PIXELS:
        raise InspectionError("oversize", f"Select a single-frame PNG within {MAX_PIXELS} pixels.")


def pixel_samples(image, coordinates):
    samples = []
    for x, y in coordinates:
        if not (0 <= x < image.width and 0 <= y < image.height):
            raise InspectionError("invalid_region", "Choose sample coordinates inside the decoded PNG.")
        samples.append({"x": x, "y": y, "value": image.getpixel((x, y))})
    return samples


def png_bytes(image):
    stream = BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


def inspection_result(result, png=None, *, error=False):
    content = [TextContent(type="text", text=json.dumps(result, ensure_ascii=False))]
    if png is not None:
        content.append(ImageContent(type="image", mimeType="image/png", data=b64encode(png).decode("ascii")))
    return CallToolResult(content=content, structured_content=result, isError=error)


@contextmanager
def _inspection_directory(binding, parts):
    with ExitStack() as stack:
        try:
            root_fd = stack.enter_context(binding.open())
        except (OSError, ValueError) as exc:
            raise InspectionError("binding_unavailable", "Ask the operator to restore the requested binding.") from exc
        try:
            with _checked_directory(root_fd, parts[:-1]) as folder:
                yield folder
        except InspectionError:
            raise
        except SnapshotChanged as exc:
            raise InspectionError("file_changed", "Retry after the file is stable and verify its pin.") from exc
        except FileNotFoundError as exc:
            raise InspectionError("file_unavailable", "Check the exact relative path and restore the file.") from exc
        except ValueError as exc:
            raise InspectionError("forbidden_path", "Choose an unambiguous regular file without symbolic links.") from exc
        except OSError as exc:
            if exc.errno in {ELOOP, ENOTDIR}:
                raise InspectionError("forbidden_path", "Choose a regular file without symbolic links.") from exc
            raise InspectionError("file_unavailable", "Ask the operator to check access to the file.") from exc


def _read_snapshot(folder, name, limit):
    _check_alias(folder, name)
    try:
        return _read_file(folder, [name], limit)
    except SnapshotTooLarge as exc:
        raise InspectionError("oversize", f"Select a file within {limit} bytes.") from exc


def _snapshot(binding, parts, limit):
    with _inspection_directory(binding, parts) as folder:
        return _read_snapshot(folder, parts[-1], limit)


def _sidecar_parts(path, candidate_dirs):
    parts = _parts(path)
    name = parts[-1]
    if not (name.startswith("._") or PurePosixPath(name).suffix.lower() == ".xmp"):
        return None
    if len(parts) < 4 or parts[-3] != "Archive" or "/".join(parts[:-3]) not in candidate_dirs:
        raise ValueError
    _path_parts("/".join(parts[:-1]))
    stamp(parts[-2])
    if len(name.encode("utf-8")) > 255:
        raise ValueError
    _basename(name[2:] if name.startswith("._") else name)
    return parts


def _sidecar_snapshot(binding, parts):
    blocker = (
        "Use an exact archived_path from a completed prepare_candidates receipt or ask the operator "
        "to restore its index and completion marker."
    )
    name = parts[-1]
    archive_path = "/".join(parts[-3:-1])
    with _inspection_directory(binding, parts) as folder:
        try:
            index_raw = _read_snapshot(folder, INDEX, MAX_BYTES)
            marker_raw = _read_snapshot(folder, COMPLETE, MAX_TEXT_BYTES)
        except FileNotFoundError as exc:
            raise InspectionError("archive_sidecar_unverified", blocker) from exc
        try:
            index, marker = parse_json(index_raw), parse_json(marker_raw)
            if (
                marker != {"archive_index_sha256": sha256(index_raw).hexdigest()}
                or not isinstance(index, dict)
                or index.get("tool") != "prepare_candidates"
                or index.get("schema_version") != 1
                or index.get("archive_path") != archive_path
                or index.get("timestamp_local") != parts[-2]
                or not isinstance(index.get("files"), list)
            ):
                raise ValueError
            row, = (
                entry for entry in index["files"]
                if isinstance(entry, dict) and entry.get("filename") == name
            )
            digest, size = row.get("source_sha256"), row.get("bytes")
            _validate_sha256(digest)
            if type(size) is not int or size < 0 or row != archive_record(name, digest, size, archive_path):
                raise ValueError
        except (ValueError, RecursionError) as exc:
            raise InspectionError("archive_sidecar_unverified", blocker) from exc
        return _read_snapshot(folder, name, MAX_BYTES), digest, size


def _image_metadata(image, header, pixels):
    profile = image.info.get("icc_profile")
    transparency = image.info.get("transparency") is not None
    alpha_channel = "A" in image.getbands()
    palette_alpha = image.palette is not None and image.palette.mode == "RGBA"
    return {
        "mode": image.mode, "width": image.width, "height": image.height,
        "has_alpha": alpha_channel or transparency or palette_alpha,
        "has_alpha_channel": alpha_channel,
        "has_transparency_metadata": transparency or palette_alpha,
        "icc_profile": {"bytes": len(profile), "sha256": sha256(profile).hexdigest()} if profile else None,
        "pixel_digest_version": PIXEL_DIGEST_VERSION, "pixel_sha256": decoded_pixel_sha256(image),
        "samples": pixel_samples(image, pixels), "png_header": header,
    }


def _preview(image, crop, magnification):
    if crop is None:
        reduced = max(image.size) > PREVIEW_SIDE
        display = image.convert("RGBA") if reduced or image.mode not in NATIVE_MODES else image.copy()
        if reduced:
            display.thumbnail((PREVIEW_SIDE, PREVIEW_SIDE), Image.Resampling.LANCZOS)
        box = (0, 0, image.width, image.height)
        origin = (0, 0)
    else:
        left, top, right, bottom = crop
        if not (0 <= left < right <= image.width and 0 <= top < bottom <= image.height):
            raise InspectionError("invalid_region", "Supply a nonempty half-open crop inside the PNG.")
        size = ((right - left) * magnification, (bottom - top) * magnification)
        if max(size) > PREVIEW_SIDE:
            raise InspectionError("oversize", f"Choose a crop and magnification within {PREVIEW_SIDE} pixels per side.")
        display = image.crop(crop)
        if magnification != 1:
            display = display.resize(size, Image.Resampling.NEAREST)
        box, origin, reduced = crop, crop[:2], False

    transparency = display.info.get("transparency")
    display.info.clear()
    if transparency is not None and display.mode in {"1", "L", "I;16", "RGB"}:
        display.info["transparency"] = transparency
    png = png_bytes(display)
    if len(png) > MAX_PREVIEW_BYTES:
        raise InspectionError("oversize", "Choose a smaller preview or request metadata only.")
    return {
        "kind": "crop" if crop is not None else "full", "box": box, "origin": origin,
        "width": display.width, "height": display.height, "mode": display.mode,
        "magnification": magnification, "reduced": reduced, "sha256": sha256(png).hexdigest(),
        "pixel_digest_version": PIXEL_DIGEST_VERSION, "pixel_sha256": decoded_pixel_sha256(display),
    }, png


def _json_page(value, field, offset, limit):
    if field is not None:
        if not isinstance(value, dict) or field not in value:
            raise InspectionError("invalid_json_page", "Choose an exact JSON object field.")
        value = value[field]
    if not isinstance(value, (list, dict)):
        raise InspectionError("invalid_json_page", "Choose a JSON array or object for paging.")
    is_object = isinstance(value, dict)
    items = list(value.items()) if is_object else value
    selection = []
    remaining = MAX_JSON_PAGE_BYTES
    for item in items[offset:offset + limit]:
        size = len(json.dumps(item, ensure_ascii=False, allow_nan=False).encode("utf-8")) + 16
        if size > remaining:
            if not selection:
                raise InspectionError("oversize", "Choose a smaller JSON object field or row.")
            break
        selection.append(item)
        remaining -= size
    end = offset + len(selection)
    return (dict(selection) if is_object else selection), {
        "field": field, "offset": offset, "total": len(items),
        "next_offset": end if end < len(items) else None,
    }


def inspect_bound_file(
    binding, path, *, expected_sha256=None, pixels=(), crop=None, magnification=1,
    preview=True, candidate_dirs=(), mode="decoded", checksum_targets=(),
    json_offset=None, json_field=None, json_limit=64,
    markdown_offset=None, markdown_limit=32_768,
):
    """Read one snapshot, verify the optional byte pin, and derive all evidence from it."""
    try:
        if len(path.encode("utf-8")) > 4096:
            raise ValueError
        sidecar_parts = _sidecar_parts(path, candidate_dirs) if candidate_dirs else None
        parts = sidecar_parts or _path_parts(path)
        if len(parts) > 64:
            raise ValueError
    except (ValueError, UnicodeError) as exc:
        raise InspectionError("forbidden_path", "Supply a safe path relative to the selected root.") from exc

    if expected_sha256 is not None:
        try:
            _validate_sha256(expected_sha256)
        except ValueError as exc:
            raise InspectionError("invalid_pin", str(exc)) from exc

    kind = "archive_sidecar" if sidecar_parts else FILE_TYPES.get(PurePosixPath(parts[-1]).suffix.lower())
    if path in checksum_targets:
        kind = "checksum_inventory"
    if sidecar_parts and (preview or pixels or crop is not None or magnification != 1):
        raise InspectionError(
            "archive_sidecar_metadata_only",
            "Set preview to false, omit pixels and crop, and use magnification 1 for archive sidecar readback.",
        )
    if kind is None:
        raise InspectionError("unsupported_type", "Choose a PNG, JSON, or Markdown file.")
    if (json_offset is not None or json_field is not None) and (kind != "json" or mode != "decoded"):
        raise InspectionError("invalid_json_page", "Use JSON paging with a UTF-8 JSON file in decoded mode.")
    if markdown_offset is not None and (kind != "markdown" or mode != "decoded"):
        raise InspectionError("invalid_markdown_page", "Use Markdown paging with a UTF-8 Markdown file in decoded mode.")
    if mode != "decoded":
        if kind != "png" or pixels or crop is not None or magnification != 1:
            raise InspectionError("invalid_region", "Use header/hash mode with a PNG and omit pixel and crop options.")
        return _inspect_encoded(binding, parts, path, mode, expected_sha256), None
    if len(pixels) > MAX_SAMPLES:
        raise InspectionError("oversize", f"Supply at most {MAX_SAMPLES} pixel coordinates.")
    if not 1 <= magnification <= MAX_MAGNIFICATION or (magnification != 1 and crop is None):
        raise InspectionError("invalid_region", "Use magnification 1–16 and supply a crop for enlargement.")
    if (pixels or crop is not None) and kind != "png":
        raise InspectionError("invalid_region", "Choose a PNG for pixel samples or a crop.")
    if crop is not None and not preview:
        raise InspectionError("invalid_region", "Enable the preview to receive a crop.")

    if sidecar_parts:
        data, archive_digest, archive_size = _sidecar_snapshot(binding, parts)
    else:
        try:
            if kind == "png":
                file_limit = MAX_BYTES
            elif json_offset is not None or json_field is not None:
                file_limit = MAX_PAGED_JSON_BYTES
            else:
                file_limit = MAX_TEXT_BYTES
            data = _snapshot(binding, parts, file_limit)
        except InspectionError as exc:
            if kind == "png" and exc.code == "oversize":
                raise InspectionError("oversize", f"{exc} Use mode=header or mode=hash for encoded inspection.") from exc
            raise
    digest = sha256(data).hexdigest()
    if sidecar_parts and (digest != archive_digest or len(data) != archive_size):
        raise InspectionError("hash_mismatch", "Restore the archived sidecar bytes recorded in the archive index.")
    if expected_sha256 is not None and digest != expected_sha256:
        raise InspectionError("hash_mismatch", "The file SHA-256 differs from the pin. Restore the intended bytes.")
    result = {"schema_version": "1.0", "path": path, "file_type": kind, "sha256": digest, "byte_count": len(data)}
    if sidecar_parts:
        return result, None
    try:
        if kind == "json":
            value = json.loads(data.decode("utf-8"))
            json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
            if json_offset is not None or json_field is not None:
                value, result["json_page"] = _json_page(value, json_field, json_offset or 0, json_limit)
            result["json"] = value
        elif kind == "markdown":
            document = data.decode("utf-8")
            if markdown_offset is not None:
                page = document[markdown_offset:markdown_offset + markdown_limit]
                end = markdown_offset + len(page)
                result["markdown_page"] = {
                    "offset": markdown_offset, "total": len(document),
                    "next_offset": end if end < len(document) else None,
                }
                document = page
            result["markdown"] = document
        elif kind == "checksum_inventory":
            result["text"] = data.decode("utf-8")
        else:
            with decode_png(data) as (image, header):
                if (pixels or crop is not None) and image.mode not in NATIVE_MODES:
                    raise InspectionError("unsupported_mode", "Choose RGB, RGBA, or grayscale for native samples and crops.")
                result["image"] = _image_metadata(image, header, pixels)
                if preview:
                    result["preview"], png = _preview(image, crop, magnification)
                    return result, png
    except InspectionError:
        raise
    except Image.DecompressionBombError as exc:
        raise InspectionError("oversize", "Choose a PNG within the decoded pixel limit.") from exc
    except (OSError, ValueError, SyntaxError, RecursionError, OverflowError) as exc:
        raise InspectionError("invalid_content", "Choose readable single-frame PNG or valid UTF-8 document content.") from exc
    return result, None


def _inspect_encoded(binding, parts, path, mode, expected_sha256):
    with _inspection_directory(binding, parts) as folder:
        _check_alias(folder, parts[-1])
        try:
            digest, size, prefix = hash_snapshot(
                folder, [parts[-1]], MAX_HASH_BYTES,
                prefix_bytes=MAX_HEADER_BYTES if mode == "header" else 0,
            )
        except SnapshotTooLarge as exc:
            raise InspectionError("oversize", f"Select a PNG within {MAX_HASH_BYTES} encoded bytes.") from exc
    if expected_sha256 is not None and digest != expected_sha256:
        raise InspectionError("hash_mismatch", "The file SHA-256 differs from the pin. Restore the intended bytes.")
    result = {
        "schema_version": "1.0", "path": path, "file_type": "png", "mode": mode,
        "sha256": digest, "byte_count": size,
    }
    notices = []
    if mode == "header":
        header = png_header(prefix, byte_count=size)
        result["png_header"] = header
        if header["width"] * header["height"] > MAX_PIXELS:
            notices.append(f"PNG exceeds the {MAX_PIXELS} decoded pixel limit. Select a smaller PNG for samples.")
    if size > MAX_BYTES:
        notices.append(f"PNG exceeds the {MAX_BYTES} decoded input byte limit. Select a smaller PNG for samples.")
    if notices:
        result["notices"] = notices
    return result


def register_inspect_file(mcp, config):
    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    def inspect_file(
        root: Literal["job", "project"], path: str, expected_sha256: str | None = None,
        pixels: list[NativePair] | None = None,
        crop: NativeBox | None = None,
        magnification: NativeInteger = 1, preview: bool = True,
        mode: Literal["decoded", "header", "hash"] = "decoded",
        json_offset: Annotated[int, Field(ge=0)] | None = None,
        json_field: str | None = None,
        json_limit: Annotated[int, Field(ge=1, le=128)] = 64,
        markdown_offset: Annotated[int, Field(ge=0)] | None = None,
        markdown_limit: Annotated[int, Field(ge=1, le=65_536)] = 32_768,
    ) -> Annotated[CallToolResult, InspectionResult]:
        """Read a root-relative PNG, JSON, or Markdown file from the active binding.

        Optionally verify the file SHA-256. PNGs support native (x,y) samples and a
        half-open (left,top,right,bottom) crop, optionally enlarged without interpolation.
        PNG previews arrive as native MCP image blocks. Use mode=header for bounded
        PNG declarations and an encoded pin, or mode=hash for the encoded pin alone.
        Both modes omit decoding and previews. For an exact indexed AppleDouble
        or XMP path in a completed project candidate archive, set preview=false and
        omit pixel options to read only byte count and SHA-256. Exact project
        checksum inventory grants also allow UTF-8 inventory inspection.
        For large JSON, use json_offset=0 and optionally json_field to page through
        an exact top-level field. Follow json_page.next_offset with the original SHA-256.
        """
        binding = config.job_root if root == "job" else config.project_root
        try:
            result, png = inspect_bound_file(
                binding, path, expected_sha256=expected_sha256, pixels=pixels or (),
                crop=crop, magnification=magnification, preview=preview, mode=mode,
                candidate_dirs=config.candidate_dirs if root == "project" else (),
                checksum_targets=config.governance.checksum_entries if root == "project" and config.governance else (),
                json_offset=json_offset, json_field=json_field, json_limit=json_limit,
                markdown_offset=markdown_offset, markdown_limit=markdown_limit,
            )
        except InspectionError as exc:
            return inspection_result({"code": exc.code, "message": str(exc)}, error=True)
        return inspection_result({"root": root, **result}, png)
