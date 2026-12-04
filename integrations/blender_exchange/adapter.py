"""Scoped Blender artifact exchange, independent of the scene bridge."""

import base64
from dataclasses import dataclass
import json
from pathlib import Path
import re
import socket
from struct import unpack_from
from typing import Literal
from uuid import UUID

from exchange_transport import canonical, digest, read_packet, seal_packet

SCHEMA = "mcp-artifact-transfer/v1"
LIMIT = 64 * 1024 * 1024
CHUNK = 128 * 1024
SHA = re.compile(r"[0-9a-f]{64}")
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
FRAME = re.compile(r"frame-([0-9]{4})\.png")
if __package__:
    from .workspace_sources import list_sources, make_catalog_packet, source_catalog
else:
    from workspace_sources import list_sources, make_catalog_packet, source_catalog


Action = Literal["discover", "list_sources", "inspect_source", "plan", "commit", "status", "import"]
Source = Literal["broker", "workspace", "catalog"]


def require_pin(value):
    if not isinstance(value, str) or not SHA.fullmatch(value):
        raise ValueError("Supply the exact lowercase SHA-256.")
    return value


def require_uuid(value):
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise ValueError("Supply a canonical lowercase transfer UUID.")
    return value


def local_broker(path, request):
    """Use only the broker's existing bounded Unix status/result protocol."""
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(5)
        conn.connect(str(path))
        conn.sendall(canonical(request) + b"\n")
        with conn.makefile("rb") as stream:
            line = stream.readline(384 * 1024 + 1)
    if len(line) > 384 * 1024 or not line.endswith(b"\n"):
        raise ValueError("Render broker response is incomplete or oversized.")
    reply = json.loads(line)
    if not isinstance(reply, dict) or reply.get("error") is not None:
        raise ValueError("Render broker rejected the requested job or artifact pin.")
    return reply


def scoped_directory(value):
    path = Path(value)
    if not path.is_absolute() or path != path.resolve(strict=True) or not path.is_dir():
        raise ValueError("Exchange directories must be existing absolute paths without symlinks.")
    return path


@dataclass(frozen=True)
class Config:
    workspace_id: str
    character_project_id: str
    character_job_id: str
    source_build: str
    workspace_exports: Path
    workspace_inbox: Path
    blender_outbox: Path
    character_outbox: Path
    broker_socket: Path | None
    render_jobs: dict[str, str]
    allow_import: bool

    @property
    def destination(self):
        return {"service": "character", "project_id": self.character_project_id,
                "job_id": self.character_job_id}

    @classmethod
    def load(cls, path):
        with Path(path).open('rb') as stream:
            raw = stream.read(64 * 1024 + 1)
        if len(raw) > 64 * 1024:
            raise ValueError("Exchange configuration exceeds 64 KiB.")
        data = json.loads(raw)
        for key in ("workspace_id", "character_project_id", "character_job_id", "source_build"):
            if not isinstance(data[key], str) or not IDENTIFIER.fullmatch(data[key]):
                raise ValueError(f"Invalid exchange configuration field {key}.")
        roots = [scoped_directory(data[key]) for key in (
            "workspace_exports", "workspace_inbox", "blender_outbox", "character_outbox"
        )]
        for index, root in enumerate(roots):
            if any(other == root or other in root.parents or root in other.parents
                   for other in roots[:index]):
                raise ValueError("Workspace and peer mailbox directories must be disjoint.")
        jobs = data.get("render_jobs", {})
        if not isinstance(jobs, dict):
            raise ValueError("Configure render_jobs as a mapping of exact job UUIDs to input pins.")
        for job, pin in jobs.items():
            require_uuid(job)
            require_pin(pin)
        broker = data.get("broker_socket")
        if broker is not None:
            broker = Path(broker)
            if (not broker.is_absolute() or broker != broker.resolve() or broker.is_symlink()
                    or (broker.exists() and not broker.is_socket())):
                raise ValueError("Configure a local absolute render broker socket without symlinks.")
        if jobs and broker is None:
            raise ValueError("A local broker socket is required for configured render jobs.")
        allow_import = data.get("allow_import", False)
        if type(allow_import) is not bool:
            raise ValueError("allow_import must be a Boolean.")
        return cls(data["workspace_id"], data["character_project_id"], data["character_job_id"],
                   data["source_build"], *roots, broker, jobs, allow_import)


class Exchange:
    def __init__(self, config, broker=local_broker):
        self.config = config
        self.broker = broker

    def discover(self):
        config = self.config
        sources = ["workspace", "catalog"]
        if config.render_jobs:
            sources.append("broker")
        return {"schema": SCHEMA, "workspace_id": config.workspace_id,
                "destination": config.destination, "sources": sources,
                "source_build": config.source_build, "render_jobs": sorted(config.render_jobs),
                "allow_import": config.allow_import, "max_packet_bytes": LIMIT,
                "guide_uri": "blender://exchange/guide"}

    def broker_packet(self, transfer_id, job_id, frames, metadata):
        config = self.config
        if not job_id or job_id not in config.render_jobs:
            raise ValueError("Render job is outside the configured exchange grant.")
        status = self.broker(config.broker_socket, {"action": "status", "job_id": job_id})
        if status.get("job_id") != job_id or status.get("state") != "succeeded":
            raise ValueError("Use a completed, successful render job.")
        plan = status["plan"]
        if plan["input_sha256"] != config.render_jobs[job_id]:
            raise ValueError("Render input does not match the configured grant.")
        inventory = {item["name"]: item for item in status["artifacts"]}
        names = list(inventory) if frames is None else frames
        if not names or len(set(names)) != len(names) or any(
            name not in inventory or not FRAME.fullmatch(name) for name in names
        ):
            raise ValueError("Choose distinct completed frame basenames in the desired order.")
        items = [inventory[name] for name in names]
        if any(type(item["bytes"]) is not int or item["bytes"] <= 0 for item in items):
            raise ValueError("Invalid completed render artifact size.")
        if sum(item["bytes"] for item in items) >= LIMIT:
            raise ValueError("Select fewer frames and submit separate linked packets within 64 MiB.")
        manifest = {
            "schema": SCHEMA, "transfer_id": transfer_id, "source_service": "blender",
            "source_build": config.source_build, "source_workspace": config.workspace_id,
            "destination": config.destination, "artifacts": [],
            "metadata": {
                "render_job_id": job_id, "render_plan": plan, "render_evidence": status["evidence"],
                "view_order": names, "framing": {"width": plan["width"], "height": plan["height"]},
            },
        }
        if metadata is not None:
            manifest["metadata"]["handoff"] = metadata
        for item in items:
            name = item["name"]
            manifest["artifacts"].append({
                "name": name, "sha256": require_pin(item["sha256"]), "size_bytes": item["bytes"],
                "role": "beauty", "metadata": {
                    "frame": int(FRAME.fullmatch(name)[1]), "mime_type": "image/png",
                    "width": plan["width"], "height": plan["height"],
                },
            })
        manifest_size = len(canonical(manifest))
        if manifest_size > 1024 * 1024 or manifest_size + sum(item["bytes"] for item in items) > LIMIT:
            raise ValueError("The manifest and files exceed the exchange packet limit.")
        return manifest

    def broker_file(self, job_id, item):
        size = item["size_bytes"]
        checksum = item["sha256"]
        name = item["name"]
        data = bytearray()
        while len(data) < size:
            offset = len(data)
            reply = self.broker(self.config.broker_socket, {
                "action": "result", "job_id": job_id, "artifact": name, "sha256": checksum,
                "offset": offset,
            })
            if (reply.get("artifact"), reply.get("sha256"), reply.get("offset"),
                    reply.get("total_bytes")) != (name, checksum, offset, size):
                raise ValueError("Render broker chunk does not match the planned artifact.")
            chunk = base64.b64decode(reply["base64"], validate=True)
            end = offset + len(chunk)
            expected_next = end if end < size else None
            if len(chunk) != min(CHUNK, size - offset) or reply["next_offset"] != expected_next:
                raise ValueError("Render broker chunk has an invalid length or continuation.")
            data.extend(chunk)
        raw = bytes(data)
        dimensions = item["metadata"]["width"], item["metadata"]["height"]
        if (digest(raw) != checksum or len(raw) < 33 or not raw.startswith(b"\x89PNG\r\n\x1a\n")
                or raw[12:16] != b"IHDR" or unpack_from(">II", raw, 16) != dimensions):
            raise ValueError("Completed render bytes disagree with the planned PNG pin or dimensions.")
        return raw

    def check_export(self, manifest):
        config = self.config
        if (manifest["source_service"] != "blender" or manifest["source_workspace"] != config.workspace_id
                or manifest["destination"] != config.destination):
            raise ValueError("Packet is outside the configured Blender export scope.")

    def workspace_packet(self, transfer_id, source_pin):
        manifest, files = read_packet(self.config.workspace_exports, transfer_id, require_pin(source_pin))
        self.check_export(manifest)
        return manifest, files

    def receipt(self, state, manifest, checksum):
        return {"state": state, "transfer_id": manifest["transfer_id"], "manifest_sha256": checksum,
                "manifest": manifest}

    def export(self, action, transfer_id, manifest_sha256, source, broker_job_id, frames, metadata,
               source_pin, workspace_source_id=None, artifact_names=None):
        if action in ("commit", "status"):
            require_pin(manifest_sha256)
            try:
                manifest, _ = read_packet(self.config.blender_outbox, transfer_id, manifest_sha256)
            except FileNotFoundError:
                if action == "status":
                    return {"state": "not_committed", "transfer_id": transfer_id,
                            "manifest_sha256": manifest_sha256}
            else:
                self.check_export(manifest)
                return self.receipt("committed", manifest, manifest_sha256)
        if source == "catalog" and broker_job_id is None and frames is None and metadata is None:
            manifest, files = make_catalog_packet(
                self.config, transfer_id, workspace_source_id, require_pin(source_pin), artifact_names,
            )
        elif (source == "workspace" and broker_job_id is None and frames is None and metadata is None
              and workspace_source_id is None and artifact_names is None):
            manifest, files = self.workspace_packet(transfer_id, source_pin)
        elif source == "broker" and source_pin is None and workspace_source_id is None and artifact_names is None:
            manifest = self.broker_packet(transfer_id, broker_job_id, frames, metadata)
            files = None
        else:
            raise ValueError("Use a pinned workspace packet or a granted broker job with optional ordered frames.")
        checksum = digest(canonical(manifest))
        if action == "plan":
            if manifest_sha256 is not None:
                raise ValueError("Omit manifest_sha256 when planning an export.")
            return self.receipt("planned", manifest, checksum)
        if checksum != manifest_sha256:
            raise ValueError("Export no longer matches the planned manifest pin. Replan before committing.")
        if files is None:
            files = {item["name"]: self.broker_file(broker_job_id, item) for item in manifest["artifacts"]}
        seal_packet(self.config.blender_outbox, manifest, files)
        del files
        verified, _ = read_packet(self.config.blender_outbox, transfer_id, checksum)
        return self.receipt("committed", verified, checksum)

    def import_packet(self, transfer_id, checksum):
        config = self.config
        if not config.allow_import:
            raise ValueError("Reverse exchange is disabled for this workspace.")
        require_pin(checksum)
        try:
            manifest, files = read_packet(config.workspace_inbox, transfer_id, checksum)
        except FileNotFoundError:
            manifest, files = read_packet(config.character_outbox, transfer_id, checksum)
        if (manifest["source_service"] != "character" or manifest["source_workspace"] != f"{config.character_project_id}/{config.character_job_id}"
                or manifest["metadata"].get("project_id") != config.character_project_id
                or manifest["metadata"].get("job_id") != config.character_job_id
                or manifest["destination"] != {"service": "blender", "workspace_id": config.workspace_id}):
            raise ValueError("Packet is outside the configured reverse import scope.")
        seal_packet(config.workspace_inbox, manifest, files)
        del files
        verified, _ = read_packet(config.workspace_inbox, transfer_id, checksum)
        receipt = self.receipt("imported", verified, checksum)
        receipt["workspace_refs"] = [
            {"path": f"{transfer_id}/files/{item['name']}", "sha256": item["sha256"]}
            for item in verified["artifacts"]
        ]
        return receipt


def register(mcp, config):
    """Register the overlay only for an explicitly configured Blender workspace."""
    if config is None:
        return
    from mcp.types import CallToolResult, TextContent, ToolAnnotations

    def result(data):
        content = [TextContent(type="text", text=json.dumps(data, ensure_ascii=False))]
        # MCP 1 stores wire-format fields directly. MCP 2 provides snake-case aliases.
        if "structured_content" in CallToolResult.model_fields:
            return CallToolResult(content=content, structured_content=data)
        return CallToolResult(content=content, structuredContent=data)

    exchange = Exchange(config)

    @mcp.resource("blender://exchange/guide", mime_type="text/markdown")
    def exchange_guide() -> str:
        """Blender artifact exchange setup and exact tool examples."""
        return Path(__file__).with_name("README.md").read_text(encoding="utf-8")

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False,
                                         idempotent_hint=True, open_world_hint=False))
    def blender_artifact_exchange(
        action: Action,
        transfer_id: str | None = None,
        manifest_sha256: str | None = None,
        source: Source | None = None,
        broker_job_id: str | None = None,
        frames: list[str] | None = None,
        metadata: dict | None = None,
        source_manifest_sha256: str | None = None,
        workspace_source_id: str | None = None,
        artifact_names: list[str] | None = None,
        offset: int = 0,
        limit: int = 16,
    ) -> CallToolResult:
        """Discover the bound workspace or plan, commit, and check a pinned native artifact export.

        Plan with a new UUID and a granted broker job or a pinned workspace
        packet. Commit repeats the plan inputs and adds its manifest_sha256.
        Status reopens a committed export by UUID and manifest_sha256. Import
        copies a pinned Character packet to the bound workspace inbox.
        """
        try:
            export_args = (source, broker_job_id, frames, metadata, source_manifest_sha256,
                           workspace_source_id, artifact_names)
            if action == "list_sources":
                if any(value is not None for value in (transfer_id, manifest_sha256, *export_args)):
                    raise ValueError("List sources with optional pagination only.")
                return result(list_sources(config.workspace_exports, offset, limit))
            if action == "inspect_source":
                if any(value is not None for value in (transfer_id, manifest_sha256, *export_args[:5], artifact_names)):
                    raise ValueError("Inspect a source with workspace_source_id only.")
                catalog, pin = source_catalog(config.workspace_exports, workspace_source_id)
                return result({"workspace_source_id": workspace_source_id, "catalog_sha256": pin, **catalog})
            if action == "discover":
                if any(value is not None for value in (transfer_id, manifest_sha256, *export_args)):
                    raise ValueError("Discover takes no arguments beyond action.")
                return result(exchange.discover())
            require_uuid(transfer_id)
            if action in ("status", "import") and any(value is not None for value in export_args):
                raise ValueError("Status and import take only transfer_id and manifest_sha256.")
            if action == "import":
                return result(exchange.import_packet(transfer_id, manifest_sha256))
            return result(exchange.export(action, transfer_id, manifest_sha256, *export_args))
        except FileNotFoundError:
            raise ValueError("Pinned packet is unavailable in the configured source.") from None
        except OSError:
            raise ValueError("Exchange storage or broker is unavailable. Retry with the same pins.") from None
