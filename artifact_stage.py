"""Seal ordered inputs and an inert ComfyUI API graph for a later runner."""

from hashlib import sha256
from io import BytesIO
import json
import math
from pathlib import Path, PurePosixPath
import re
from typing import Any, Literal

from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from typing_extensions import NotRequired, TypedDict

from artifact_io import canonical_json, plan_sha256, publish_packet, read_pinned
from protected_edit import ActionableToolError, MAX_PIXELS

FAMILY = "artifact_stage"
TOOL_VERSION = "1.0"
RECIPE_ID = "byte_exact_stage_v1"
TEXT_LIMIT = 1024 * 1024
IMAGE_FORMATS = ("PNG", "JPEG", "WEBP")
PORTABLE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
BINDING_ID = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.:-]{0,127}")
SECRET_FIELD = re.compile(
    r"authorization|auth(?:token|key|header)|api(?:key|token)|access(?:key|token)|"
    r"bearertoken|clientsecret|cookie|credential|passwd|passphrase|password|privatekey|refreshtoken|"
    r"secret|^(?:auth|bearer|token)$",
    re.IGNORECASE,
)
UNSAFE_TEXT = re.compile(
    r"(?:^|[\s\x22\x27=(:\[])(?:/|~[/\\]|\\\\|[a-z]:[/\\])|"
    r"[a-z][a-z0-9+.-]*://|\bBearer\s+\S|-----BEGIN [^-]*PRIVATE KEY-----|"
    r"\b(?:sk-[a-z0-9_-]{12,}|gh[pousr]_[a-z0-9]{12,}|hf_[a-z0-9]{12,}|AKIA[A-Z0-9]{16})\b|"
    r"\b(?:api[_ -]?key|token|password|secret|authorization)\s*[:=]",
    re.IGNORECASE,
)


class StageRef(BaseModel):
    # Extra source authority fields are intentionally excluded from stage evidence.
    path: str
    sha256: str


class PromptBinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_id: str
    input_key: str


class StageSlot(PromptBinding):
    slot: StrictInt = Field(description="One-based index. Slots must be contiguous and ordered.")
    role: str
    ref: StageRef
    expected_format: Literal["PNG", "JPEG", "WEBP"]


class StageTransform(BaseModel):
    """Record a native half-open crop, XY scale factors and LTRB pad for a slot."""

    model_config = ConfigDict(extra="forbid")

    slot: StrictInt
    crop: tuple[StrictInt, StrictInt, StrictInt, StrictInt] | None = None
    scale: tuple[float, float] | None = None
    pad: tuple[StrictInt, StrictInt, StrictInt, StrictInt] | None = None


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Supply an API graph with unique JSON object keys.")
        result[key] = value
    return result


def _validate_graph_value(value):
    if isinstance(value, dict):
        for key, child in value.items():
            _validate_graph_value(key)
            if SECRET_FIELD.search(re.sub(r"[^a-zA-Z0-9]", "", key)):
                raise ValueError("Remove credential-bearing fields from the API graph.")
            _validate_graph_value(child)
    elif isinstance(value, list):
        for child in value:
            _validate_graph_value(child)
    elif isinstance(value, str):
        value.encode("utf-8")
        if UNSAFE_TEXT.search(value):
            raise ValueError("Remove credentials, URLs and absolute host paths from the API graph.")
    elif isinstance(value, float) and not math.isfinite(value):
        raise ValueError("Supply an API graph with finite JSON numbers.")


def _load_graph(raw):
    try:
        graph = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
        _validate_graph_value(graph)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("Supply a valid UTF-8 JSON API graph.") from exc
    if not isinstance(graph, dict) or not graph:
        raise ValueError("Supply a nonempty API graph keyed by node ID.")
    for node_id, node in graph.items():
        if (not BINDING_ID.fullmatch(node_id) or not isinstance(node, dict)
                or set(node) - {"class_type", "inputs", "_meta"}
                or not isinstance(node.get("class_type"), str) or not node["class_type"]
                or not isinstance(node.get("inputs"), dict)):
            raise ValueError("Supply API nodes with class_type and inputs objects.")
        if "_meta" in node:
            metadata = node["_meta"]
            if (not isinstance(metadata, dict) or set(metadata) - {"title"}
                    or ("title" in metadata and not isinstance(metadata["title"], str))):
                raise ValueError("Graph node metadata may contain only a text title.")
    return graph


def _bind(graph, binding, value):
    inputs = graph.get(binding.node_id, {}).get("inputs", {})
    if not isinstance(inputs.get(binding.input_key), str):
        raise ValueError("Each binding must identify an existing string input in the API graph.")
    inputs[binding.input_key] = value


def _image_receipt(raw, expected_format):
    try:
        with Image.open(BytesIO(raw), formats=IMAGE_FORMATS) as image:
            if image.format != expected_format:
                raise ValueError("Supply slot bytes matching the declared image format.")
            if image.width * image.height > MAX_PIXELS or getattr(image, "n_frames", 1) != 1:
                raise ValueError("Supply a single-frame slot image within the pixel limit.")
            pixels = image.convert("RGBA") if image.mode in {"P", "PA"} else image
            return {
                "format": image.format,
                "mode": image.mode,
                "size": list(image.size),
                "pixel_mode": pixels.mode,
                "pixel_sha256": sha256(pixels.tobytes()).hexdigest(),
            }
    except (OSError, Image.DecompressionBombError, SyntaxError) as exc:
        raise ValueError("Supply a decodable PNG, JPEG or WebP slot image.") from exc


def _record_transforms(transforms, count):
    records = {}
    for transform in transforms:
        if transform.slot not in range(1, count + 1) or transform.slot in records:
            raise ValueError("Use one transform record per existing slot.")
        if transform.crop is not None:
            left, top, right, bottom = transform.crop
            if left < 0 or top < 0 or right <= left or bottom <= top:
                raise ValueError("Use nonempty native half-open crop boxes.")
        if transform.scale is not None and any(not math.isfinite(n) or n <= 0 for n in transform.scale):
            raise ValueError("Use positive finite XY scale factors.")
        if transform.pad is not None and any(n < 0 for n in transform.pad):
            raise ValueError("Use nonnegative left, top, right and bottom pad values.")
        records[transform.slot] = transform.model_dump(mode="json", exclude_none=True)
    return [records[slot] for slot in sorted(records)]


class StagePacketResult(TypedDict):
    schema_version: Literal["1.0"]
    task_id: str
    tool: Literal["artifact_stage_packet"]
    tool_version: str
    recipe_id: str
    inputs: dict[str, Any]
    artifacts: dict[str, Any]
    metrics: dict[str, int]
    warnings: list[str]
    blockers: list[str]
    plan_sha256: str
    status: Literal["planned", "verified"]
    packet_path: NotRequired[str]
    receipts: NotRequired[list[dict[str, Any]]]


def register_stage_packet(mcp, root: Path):
    @mcp.tool()
    def artifact_stage_packet(
        task_id: str,
        slots: list[StageSlot],
        expected_roles: list[str],
        prompt_ref: StageRef,
        workflow_ref: StageRef,
        prompt_binding: PromptBinding,
        schema_version: Literal["1.0"] = "1.0",
        execution: Literal["plan", "write"] = "plan",
        expected_plan_sha256: str | None = None,
        mask_polarity: Literal["positive_permission", "inverse_engine_alpha"] | None = None,
        transforms: list[StageTransform] | None = None,
        runtime_pins: dict[str, str] | None = None,
    ) -> StagePacketResult:
        """Plan or seal pinned job-root images, a UTF-8 prompt and an inert API graph.

        This packet never submits a job and has no inherent submission contract.

        Transforms are evidence only. Each record identifies a slot and may record
        crop (LTRB), scale (XY) or pad (LTRB). Runtime pins map names to version
        strings or digests. Write requires the digest returned by plan.
        """
        try:
            if not PORTABLE_ID.fullmatch(task_id):
                raise ValueError("Use a portable task ID of 1–64 characters.")
            if not slots or [slot.slot for slot in slots] != list(range(1, len(slots) + 1)):
                raise ValueError("Supply contiguous slots in order starting at 1.")
            if [slot.role for slot in slots] != expected_roles or any(
                not role.strip() or UNSAFE_TEXT.search(role) for role in expected_roles
            ):
                raise ValueError("Supply slot roles matching expected_roles in order.")
            bindings = [(row.node_id, row.input_key) for row in [*slots, prompt_binding]]
            if len(set(bindings)) != len(bindings):
                raise ValueError("Give each slot and the prompt a distinct graph binding.")
            transform_records = _record_transforms(transforms or [], len(slots))
            pins = runtime_pins or {}
            for name, value in pins.items():
                if (not PORTABLE_ID.fullmatch(name)
                        or SECRET_FIELD.search(re.sub(r"[^a-zA-Z0-9]", "", name))
                        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:+-]{0,127}", value)
                        or UNSAFE_TEXT.search(value)):
                    raise ValueError("Use public runtime pin names and version strings or digests.")

            prompt = read_pinned(root, prompt_ref.path, prompt_ref.sha256, limit=TEXT_LIMIT)
            workflow = read_pinned(root, workflow_ref.path, workflow_ref.sha256, limit=TEXT_LIMIT)
            graph = _load_graph(workflow)
            try:
                _bind(graph, prompt_binding, prompt.decode("utf-8"))
            except UnicodeError as exc:
                raise ValueError("Supply a UTF-8 prompt file.") from exc

            files = {"prompt.txt": prompt}
            slot_records = []
            for slot in slots:
                raw = read_pinned(root, slot.ref.path, slot.ref.sha256)
                basename = PurePosixPath(slot.ref.path).name
                if re.search(r'[<>:"\\|?*\x00-\x1f]', basename) or basename.endswith((".", " ")):
                    raise ValueError("Supply slot files with portable basenames.")
                path = f"slots/{slot.slot}/{basename}"
                _bind(graph, slot, path)
                files[path] = raw
                slot_records.append({
                    "slot": slot.slot,
                    "role": slot.role,
                    "binding": {"node_id": slot.node_id, "input_key": slot.input_key},
                    "ref": slot.ref.model_dump(),
                    "artifact": {"path": path, "sha256": sha256(raw).hexdigest(),
                                 **_image_receipt(raw, slot.expected_format)},
                })

            files["workflow.json"] = canonical_json(graph)
            inputs = {
                "slots": slot_records,
                "expected_roles": expected_roles,
                "prompt_ref": prompt_ref.model_dump(),
                "workflow_ref": workflow_ref.model_dump(),
                "prompt_binding": prompt_binding.model_dump(),
                "mask_polarity": mask_polarity,
                "transforms": transform_records,
                "runtime_pins": pins,
            }
            artifacts = {
                "slots": [record["artifact"] for record in slot_records],
                "prompt": {"path": "prompt.txt", "sha256": sha256(prompt).hexdigest()},
                "workflow": {"path": "workflow.json", "sha256": sha256(files["workflow.json"]).hexdigest()},
            }
            evidence = {
                "schema_version": schema_version,
                "task_id": task_id,
                "tool": "artifact_stage_packet",
                "tool_version": TOOL_VERSION,
                "recipe_id": RECIPE_ID,
                "inputs": inputs,
                "artifacts": artifacts,
                "metrics": {"slot_count": len(slots), "slot_bytes": sum(
                    len(files[record["artifact"]["path"]]) for record in slot_records
                )},
                "warnings": [],
                "blockers": [],
            }
            digest = plan_sha256(evidence)
            result = {**evidence, "plan_sha256": digest, "status": "planned"}
            if execution == "plan":
                return result
            if expected_plan_sha256 != digest:
                raise ValueError("Run plan again and supply its matching expected_plan_sha256.")

            files["evidence.json"] = canonical_json({**evidence, "plan_sha256": digest})
            packet = publish_packet(root, FAMILY, digest, files)
            slot_artifacts = {record["artifact"]["path"]: record["artifact"] for record in slot_records}
            receipts = []
            for path, contents in files.items():
                artifact_path = f"{packet}/{path}"
                expected_hash = sha256(contents).hexdigest()
                saved = read_pinned(root, artifact_path, expected_hash)
                if saved != contents:
                    raise ValueError("The sealed packet failed exact byte read-back.")
                receipt = {"path": artifact_path, "sha256": sha256(saved).hexdigest(), "byte_exact": True}
                if path in slot_artifacts:
                    receipt.update(_image_receipt(saved, slot_artifacts[path]["format"]))
                    if receipt["pixel_sha256"] != slot_artifacts[path]["pixel_sha256"]:
                        raise ValueError("The sealed slot failed decoded pixel read-back.")
                receipts.append(receipt)
            return {**result, "status": "verified", "packet_path": packet, "receipts": receipts}
        except ValueError as exc:
            raise ActionableToolError(str(exc)) from exc
        except OSError as exc:
            raise ActionableToolError("Check file access and free space in the configured job root.") from exc
