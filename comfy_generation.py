"""Submit and recover the bundled solid-color ComfyUI workflow."""

from contextlib import contextmanager
import fcntl
from http.client import HTTPConnection, HTTPSConnection, HTTPException
from ipaddress import ip_address
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from typing import Literal
from urllib.parse import quote, urlencode, urlsplit
from uuid import UUID

from mcp.types import CallToolResult, TextContent

from protected_edit import ActionableToolError, ExpectedJobError, load_png

HTTP_TIMEOUT = 5
JSON_LIMIT = 1024 * 1024
PNG_LIMIT = 2 * 1024 * 1024


class ComfyResponseError(ValueError):
    """ComfyUI could not provide a usable response."""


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

    def request(self, path, *, payload=None, limit=JSON_LIMIT):
        connection = self.connection(self.host, self.port, timeout=HTTP_TIMEOUT)
        try:
            if payload is None:
                connection.request("GET", self.base_path + path)
            else:
                connection.request("POST", self.base_path + path, json.dumps(payload).encode(),
                                   {"Content-Type": "application/json"})
            with connection.getresponse() as response:
                if not 200 <= response.status < 300:
                    # http.client never follows redirects.
                    raise ComfyResponseError(f"ComfyUI returned HTTP {response.status}.")
                body = response.read(limit + 1)
                if len(body) > limit:
                    raise ComfyResponseError("ComfyUI response exceeded the size limit.")
                return body
        except (OSError, HTTPException) as exc:
            raise ComfyResponseError("ComfyUI connection failed or timed out.") from exc
        finally:
            connection.close()

    def object(self, path, *, payload=None):
        try:
            data = json.loads(self.request(path, payload=payload))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise ComfyResponseError("ComfyUI returned invalid JSON.") from exc
        if not isinstance(data, dict):
            raise ComfyResponseError("ComfyUI returned an unexpected JSON response.")
        return data


@contextmanager
def locked_root(root):
    # Serialize the queue check and POST across callers sharing this job root.
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield fd
    finally:
        os.close(fd)


def atomic_write(path, data):
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            temporary.replace(path)
            fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        finally:
            temporary.unlink(missing_ok=True)


def save_record(job, record):
    atomic_write(job / "job.json", (json.dumps(record, indent=2) + "\n").encode())
    return record


def workflow_graph(job_name, width, height, color):
    return {
        "1": {"class_type": "EmptyImage", "inputs": {
            "width": width, "height": height, "batch_size": 1, "color": int(color[1:], 16),
        }},
        "2": {"class_type": "SaveImage", "inputs": {"images": ["1", 0], "filename_prefix": job_name}},
    }


def submit(client, root_fd, job, key, settings):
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

    graph = workflow_graph(job.name, settings["width"], settings["height"], settings["color"])
    record = {
        "status": "ambiguous", "submission_key": key, "settings": settings, "seed": None,
        "inputs": [], "graph": graph, "prompt_id": None, "record_path": f"{job.name}/job.json",
        "recovery": "Inspect ComfyUI queue and history before authorizing a new submission key.",
    }
    job.mkdir(mode=0o700)
    save_record(job, record)
    os.fsync(root_fd)
    try:
        response = client.object("/prompt", payload={"prompt": graph})
        prompt_id = response.get("prompt_id")
        if not isinstance(prompt_id, str) or not prompt_id:
            raise ComfyResponseError("ComfyUI did not return a prompt ID.")
    except ComfyResponseError as exc:
        return save_record(job, {**record, "error": str(exc)})
    record.pop("recovery")
    return save_record(job, {**record, "status": "submitted", "prompt_id": prompt_id})


def download_output(client, job, record, history):
    outputs = history.get("outputs")
    node = outputs.get("2") if isinstance(outputs, dict) else None
    images = node.get("images") if isinstance(node, dict) else None
    if not isinstance(images, list) or len(images) != 1 or not isinstance(images[0], dict):
        raise ExpectedJobError("Expected one PNG from the bundled SaveImage node.")
    image = images[0]
    filename = image.get("filename")
    if (image.get("type") != "output" or image.get("subfolder") != ""
            or not isinstance(filename, str)
            or not re.fullmatch(re.escape(job.name) + r"_[0-9]{5,}_\.png", filename)):
        raise ExpectedJobError("ComfyUI reported a file outside this job's expected output.")

    query = urlencode({"filename": filename, "subfolder": "", "type": "output"})
    raw = client.request("/view?" + query, limit=PNG_LIMIT)
    with NamedTemporaryFile(dir=job, suffix=".png") as temporary:
        temporary.write(raw)
        temporary.flush()
        saved, digest = load_png(job, Path(temporary.name).name, {"RGB", "RGBA"})
    settings = record["settings"]
    if saved.size != (settings["width"], settings["height"]):
        raise ExpectedJobError("ComfyUI returned a PNG with unexpected dimensions.")
    atomic_write(job / filename, raw)
    return {"path": f"{job.name}/{filename}", "sha256": digest}


def refresh(client, job, record):
    if record["status"] != "submitted":
        return record
    try:
        prompt_id = record["prompt_id"]
        history = client.object("/history/" + quote(prompt_id, safe="")).get(prompt_id)
        if history is None:
            return {**record, "recovery": "Poll status with the same submission key."}
        state = history.get("status") if isinstance(history, dict) else None
        if not isinstance(state, dict):
            raise ComfyResponseError("ComfyUI returned an unexpected history response.")
        if state.get("status_str") == "error":
            return save_record(job, {**record, "status": "failed", "error": "ComfyUI execution failed.",
                                     "recovery": "Inspect ComfyUI history for the recorded prompt ID."})
        if state.get("status_str") != "success" or state.get("completed") is not True:
            return {**record, "recovery": "Poll status with the same submission key."}
        output = download_output(client, job, record, history)
    except ComfyResponseError as exc:
        return {**record, "status": "unavailable", "error": str(exc),
                "recovery": "Check the configured ComfyUI service and poll status with the same key."}
    except ExpectedJobError as exc:
        return {**record, "status": "output_error", "error": str(exc),
                "recovery": "Check the recorded prompt's output on ComfyUI and poll status again."}
    return save_record(job, {**record, "status": "completed", "outputs": [output]})


def run_generation(client, root, action, key, settings):
    job = root / f"character-mcp-comfy-{key}"
    try:
        with locked_root(root) as root_fd:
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
                if action == "submit" and settings != record["settings"]:
                    raise ExpectedJobError("Use the original settings or a new submission key.")
                return refresh(client, job, record)
            if action == "status":
                return {"status": "unknown", "submission_key": key,
                        "recovery": "Check the submission key or submit a job with it."}
            return submit(client, root_fd, job, key, settings)
    except OSError as exc:
        raise ExpectedJobError("Check job root access and free space, then retry with the same key.") from exc


def register_comfy(mcp, root, url):
    """Register local generation with an operator-provided job root and ComfyUI URL."""
    root = Path(root)
    client = ComfyHTTP(url)

    @mcp.tool()
    def comfy_generate(
        action: Literal["submit", "status"],
        submission_key: str,
        workflow_id: Literal["solid_color"] = "solid_color",
        width: int | None = None,
        height: int | None = None,
        color: str | None = None,
    ) -> CallToolResult:
        """Submit a solid-color job (64×64 black by default), or look it up by submission key."""
        try:
            key = str(UUID(submission_key))
        except ValueError as exc:
            raise ActionableToolError("Supply a UUID submission key.") from exc
        if action == "status" and any(value is not None for value in (width, height, color)):
            raise ActionableToolError("Use the submission key alone to look up status.")
        width = 64 if width is None else width
        height = 64 if height is None else height
        color = "#000000" if color is None else color
        if not 1 <= width <= 512 or not 1 <= height <= 512:
            raise ActionableToolError("Supply width and height from 1 to 512.")
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ActionableToolError("Supply a solid color in #RRGGBB form.")
        settings = {"workflow_id": workflow_id, "width": width, "height": height, "color": color.lower()}
        try:
            result = run_generation(client, root, action, key, settings)
        except ExpectedJobError as exc:
            raise ActionableToolError(str(exc)) from exc
        return CallToolResult(
            content=[TextContent(type="text", text=json.dumps(result))],
            structured_content=result,
        )
