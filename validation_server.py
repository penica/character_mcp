"""Opt-in loopback MCP service for isolated synthetic Character validation."""

import argparse
from contextlib import asynccontextmanager, contextmanager
import fcntl
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
from secrets import token_hex
from tempfile import TemporaryDirectory
from typing import Any, Literal
from urllib.parse import urlsplit

import anyio
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult
from PIL import Image, UnidentifiedImageError
from starlette.applications import Starlette
from starlette.responses import Response
from starlette.routing import Route
import uvicorn

from artifact_io import _DIRECTORY, _parts, _read_file
from comfy_generation import ComfyHTTP
from file_inspection import (
    MAX_BYTES, MAX_SAMPLES, MAX_TEXT_BYTES, PREVIEW_SIDE,
    check_png, inspection_result, pixel_samples, png_bytes,
)
from lifecycle_validation_fixture import provision_lifecycle_fixture
from project_config import load_project_config
from r02_validation_fixture import provision_r02_fixture
from r03_validation_fixture import provision_r03_fixture
from server import create_server
from validation_fixture import provision_fixture

DEFAULT_ROUTE_PREFIX = "/character-validation"
BOOTSTRAP_PATH = DEFAULT_ROUTE_PREFIX + "/mcp"
RUN_PATH = DEFAULT_ROUTE_PREFIX + "/runs/{run_id}/mcp"
ROUTE_PREFIX = re.compile(r"(?:/[A-Za-z0-9][A-Za-z0-9_-]*)+")
RUN_ID = re.compile(r"[0-9a-f]{48}")
MAX_RUNS = 32
FIRST_CALL = {"name": "get_context", "arguments": {}}
GENERATION_FLAGS = {
    "enable_qwen_reference": "Enable the Qwen reference workflow",
    "enable_native_inpaint": "Enable native Qwen masked and reference inpaint",
    "enable_text_to_image": "Enable FLUX.2 Klein text-to-image and variations",
    "enable_image_to_image": "Enable FLUX.2 Klein image-to-image",
    "enable_multi_reference_generate": "Enable FLUX.2 Klein two-reference generation",
    "enable_upscale_detail": "Enable Real-ESRGAN 4× enlargement",
    "enable_structure_control": "Enable Z-Image Turbo Union prepared-map control",
}


@contextmanager
def _storage_lock(storage):
    fd = os.open(storage / ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Run one validation worker per storage directory.") from exc
        yield
    finally:
        os.close(fd)


def _read_manifest(folder):
    fd = os.open(folder, _DIRECTORY)
    try:
        return json.loads(_read_file(fd, ["fixture.json"], MAX_TEXT_BYTES))
    finally:
        os.close(fd)


def _inspect_file(binding, path, samples):
    parts = _parts(path)
    suffix = "" if parts[-1].startswith("._") else Path(parts[-1]).suffix.lower()
    with binding.open() as fd:
        data = _read_file(fd, parts, MAX_TEXT_BYTES if suffix == ".json" else MAX_BYTES)
    result = {"path": path, "sha256": sha256(data).hexdigest(), "byte_count": len(data)}
    preview = None
    if suffix == ".json":
        result["json"] = json.loads(data)
    if suffix == ".png":
        with Image.open(BytesIO(data), formats=["PNG"]) as image:
            check_png(image)
            pixels = pixel_samples(image, samples)
            result["image"] = {
                "mode": image.mode, "width": image.width, "height": image.height,
                "pixel_sha256": sha256(image.tobytes()).hexdigest(), "samples": pixels,
            }
            reduced = max(image.size) > PREVIEW_SIDE
            if reduced or len(data) > MAX_TEXT_BYTES:
                preview_image = image.convert("RGBA")
                preview_image.thumbnail((PREVIEW_SIDE, PREVIEW_SIDE), Image.Resampling.LANCZOS)
                preview = png_bytes(preview_image)
                preview_size = preview_image.size
            else:
                preview, preview_size = data, image.size
            result["preview"] = {"width": preview_size[0], "height": preview_size[1], "reduced": reduced}
    elif samples:
        raise ValueError("Select a PNG to sample pixels.")
    return result, preview


def _register_fixture_tools(mcp, fixture, binding):
    @mcp.tool(structured_output=True)
    def get_fixture_manifest() -> dict[str, Any]:
        """Return the starting pins, fixture inputs and independent expected outcomes for this run."""
        return fixture

    @mcp.tool()
    def inspect_fixture_file(
        root: Literal["job", "project"], path: str, pixels: list[tuple[int, int]] | None = None,
    ) -> CallToolResult:
        """Read a safe root-relative file with SHA-256, JSON or PNG pixel evidence and a native PNG preview."""
        samples = pixels or []
        if len(samples) > MAX_SAMPLES:
            raise ToolError(f"Supply at most {MAX_SAMPLES} pixel coordinates.")
        try:
            result, png = _inspect_file(
                binding.job_root if root == "job" else binding.project_root, path, samples,
            )
        except (OSError, UnicodeError, UnidentifiedImageError, Image.DecompressionBombError, RecursionError) as exc:
            raise ToolError("Select a readable regular file in this run with valid JSON or PNG bytes.") from exc
        except ValueError as exc:
            raise ToolError(str(exc)) from exc

        return inspection_result({**result, "root": root}, png)


def _origin(public_origin):
    parsed = urlsplit(public_origin)
    if (
        parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username is not None
        or parsed.path not in {"", "/"} or parsed.query or parsed.fragment
        or any(char.isspace() or ord(char) < 32 or char in "\\?#" for char in public_origin)
        or parsed.port == 0
        or (parsed.scheme == "http" and parsed.hostname != "127.0.0.1")
    ):
        raise ValueError("Choose an HTTPS origin or an HTTP loopback origin at 127.0.0.1.")
    # Accessing port also rejects malformed or out-of-range values.
    authority = parsed.hostname if parsed.port is None else parsed.netloc
    return public_origin.rstrip("/"), authority


def create_validation_app(
    storage_root, *, public_origin="http://127.0.0.1:8876", max_runs=16,
    server_version="unversioned", comfy_url=None, enable_qwen_reference=False,
    route_prefix=DEFAULT_ROUTE_PREFIX, fixture_mode="default",
    enable_native_inpaint=False, enable_text_to_image=False, enable_image_to_image=False,
    enable_multi_reference_generate=False, enable_upscale_detail=False, upscale_model_path=None,
    enable_structure_control=False,
):
    """Serve a bootstrap and at most max_runs persistent, independently bound MCP endpoints."""
    if not ROUTE_PREFIX.fullmatch(route_prefix):
        raise ValueError("Choose a slash-prefixed route with alphanumeric, hyphen or underscore segments.")
    if fixture_mode not in {"default", "r02", "r03", "lifecycle"}:
        raise ValueError("Choose fixture mode default, r02, r03, or lifecycle.")
    bootstrap_path = route_prefix + "/mcp"
    run_path = route_prefix + "/runs/{run_id}/mcp"
    if not 1 <= max_runs <= MAX_RUNS:
        raise ValueError(f"Choose max_runs between 1 and {MAX_RUNS}.")
    if fixture_mode == "lifecycle" and comfy_url is not None:
        raise ValueError("Lifecycle fixtures are self-contained and do not use ComfyUI.")
    if enable_qwen_reference and comfy_url is None:
        raise ValueError("Enabling Qwen requires a configured ComfyUI URL.")
    generation_options = {
        "enable_qwen_reference": enable_qwen_reference,
        "enable_native_inpaint": enable_native_inpaint,
        "enable_text_to_image": enable_text_to_image,
        "enable_image_to_image": enable_image_to_image,
        "enable_multi_reference_generate": enable_multi_reference_generate,
        "enable_upscale_detail": enable_upscale_detail,
        "enable_structure_control": enable_structure_control,
    }
    for name, enabled in generation_options.items():
        if enabled and comfy_url is None:
            raise ValueError(f"--{name.replace('_', '-')} requires --comfy-url")
    if upscale_model_path is not None and not enable_upscale_detail:
        raise ValueError("--upscale-model-path requires --enable-upscale-detail")
    if comfy_url is not None:
        ComfyHTTP(comfy_url)
    origin, authority = _origin(public_origin)
    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[authority, "127.0.0.1:*"],
        allowed_origins=[origin],
    )
    storage = Path(os.path.abspath(storage_root))
    if storage != storage.resolve():
        raise ValueError("Choose a validation storage directory without symbolic links.")

    def transport(mcp, path):
        return mcp.streamable_http_app(
            streamable_http_path=path, json_response=True, max_sessions=16,
            session_idle_timeout=300, transport_security=security,
        )

    def build_run(run_id):
        folder = storage / run_id
        job, config = folder / "job", folder / "project.json"
        binding = load_project_config(config, job)
        fixture = _read_manifest(folder)
        if binding.project_root.path != folder / "project" or fixture["run_id"] != run_id:
            raise ValueError("Restore the run's original fixture and directory binding.")
        if fixture.get("fixture_mode", "default") != fixture_mode:
            raise ValueError("Choose storage dedicated to the configured fixture mode.")
        mcp = create_server(
            job, project_config=config, comfy_url=comfy_url, upscale_model_path=upscale_model_path,
            server_version=server_version, environment="validation", lifecycle_project_root=fixture_mode != "lifecycle",
            validation_url=origin + bootstrap_path, r02_validation=fixture_mode == "r02",
            r03_validation=fixture_mode == "r03", lifecycle_validation=fixture_mode == "lifecycle",
            **generation_options,
        )
        _register_fixture_tools(mcp, fixture, binding)
        return transport(mcp, run_path.format(run_id=run_id))

    bootstrap = MCPServer("Character MCP validation bootstrap")
    apps = {}
    persisted_ids = set()
    provisioning_lock = anyio.Lock()
    workers = None

    @bootstrap.tool(structured_output=True)
    def get_context() -> dict[str, Any]:
        """Discover how to open a disposable Character MCP validation run."""
        return {
            "environment": "validation", "server_version": server_version,
            "bootstrap_endpoint": origin + bootstrap_path,
            "first_call": {"name": "open_validation_run", "arguments": {}},
        }

    @bootstrap.tool(structured_output=True)
    async def open_validation_run() -> dict[str, Any]:
        """Create an independent synthetic run and return its MCP endpoint and first call."""
        async with provisioning_lock:
            if len(persisted_ids) >= max_runs:
                raise ToolError("Validation storage has reached its run limit. Ask the operator for new storage.")
            run_id = token_hex(24)
            while run_id in persisted_ids:
                run_id = token_hex(24)

            def provision():
                final = storage / run_id
                with TemporaryDirectory(prefix=".staging-", dir=storage) as temporary:
                    staging = Path(temporary)
                    if fixture_mode == "r02":
                        provision_r02_fixture(staging, final, run_id)
                    elif fixture_mode == "r03":
                        provision_r03_fixture(staging, final, run_id)
                    elif fixture_mode == "lifecycle":
                        provision_lifecycle_fixture(staging, final, run_id)
                    else:
                        provision_fixture(
                            staging, final, run_id, include_external_overview=True,
                            include_structure_control=enable_structure_control,
                        )
                    staging.rename(final)

            # A disconnected client must not leave the in-memory and persisted inventories out of sync.
            with anyio.CancelScope(shield=True):
                try:
                    await anyio.to_thread.run_sync(provision)
                    persisted_ids.add(run_id)
                    app = build_run(run_id)
                    await workers.start(serve_run, app)
                    apps[run_id] = app
                except (OSError, ValueError) as exc:
                    raise ToolError("Ask the operator to check validation storage and configuration.") from exc
        first_call = (
            {"name": "get_context", "arguments": {"detail": "compact"}}
            if fixture_mode == "lifecycle" else FIRST_CALL
        )
        return {"run_id": run_id, "endpoint": origin + run_path.format(run_id=run_id), "first_call": first_call}

    boot_app = transport(bootstrap, bootstrap_path)

    async def serve_run(app, *, task_status):
        async with app.router.lifespan_context(app):
            task_status.started()
            await anyio.sleep_forever()

    @asynccontextmanager
    async def lifespan(_app):
        nonlocal workers
        storage.mkdir(mode=0o700, parents=True, exist_ok=True)
        with _storage_lock(storage):
            persisted_ids.clear()
            for item in storage.iterdir():
                if RUN_ID.fullmatch(item.name):
                    if item.is_symlink() or not item.is_dir():
                        raise ValueError("Restore the validation storage directory and its run entries.")
                    persisted_ids.add(item.name)
                    if len(persisted_ids) > max_runs:
                        raise ValueError("Increase max_runs or choose another validation storage directory.")
            async with boot_app.router.lifespan_context(boot_app), anyio.create_task_group() as workers:
                try:
                    for run_id in persisted_ids:
                        app = build_run(run_id)
                        await workers.start(serve_run, app)
                        apps[run_id] = app
                    yield
                finally:
                    workers.cancel_scope.cancel()
                    apps.clear()

    class Dispatch:
        async def __call__(self, scope, receive, send):
            run_id = scope["path_params"].get("run_id")
            app = boot_app if run_id is None else apps.get(run_id)
            if app is None:
                await Response(status_code=404)(scope, receive, send)
            else:
                await app(scope, receive, send)

    methods = ["GET", "POST", "DELETE"]
    return Starlette(
        routes=[Route(bootstrap_path, Dispatch(), methods=methods), Route(run_path, Dispatch(), methods=methods)],
        lifespan=lifespan,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--storage-root", required=True, type=Path)
    parser.add_argument("--port", type=int, default=8876)
    parser.add_argument("--public-origin", help="Origin published in validation endpoint URLs")
    parser.add_argument("--route-prefix", default=DEFAULT_ROUTE_PREFIX, help="Path prefix for bootstrap and run URLs")
    parser.add_argument(
        "--fixture-mode", choices=["default", "r02", "r03", "lifecycle"], default="default",
        help="Synthetic dataset to provision in this instance's dedicated storage",
    )
    parser.add_argument("--max-runs", type=int, default=16)
    parser.add_argument("--server-version", default="unversioned")
    parser.add_argument("--comfy-url")
    for name, help_text in GENERATION_FLAGS.items():
        parser.add_argument(f"--{name.replace('_', '-')}", action="store_true", help=f"{help_text} (requires --comfy-url)")
    parser.add_argument("--upscale-model-path", type=Path, help="Exact approved Real-ESRGAN file served by ComfyUI")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    try:
        app = create_validation_app(
            args.storage_root, public_origin=args.public_origin or f"http://127.0.0.1:{args.port}",
            max_runs=args.max_runs, server_version=args.server_version,
            comfy_url=args.comfy_url, upscale_model_path=args.upscale_model_path,
            route_prefix=args.route_prefix, fixture_mode=args.fixture_mode,
            **{name: getattr(args, name) for name in GENERATION_FLAGS},
        )
    except ValueError as exc:
        parser.error(str(exc))
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    main()
