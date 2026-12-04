"""Submit and recover bundled local ComfyUI workflows."""

from contextlib import ExitStack, contextmanager, nullcontext
from datetime import datetime, timezone
import fcntl
from hashlib import sha256
from http.client import HTTPConnection, HTTPSConnection, HTTPException
from io import BytesIO
from ipaddress import ip_address
import json
import os
from pathlib import Path
import re
import stat
from tempfile import NamedTemporaryFile, TemporaryDirectory
from typing import Annotated, Literal
from urllib.parse import quote, urlencode, urlsplit
from uuid import UUID, uuid4

from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult, TextContent
from PIL import Image
from pydantic import BeforeValidator, Field, StrictFloat, StrictInt
from typing_extensions import NotRequired, TypedDict

from artifact_io import plan_sha256
import flux_image_recipes as flux_images
import flux_text_to_image as flux
import qwen_masked_graph as native
import upscale_detail as upscale
import z_image_structure as structure
from protected_edit import ActionableToolError, ExpectedJobError, MAX_BYTES, MAX_PIXELS, decode_edit_png, load_png

HTTP_TIMEOUT = 5
JSON_LIMIT = 1024 * 1024
PNG_LIMIT = 2 * 1024 * 1024
SOLID_MAX_EDGE = 512
QWEN_MAX_STEPS = 50
QWEN_SEED_BITS = 64
FLUX_VERSIONS = {"text_to_image": flux.RECIPE_VERSION, **flux_images.IMAGE_RECIPE_VERSIONS}
QWEN_ROLES = ("target_canvas", "primary_reference", "secondary_reference")


class SolidSettings(TypedDict):
    workflow_id: Literal["solid_color"]
    width: int
    height: int
    color: str


class QwenSettings(TypedDict):
    workflow_id: Literal["qwen_reference"]
    target_path: str
    reference_paths: tuple[str, str]
    prompt: str
    seed: int
    steps: int


class FixtureSettings(TypedDict):
    workflow_id: Literal["r03_fixture"]
    target_path: str


class GenerationFile(TypedDict):
    path: str
    sha256: str


class GenerationInput(GenerationFile):
    slot: int
    role: Literal["target_canvas", "primary_reference", "secondary_reference", "primary",
                  "generation_mask", "visual_reference", "source", "target", "appearance", "upscale_source", "control_map"]
    upload_name: NotRequired[str]


class GraphNode(TypedDict):
    class_type: str
    inputs: dict[str, str | int | float | tuple[str, int]]


class GenerationResult(TypedDict):
    status: Literal[
        "unknown", "unavailable", "busy", "uploading", "upload_error", "ambiguous",
        "submitted", "failed", "output_error", "completed", "dependency_error",
    ]
    submission_key: str
    recovery: NotRequired[str]
    error: NotRequired[str]
    running: NotRequired[int]
    pending: NotRequired[int]
    settings: NotRequired[
        SolidSettings | QwenSettings | FixtureSettings | flux.TextToImageSettings | native.NativeSettings
        | flux_images.ImageToImageSettings | flux_images.MultiReferenceSettings
        | upscale.UpscaleSettings | structure.ControlledSettings | structure.BaselineSettings
    ]
    seed: NotRequired[int | None]
    inputs: NotRequired[list[GenerationInput]]
    prompt_id: NotRequired[str | None]
    record_path: NotRequired[str]
    record_ref: NotRequired[GenerationFile]
    graph: NotRequired[dict[str, GraphNode]]
    outputs: NotRequired[list[GenerationFile]]
    recipe_version: NotRequired[str]
    template_sha256: NotRequired[str]
    graph_sha256: NotRequired[str]
    code: NotRequired[flux.DependencyCode]
    readiness: NotRequired[Literal["resolved", "runtime_validated", "failed_validation"]]
    backend: NotRequired[flux.BackendEvidence]
    submission_started_at: NotRequired[str]
    completed_at: NotRequired[str]
    working_size: NotRequired[list[int]]
    source_size: NotRequired[list[int]]
    output_size: NotRequired[list[int]]
    model: NotRequired[upscale.ModelPin]


class ComfyResponseError(ValueError):
    """ComfyUI could not provide a usable response."""

    def __init__(self, message, *, http_status=None):
        super().__init__(message)
        self.http_status = http_status


class ComfyHTTP:
    def __init__(self, url):
        parsed = urlsplit(url)
        host = parsed.hostname
        if host == "localhost":
            host = "127.0.0.1"
        try:
            loopback = ip_address(host).is_loopback
            port = parsed.port
        except ValueError:
            loopback = False
        if (not loopback or parsed.scheme not in {"http", "https"} or parsed.username is not None
                or parsed.query or parsed.fragment or port == 0):
            raise ValueError("Configure an HTTP or HTTPS ComfyUI URL on loopback.")
        self.host = host
        self.port = port
        self.base_path = parsed.path.rstrip("/")
        self.connection = HTTPSConnection if parsed.scheme == "https" else HTTPConnection

    def request(self, path, *, body=None, content_type="application/json", limit=JSON_LIMIT):
        connection = self.connection(self.host, self.port, timeout=HTTP_TIMEOUT)
        try:
            if body is None:
                connection.request("GET", self.base_path + path)
            else:
                connection.request("POST", self.base_path + path, body, {"Content-Type": content_type})
            with connection.getresponse() as response:
                if not 200 <= response.status < 300:
                    # http.client never follows redirects.
                    raise ComfyResponseError(f"ComfyUI returned HTTP {response.status}.", http_status=response.status)
                body = response.read(limit + 1)
                if len(body) > limit:
                    raise ComfyResponseError("ComfyUI response exceeded the size limit.")
                return body
        except (OSError, HTTPException) as exc:
            raise ComfyResponseError("ComfyUI connection failed or timed out.") from exc
        finally:
            connection.close()

    def object(self, path, *, payload=None):
        body = None if payload is None else json.dumps(payload).encode()
        return self.json_response(path, body=body)

    def json_response(self, path, **request_options):
        try:
            data = json.loads(self.request(path, **request_options))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise ComfyResponseError("ComfyUI returned invalid JSON.") from exc
        if not isinstance(data, dict):
            raise ComfyResponseError("ComfyUI returned an unexpected JSON response.")
        return data

    def upload_png(self, name, raw):
        boundary = uuid4().hex
        while boundary.encode() in raw:
            boundary = uuid4().hex
        header = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="type"\r\n\r\ninput\r\n'
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="image"; filename="{name}"\r\n'
            "Content-Type: image/png\r\n\r\n"
        ).encode()
        response = self.json_response(
            "/upload/image", body=header + raw + f"\r\n--{boundary}--\r\n".encode(),
            content_type=f"multipart/form-data; boundary={boundary}",
        )
        if response.get("name") != name or response.get("type") != "input" or response.get("subfolder") != "":
            raise ComfyResponseError("ComfyUI did not confirm the expected input upload.")


@contextmanager
def locked_root(root):
    # Serialize the queue check and POST across callers sharing this job root.
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield fd
    finally:
        os.close(fd)


def atomic_write(path, data, *, replace=True):
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            if replace:
                temporary.replace(path)
            else:
                os.link(temporary, path)
            fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        finally:
            temporary.unlink(missing_ok=True)


def record_bytes(record):
    return (json.dumps(record, indent=2) + "\n").encode()


def save_record(job, record):
    atomic_write(job / "job.json", record_bytes(record))
    return record


def initialize_record(root_fd, job, record):
    """Expose the directory and its first receipt together before any backend write."""
    with TemporaryDirectory(dir=job.parent, prefix=".comfy-stage-") as staging:
        save_record(Path(staging), record)
        Path(staging).rename(job)
    os.fsync(root_fd)


def workflow_graph(job_name, width, height, color):
    return {
        "1": {"class_type": "EmptyImage", "inputs": {
            "width": width, "height": height, "batch_size": 1, "color": int(color[1:], 16),
        }},
        "2": {"class_type": "SaveImage", "inputs": {"images": ["1", 0], "filename_prefix": job_name}},
    }


def fixture_graph(job_name, inputs):
    return {
        "1": {"class_type": "LoadImage", "inputs": {"image": inputs[0]["upload_name"]}},
        "rgba": {"class_type": "JoinImageWithAlpha", "inputs": {"image": ["1", 0], "alpha": ["1", 1]}},
        "2": {"class_type": "SaveImage", "inputs": {"images": ["rgba", 0], "filename_prefix": job_name}},
    }


def qwen_graph(job_name, settings, inputs):
    """Adapt node and model values from Head Integration Front/Local_Qwen/Executed_API_Graph.json."""
    graph = {
        f"image{item['slot']}": {"class_type": "LoadImage", "inputs": {"image": item["upload_name"]}}
        for item in inputs
    }
    return {
        **graph,
        "model": {"class_type": "UNETLoader", "inputs": {
            "unet_name": "qwen_image_2.1_int8_convrot.safetensors", "weight_dtype": "default",
        }},
        "clip": {"class_type": "CLIPLoader", "inputs": {
            "clip_name": "qwen3vl_8b_w4a8.safetensors", "type": "qwen_image", "device": "default",
        }},
        "vae": {"class_type": "VAELoader", "inputs": {"vae_name": "qwen_image_2.1_vae_bf16.safetensors"}},
        "cache": {"class_type": "QwenImage21Cache", "inputs": {
            "model": ["model", 0], "device": "cpu", "dtype": "default",
        }},
        "condition": {"class_type": "TextEncodeQwenImage21", "inputs": {
            "clip": ["clip", 0], "vae": ["vae", 0], "prompt": settings["prompt"],
            "negative_prompt": "", "resolution": 0,
            "images.image_1": ["image1", 0], "images.image_2": ["image2", 0], "images.image_3": ["image3", 0],
        }},
        "sample": {"class_type": "KSampler", "inputs": {
            "model": ["cache", 0], "positive": ["condition", 0], "negative": ["condition", 1],
            "latent_image": ["condition", 2], "seed": settings["seed"], "steps": settings["steps"],
            "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0,
        }},
        "decode": {"class_type": "VAEDecode", "inputs": {"samples": ["sample", 0], "vae": ["vae", 0]}},
        "save": {"class_type": "SaveImage", "inputs": {"images": ["decode", 0], "filename_prefix": job_name}},
    }


def capture_png_bytes(root_fd, path):
    # Keep one bounded byte snapshot for validation, hashing and the multipart request.
    parts = path.split("/")
    if any(part in {"", ".", ".."} or "\\" in part or "\0" in part for part in parts):
        raise ExpectedJobError("Supply a root-relative PNG path without traversal.")
    try:
        with ExitStack() as stack:
            fd = root_fd
            for part in parts[:-1]:
                fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                stack.callback(os.close, fd)
            file_fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            with os.fdopen(file_fd, "rb") as stream:
                before = os.fstat(stream.fileno())
                if not stat.S_ISREG(before.st_mode) or before.st_size > MAX_BYTES:
                    raise ExpectedJobError("Use a regular PNG file within the size limit.")
                raw = stream.read(MAX_BYTES + 1)
                after = os.fstat(stream.fileno())
                if len(raw) != before.st_size or before.st_ctime_ns != after.st_ctime_ns:
                    raise ExpectedJobError("The PNG changed while reading. Retry with a stable source.")
    except OSError as exc:
        raise ExpectedJobError("Use a readable PNG within the configured edit root, without symlinks.") from exc
    return raw


def capture_png(root_fd, path):
    raw = capture_png_bytes(root_fd, path)
    try:
        with Image.open(BytesIO(raw), formats=["PNG"]) as image:
            if image.width * image.height > MAX_PIXELS or getattr(image, "n_frames", 1) != 1:
                raise ExpectedJobError("Use a single-frame PNG within the pixel limit.")
            image.load()
    except ExpectedJobError:
        raise
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ExpectedJobError("Use a readable PNG within the configured edit root, without symlinks.") from exc
    return raw


def capture_inputs(root_fd, settings):
    inputs, snapshots = [], []
    paths = [settings["target_path"], *settings["reference_paths"]]
    for slot, (role, path) in enumerate(zip(QWEN_ROLES, paths, strict=True), start=1):
        raw = capture_png(root_fd, path)
        inputs.append({"slot": slot, "role": role, "path": path, "sha256": sha256(raw).hexdigest()})
        snapshots.append(raw)
    return inputs, snapshots


def capture_native_inputs(root_fd, settings):
    mask = settings["generation_mask"]
    paths = [settings["target_path"], mask["path"], *settings.get("reference_paths", [])]
    if len(set(paths)) != len(paths):
        raise ExpectedJobError("Supply a distinct root-relative PNG path for each inpaint slot.")
    inputs, snapshots, images = [], [], []
    for slot, path in enumerate(paths, 1):
        role = native.SLOT_ROLES[slot - 1]
        is_mask = role == "generation_mask"
        raw = capture_png_bytes(root_fd, path)
        digest = sha256(raw).hexdigest()
        if is_mask and digest != mask["sha256"]:
            raise ExpectedJobError("The generation mask SHA-256 differs from the requested pin.")
        inputs.append({"slot": slot, "role": role, "path": path, "sha256": digest})
        snapshots.append(raw)
        images.append(decode_edit_png(raw, {"L"} if is_mask else {"RGB"}))
    try:
        native.validate_working_images(*images)
    except ValueError as exc:
        raise ExpectedJobError(str(exc)) from exc
    return inputs, snapshots, list(images[0].size)


def capture_structure_input(root_fd, control):
    raw = capture_png_bytes(root_fd, control["path"])
    digest = sha256(raw).hexdigest()
    if digest != control["sha256"]:
        raise ExpectedJobError("The control map SHA-256 differs from the requested pin.")
    image = decode_edit_png(raw, {"RGB"} if control["kind"] == "pose" else {"L"})
    if any(not structure.MIN_EDGE <= edge <= structure.MAX_EDGE or edge % structure.EDGE_MULTIPLE for edge in image.size):
        raise ExpectedJobError(
            f"Use control map dimensions from {structure.MIN_EDGE} to {structure.MAX_EDGE} "
            f"in multiples of {structure.EDGE_MULTIPLE}."
        )
    if control["kind"] == "contour" and any(image.histogram()[1:255]):
        raise ExpectedJobError("Use a binary contour PNG with only values 0 and 255.")
    return [{"slot": 1, "role": "control_map", "path": control["path"], "sha256": digest}], [raw], list(image.size)


def capture_flux_inputs(root_fd, settings):
    if settings["workflow_id"] == "image_to_image":
        pins = [{"role": "source", **settings["source"]}]
        size = None
    else:
        pins = settings["references"]
        size = (flux_images.REFERENCE_EDGE, flux_images.REFERENCE_EDGE)
    inputs, snapshots = [], []
    for slot, pin in enumerate(pins, start=1):
        raw = capture_png_bytes(root_fd, pin["path"])
        try:
            with Image.open(BytesIO(raw), formats=["PNG"]) as image:
                image.verify()
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
            raise ExpectedJobError(f"Use a valid PNG in slot {slot}.") from exc
        decoded = decode_edit_png(raw, {"RGB"})
        if size is not None and decoded.size != size:
            raise ExpectedJobError(f"Use a {size[0]} × {size[1]} PNG.")
        if sha256(raw).hexdigest() != pin["sha256"]:
            raise ExpectedJobError(f"PNG SHA-256 mismatch in slot {slot}. Supply the exact pinned PNG bytes.")
        inputs.append({"slot": slot, **pin})
        snapshots.append(raw)
    return inputs, snapshots


def tracked_workflow(workflow):
    return workflow in FLUX_VERSIONS or workflow in native.WORKFLOWS or workflow in (upscale.WORKFLOW, structure.WORKFLOW)


def submit(
    client, root_fd, job, key, settings, inputs, snapshots, *, retry_upload, flux_template,
    working_size=None, upscale_sizes=None, upscale_model_path=None, expected_template_sha256=None,
):
    try:
        queue = client.object("/queue")
        running, pending = queue.get("queue_running"), queue.get("queue_pending")
        if not isinstance(running, list) or not isinstance(pending, list):
            raise ComfyResponseError("ComfyUI returned an unexpected queue response.")
    except ComfyResponseError as exc:
        return {"status": "unavailable", "submission_key": key, "error": str(exc),
                "recovery": "Check the configured ComfyUI service and retry with the same key."}
    if running or pending:
        return {"status": "busy", "submission_key": key, "running": len(running), "pending": len(pending),
                "recovery": "Retry with the same key when the queue is empty."}

    record = {
        "submission_key": key, "settings": settings, "seed": settings.get("seed"),
        "inputs": inputs, "prompt_id": None, "record_path": f"{job.name}/job.json",
    }
    workflow = settings["workflow_id"]
    flux_recipe = workflow in FLUX_VERSIONS
    inpaint = workflow in native.WORKFLOWS
    structure_control = workflow == structure.WORKFLOW
    model_upscale = workflow == upscale.WORKFLOW
    tracked = tracked_workflow(workflow)
    if inputs:
        upload_id = uuid4().hex
        for item in inputs:
            item["upload_name"] = f"{job.name}-{upload_id}-{item['slot']}.png"
    if inpaint:
        graph = native.render_graph(settings, inputs)
        template = native.recipe_template(workflow)
        recipe_version = native.RECIPE_VERSION
        record["working_size"] = working_size
    elif structure_control:
        upload_name = inputs[0]["upload_name"] if inputs else None
        graph = structure.render_graph(settings, upload_name, working_size)
        template = structure.TEMPLATE
        recipe_version = structure.RECIPE_VERSION
        record["working_size"] = working_size
    elif model_upscale:
        graph = upscale.render_graph(inputs[0]["upload_name"], job.name)
        template = upscale.recipe_template()
        recipe_version = upscale.RECIPE_VERSION
        source_size, output_size = upscale_sizes
        record.update(source_size=source_size, output_size=output_size, model=upscale.model_pin())
    elif flux_recipe:
        graph = (
            flux.render_graph(flux_template, job.name, settings) if workflow == "text_to_image"
            else flux_images.render_graph(flux_template, job.name, settings, inputs)
        )
        template = flux_template
        recipe_version = FLUX_VERSIONS[workflow]
    if tracked:
        template_pin = plan_sha256(template)
        if expected_template_sha256 is not None and template_pin != expected_template_sha256:
            raise ExpectedJobError("Restore the original recipe template before submitting.")
        try:
            if model_upscale:
                upscale.verify_model(upscale_model_path)
                backend = flux.resolve_dependencies(client, graph, loaders={"UpscaleModelLoader": "model_name"})
            else:
                backend = flux.resolve_dependencies(client, graph, check_schema=structure_control)
        except flux.RecipeDependencyError as exc:
            return {"submission_key": key, "status": "dependency_error", "code": exc.code, "error": str(exc),
                    "recovery": "Ask the operator to resolve the reported dependency, then retry with the same key."}
        except ComfyResponseError as exc:
            return {"status": "unavailable", "submission_key": key, "error": str(exc),
                    "recovery": "Check the configured ComfyUI service and retry with the same key."}
        record.update(
            recipe_version=recipe_version, template_sha256=template_pin,
            graph_sha256=plan_sha256(graph), backend=backend, readiness="resolved",
        )
    stage_job = tracked and not retry_upload
    if not retry_upload and not stage_job:
        job.mkdir(mode=0o700)
    if inputs:
        # A stopped upload can be retried with fresh names. A possibly sent prompt cannot.
        uploading = {
            **record, "status": "uploading",
            "recovery": "Retry submit with the same key and unchanged settings and PNGs.",
        }
        if stage_job:
            initialize_record(root_fd, job, uploading)
        else:
            save_record(job, uploading)
            os.fsync(root_fd)
        try:
            for item, raw in zip(inputs, snapshots, strict=True):
                client.upload_png(item["upload_name"], raw)
        except ComfyResponseError as exc:
            return save_record(job, {**uploading, "status": "upload_error", "error": str(exc)})
        if not tracked:
            graph = (fixture_graph(job.name, inputs) if workflow == "r03_fixture"
                     else qwen_graph(job.name, settings, inputs))
    elif not tracked:
        graph = workflow_graph(job.name, settings["width"], settings["height"], settings["color"])
    record.update(status="ambiguous", graph=graph,
                  recovery="Inspect ComfyUI queue and history before authorizing a new submission key.")
    payload = {"prompt": graph}
    if tracked:
        record.update(submission_started_at=datetime.now(timezone.utc).isoformat(), prompt_id=str(uuid4()))
        payload["prompt_id"] = record["prompt_id"]
        record["recovery"] = "Poll with the same submission key and inspect ComfyUI using the recorded prompt ID."
    if stage_job and not inputs:
        initialize_record(root_fd, job, record)
    else:
        save_record(job, record)
        os.fsync(root_fd)
    try:
        response = client.object("/prompt", payload=payload)
        prompt_id = response.get("prompt_id")
        if not isinstance(prompt_id, str) or not prompt_id:
            raise ComfyResponseError("ComfyUI did not return a prompt ID.")
        if tracked and prompt_id != record["prompt_id"]:
            raise ComfyResponseError("ComfyUI did not confirm the requested prompt ID.")
    except ComfyResponseError as exc:
        if tracked and exc.http_status == 400:
            return save_record(job, {
                **record, "status": "failed", "readiness": "failed_validation", "code": "failed_validation",
                "error": "ComfyUI rejected the bundled prompt during validation.",
                "recovery": "Ask the operator to inspect ComfyUI validation logs for this submission.",
            })
        return save_record(job, {**record, "error": str(exc)})
    record.pop("recovery")
    return save_record(job, {**record, "status": "submitted", "prompt_id": prompt_id})


def download_output(client, job, record, history):
    settings = record["settings"]
    workflow = settings["workflow_id"]
    qwen = workflow == "qwen_reference"
    flux_recipe = workflow in FLUX_VERSIONS
    inpaint = workflow in native.WORKFLOWS
    structure_control = workflow == structure.WORKFLOW
    preview = inpaint or structure_control
    model_upscale = workflow == upscale.WORKFLOW
    tracked = tracked_workflow(workflow)
    outputs = history.get("outputs")
    if inpaint:
        save_node = native.OUTPUT_NODE
    elif structure_control:
        save_node = structure.OUTPUT_NODE
    elif flux_recipe:
        save_node = flux.SAVE_NODE
    elif model_upscale:
        save_node = upscale.SAVE_NODE
    else:
        save_node = "save" if qwen else "2"
    node = outputs.get(save_node) if isinstance(outputs, dict) else None
    images = node.get("images") if isinstance(node, dict) else None
    if not isinstance(images, list) or len(images) != 1 or not isinstance(images[0], dict):
        raise ExpectedJobError("Expected one PNG from the bundled output node.")
    image = images[0]
    filename = image.get("filename")
    kind = "temp" if preview else "output"
    pattern = r"[A-Za-z0-9_-]{1,220}\.png" if preview else re.escape(job.name) + r"_[0-9]{5,}_\.png"
    if (image.get("type") != kind or image.get("subfolder") != ""
            or not isinstance(filename, str) or not re.fullmatch(pattern, filename)):
        raise ExpectedJobError("ComfyUI reported a file outside this job's expected output.")

    query = urlencode({"filename": filename, "subfolder": "", "type": kind})
    raw = client.request("/view?" + query, limit=MAX_BYTES if qwen or tracked else PNG_LIMIT)
    if model_upscale:
        saved = upscale.decode_rgb(raw)
        digest = sha256(raw).hexdigest()
        expected_size = record["output_size"]
    else:
        with NamedTemporaryFile(dir=job, suffix=".png") as temporary:
            temporary.write(raw)
            temporary.flush()
            saved, digest = load_png(job, Path(temporary.name).name, {"RGB", "RGBA"})
        expected_size = record["working_size"] if preview else (
            [settings["width"], settings["height"]] if flux_recipe or workflow == "solid_color" else None
        )
    if expected_size is not None and list(saved.size) != expected_size:
        raise ExpectedJobError("ComfyUI returned a PNG with unexpected dimensions.")
    destination = job / ("raw.png" if preview or model_upscale else filename)
    if tracked:
        try:
            atomic_write(destination, raw, replace=False)
        except FileExistsError:
            with os.fdopen(os.open(destination, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode) or stream.read(len(raw) + 1) != raw:
                    raise ExpectedJobError("A different file occupies the recorded job output path.") from None
    else:
        atomic_write(destination, raw)
    return {"path": f"{job.name}/{destination.name}", "sha256": digest}


def refresh(client, job, record):
    workflow = record["settings"].get("workflow_id")
    tracked = tracked_workflow(workflow)
    recovering = tracked and record["status"] == "ambiguous"
    if record["status"] != "submitted" and not recovering:
        return record
    try:
        prompt_id = record["prompt_id"]
        history = client.object("/history/" + quote(prompt_id, safe="")).get(prompt_id)
        if history is None:
            return record if recovering else {**record, "recovery": "Poll status with the same submission key."}
        state = history.get("status") if isinstance(history, dict) else None
        if not isinstance(state, dict):
            raise ComfyResponseError("ComfyUI returned an unexpected history response.")
        if tracked:
            prompt = history.get("prompt")
            if (not isinstance(prompt, list) or len(prompt) < 3 or prompt[1] != prompt_id
                    or not isinstance(prompt[2], dict) or plan_sha256(prompt[2]) != record["graph_sha256"]):
                raise ExpectedJobError("ComfyUI history did not confirm the submitted graph for this prompt ID.")
        if state.get("status_str") == "error":
            if tracked:
                record = {**record, "readiness": "failed_validation", "code": "failed_validation"}
            return save_record(job, {**record, "status": "failed", "error": "ComfyUI execution failed.",
                                     "recovery": "Inspect ComfyUI history for the recorded prompt ID."})
        if state.get("status_str") != "success" or state.get("completed") is not True:
            return {**record, "recovery": "Poll status with the same submission key."}
        output = download_output(client, job, record, history)
    except ComfyResponseError as exc:
        return {**record, "status": "unavailable", "error": str(exc),
                "recovery": "Check the configured ComfyUI service and poll status with the same key."}
    except ExpectedJobError as exc:
        if tracked:
            record = {**record, "readiness": "failed_validation", "code": "failed_validation"}
        return {**record, "status": "output_error", "error": str(exc),
                "recovery": "Check the recorded prompt's output on ComfyUI and poll status again."}
    if recovering:
        record = {name: value for name, value in record.items() if name not in {"error", "recovery"}}
    if tracked:
        record = {**record, "readiness": "runtime_validated", "completed_at": datetime.now(timezone.utc).isoformat()}
    return save_record(job, {**record, "status": "completed", "outputs": [output]})


def generation_status(client, job, record):
    result = refresh(client, job, record)
    if result["status"] == "completed" and result["settings"]["workflow_id"] in (
        "qwen_reference", upscale.WORKFLOW, structure.WORKFLOW, *native.WORKFLOWS, *flux_images.IMAGE_RECIPE_VERSIONS,
    ):
        return {**result, "record_ref": {
            "path": f"{job.name}/job.json", "sha256": sha256(record_bytes(result)).hexdigest(),
        }}
    return result


def capture_generation_inputs(root_fd, settings):
    inputs, snapshots = [], []
    working_size = upscale_sizes = None
    if settings["workflow_id"] in native.WORKFLOWS:
        inputs, snapshots, working_size = capture_native_inputs(root_fd, settings)
    elif settings["workflow_id"] in flux_images.IMAGE_RECIPE_VERSIONS:
        inputs, snapshots = capture_flux_inputs(root_fd, settings)
    elif settings["workflow_id"] == upscale.WORKFLOW:
        source = settings["source"]
        raw = capture_png_bytes(root_fd, source["path"])
        upscale_sizes = upscale.input_geometry(raw, source["sha256"])
        inputs = [{**source, "role": "upscale_source", "slot": 1}]
        snapshots = [raw]
    elif settings["workflow_id"] == structure.WORKFLOW:
        if "control" in settings:
            inputs, snapshots, working_size = capture_structure_input(root_fd, settings["control"])
        else:
            working_size = [settings["width"], settings["height"]]
    elif settings["workflow_id"] == "qwen_reference":
        inputs, snapshots = capture_inputs(root_fd, settings)
    elif settings["workflow_id"] == "r03_fixture":
        path = settings["target_path"]
        raw = capture_png(root_fd, path)
        inputs = [{"slot": 1, "role": "primary", "path": path, "sha256": sha256(raw).hexdigest()}]
        snapshots = [raw]
    return inputs, snapshots, working_size, upscale_sizes


def run_generation(
    client, root, action, key, settings, *, flux_template=None, locked_root_fd=None, expected_template_sha256=None,
    upscale_model_path=None, expected_inputs=None,
):
    lock = locked_root(root) if locked_root_fd is None else nullcontext(locked_root_fd)
    job = root / f"character-mcp-comfy-{key}"
    try:
        with lock as root_fd:
            record = None
            if job.is_symlink():
                raise ExpectedJobError("Ask the operator to inspect the symlink at the job path.")
            if job.exists():
                path = job / "job.json"
                if path.is_symlink() or not path.is_file():
                    raise ExpectedJobError("Ask the operator to inspect the job directory before retrying.")
                try:
                    record = json.loads(path.read_text(encoding="utf-8"))
                except (UnicodeError, json.JSONDecodeError) as exc:
                    raise ExpectedJobError("Ask the operator to inspect the job record before retrying.") from exc
                if (not isinstance(record, dict) or record.get("submission_key") != key
                        or not isinstance(record.get("settings"), dict)
                        or not isinstance(record.get("inputs"), list)
                        or any(not isinstance(item, dict) for item in record["inputs"])):
                    raise ExpectedJobError("Ask the operator to inspect the job record before retrying.")
            if record is not None:
                if settings is not None and settings != record["settings"]:
                    raise ExpectedJobError("Use the original settings or a new submission key.")
                if expected_template_sha256 is not None and record.get("template_sha256") != expected_template_sha256:
                    raise ExpectedJobError("Ask the operator to inspect the child receipt's recipe template pin.")
            if action == "status":
                if record is not None:
                    return generation_status(client, job, record)
                return {"status": "unknown", "submission_key": key,
                        "recovery": "Check the submission key or submit a job with it."}
            inputs, snapshots, working_size, upscale_sizes = capture_generation_inputs(root_fd, settings)
            if expected_inputs is not None and inputs != expected_inputs:
                raise ExpectedJobError("Restore the exact batch-planned PNG inputs before submission.")
            if record is not None:
                previous_inputs = [{k: v for k, v in item.items() if k != "upload_name"}
                                   for item in record["inputs"]]
                if inputs != previous_inputs:
                    raise ExpectedJobError("Use the original PNG bytes or a new submission key.")
                if record["status"] not in {"uploading", "upload_error"}:
                    return generation_status(client, job, record)
                if flux_template is not None and record.get("template_sha256") != plan_sha256(flux_template):
                    raise ExpectedJobError("Restore the original recipe template or use a new submission key.")
            return submit(
                client, root_fd, job, key, settings, inputs, snapshots,
                retry_upload=record is not None, flux_template=flux_template, working_size=working_size,
                upscale_sizes=upscale_sizes, upscale_model_path=upscale_model_path,
                expected_template_sha256=expected_template_sha256,
            )
    except OSError as exc:
        raise ExpectedJobError("Check job root access and free space, then retry with the same key.") from exc


def validate_prompt(prompt):
    try:
        prompt_size = len(prompt.encode("utf-8")) if prompt else 0
    except UnicodeEncodeError as exc:
        raise ActionableToolError("Supply a valid UTF-8 prompt.") from exc
    if not prompt or not prompt.strip() or prompt_size > flux.MAX_PROMPT_BYTES:
        raise ActionableToolError(f"Supply a nonempty prompt of at most {flux.MAX_PROMPT_BYTES} UTF-8 bytes.")


def normalize_text_to_image(prompt, width, height, steps, seed) -> flux.TextToImageSettings:
    validate_prompt(prompt)
    options = {"width": width, "height": height, "steps": steps, "seed": seed}
    options = {name: flux.DEFAULTS[name] if value is None else value for name, value in options.items()}
    for name in ("width", "height"):
        edge = options[name]
        if type(edge) is not int or not flux.MIN_EDGE <= edge <= flux.MAX_EDGE or edge % flux.EDGE_MULTIPLE:
            raise ActionableToolError(
                f"Supply {name} from {flux.MIN_EDGE} to {flux.MAX_EDGE} in multiples of {flux.EDGE_MULTIPLE}."
            )
    if type(options["steps"]) is not int or not 1 <= options["steps"] <= flux.MAX_STEPS:
        raise ActionableToolError(f"Supply steps from 1 to {flux.MAX_STEPS}.")
    if type(options["seed"]) is not int or not 0 <= options["seed"] < 2**flux.SEED_BITS:
        raise ActionableToolError(f"Supply an unsigned {flux.SEED_BITS}-bit seed.")
    return {"workflow_id": "text_to_image", "prompt": prompt, **options}


def register_comfy(mcp, root, url, *, enable_qwen_reference=False, enable_r03_fixture=False,
                   enable_text_to_image=False, enable_native_inpaint=False, enable_structure_control=False,
                   enable_image_to_image=False, enable_multi_reference_generate=False,
                   enable_upscale_detail=False, upscale_model_path=None, enable_generation_batches=False):
    """Register local generation with an operator-provided job root and ComfyUI URL."""
    root = Path(root)
    client = ComfyHTTP(url)
    workflows = ["solid_color"]
    if enable_qwen_reference:
        workflows.append("qwen_reference")
    if enable_r03_fixture:
        workflows.append("r03_fixture")
    flux_templates = {}
    if enable_text_to_image:
        flux_templates["text_to_image"] = flux.load_template()
    for workflow, enabled in (
        ("image_to_image", enable_image_to_image), ("multi_reference_generate", enable_multi_reference_generate),
    ):
        if enabled:
            flux_templates[workflow] = flux_images.load_template(FLUX_VERSIONS[workflow])
    workflows.extend(flux_templates)
    if enable_native_inpaint:
        workflows.extend(native.WORKFLOWS)
    if enable_upscale_detail:
        workflows.append(upscale.WORKFLOW)
    if enable_structure_control:
        workflows.append(structure.WORKFLOW)
    workflow_choices = Literal[tuple(workflows)]

    def validate_edge(value, info):
        workflow = info.data.get("workflow_id")
        if (workflow in FLUX_VERSIONS or workflow == structure.WORKFLOW) and value is not None and type(value) is not int:
            raise ValueError("FLUX and structure_control dimensions must be JSON integers.")
        return value

    edge_type = Annotated[int, BeforeValidator(validate_edge)] if flux_templates or enable_structure_control else int

    def normalize_settings(
        action, workflow_id, *, width=None, height=None, color=None, target_path=None, reference_paths=None,
        prompt=None, seed=None, steps=None, generation_mask=None, source=None, references=None,
        denoise=None, control=None,
    ):
        solid_options = any(value is not None for value in (width, height, color))
        qwen_options = any(value is not None for value in (target_path, reference_paths, prompt, seed, steps))
        flux_image_options = references is not None or denoise is not None
        image_options = source is not None or flux_image_options
        if flux_image_options and workflow_id not in flux_images.IMAGE_RECIPE_VERSIONS:
            raise ActionableToolError("References and denoise are specific to FLUX image workflows.")
        if source is not None and (action != "submit" or workflow_id not in ("image_to_image", upscale.WORKFLOW)):
            raise ActionableToolError("Use source only when submitting image_to_image or upscale_detail.")
        if generation_mask is not None and (action != "submit" or workflow_id not in native.WORKFLOWS):
            raise ActionableToolError("Use generation_mask only when submitting a native inpaint recipe.")
        if control is not None and (action != "submit" or workflow_id != structure.WORKFLOW):
            raise ActionableToolError("Use control only when submitting structure_control.")
        if action == "status":
            if solid_options or qwen_options or image_options or workflow_id != "solid_color":
                raise ActionableToolError("Use the submission key alone to look up status.")
            settings = None
        elif action != "submit":
            raise ActionableToolError("Choose submit or status.")
        elif workflow_id == "solid_color":
            if qwen_options:
                raise ActionableToolError("Use only width, height and color options for solid_color.")
            width = 64 if width is None else width
            height = 64 if height is None else height
            color = "#000000" if color is None else color
            if not 1 <= width <= SOLID_MAX_EDGE or not 1 <= height <= SOLID_MAX_EDGE:
                raise ActionableToolError(f"Supply width and height from 1 to {SOLID_MAX_EDGE}.")
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
                raise ActionableToolError("Supply a solid color in #RRGGBB form.")
            settings = {"workflow_id": workflow_id, "width": width, "height": height, "color": color.lower()}
        elif workflow_id == upscale.WORKFLOW and enable_upscale_detail:
            if source is None or solid_options or qwen_options:
                raise ActionableToolError("Supply only the pinned RGB PNG as source for upscale_detail.")
            settings = {"workflow_id": workflow_id, "source": source}
        elif workflow_id in flux_templates:
            if any(value is not None for value in (color, target_path, reference_paths)):
                raise ActionableToolError("Omit color, target_path and reference_paths for FLUX workflows.")
            recipe_inputs = {}
            if not prompt or not prompt.strip():
                raise ActionableToolError("Supply a nonempty prompt.")
            rendered_prompt = prompt
            if workflow_id == "image_to_image":
                if source is None or references is not None:
                    raise ActionableToolError("Supply a source PNG pin for image_to_image and omit references.")
                strength = flux_images.DEFAULT_DENOISE if denoise is None else denoise
                recipe_inputs = {"source": source, "denoise": strength}
            elif workflow_id == "multi_reference_generate":
                if (references is None or {pin["role"] for pin in references} != set(flux_images.ROLE_PROMPT)
                        or len({pin["path"] for pin in references}) != 2):
                    raise ActionableToolError("Supply two distinct ordered PNG pins, one target and one appearance.")
                if any(value is not None for value in (source, denoise, width, height)):
                    raise ActionableToolError("Omit source, denoise, width and height for multi_reference_generate.")
                recipe_inputs = {"references": references}
                rendered_prompt = flux_images.reference_prompt([pin["role"] for pin in references], prompt)
                width = height = flux_images.REFERENCE_EDGE
            settings = normalize_text_to_image(rendered_prompt, width, height, steps, seed)
            if workflow_id == "image_to_image":
                strength = recipe_inputs["denoise"]
                if not 0 < strength <= 1 or round(settings["steps"] * strength) < 1:
                    raise ActionableToolError("Supply denoise in (0, 1] that retains at least one sampling step.")
            settings = {**settings, "workflow_id": workflow_id, "prompt": prompt, **recipe_inputs}
        elif workflow_id == structure.WORKFLOW and enable_structure_control:
            if any(value is not None for value in (color, target_path, reference_paths)):
                raise ActionableToolError("Omit color, target_path and reference_paths for structure_control.")
            if control is not None:
                if width is not None or height is not None:
                    raise ActionableToolError("Omit width and height when supplying a control map.")
                recipe_inputs = {"control": control.model_dump()}
            else:
                for name, edge in (("width", width), ("height", height)):
                    if (type(edge) is not int or not structure.MIN_EDGE <= edge <= structure.MAX_EDGE
                            or edge % structure.EDGE_MULTIPLE):
                        raise ActionableToolError(
                            f"Supply baseline {name} from {structure.MIN_EDGE} to {structure.MAX_EDGE} "
                            f"in multiples of {structure.EDGE_MULTIPLE}."
                        )
                recipe_inputs = {"width": width, "height": height}
            validate_prompt(prompt)
            seed = 0 if seed is None else seed
            steps = structure.DEFAULT_STEPS if steps is None else steps
            if not 0 <= seed < 2**structure.SEED_BITS:
                raise ActionableToolError(f"Supply an unsigned {structure.SEED_BITS}-bit seed.")
            if not 1 <= steps <= structure.MAX_STEPS:
                raise ActionableToolError(f"Supply steps from 1 to {structure.MAX_STEPS}.")
            settings = {
                "workflow_id": workflow_id, **recipe_inputs,
                "prompt": prompt, "seed": seed, "steps": steps,
            }
        elif workflow_id in native.WORKFLOWS and enable_native_inpaint:
            if solid_options or not target_path or generation_mask is None:
                raise ActionableToolError("Supply target_path and generation_mask. Omit width, height and color.")
            if workflow_id == "reference_inpaint":
                if reference_paths is None or len(reference_paths) != 1 or not reference_paths[0]:
                    raise ActionableToolError("Supply exactly one visual reference in reference_paths.")
            elif reference_paths is not None:
                raise ActionableToolError("Omit reference_paths for masked_inpaint.")
            try:
                prompt_size = len(prompt.encode("utf-8")) if prompt else 0
            except UnicodeEncodeError as exc:
                raise ActionableToolError("Supply a valid UTF-8 prompt.") from exc
            if not prompt or not prompt.strip() or prompt_size > flux.MAX_PROMPT_BYTES:
                raise ActionableToolError(f"Supply a nonempty prompt of at most {flux.MAX_PROMPT_BYTES} UTF-8 bytes.")
            seed = 0 if seed is None else seed
            steps = native.DEFAULT_STEPS if steps is None else steps
            if not 0 <= seed < 2**QWEN_SEED_BITS:
                raise ActionableToolError(f"Supply an unsigned {QWEN_SEED_BITS}-bit seed.")
            if not 1 <= steps <= QWEN_MAX_STEPS:
                raise ActionableToolError(f"Supply steps from 1 to {QWEN_MAX_STEPS}.")
            settings = {
                "workflow_id": workflow_id, "target_path": target_path, "generation_mask": generation_mask.model_dump(),
                "prompt": prompt, "seed": seed, "steps": steps,
            }
            if reference_paths is not None:
                settings["reference_paths"] = reference_paths
        elif workflow_id == "r03_fixture" and enable_r03_fixture:
            if solid_options or not target_path or any(
                value is not None for value in (reference_paths, prompt, seed, steps)
            ):
                raise ActionableToolError("Supply only the staged synthetic donor as target_path.")
            settings = {"workflow_id": workflow_id, "target_path": target_path}
        elif workflow_id == "qwen_reference" and enable_qwen_reference:
            if solid_options:
                raise ActionableToolError("Omit width, height and color for qwen_reference.")
            if (not target_path or not isinstance(reference_paths, list) or len(reference_paths) != len(QWEN_ROLES) - 1
                    or not all(isinstance(path, str) and path for path in reference_paths)
                    or not prompt or not prompt.strip()):
                raise ActionableToolError("Supply target_path, two ordered reference_paths and a nonempty prompt.")
            seed = 0 if seed is None else seed
            steps = 25 if steps is None else steps
            if type(seed) is not int or not 0 <= seed < 2**QWEN_SEED_BITS:
                raise ActionableToolError(f"Supply an unsigned {QWEN_SEED_BITS}-bit seed.")
            if type(steps) is not int or not 1 <= steps <= QWEN_MAX_STEPS:
                raise ActionableToolError(f"Supply steps from 1 to {QWEN_MAX_STEPS}.")
            settings = {"workflow_id": workflow_id, "target_path": target_path, "reference_paths": reference_paths,
                        "prompt": prompt, "seed": seed, "steps": steps}
        else:
            raise ActionableToolError("Choose a workflow enabled by the operator.")
        return settings

    @mcp.tool()
    def comfy_generate(
        action: Literal["submit", "status"],
        submission_key: Annotated[str, Field(description="Caller-generated UUID. Reuse for retries and status.")],
        workflow_id: workflow_choices = "solid_color",
        width: edge_type | None = None,
        height: edge_type | None = None,
        color: str | None = None,
        target_path: str | None = None,
        reference_paths: Annotated[
            list[str] | None, Field(description="Two ordered Qwen references, or one visual reference for reference_inpaint.")
        ] = None,
        prompt: str | None = None,
        seed: StrictInt | None = None,
        steps: StrictInt | None = None,
        generation_mask: native.GenerationMaskRef | None = None,
        source: flux_images.PinnedPNG | None = None,
        references: Annotated[
            list[flux_images.PinnedReference], Field(min_length=2, max_length=2,
                                                    description="Ordered target and appearance PNG pins.")
        ] | None = None,
        denoise: StrictFloat | None = None,
        control: structure.PreparedControl | None = None,
    ) -> Annotated[CallToolResult, GenerationResult]:
        """Submit an enabled bundled ComfyUI workflow or poll by submission key.

        Use solid_color for a connectivity probe. Use text_to_image to start from a
        prompt without a source image, or image_to_image to transform one pinned RGB
        PNG with optional denoise. Both accept optional width, height, steps and seed.
        Use qwen_reference for an edit guided by a target canvas and two ordered
        visual PNG references (primary, then secondary). Supply target_path,
        reference_paths and an edit prompt. Seed defaults to 0 and steps to 25.
        Inspect the raw candidate before placement with align_reference.
        Use multi_reference_generate for FLUX.2 generation from exactly two distinct
        pinned 512 × 512 RGB PNGs, one target and one appearance. Their order sets the
        prompt slots. Supply a prompt and inspect the raw candidate before reuse.
        Use masked_inpaint when a prompt alone guides the masked region. Use
        reference_inpaint when exactly one visual RGB PNG should also guide it.
        Both take target_path, a pinned generation_mask and a prompt.
        For reference_inpaint, pass the PNG in reference_paths with both edges
        positive multiples of 32. The generation mask directs sampling only.
        For a native crop, use regional_generation prepare before submitting and restore
        with its plan pin and the completed record_ref before protected_edit preview.
        Final permission bounds changes and opacity controls blending within permission.
        Use upscale_detail to enlarge a pinned RGB PNG by 4× per side. Supply only source.
        Use structure_control when a prepared pose, depth or contour map should guide
        generation. Supply a prompt and either one pinned map or explicit width and
        height (256–1024 in multiples of 16) for a same-model baseline. Strength
        zero retains the control patch. Omitting control bypasses it.
        """
        try:
            key = str(UUID(submission_key))
        except ValueError as exc:
            raise ActionableToolError("Supply a UUID submission key.") from exc
        settings = normalize_settings(
            action, workflow_id, width=width, height=height, color=color, target_path=target_path,
            reference_paths=reference_paths, prompt=prompt, seed=seed, steps=steps,
            generation_mask=generation_mask, source=source, references=references,
            denoise=denoise, control=control,
        )
        try:
            result = run_generation(
                client, root, action, key, settings, flux_template=flux_templates.get(workflow_id),
                upscale_model_path=upscale_model_path,
            )
        except ExpectedJobError as exc:
            raise ActionableToolError(str(exc)) from exc
        return CallToolResult(
            content=[TextContent(type="text", text=json.dumps(result))],
            structured_content=result,
        )

    if isinstance(mcp, MCPServer):
        # MCP's generated argument model otherwise ignores extra top-level inputs.
        tool = mcp._tool_manager.get_tool("comfy_generate")
        model = tool.fn_metadata.arg_model
        model.model_config["extra"] = "forbid"
        model.model_rebuild(force=True)
        tool.parameters = model.model_json_schema(by_alias=True)

    if enable_text_to_image:
        from generation_variations import register_variations

        register_variations(mcp, root, client, flux_templates["text_to_image"])

    if enable_generation_batches:
        from generation_batch import register_generation_batch

        return register_generation_batch(
            mcp, root, client, normalize_settings, workflows, flux_templates, upscale_model_path,
        )
