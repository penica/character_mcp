"""Verify archived masked commits and reconcile existing ComfyUI receipts."""

import json
import re
import zlib
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote

from PIL import Image, ImageChops, PngImagePlugin, __version__ as PILLOW_VERSION
from pydantic import BaseModel, Field, StrictBool, StrictInt, StrictStr
from typing_extensions import NotRequired, TypedDict

from artifact_io import canonical_json, plan_sha256, publish_packet, read_pinned
from comfy_generation import ComfyHTTP, ComfyResponseError
from pixel_digest import PIXEL_DIGEST_VERSION, decoded_pixel_sha256
from protected_edit import (
    MAX_PIXELS,
    change_counts,
    compose_edit,
    decode_edit_png,
    encode_edit_png,
    load_edit_inputs,
    normalize_edit_color,
)

TOOL = "artifact_verify_replay"
RECIPE = "masked_rgb_commit_v1"
PROTECTED_RECIPE = "protected_composite_v1"
TASK_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
PROMPT_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")


class FileRef(BaseModel):
    path: StrictStr
    sha256: StrictStr


def pinned_bytes(root, ref, label):
    try:
        return read_pinned(root, ref.path, ref.sha256)
    except (OSError, ValueError) as exc:
        raise ValueError(f"Check the job-root path and exact SHA-256 for {label}.") from exc


def decode_png(raw, modes, label):
    try:
        with Image.open(BytesIO(raw), formats=["PNG"]) as image:
            if ((modes is not None and (image.mode not in modes or raw[24:25] != b"\x08"))
                    or image.width * image.height > MAX_PIXELS
                    or getattr(image, "n_frames", 1) != 1):
                raise ValueError
            image.load()
            return image.copy()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        allowed = "8-bit " + ", ".join(sorted(modes)) + " " if modes is not None else ""
        raise ValueError(f"Supply a readable single-frame {allowed}PNG for {label}.") from exc


def diff_mask(base, result):
    red, green, blue = ImageChops.difference(base, result).split()
    return ImageChops.lighter(ImageChops.lighter(red, green), blue).point([0] + [255] * 255)


def replay_fixture(root, refs, result, frozen_from_row, expected_permission_pixels,
                   expected_changed_pixels, srgb_intent):
    images = []
    for label, mode in zip(("base_ref", "patch_ref", "mask_ref", "expected_ref"),
                           ("RGB", "RGBA", "L", "RGB"), strict=True):
        ref = refs[label]
        raw = pinned_bytes(root, ref, label)
        images.append(decode_png(raw, {mode}, label))
        result["inputs"][label] = ref.model_dump()
    base, patch, permission, expected = images
    if any(image.size != base.size for image in images[1:]):
        raise ValueError("Supply base, patch, permission, and expected PNGs with identical dimensions.")

    histogram = permission.histogram()
    if any(histogram[1:255]):
        raise ValueError("Supply a binary permission mask with pixel values 0 and 255 only.")
    width, height = base.size
    if frozen_from_row is not None and not 0 <= frozen_from_row <= height:
        raise ValueError("Set frozen_from_row to a native row boundary from zero through image height.")
    for count in (expected_permission_pixels, expected_changed_pixels):
        if count is not None and not 0 <= count <= width * height:
            raise ValueError("Set expected counts to values between zero and the canvas pixel count.")
    if srgb_intent is not None and srgb_intent not in range(4):
        raise ValueError("Set srgb_intent to a PNG rendering intent from 0 through 3.")

    # Start with no inherited image metadata and use the archived mask as the only permission.
    replayed = Image.frombytes("RGB", base.size, base.tobytes())
    replayed.paste(patch.convert("RGB"), (0, 0), permission)
    png_info = PngImagePlugin.PngInfo()
    if srgb_intent is not None:
        png_info.add(b"sRGB", bytes([srgb_intent]))
    stream = BytesIO()
    replayed.save(stream, format="PNG", pnginfo=png_info)
    encoded = stream.getvalue()
    saved = decode_png(encoded, {"RGB"}, "replay output")

    changed = diff_mask(base, saved)
    changed_pixels = changed.histogram()[255]
    changed_inside = ImageChops.multiply(changed, permission).histogram()[255]
    changed_outside = changed_pixels - changed_inside
    changed_bounds = changed.getbbox()
    frozen_changed = frozen_permission = None
    if frozen_from_row is not None:
        frozen_box = (0, frozen_from_row, width, height)
        frozen_changed = changed.crop(frozen_box).histogram()[255]
        frozen_permission = permission.crop(frozen_box).histogram()[255]
    file_hash = sha256(encoded).hexdigest()
    pixel_hash = sha256(saved.tobytes()).hexdigest()
    expected_pixel_hash = sha256(expected.tobytes()).hexdigest()
    file_match = file_hash == refs["expected_ref"].sha256
    pixel_match = pixel_hash == expected_pixel_hash
    result["metrics"].update(
        recipe_id=RECIPE, mode=saved.mode, width=width, height=height,
        permission_pixels=histogram[255], changed_pixels=changed_pixels,
        changed_pixels_inside=changed_inside, changed_pixels_outside=changed_outside,
        changed_bounds=list(changed_bounds) if changed_bounds else None,
        frozen_from_row=frozen_from_row, frozen_changed_pixels=frozen_changed,
        frozen_permission_pixels=frozen_permission, srgb_intent=srgb_intent,
        file_sha256=file_hash, pixel_sha256=pixel_hash,
        expected_pixel_sha256=expected_pixel_hash, file_match=file_match, pixel_match=pixel_match,
        expected_permission_pixels=expected_permission_pixels,
        expected_changed_pixels=expected_changed_pixels,
        encoder={"name": "Pillow", "version": PILLOW_VERSION},
    )
    for failed, message in (
        (not file_match, "Encoded PNG differs from the pinned expected artifact."),
        (not pixel_match, "Decoded pixels differ from the pinned expected artifact."),
        (changed_outside != 0, "Replay changed pixels outside permission."),
        (bool(frozen_changed), "Replay changed pixels in the frozen rows."),
        (expected_permission_pixels is not None and expected_permission_pixels != histogram[255],
         "Permission pixel count differs from the expected count."),
        (expected_changed_pixels is not None and expected_changed_pixels != changed_pixels,
         "Changed pixel count differs from the expected count."),
    ):
        if failed:
            result["blockers"].append(message)
    return encoded


def replay_protected(root, refs, result, color, donor_blend):
    metrics = result["metrics"]
    metrics.update(recipe_id=PROTECTED_RECIPE, input_integrity=False)
    if any(refs[key] is None for key in ("base_ref", "mask_ref", "expected_ref")):
        raise ValueError("Supply pinned base_ref, mask_ref and expected_ref PNGs.")
    color = normalize_edit_color(refs["patch_ref"], color)

    def load(label, modes):
        ref = refs[label]
        raw = pinned_bytes(root, ref, label)
        result["inputs"][label] = ref.model_dump()
        try:
            return decode_edit_png(raw, modes), ref.sha256
        except ValueError as exc:
            raise ValueError(f"{label}: {exc}") from exc

    base, donor, _, editable, excluded, opacity, _, alpha, use_alpha, _ = load_edit_inputs(
        load, "base_ref", "mask_ref",
        "exclusions_ref" if refs["exclusions_ref"] else None,
        "patch_ref" if refs["patch_ref"] else None,
        "opacity_ref" if refs["opacity_ref"] else None,
        color, donor_blend,
    )
    expected, expected_file_hash = load("expected_ref", {"RGB", "RGBA"})
    metrics["input_integrity"] = True
    if expected.size != base.size or expected.mode != base.mode:
        raise ValueError("Supply an expected result with the base dimensions and mode.")

    composed = compose_edit(base, donor, editable, use_alpha=use_alpha, alpha=alpha, opacity=opacity)
    stream = BytesIO()
    encode_edit_png(base, composed, stream)
    encoded = stream.getvalue()
    saved = decode_edit_png(encoded, {base.mode})
    counts = change_counts(base, saved, editable, excluded)
    expected_counts = change_counts(base, expected, editable, excluded)
    pixel_hash = decoded_pixel_sha256(saved)
    expected_pixel_hash = decoded_pixel_sha256(expected)
    file_hash = sha256(encoded).hexdigest()
    profile = base.info.get("icc_profile")
    preserve_alpha = use_alpha or color is not None
    metrics.update(
        mode=saved.mode, width=saved.width, height=saved.height,
        color=color, donor_blend=donor_blend, preserve_alpha=preserve_alpha,
        effective_permission_pixels=editable.histogram()[255],
        pixel_digest_version=PIXEL_DIGEST_VERSION,
        pixel_sha256=pixel_hash, expected_pixel_sha256=expected_pixel_hash,
        pixel_match=pixel_hash == expected_pixel_hash,
        file_sha256=file_hash, file_match=file_hash == expected_file_hash,
        icc_profile_sha256=sha256(profile).hexdigest() if profile is not None else None,
        icc_profile_match=profile == saved.info.get("icc_profile") == expected.info.get("icc_profile"),
        counts=counts, expected_counts=expected_counts,
        encoder={"name": "Pillow", "version": PILLOW_VERSION, "zlib_version": zlib.ZLIB_RUNTIME_VERSION},
    )
    if not metrics["file_match"]:
        result["warnings"].append("Encoded PNG differs from the pinned expected artifact.")
    for failed, message in (
        (decoded_pixel_sha256(composed) != pixel_hash, "Encoded replay changed the composite pixels."),
        (not metrics["pixel_match"], "Decoded pixels differ from the pinned expected artifact."),
        (not metrics["icc_profile_match"], "PNG ICC profile differs from the base profile."),
        (any(sample["changed_pixels_outside"] or sample["changed_exclusion_pixels"]
             for sample in (counts, expected_counts)), "Protected pixels changed."),
        (preserve_alpha and (counts["changed_alpha_pixels"] or expected_counts["changed_alpha_pixels"]),
         "Base alpha changed."),
    ):
        if failed:
            result["blockers"].append(message)
    return encoded


def reconcile_receipt(root, ref, prompt_id, result):
    raw = pinned_bytes(root, ref, "receipt_ref")
    result["inputs"]["receipt_ref"] = ref.model_dump()
    try:
        receipt = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError) as exc:
        raise ValueError("Supply a pinned UTF-8 JSON ComfyUI job record.") from exc
    if not isinstance(receipt, dict) or receipt.get("prompt_id") != prompt_id:
        raise ValueError("Supply the expected prompt ID from the pinned ComfyUI job record.")
    graph = receipt.get("graph")
    if not isinstance(graph, dict) or not graph:
        raise ValueError("Supply a ComfyUI job record containing its executed API graph.")
    try:
        graph_hash = plan_sha256(graph)
    except (ValueError, RecursionError) as exc:
        raise ValueError("Supply a valid JSON API graph in the pinned job record.") from exc
    if "graph_sha256" in receipt and receipt["graph_sha256"] != graph_hash:
        raise ValueError("The executed graph differs from its declared SHA-256.")
    result["metrics"].update(prompt_id=prompt_id, graph_sha256=graph_hash, receipt_files={})
    if receipt.get("status") != "completed":
        raise ValueError("Supply a completed ComfyUI job record with a retained PNG.")
    for field in ("inputs", "outputs"):
        items = receipt.get(field)
        if not isinstance(items, list) or (field == "outputs" and not items):
            raise ValueError(f"Supply a completed job record with its {field} list.")
        verified = []
        result["metrics"]["receipt_files"][field] = verified
        for index, item in enumerate(items):
            label = f"receipt {field}[{index}]"
            try:
                file_ref = FileRef.model_validate(item)
            except ValueError as exc:
                raise ValueError(f"Supply a path and SHA-256 for {label}.") from exc
            modes = None if field == "inputs" else {"RGB", "RGBA"}
            image = decode_png(pinned_bytes(root, file_ref, label), modes, label)
            pixel_bytes = image.convert("RGBA").tobytes() if image.mode == "P" else image.tobytes()
            verified.append({**file_ref.model_dump(), "mode": image.mode,
                             "width": image.width, "height": image.height,
                             "pixel_sha256": sha256(pixel_bytes).hexdigest()})
    return graph_hash


def check_live_history(client, prompt_id, graph_hash):
    try:
        history = client.object("/history/" + quote(prompt_id, safe="")).get(prompt_id)
        if history is None:
            return {"status": "missing"}
        if not isinstance(history, dict):
            return {"status": "unavailable"}
        prompt = history.get("prompt")
        if (not isinstance(prompt, list) or len(prompt) < 3 or prompt[1] != prompt_id
                or not isinstance(prompt[2], dict)):
            return {"status": "found", "graph_match": None}
        live_hash = plan_sha256(prompt[2])
    except (ComfyResponseError, ValueError, RecursionError):
        return {"status": "unavailable"}
    return {"status": "found", "graph_match": live_hash == graph_hash, "graph_sha256": live_hash}


class ReplayResult(TypedDict):
    tool: Literal["artifact_verify_replay"]
    schema_version: Literal["1.0"]
    task_id: str
    check_kind: Literal["offline_fixture", "live_receipt"]
    status: Literal["verified", "written", "blocked"]
    plan_sha256: str
    inputs: dict[str, dict[str, str]]
    artifacts: dict[str, str]
    metrics: dict[str, object]
    warnings: list[str]
    blockers: list[str]
    live_history: NotRequired[dict[str, object]]


def register_verify_replay(mcp, root, comfy_url=None):
    """Register replay and receipt verification at an operator-provided job root."""
    root = Path(root)
    client = ComfyHTTP(comfy_url) if comfy_url else None

    @mcp.tool(structured_output=True)
    def artifact_verify_replay(
        task_id: StrictStr,
        check_kind: Annotated[Literal["offline_fixture", "live_receipt"], Field(
            description="Offline needs recipe_id and pinned PNG refs. Receipt mode needs receipt_ref and expected_prompt_id."
        )],
        schema_version: Literal["1.0"] = "1.0",
        execution: Literal["plan", "write"] = "plan",
        expected_plan_sha256: StrictStr | None = None,
        recipe_id: Literal["masked_rgb_commit_v1", "protected_composite_v1"] | None = None,
        base_ref: FileRef | None = None,
        patch_ref: FileRef | None = None,
        mask_ref: FileRef | None = None,
        expected_ref: FileRef | None = None,
        frozen_from_row: StrictInt | None = None,
        expected_permission_pixels: StrictInt | None = None,
        expected_changed_pixels: StrictInt | None = None,
        srgb_intent: StrictInt | None = None,
        receipt_ref: FileRef | None = None,
        expected_prompt_id: StrictStr | None = None,
        check_history: StrictBool = False,
        exclusions_ref: FileRef | None = None,
        opacity_ref: FileRef | None = None,
        color: StrictStr | None = None,
        donor_blend: Literal["replace", "alpha"] | None = None,
    ) -> ReplayResult:
        """Check pinned job-root files using offline_fixture or live_receipt.

        Offline replay compares encoded PNG bytes and decoded RGB/RGBA pixels. Receipt mode
        checks an existing completed ComfyUI record with optional history lookup.
        Write seals evidence using the reviewed digest. See the artifact_verify_replay guide."""
        result = {
            "tool": TOOL, "schema_version": schema_version, "task_id": task_id, "check_kind": check_kind,
            "status": "blocked", "plan_sha256": None, "inputs": {}, "artifacts": {},
            "metrics": {}, "warnings": [], "blockers": [],
        }
        refs = {"base_ref": base_ref, "patch_ref": patch_ref, "mask_ref": mask_ref,
                "expected_ref": expected_ref}
        options = (frozen_from_row, expected_permission_pixels, expected_changed_pixels, srgb_intent)
        protected_refs = {"exclusions_ref": exclusions_ref, "opacity_ref": opacity_ref}
        protected_options = (*protected_refs.values(), color, donor_blend)
        encoded = None
        graph_hash = None
        try:
            if not TASK_ID.fullmatch(task_id):
                raise ValueError("Supply a portable task ID of 1–64 characters.")
            if check_kind == "offline_fixture":
                if receipt_ref is not None or expected_prompt_id is not None or check_history:
                    raise ValueError("Use receipt and history arguments with live_receipt.")
                if recipe_id == PROTECTED_RECIPE:
                    if any(value is not None for value in options):
                        raise ValueError("Use frozen rows, expected counts and sRGB intent with masked_rgb_commit_v1.")
                    encoded = replay_protected(
                        root, {**refs, **protected_refs}, result, color, donor_blend or "replace",
                    )
                else:
                    if recipe_id != RECIPE or any(ref is None for ref in refs.values()):
                        raise ValueError(f"Supply recipe_id={RECIPE} and all four pinned PNG refs.")
                    if any(value is not None for value in protected_options):
                        raise ValueError("Use exclusions, opacity, color and donor blend with protected_composite_v1.")
                    encoded = replay_fixture(root, refs, result, *options)
            else:
                result["metrics"]["local_check"] = "failed"
                if recipe_id is not None or any(value is not None for value in (*refs.values(), *options, *protected_options)):
                    raise ValueError("Use the masked-replay arguments with offline_fixture.")
                if receipt_ref is None or not PROMPT_ID.fullmatch(expected_prompt_id or ""):
                    raise ValueError("Supply a pinned receipt_ref and a portable expected_prompt_id.")
                graph_hash = reconcile_receipt(root, receipt_ref, expected_prompt_id, result)
                result["metrics"]["local_check"] = "verified"
        except ValueError as exc:
            result["blockers"].append(str(exc))

        if not result["blockers"]:
            result["status"] = "verified"
        digest = plan_sha256({key: value for key, value in result.items() if key != "plan_sha256"})
        result["plan_sha256"] = digest
        if not result["blockers"] and execution == "write":
            if expected_plan_sha256 != digest:
                result["blockers"].append("Supply the matching expected_plan_sha256 from a current plan.")
            else:
                files = {"evidence.json": canonical_json(result)}
                if encoded is not None:
                    files["replay.png"] = encoded
                try:
                    packet = publish_packet(root, "replay", digest, files)
                except (OSError, ValueError):
                    result["blockers"].append("Check the output packet for conflicts and verify job-root access.")
                else:
                    result["artifacts"] = {name: f"{packet}/{name}" for name in files}
                    result["status"] = "written"
        if result["blockers"]:
            result["status"] = "blocked"

        # Optional live evidence is independent of the reproducible local plan and packet.
        if check_kind == "live_receipt":
            result["live_history"] = {"status": "unchecked"}
            if check_history and graph_hash is not None and client is not None and not result["blockers"]:
                result["live_history"] = check_live_history(client, expected_prompt_id, graph_hash)
            elif check_history and client is None:
                result["warnings"].append("Configure a loopback ComfyUI URL to check live history.")
        return result
