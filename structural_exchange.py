"""Validate and seal renderer-neutral sources and explicit conditioning derivatives."""

import json
import math
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from struct import Struct
from typing import Literal

from jsonschema import Draft202012Validator, validators
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field

from artifact_io import canonical_json, plan_sha256, publish_packet, read_pinned
from png_snapshot import MAX_BYTES, MAX_PIXELS, decode_png
from protected_edit import ActionableToolError
from skill_catalog import read_packaged_file

TOOL = "stage_structural_exchange"
FAMILY = "structural_exchange"
SCHEMA_FILE = "docs/schemas/structural_exchange.v1.schema.json"
SCHEMA_URI = "character://schemas/structural_exchange/v1"
MAX_MANIFEST = 256 * 1024
MAX_METADATA = 1024 * 1024
MAX_SOURCE = 32 * 1024 * 1024
MAX_PACKET = 64 * 1024 * 1024
ARRAY_TYPES = {"f32le": "f", "f64le": "d", "u32le": "I"}
NORMALS = {"camera_normals", "world_normals"}
LABELS = {"object_segmentation", "material_segmentation"}
SRGB_CHROMATICITY = (0.3127, 0.329, 0.64, 0.33, 0.3, 0.6, 0.15, 0.06)
STRICT_VALIDATOR = validators.extend(
    Draft202012Validator,
    type_checker=Draft202012Validator.TYPE_CHECKER.redefine("integer", lambda _, value: type(value) is int),
)


class ExchangeRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=1024, description="POSIX path relative to the standalone job root.")
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$", description="SHA-256 of the file's exact encoded bytes.")


def exchange_schema_bytes():
    return read_packaged_file(Path(__file__).resolve().parent, SCHEMA_FILE)


@lru_cache(maxsize=1)
def _validator():
    schema = _json_object(exchange_schema_bytes())
    Draft202012Validator.check_schema(schema)
    return STRICT_VALIDATOR(schema)


def _finite_number(value):
    try:
        number = float(value)
    except OverflowError as exc:
        raise ValueError("Supply finite JSON numbers within float64 range.") from exc
    if not math.isfinite(number):
        raise ValueError("Supply finite JSON numbers.")
    return number


def _finite_integer(value):
    integer = int(value)
    _finite_number(integer)
    return integer


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Remove duplicate JSON keys.")
        result[key] = value
    return result


def _json_object(raw):
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_pairs,
                           parse_float=_finite_number, parse_constant=_finite_number, parse_int=_finite_integer)
    except (ValueError, RecursionError) as exc:
        raise ValueError("Supply bounded UTF-8 JSON with unique keys and finite numbers.") from exc
    if not isinstance(value, dict):
        raise ValueError("Supply a JSON object.")
    return value


def _nonsingular(matrix):
    rows = []
    for row in matrix:
        scale = max(map(abs, row))
        if not scale:
            return False
        rows.append([value / scale for value in row])
    for column in range(len(rows)):
        pivot = max(range(column, len(rows)), key=lambda index: abs(rows[index][column]))
        rows[column], rows[pivot] = rows[pivot], rows[column]
        divisor = rows[column][column]
        if abs(divisor) <= 1e-12:
            return False
        for row in rows[column + 1:]:
            factor = row[column] / divisor
            for index in range(column, len(rows)):
                row[index] -= factor * rows[column][index]
    return True


def _is_affine(matrix):
    return matrix[3] == [0, 0, 0, 1] and _nonsingular([row[:3] for row in matrix[:3]])


def _metadata(raw, layout):
    data = _json_object(raw)
    validator = _validator().evolve(schema={"$ref": f"#/$defs/{layout}"})
    error = next(validator.iter_errors(data), None)
    if error is not None:
        raise ValueError(f"Supply JSON matching {layout} ({error.validator}).")
    if layout == "mesh.v1" and any(max(triangle) >= len(data["vertices"]) for triangle in data["triangles"]):
        raise ValueError("Mesh triangle indices must reference existing vertices.")
    if layout == "scene.v1" and not all(_is_affine(matrix) for matrix in data["world_from_object"].values()):
        raise ValueError("Supply invertible affine world_from_object matrices.")
    return {"encoding": "utf-8", "layout": layout}


def _manifest(raw):
    manifest = _json_object(raw)
    error = next(_validator().iter_errors(manifest), None)
    if error is not None:
        parts = list(error.absolute_path)
        location = ".".join(map(str, parts)) or "manifest"
        if error.validator in {"enum", "const"}:
            allowed = error.validator_value if error.validator == "enum" else [error.validator_value]
            message = f"Unsupported value. Use one of {', '.join(map(str, allowed))}."
        else:
            message = f"Check the v1 schema ({error.validator})."
        raise ValueError(f"{location}: {message}")
    orientation = manifest["orientation"]
    if orientation["world_up"][1] == orientation["world_forward"][1]:
        raise ValueError("Choose distinct axes for world_up and world_forward.")
    camera = manifest["camera"]
    transform = camera["world_from_camera"]
    projection = camera["clip_from_camera"]
    if not _is_affine(transform):
        raise ValueError("Supply an invertible affine world_from_camera matrix.")
    valid_projection = (projection[3] == [0, 0, 0, 1] if camera["projection"] == "orthographic"
                        else any(projection[3][:3]))
    if not valid_projection or not _nonsingular(projection):
        raise ValueError("Supply an invertible clip_from_camera matrix matching the projection type.")
    return manifest


def _array_samples(raw, encoding, size, channels):
    record = Struct("<" + ARRAY_TYPES[encoding] * channels)
    if len(raw) != size[0] * size[1] * record.size:
        raise ValueError("Array byte count disagrees with dimensions, channels, or declared format.")
    return record.iter_unpack(raw), {"channels": channels, "encoding": encoding, "layout": "pixel_interleaved"}


def _png_color(header, member):
    has_profile = header["icc_profile"] is not None
    srgb = header["srgb_intent"] is not None
    gamma = header["gamma"]
    if member["sample_class"] == "structural":
        if has_profile or srgb or any(header[key] is not None for key in ("gamma", "chromaticity", "cicp")):
            raise ValueError("Supply untagged structural samples without PNG color metadata.")
        if header["alpha_representation"] != "none":
            raise ValueError("Supply structural maps without embedded PNG transparency.")
        return
    encoding = member["color_encoding"]
    if ((encoding == "embedded-icc") != has_profile or (encoding != "srgb" and srgb)
            or (encoding != "embedded-icc" and header["chromaticity"] not in (None, SRGB_CHROMATICITY))
            or (encoding == "linear-srgb" and gamma not in (None, 1.0))
            or (encoding == "srgb" and gamma not in (None, 0.45455)) or header["cicp"] is not None):
        raise ValueError("Use beauty color metadata consistent with the declared color_encoding.")


def _quantize(value):
    return int(255 * value + 0.5)


def _structural_pixels(samples, role, member, full_scale):
    conversion = member.get("conversion")
    pixels = bytearray() if conversion else None
    clipped = 0
    if role in LABELS:
        labels = {int(key) for key in member["labels"]}
        if max(labels) > 0xFFFFFFFF:
            raise ValueError("Use unsigned 32-bit segmentation label IDs.")
    if role == "float_depth" and conversion:
        near, far = float(conversion["near"]), float(conversion["far"])
        if not 0 <= near < far:
            raise ValueError("Supply finite depth bounds with 0 <= near < far.")
    for values in samples:
        if role in LABELS:
            (label,) = values
            if label not in labels:
                raise ValueError("Declare every sampled segmentation ID in labels.")
            if pixels is not None:
                if label > 0xFFFFFF:
                    raise ValueError("id_rgb24_v1 supports IDs through 16777215. Omit conversion or remap IDs upstream.")
                pixels.extend(label.to_bytes(3, "big"))
            continue
        if not all(math.isfinite(value) for value in values):
            raise ValueError("Supply finite structural samples.")
        if role in NORMALS:
            if full_scale:
                unit = tuple(value / full_scale for value in values)
            else:
                if any(not -1 <= value <= 1 for value in values):
                    raise ValueError("Supply signed XYZ components in [-1, 1].")
                unit = tuple((value + 1) / 2 for value in values)
            if pixels is not None:
                pixels.extend(_quantize(value) for value in unit)
            continue
        (value,) = values
        if role == "float_depth":
            if value < 0:
                raise ValueError("Supply nonnegative depths in scene units.")
            if pixels is not None:
                clipped += not near <= value <= far
                unit = (min(far, max(near, value)) - near) / (far - near)
                pixels.append(_quantize(1 - unit if conversion["polarity"] == "near_white" else unit))
        else:
            unit = value / full_scale if full_scale else value
            if not 0 <= unit <= 1:
                raise ValueError("Supply relative depth and alpha samples in [0, 1].")
            if pixels is not None:
                pixels.append(_quantize(unit))
    return pixels, clipped


def _png_samples(raw, size, role, member):
    with decode_png(raw) as (image, header):
        if image.size != size:
            raise ValueError("PNG dimensions disagree with the manifest canvas.")
        _png_color(header, member)
        if image.info.get("exif"):
            raise ValueError("Remove PNG EXIF and declare the row origin in the manifest.")
        with Image.open(BytesIO(raw), formats=["PNG"]) as encoded:
            encoded.verify()
        depth, kind = header["bit_depth"], header["color_type"]
        encoding = {"bit_depth": depth, "color_type": kind}
        if role == "beauty":
            if (kind, depth) not in {(2, 8), (2, 16), (6, 8), (6, 16)}:
                raise ValueError("Use an RGB or RGBA beauty PNG with 8 or 16 bits per sample.")
            return encoding, None, 0
        if role in NORMALS:
            if (kind, depth) != (2, 8):
                raise ValueError("Use RGB8 normals or a signed XYZ float array. RGB16 decoding is unsupported.")
            samples = Struct("3B").iter_unpack(image.tobytes())
        else:
            if kind != 0 or depth not in {8, 16}:
                raise ValueError("Use grayscale PNG with 8 or 16 bits per sample, or the declared raw array format.")
            layout = {"L": "B", "I;16": "<H", "I;16B": ">H", "I": "=i"}.get(image.mode)
            if layout is None:
                raise ValueError("The PNG decoder did not return native grayscale samples.")
            samples = Struct(layout).iter_unpack(image.tobytes())
        pixels, clipped = _structural_pixels(samples, role, member, (1 << depth) - 1)
    return encoding, pixels, clipped


def _member(raw, size, role, member, origin):
    encoding = member["format"]
    if encoding == "json":
        return _metadata(raw, member["layout"]), None, None
    if encoding == "png":
        metadata, pixels, clipped = _png_samples(raw, size, role, member)
    else:
        samples, metadata = _array_samples(raw, encoding, size, 3 if role in NORMALS else 1)
        pixels, clipped = _structural_pixels(samples, role, member, None)
    if pixels is None:
        return metadata, None, None

    mode = "RGB" if role in NORMALS | LABELS else "L"
    image = Image.frombytes(mode, size, bytes(pixels))
    if origin == "bottom_left":
        image = image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    output = BytesIO()
    image.save(output, format="PNG")
    return metadata, output.getvalue(), {
        **member["conversion"], "sample_class": "structural", "origin": "top_left",
        "mode": mode, "bit_depth": 8, "clipped_samples": clipped,
        "provenance": member["provenance"], "color_transform": "none",
    }


def _pin(path, raw):
    return {"path": path, "sha256": sha256(raw).hexdigest(), "bytes": len(raw)}


def structural_exchange(root, manifest_ref, operation="validate", expected_plan_sha256=None, *, read_member=None, read_manifest=None):
    """Validate pinned sources and optionally seal the exact plan under the job root."""
    if operation not in {"validate", "stage"}:
        raise ValueError("Choose validate or stage.")
    if operation == "stage" and expected_plan_sha256 is None:
        raise ValueError("Validate first and supply the returned plan_sha256 as expected_plan_sha256.")
    if read_manifest is None:
        raw_manifest = read_pinned(root, manifest_ref["path"], manifest_ref["sha256"], MAX_MANIFEST)
    else:
        if operation != "validate":
            raise ValueError("An in-memory structural manifest is only available for validation.")
        raw_manifest = read_manifest(manifest_ref["path"], manifest_ref["sha256"], MAX_MANIFEST)
    manifest = _manifest(raw_manifest)
    width, height = size = (manifest["dimensions"]["width"], manifest["dimensions"]["height"])
    if width * height > MAX_PIXELS:
        raise ValueError(f"Limit the shared canvas to {MAX_PIXELS} pixels.")

    files = {"source-manifest.json": raw_manifest}
    evidence = {
        "schema_version": 1,
        "manifest_ref": manifest_ref,
        "manifest": _pin("source-manifest.json", raw_manifest),
        "dimensions": manifest["dimensions"],
        "orientation": manifest["orientation"],
        "camera": manifest["camera"],
        "members": {},
    }
    remaining = MAX_PACKET - len(raw_manifest)
    for role, member in sorted(manifest["members"].items()):
        encoding = member["format"]
        limit = {"json": MAX_METADATA, "png": MAX_BYTES}.get(encoding, MAX_SOURCE)
        try:
            path, pin = member["ref"]["path"], member["ref"]["sha256"]
            budget = min(limit, remaining)
            raw = (read_pinned(root, path, pin, budget) if read_member is None
                   else read_member(path, pin, budget))
            metadata, png, conversion = _member(raw, size, role, member, manifest["orientation"]["raster_origin"])
        except ValueError as exc:
            raise ValueError(f"{role}: {exc}") from exc
        except (OSError, SyntaxError) as exc:
            raise ValueError(f"{role}: Restore a readable source in the declared format.") from exc
        extension = encoding if encoding in {"png", "json"} else "raw"
        path = f"sources/{role}.{extension}"
        files[path] = raw
        remaining -= len(raw)
        receipt = {"input": member, "source": _pin(path, raw), "source_encoding": metadata}
        if png is not None:
            if len(png) > min(MAX_BYTES, remaining):
                raise ValueError(f"{role}: Conditioning PNG exceeds the packet budget.")
            path = f"conditioning/{role}.png"
            files[path] = png
            remaining -= len(png)
            receipt["conditioning"] = {"artifact": _pin(path, png), "conversion": conversion}
        evidence["members"][role] = receipt

    digest = plan_sha256(evidence)
    result = {**evidence, "plan_sha256": digest, "status": "validated"}
    receipt_bytes = canonical_json({**evidence, "plan_sha256": digest})
    if len(receipt_bytes) > remaining:
        raise ValueError("Exchange receipt exceeds the remaining packet budget.")
    if operation == "validate":
        return result
    if expected_plan_sha256 != digest:
        raise ValueError("Validate again and supply the matching plan_sha256.")
    files["exchange-receipt.json"] = receipt_bytes
    packet = publish_packet(root, FAMILY, digest, files, verify_published=True, durable=True)
    return {
        **result, "status": "verified", "packet_path": packet,
        "receipt": _pin(f"{packet}/exchange-receipt.json", receipt_bytes),
    }


def register_structural_exchange(mcp, root):
    @mcp.resource(SCHEMA_URI, mime_type="application/schema+json")
    def structural_exchange_schema() -> str:
        """Read the v1 structural exchange manifest schema."""
        return exchange_schema_bytes().decode("utf-8")

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True,
                                         open_world_hint=False))
    def stage_structural_exchange(
        manifest_ref: ExchangeRef,
        operation: Literal["validate", "stage"] = "validate",
        expected_plan_sha256: str | None = None,
    ) -> CallToolResult:
        """Validate a pinned structural exchange or seal its reviewed plan in the standalone job root.

        Validation returns source and conditioning pins without writing files. Read the
        structural exchange schema and guide to choose source formats and conversions.
        Stage with the exact validation plan SHA-256 to receive a verified packet.
        """
        try:
            result = structural_exchange(root, manifest_ref.model_dump(), operation, expected_plan_sha256)
            message = (
                f"Verified {result['receipt']['path']} with SHA-256 {result['receipt']['sha256']}."
                if result["status"] == "verified"
                else f"Validated {len(result['members'])} exchange members. Plan SHA-256 {result['plan_sha256']}."
            )
            return CallToolResult(content=[TextContent(type="text", text=message)], structured_content=result)
        except ValueError as exc:
            raise ActionableToolError(str(exc)) from exc
