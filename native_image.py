"""Shared bounds and pinned snapshots for native PNG work."""

from io import BytesIO
from pathlib import PurePosixPath

from PIL import Image

from artifact_io import read_pinned

MAX_BYTES = 16 * 1024 * 1024
MAX_PIXELS = 4_194_304
NATIVE_MODES = {"1", "L", "LA", "I;16", "RGB", "RGBA"}


def check_png(image):
    if image.is_animated or image.width * image.height > MAX_PIXELS:
        raise ValueError(f"Select a single-frame PNG within {MAX_PIXELS} pixels.")


def open_pinned_png(root, path, digest):
    """Return a loaded native image from one verified, bounded job snapshot."""
    if len(path.encode("utf-8")) > 4096 or path.count("/") >= 64:
        raise ValueError("Supply a job-relative path within 4096 bytes and 64 components.")
    if PurePosixPath(path).suffix.lower() != ".png":
        raise ValueError("Supply a job-relative PNG path.")
    data = read_pinned(root, path, digest, MAX_BYTES)
    try:
        with Image.open(BytesIO(data), formats=["PNG"]) as image:
            check_png(image)
            if image.mode not in NATIVE_MODES:
                raise ValueError("Choose a native RGB, RGBA, or grayscale PNG.")
            image.load()
            return image.copy()
    except Image.DecompressionBombError as exc:
        raise ValueError(f"Choose a PNG within {MAX_PIXELS} decoded pixels.") from exc
    except (OSError, SyntaxError, OverflowError) as exc:
        raise ValueError("Restore a readable single-frame PNG and supply its pin.") from exc
