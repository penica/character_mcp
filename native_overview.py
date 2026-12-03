"""Lossless horizontal PNG strips and portable per-panel evidence."""

from hashlib import sha256
from io import BytesIO
from struct import pack

from PIL import Image, PngImagePlugin

from pixel_digest import PIXEL_DIGEST_VERSION, decoded_pixel_sha256
from png_snapshot import decode_png

NATIVE_OVERVIEW_NAME = "NATIVE_OVERVIEW.png"
MAX_STRIP_BYTES = 32 * 1024 * 1024
MAX_STRIP_PIXELS = 16 * 1024 * 1024
MAX_STRIP_WIDTH = 32768
COLOR_FIELDS = ("icc_profile", "srgb_intent", "gamma", "chromaticity", "cicp")


def _layout(image, header):
    alpha = "channel" if image.mode == "RGBA" else "none"
    if (
        image.mode not in {"RGB", "RGBA"} or header["bit_depth"] != 8
        or header["alpha_representation"] != alpha or header["cicp"] is not None
    ):
        raise ValueError("Native overview requires 8-bit RGB or RGBA PNGs without color keys or cICP.")
    return image.mode, {key: header[key] for key in COLOR_FIELDS}


def _png_metadata(color):
    metadata = PngImagePlugin.PngInfo()
    if color["srgb_intent"] is not None:
        metadata.add(b"sRGB", pack(">B", color["srgb_intent"]))
    if color["gamma"] is not None:
        metadata.add(b"gAMA", pack(">I", round(color["gamma"] * 100000)))
    if color["chromaticity"] is not None:
        metadata.add(b"cHRM", pack(">8I", *(round(value * 100000) for value in color["chromaticity"])))
    return metadata


def assemble_native_overview(panels):
    """Assemble from ordered (sealed manifest member, pinned PNG bytes) pairs."""
    first = panels[0][1]
    with decode_png(first) as (image, header):
        mode, color = _layout(image, header)
        width, height = image.size
        icc_profile = image.info.get("icc_profile")
    strip_width = width * len(panels)
    if strip_width > MAX_STRIP_WIDTH or strip_width * height > MAX_STRIP_PIXELS:
        raise ValueError("Native overview exceeds the strip width or decoded pixel limit.")
    with Image.new(mode, (strip_width, height)) as strip:
        for index, (_, data) in enumerate(panels):
            with decode_png(data) as (source, header):
                if source.size != (width, height) or _layout(source, header) != (mode, color):
                    raise ValueError("Native overview panels must have equal canvas, mode and color declarations.")
                strip.paste(source, (index * width, 0))
        output = BytesIO()
        strip.save(output, format="PNG", pnginfo=_png_metadata(color), icc_profile=icc_profile)
    return output.getvalue()


def verify_native_overview(data, panels):
    """Decode and compare every reopened crop, including color under zero alpha."""
    evidence = []
    with decode_png(data, max_bytes=MAX_STRIP_BYTES, max_pixels=MAX_STRIP_PIXELS) as (strip, header):
        layout = _layout(strip, header)
        if strip.width > MAX_STRIP_WIDTH:
            raise ValueError("Native overview exceeds the strip width limit.")
        left = 0
        for member, source_data in panels:
            with decode_png(source_data) as (source, source_header):
                width, height = source.size
                if (
                    width * len(panels) != strip.width or height != strip.height
                    or _layout(source, source_header) != layout
                ):
                    raise ValueError("The reopened native overview differs in geometry, mode or color declarations.")
                box = (left, 0, left + width, height)
                with strip.crop(box) as crop:
                    if crop.tobytes() != source.tobytes():
                        raise ValueError(f"Native overview pixel mismatch for {member['member_id']!r}.")
                    evidence.append({
                        "member_id": member["member_id"],
                        "review_copy_path": member["review_copy_path"],
                        "source_sha256": member["sha256"],
                        "box": box,
                        "pixel_sha256": decoded_pixel_sha256(crop),
                        "changed_pixels": 0,
                    })
                left += width
        return {
            "schema_version": 1,
            "path": NATIVE_OVERVIEW_NAME,
            "sha256": sha256(data).hexdigest(),
            "size_bytes": len(data),
            "width": strip.width,
            "height": strip.height,
            "mode": strip.mode,
            "color": layout[1],
            "pixel_digest_version": PIXEL_DIGEST_VERSION,
            "panels": evidence,
        }
