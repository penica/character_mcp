"""Versioned identity for decoded PNG samples."""

from hashlib import sha256
from struct import pack

PIXEL_DIGEST_VERSION = "character-mcp-pixels-v1"


def decoded_pixel_sha256(image):
    """Hash mode, geometry and row-major samples, including RGB under zero alpha."""
    if image.mode == "P":
        image = image.convert("RGBA")
    digest = sha256(PIXEL_DIGEST_VERSION.encode("ascii") + b"\0")
    digest.update(image.mode.encode("ascii") + b"\0")
    digest.update(pack(">II", *image.size))
    digest.update(image.tobytes())
    return digest.hexdigest()
