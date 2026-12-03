"""Bounded PNG declarations and native decoding from a single byte snapshot."""

from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import PurePosixPath
from struct import unpack
from typing import Literal
from zlib import crc32, decompressobj, error as ZlibError

from PIL import Image
from typing_extensions import TypedDict

from artifact_io import read_pinned

MAX_BYTES = 16 * 1024 * 1024
MAX_PIXELS = 4_194_304
MAX_HASH_BYTES = 128 * 1024 * 1024
MAX_HEADER_BYTES = 2 * 1024 * 1024
MAX_ICC_BYTES = 1024 * 1024
MAX_HEADER_CHUNKS = 4096
NATIVE_MODES = {"1", "L", "LA", "I;16", "RGB", "RGBA"}
SIGNATURE = b"\x89PNG\r\n\x1a\n"
DEPTHS = {0: {1, 2, 4, 8, 16}, 2: {8, 16}, 3: {1, 2, 4, 8}, 4: {8, 16}, 6: {8, 16}}


class InspectionError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class Profile(TypedDict):
    bytes: int
    sha256: str


class PNGHeader(TypedDict):
    width: int
    height: int
    bit_depth: int
    color_type: int
    interlace: int
    alpha_representation: Literal["none", "channel", "color_key", "palette"]
    icc_profile: Profile | None
    srgb_intent: int | None
    gamma: float | None
    chromaticity: tuple[float, ...] | None
    animated: bool
    cicp: tuple[int, ...] | None


def _invalid(message):
    return InspectionError("invalid_content", message)


def _icc_profile(data):
    name, separator, compressed = data.partition(b"\0")
    if not separator or not 1 <= len(name) <= 79 or compressed[:1] != b"\0":
        raise _invalid("Restore a PNG with a valid iCCP chunk.")
    decoder = decompressobj()
    try:
        profile = decoder.decompress(compressed[1:], MAX_ICC_BYTES + 1)
    except ZlibError as exc:
        raise _invalid("Restore a PNG with readable compressed ICC data.") from exc
    if len(profile) > MAX_ICC_BYTES:
        raise InspectionError("oversize", f"Choose a PNG with ICC data within {MAX_ICC_BYTES} bytes.")
    if not profile or not decoder.eof or decoder.unused_data:
        raise _invalid("Restore a PNG with complete ICC data.")
    return {"bytes": len(profile), "sha256": sha256(profile).hexdigest()}


def png_header(data: bytes, *, byte_count: int | None = None) -> PNGHeader:
    """Check the signature and chunks before IDAT. IDAT contents are opaque here."""
    size = len(data) if byte_count is None else byte_count
    if not data.startswith(SIGNATURE):
        raise _invalid("Choose a PNG with a valid signature.")
    chunks = {}
    offset = len(SIGNATURE)
    for _ in range(MAX_HEADER_CHUNKS):
        if offset + 8 > min(size, MAX_HEADER_BYTES, len(data)):
            if offset + 8 > size:
                raise _invalid("Restore the complete PNG header through the first IDAT.")
            break
        length, kind = unpack(">I4s", data[offset:offset + 8])
        end = offset + length + 12
        if length > 0x7fffffff or end > size:
            raise _invalid("Restore the PNG with valid chunk lengths.")
        if offset == 8 and (kind != b"IHDR" or length != 13):
            raise _invalid("Choose a PNG with a valid first IHDR chunk.")
        if kind == b"IDAT":
            return _header_fields(chunks)
        if end > min(MAX_HEADER_BYTES, len(data)):
            break
        if kind == b"IEND":
            raise _invalid("Restore the PNG with an IDAT chunk.")
        payload = data[offset + 8:end - 4]
        if crc32(data[offset + 4:end - 4]) != unpack(">I", data[end - 4:end])[0]:
            raise _invalid("Restore the PNG with valid header chunk checksums.")
        if kind in {b"IHDR", b"PLTE", b"iCCP", b"sRGB", b"gAMA", b"cHRM", b"tRNS", b"acTL", b"cICP"}:
            if kind in chunks:
                raise _invalid("Restore the PNG with a single declaration of each header field.")
            chunks[kind] = payload
        offset = end
    raise InspectionError("oversize", "PNG header exceeds the scan budget. Use mode=hash for the encoded pin.")


def _header_fields(chunks):
    width, height, depth, kind, compression, filtering, interlace = unpack(">IIBBBBB", chunks[b"IHDR"])
    if (
        not (0 < width < 2**31 and 0 < height < 2**31)
        or depth not in DEPTHS.get(kind, ())
        or compression != 0 or filtering != 0 or interlace not in (0, 1)
    ):
        raise _invalid("Choose a PNG with supported IHDR fields.")
    for name, length in ((b"sRGB", 1), (b"gAMA", 4), (b"cHRM", 32), (b"acTL", 8), (b"cICP", 4)):
        if name in chunks and len(chunks[name]) != length:
            raise _invalid("Restore the PNG with valid declaration chunk lengths.")
    srgb = chunks[b"sRGB"][0] if b"sRGB" in chunks else None
    gamma = unpack(">I", chunks[b"gAMA"])[0] if b"gAMA" in chunks else None
    if (srgb is not None and srgb > 3) or gamma == 0:
        raise _invalid("Restore the PNG with a valid sRGB intent and positive gamma.")
    palette = chunks.get(b"PLTE", b"")
    if kind == 3 and (not palette or len(palette) % 3 or len(palette) // 3 > 2**depth):
        raise _invalid("Restore the indexed PNG with a valid palette.")
    transparency = chunks.get(b"tRNS")
    if transparency is not None:
        length = len(transparency)
        if not ((kind == 0 and length == 2) or (kind == 2 and length == 6)
                or (kind == 3 and 0 < length <= len(palette) // 3)):
            raise _invalid("Restore the PNG with valid transparency metadata.")
    alpha = "channel" if kind in (4, 6) else "none"
    if transparency is not None:
        alpha = "palette" if kind == 3 else "color_key"
    return {
        "width": width, "height": height, "bit_depth": depth, "color_type": kind,
        "interlace": interlace, "alpha_representation": alpha, "srgb_intent": srgb,
        "gamma": gamma / 100000 if gamma is not None else None,
        "chromaticity": tuple(v / 100000 for v in unpack(">8I", chunks[b"cHRM"])) if b"cHRM" in chunks else None,
        "icc_profile": _icc_profile(chunks[b"iCCP"]) if b"iCCP" in chunks else None,
        "animated": b"acTL" in chunks,
        "cicp": tuple(chunks[b"cICP"]) if b"cICP" in chunks else None,
    }


@contextmanager
def decode_png(data: bytes):
    """Yield the loaded Pillow image and encoded PNG declarations."""
    if len(data) > MAX_BYTES:
        raise InspectionError("oversize", f"Select a PNG within {MAX_BYTES} bytes or use mode=header or mode=hash.")
    header = png_header(data)
    if header["width"] * header["height"] > MAX_PIXELS:
        raise InspectionError("oversize", f"Choose a PNG within {MAX_PIXELS} decoded pixels or use mode=header or mode=hash.")
    if header["animated"]:
        raise InspectionError("oversize", "Choose a single-frame PNG for decoded inspection.")
    try:
        image = Image.open(BytesIO(data), formats=["PNG"])
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise _invalid("Restore a readable single-frame PNG.") from exc
    with image:
        try:
            image.load()
        except (OSError, ValueError, SyntaxError, OverflowError) as exc:
            raise _invalid("Restore a readable single-frame PNG.") from exc
        yield image, header


def read_pinned_png(root, path, digest):
    """Return bounded, pinned encoded PNG bytes from an exact job-relative path."""
    if len(path.encode("utf-8")) > 4096 or path.count("/") >= 64 or PurePosixPath(path).suffix.lower() != ".png":
        raise ValueError("Supply a job-relative PNG path within 4096 bytes and 64 components.")
    return read_pinned(root, path, digest, MAX_BYTES)
