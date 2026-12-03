"""Read-only, bounded inspection of files in an operator-bound project or job."""

from base64 import b64encode
from contextlib import ExitStack
from errno import ELOOP, ENOTDIR
from hashlib import sha256
from io import BytesIO
import json
from pathlib import PurePosixPath
from typing import Annotated, Literal

from mcp.types import CallToolResult, ImageContent, TextContent, ToolAnnotations
from PIL import Image
from pydantic import JsonValue
from typing_extensions import NotRequired, TypedDict

from approval_set import _check_alias, _checked_directory, _path_parts
from artifact_io import SnapshotChanged, SnapshotTooLarge, _read_file, _validate_sha256
from image_coordinates import NativeInteger
from pixel_digest import PIXEL_DIGEST_VERSION, decoded_pixel_sha256

MAX_BYTES = 16 * 1024 * 1024
MAX_TEXT_BYTES = 1024 * 1024
MAX_PIXELS = 4_194_304
MAX_SAMPLES = 64
PREVIEW_SIDE = 512
MAX_PREVIEW_BYTES = 2 * 1024 * 1024
MAX_MAGNIFICATION = 16
NATIVE_MODES = {"1", "L", "LA", "I;16", "RGB", "RGBA"}
FILE_TYPES = {".png": "png", ".json": "json", ".md": "markdown"}


class PixelPin(TypedDict):
    pixel_digest_version: Literal["character-mcp-pixels-v1"]
    pixel_sha256: str


class Profile(TypedDict):
    bytes: int
    sha256: str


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
    file_type: Literal["png", "json", "markdown"]
    sha256: str
    byte_count: int
    image: NotRequired[ImageMetadata]
    preview: NotRequired[PreviewMetadata]
    json: NotRequired[JsonValue]
    markdown: NotRequired[str]


class InspectionError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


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


def _snapshot(binding, parts, limit):
    with ExitStack() as stack:
        try:
            root_fd = stack.enter_context(binding.open())
        except (OSError, ValueError) as exc:
            raise InspectionError("binding_unavailable", "Ask the operator to restore the requested binding.") from exc
        try:
            with _checked_directory(root_fd, parts[:-1]) as folder:
                _check_alias(folder, parts[-1])
                return _read_file(folder, parts[-1:], limit)
        except SnapshotTooLarge as exc:
            raise InspectionError("oversize", f"Select a file within {limit} bytes.") from exc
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


def _image_metadata(image, pixels):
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
        "samples": pixel_samples(image, pixels),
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


def inspect_bound_file(binding, path, *, expected_sha256=None, pixels=(), crop=None, magnification=1, preview=True):
    """Read one snapshot, verify the optional byte pin, and derive all evidence from it."""
    try:
        if len(path.encode("utf-8")) > 4096:
            raise ValueError
        parts = _path_parts(path)
        if len(parts) > 64:
            raise ValueError
    except (ValueError, UnicodeError) as exc:
        raise InspectionError("forbidden_path", "Supply a safe path relative to the selected root.") from exc

    if expected_sha256 is not None:
        try:
            _validate_sha256(expected_sha256)
        except ValueError as exc:
            raise InspectionError("invalid_pin", str(exc)) from exc

    kind = FILE_TYPES.get(PurePosixPath(parts[-1]).suffix.lower())
    if kind is None:
        raise InspectionError("unsupported_type", "Choose a PNG, JSON, or Markdown file.")
    if len(pixels) > MAX_SAMPLES:
        raise InspectionError("oversize", f"Supply at most {MAX_SAMPLES} pixel coordinates.")
    if not 1 <= magnification <= MAX_MAGNIFICATION or (magnification != 1 and crop is None):
        raise InspectionError("invalid_region", "Use magnification 1–16 and supply a crop for enlargement.")
    if (pixels or crop is not None) and kind != "png":
        raise InspectionError("invalid_region", "Choose a PNG for pixel samples or a crop.")
    if crop is not None and not preview:
        raise InspectionError("invalid_region", "Enable the preview to receive a crop.")

    data = _snapshot(binding, parts, MAX_BYTES if kind == "png" else MAX_TEXT_BYTES)
    digest = sha256(data).hexdigest()
    if expected_sha256 is not None and digest != expected_sha256:
        raise InspectionError("hash_mismatch", "The file SHA-256 differs from the pin. Restore the intended bytes.")
    result = {"schema_version": "1.0", "path": path, "file_type": kind, "sha256": digest, "byte_count": len(data)}
    try:
        if kind == "json":
            value = json.loads(data.decode("utf-8"))
            json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
            result["json"] = value
        elif kind == "markdown":
            result["markdown"] = data.decode("utf-8")
        else:
            with Image.open(BytesIO(data), formats=["PNG"]) as image:
                check_png(image)
                if (pixels or crop is not None) and image.mode not in NATIVE_MODES:
                    raise InspectionError("unsupported_mode", "Choose RGB, RGBA, or grayscale for native samples and crops.")
                result["image"] = _image_metadata(image, pixels)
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


def register_inspect_file(mcp, config):
    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    def inspect_file(
        root: Literal["job", "project"], path: str, expected_sha256: str | None = None,
        pixels: list[tuple[NativeInteger, NativeInteger]] | None = None,
        crop: tuple[NativeInteger, NativeInteger, NativeInteger, NativeInteger] | None = None,
        magnification: NativeInteger = 1, preview: bool = True,
    ) -> Annotated[CallToolResult, InspectionResult]:
        """Read a root-relative PNG, JSON, or Markdown file from the active binding.

        Optionally verify the file SHA-256. PNGs support native (x,y) samples and a
        half-open (left,top,right,bottom) crop, optionally enlarged without interpolation.
        PNG previews arrive as native MCP image blocks.
        """
        binding = config.job_root if root == "job" else config.project_root
        try:
            result, png = inspect_bound_file(
                binding, path, expected_sha256=expected_sha256, pixels=pixels or (),
                crop=crop, magnification=magnification, preview=preview,
            )
        except InspectionError as exc:
            return inspection_result({"code": exc.code, "message": str(exc)}, error=True)
        return inspection_result({"root": root, **result}, png)
