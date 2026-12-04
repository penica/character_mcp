"""Operator-scoped Blender exchange for a Character project job."""

import json
from contextlib import ExitStack
from io import BytesIO
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal

from PIL import Image
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field

from artifact_io import _directory, _parts, _read_file, plan_sha256, publish_packet, read_pinned
from exchange_transport import MAX_MANIFEST_BYTES, MAX_PACKET_BYTES, SCHEMA, canonical, digest, read_packet, seal_packet
from png_snapshot import decode_png
from project_config import _bind_directory, _control_path, _load_fields, validate_asset_id
from protected_edit import ActionableToolError
from publication_identity import APPROVED_REGISTRY_STATES, registry_member, registry_rows, require_asset_id
from skill_catalog import read_packaged_file
from structural_exchange import SCHEMA_URI, exchange_schema_bytes, structural_exchange

FAMILY = "blender_import"
TRANSPORT_SCHEMA_URI = "character://schemas/artifact_transfer/v1"
UUID_PATTERN = r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$"
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
TransferId = Annotated[str, Field(pattern=UUID_PATTERN)]


class TransferFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: str
    job_id: str
    blender_workspace: str = Field(min_length=1, max_length=256)
    blender_outbox: str
    character_outbox: str
    receipt_root: str
    approved_assets: dict[str, str] = Field(default_factory=dict)
    development_job_inputs: dict[str, Sha256] = Field(default_factory=dict)
    development_project_inputs: dict[str, Sha256] = Field(default_factory=dict)


class ViewTransfer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transfer_id: TransferId
    manifest_sha256: Sha256
    view_id: str = Field(min_length=1, max_length=128)


class OutboundArtifact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(description="Portable logical filename used at the Blender destination.")
    role: str = Field(min_length=1, description="Role carried in the transfer manifest.")
    root: Literal["job", "project"]
    path: str = Field(min_length=1, description="Exact relative source path under the selected root.")
    sha256: Sha256
    asset_id: str | None = Field(default=None, description="Exact registry asset ID for an approved project input.")


def _import_key(binding, transfer_id):
    return plan_sha256([binding.project_id, binding.job_id, binding.blender_workspace, transfer_id])


def _dest(binding):
    return {"service": "character", "project_id": binding.project_id, "job_id": binding.job_id}


def _verify_source(binding, manifest, transfer_id):
    if (manifest["transfer_id"] != transfer_id or manifest["source_service"] != "blender"
            or manifest["source_workspace"] != binding.blender_workspace or manifest["destination"] != _dest(binding)):
        raise ValueError("Use a Blender transfer from the configured workspace to this exact project and job.")


def _receipt(binding, manifest, manifest_sha256):
    transfer_id = manifest["transfer_id"]
    packet = f"artifact-packets/{FAMILY}/{_import_key(binding, transfer_id)}"
    return {
        "status": "verified",
        "transfer_id": transfer_id,
        "manifest_sha256": manifest_sha256,
        "receipt": {"path": f"{packet}/manifest.json", "sha256": manifest_sha256},
        "source_service": manifest["source_service"],
        "source_build": manifest["source_build"],
        "source_workspace": manifest["source_workspace"],
        "destination": manifest["destination"],
        "metadata": manifest["metadata"],
        "artifacts": [
            {**artifact, "ref": {"path": f"{packet}/files/{artifact['name']}", "sha256": artifact["sha256"]}}
            for artifact in manifest["artifacts"]
        ],
    }



def _verify_payloads(manifest, files):
    """Check supported encodings and native dimensions without changing artifact bytes."""
    remaining_pixels = 64 * 1024 * 1024
    structure = [artifact for artifact in manifest["artifacts"] if artifact["role"] == "structural_manifest"]
    if len(structure) > 8:
        raise ValueError("Split transfers with more than eight structural manifests into smaller packets.")
    for artifact in manifest["artifacts"]:
        name = artifact["name"]
        data = files[name]
        suffix = Path(name).suffix
        role = artifact["role"]
        if suffix == ".png":
            with decode_png(data) as (image, header):
                if image.width * image.height > 4_194_304:
                    raise ValueError(f"{name}: canvas exceeds 4,194,304 pixels.")
                remaining_pixels -= image.width * image.height
                if remaining_pixels < 0:
                    raise ValueError("Split transfers that exceed 64 Mi decoded PNG pixels into smaller packets.")
                expected = artifact["metadata"].get("canvas")
                if expected is not None and expected != {"width": image.width, "height": image.height}:
                    raise ValueError(f"{name}: decoded dimensions disagree with the manifest.")
                if role in {"beauty", "clay", "studio", "reference", "transparent"} and (
                    header["color_type"] not in {2, 6} or header["bit_depth"] not in {8, 16}
                ):
                    raise ValueError(f"{name}: use an RGB or RGBA PNG with 8 or 16 bits per sample.")
            with Image.open(BytesIO(data), formats=["PNG"]) as encoded:
                encoded.verify()
        elif suffix == ".json" and len(data) <= MAX_MANIFEST_BYTES:
            from structural_exchange import _json_object

            _json_object(data)
        elif suffix in {".f32le", ".f64le", ".u32le", ".raw"} and role in {
            "float_depth", "relative_depth", "camera_normals", "world_normals",
            "object_segmentation", "material_segmentation", "alpha",
        }:
            if not structure:
                raise ValueError(f"{name}: include the pinned structural manifest for raw arrays.")
        else:
            raise ValueError(f"{name}: unsupported format or role. Use compatible PNG, JSON, or structural arrays.")

    def read_packet_member(name, sha256, limit):
        data = files.get(name)
        if data is None or len(data) > limit or digest(data) != sha256:
            raise ValueError("Each structural member must match a name and pin in the same transfer within its limit.")
        return data

    for artifact in structure:
        pin = {"path": artifact["name"], "sha256": artifact["sha256"]}
        structural_exchange(None, pin, read_manifest=read_packet_member, read_member=read_packet_member)


def _validate_transfer_asset_id(identity, asset_id, path, *, source_digest=None):
    try:
        validate_asset_id(asset_id)
    except ValueError:
        if identity is None or not asset_id.startswith(identity.prefix):
            raise
        # At startup only the ID is available. Export binds it to the pinned source.
        digest = asset_id[len(identity.prefix):] if source_digest is None else source_digest
        require_asset_id(identity, asset_id, digest, path)


def _registry_authority(job, project_fd, policy, source, registries):
    registry = policy.approved_assets.get(source.asset_id)
    if source.root != "project" or registry is None:
        raise ValueError("Use an explicitly granted registry asset ID with a project source.")
    _validate_transfer_asset_id(job.publication_asset_id_policy, source.asset_id, source.path,
                                source_digest=source.sha256)
    if registry not in registries:
        registries[registry] = _read_registry(project_fd, registry)
    rows, registry_pin = registries[registry]
    row = registry_member(rows, registry, source.asset_id, source.path, source.sha256)
    if (row is None or row["relative_path"] != source.path
            or row.get("approval_status") not in APPROVED_REGISTRY_STATES
            or "superseded_by" not in row or row["superseded_by"] is not None
            or not row.get("approved_scope") or not row.get("approval_evidence")):
        raise ValueError("Use the exact active approved registry member path and pin with recorded approval scope.")
    return {
        "kind": "registry_approval", "project_id": job.project_id,
        "registry": {"path": registry, "sha256": registry_pin}, "row": row,
    }


def _read_registry(project_fd, path):
    raw = _read_file(project_fd, _parts(path), MAX_MANIFEST_BYTES)
    try:
        return registry_rows(raw), sha256(raw).hexdigest()
    except (ValueError, RecursionError) as exc:
        raise ValueError("Restore a valid JSON registry snapshot for the approved source.") from exc


def _load_policy(job, config_path):
    path = _control_path(config_path)
    _, config_ancestors = _bind_directory(path.parent)
    roots = (job.project_root, job.job_root)
    if any(root.identity in config_ancestors for root in roots):
        raise ValueError("Keep the exchange configuration outside the project and job roots.")
    policy = _load_fields(path, TransferFields)
    if (policy.project_id, policy.job_id) != (job.project_id, job.job_id):
        raise ValueError("Configure exchange for the exact bound project and job IDs.")

    mailboxes = []
    ancestors = []
    for value in (policy.blender_outbox, policy.character_outbox, policy.receipt_root):
        if not Path(value).is_absolute():
            raise ValueError("Configure absolute mailbox and receipt directories.")
        mailbox, lineage = _bind_directory(_control_path(value))
        if (mailbox.identity in config_ancestors or any(
                root.identity in lineage or root.path.is_relative_to(mailbox.path) for root in roots)):
            raise ValueError("Keep mailboxes and receipt storage outside the configuration, project and job roots.")
        mailboxes.append(mailbox)
        ancestors.append(lineage)
    if any(mailbox.identity in lineage for index, mailbox in enumerate(mailboxes)
           for other, lineage in enumerate(ancestors) if index != other):
        raise ValueError("Configure disjoint mailboxes and receipt storage.")

    for asset_id, registry in policy.approved_assets.items():
        _validate_transfer_asset_id(job.publication_asset_id_policy, asset_id, registry)
        if registry not in job.registry_paths or not registry.endswith(".json"):
            raise ValueError("Use an exact JSON registry_paths entry for each approved asset grant.")
    for grants in (policy.development_job_inputs, policy.development_project_inputs):
        for file in grants:
            _parts(file)
    return policy, *mailboxes


def register_blender_transfer(mcp, job, config_path, build):
    policy, inbox, outbox, authority = _load_policy(job, config_path)

    def verify_ids(project_id, job_id):
        if (project_id, job_id) != (job.project_id, job.job_id):
            raise ValueError("Supply the exact project_id and job_id reported by get_context.")

    @mcp.resource(SCHEMA_URI, mime_type="application/schema+json")
    def transferred_structural_schema() -> str:
        """Read the v1 structural exchange manifest schema for transferred renders."""
        return exchange_schema_bytes().decode("utf-8")

    @mcp.resource(TRANSPORT_SCHEMA_URI, mime_type="application/schema+json")
    def artifact_transfer_schema() -> str:
        """Read the v1 transport manifest fields and mailbox packet format."""
        return read_packaged_file(Path(__file__).resolve().parent, "docs/schemas/artifact_transfer.v1.schema.json").decode("utf-8")

    def read_authorized(authority_fd, key, transfer_id, manifest_sha256):
        path = f"artifact-packets/{FAMILY}/{key}/manifest.json"
        raw = read_pinned(authority_fd, path, manifest_sha256, MAX_MANIFEST_BYTES)
        manifest = json.loads(raw)
        _verify_source(policy, manifest, transfer_id)
        return raw, _receipt(policy, manifest, manifest_sha256)

    def outcome(message, result):
        return CallToolResult(content=[TextContent(type="text", text=message)], structured_content=result)

    annotations = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True,
                                  open_world_hint=False)

    @mcp.tool(annotations=annotations)
    def import_blender_transfer(
        project_id: str, job_id: str, transfer_id: TransferId, manifest_sha256: Sha256,
        execution: Literal["plan", "commit", "status"] = "plan",
        expected_plan_sha256: Sha256 | None = None,
    ) -> CallToolResult:
        """Plan, commit, or recover an exact pinned Blender transfer into this bound project job.

        Supply the transfer ID and manifest hash from Blender. Plan first, then commit with
        expected_plan_sha256. Status reopens existing receipts. Commit returns ordered artifacts
        with job-relative refs and a pinned receipt for structural staging. Identical
        retries verify the sealed job copy, including after the peer removes its copy.
        """
        try:
            verify_ids(project_id, job_id)
            with job.job_root.open() as fd, authority.open() as authority_fd:
                key = _import_key(policy, transfer_id)
                already = _imported(authority_fd, key)
                if execution == "status" and not already:
                    return outcome("No committed transfer at the requested ID.", {"status": "not_committed"})
                if already:
                    raw, receipt = read_authorized(authority_fd, key, transfer_id, manifest_sha256)
                    read_pinned(fd, receipt["receipt"]["path"], manifest_sha256, MAX_MANIFEST_BYTES)
                    files = _read_imported(fd, receipt)
                else:
                    with inbox.open() as inbox_fd:
                        manifest, payloads = read_packet(inbox_fd, transfer_id, manifest_sha256)
                    _verify_source(policy, manifest, transfer_id)
                    _verify_payloads(manifest, payloads)
                    raw = canonical(manifest)
                    files = {f"files/{name}": data for name, data in payloads.items()}
                    receipt = _receipt(policy, manifest, manifest_sha256)
                plan = plan_sha256(receipt)
                if execution == "plan":
                    return outcome("Review this exact job import plan.", {**receipt, "status": "planned",
                                                                         "plan_sha256": plan})
                if execution == "status":
                    return outcome("Verified committed import.", receipt)
                if expected_plan_sha256 != plan:
                    raise ValueError("Plan the import and supply its exact expected_plan_sha256.")
                publish_packet(fd, FAMILY, key, {"manifest.json": raw, **files},
                               verify_published=True, durable=True)
                publish_packet(authority_fd, FAMILY, key, {"manifest.json": raw},
                               verify_published=True, durable=True)
            return outcome(f"Verified {len(receipt['artifacts'])} imported artifacts.", receipt)
        except (ValueError, OSError, SyntaxError) as exc:
            raise ActionableToolError(str(exc)) from exc

    @mcp.tool(annotations=annotations)
    def stage_transferred_structure(
        project_id: str, job_id: str, transfer_id: TransferId, manifest_sha256: Sha256,
        structural_manifest: str, operation: Literal["validate", "stage"] = "validate",
        expected_plan_sha256: Sha256 | None = None,
    ) -> CallToolResult:
        """Validate or stage a structural manifest from a verified Blender import receipt.

        Select a manifest by its exact logical name in the imported packet. Validate
        first, then stage with the returned plan hash. Returns job-relative source and
        conditioning refs for the staged inputs.
        """
        try:
            verify_ids(project_id, job_id)
            with job.job_root.open() as fd, authority.open() as authority_fd:
                key = _import_key(policy, transfer_id)
                if not _imported(authority_fd, key):
                    raise ValueError("Import the pinned Blender transfer before staging its structural manifest.")
                _, receipt = read_authorized(authority_fd, key, transfer_id, manifest_sha256)
                receipt_ref = receipt["receipt"]
                read_pinned(fd, receipt_ref["path"], receipt_ref["sha256"], MAX_MANIFEST_BYTES)
                artifacts = {artifact["name"]: artifact for artifact in receipt["artifacts"]}
                selected = artifacts.get(structural_manifest)
                if selected is None or selected["role"] != "structural_manifest":
                    raise ValueError("Select an imported artifact with role structural_manifest.")

                def read_member(name, sha256, limit):
                    artifact = artifacts.get(name)
                    if artifact is None or artifact["sha256"] != sha256:
                        raise ValueError("Each structural member must match a name and pin in the same transfer.")
                    return read_pinned(fd, artifact["ref"]["path"], sha256, limit)

                result = structural_exchange(fd, selected["ref"], operation, expected_plan_sha256,
                                             read_member=read_member)
            result["transfer_receipt"] = receipt["receipt"]
            if result["status"] == "verified":
                packet = result["packet_path"]
                for member in result["members"].values():
                    member["source_ref"] = _job_ref(packet, member["source"])
                    if "conditioning" in member:
                        member["conditioning_ref"] = _job_ref(packet, member["conditioning"]["artifact"])
            return outcome(f"Structural exchange {result['status']}.", result)
        except (ValueError, OSError) as exc:
            raise ActionableToolError(str(exc)) from exc

    @mcp.tool(annotations=annotations)
    def link_blender_transfers(
        project_id: str, job_id: str, group_id: TransferId,
        expected_views: Annotated[list[str], Field(min_length=1, max_length=64)],
        views: Annotated[list[ViewTransfer], Field(min_length=1, max_length=64)],
        allow_partial: bool = False,
    ) -> CallToolResult:
        """Seal an ordered parent receipt for verified per-view Blender transfers.

        Use the catalog view IDs and exact pins returned by import_blender_transfer.
        A partial receipt requires allow_partial=true and records every missing view.
        """
        try:
            verify_ids(project_id, job_id)
            identifiers = [view.view_id for view in views]
            if (len(set(expected_views)) != len(expected_views)
                    or len({view.transfer_id for view in views}) != len(views)
                    or len(set(identifiers)) != len(identifiers)
                    or identifiers != [view for view in expected_views if view in identifiers]):
                raise ValueError("List distinct expected views and distinct verified transfers in that order.")
            missing = [view for view in expected_views if view not in identifiers]
            if missing and not allow_partial:
                raise ValueError("Missing requested views. Complete the set or explicitly allow a partial receipt.")
            rows = []
            cameras = set()
            with job.job_root.open() as fd, authority.open() as authority_fd:
                for view in views:
                    key = _import_key(policy, view.transfer_id)
                    _, receipt = read_authorized(authority_fd, key, view.transfer_id, view.manifest_sha256)
                    read_pinned(fd, receipt["receipt"]["path"], view.manifest_sha256, MAX_MANIFEST_BYTES)
                    _read_imported(fd, receipt)
                    metadata = receipt["metadata"]
                    camera = metadata.get("camera_id")
                    framing = metadata.get("framing")
                    if (metadata.get("view_id") != view.view_id or not isinstance(camera, str) or not camera
                            or not isinstance(framing, str) or not framing or (camera, framing) in cameras):
                        raise ValueError("Use authentic view, camera and framing identities from distinct packets.")
                    cameras.add((camera, framing))
                    rows.append({**view.model_dump(), "receipt": receipt["receipt"], "view_metadata": metadata})
                parent = {
                    "schema": "mcp-artifact-transfer-group/v1", "group_id": group_id,
                    "destination": _dest(policy), "expected_views": expected_views,
                    "missing_views": missing, "partial": bool(missing), "views": rows,
                }
                encoded = canonical(parent)
                if len(encoded) > MAX_MANIFEST_BYTES:
                    raise ValueError("Use smaller group metadata within the manifest limit.")
                target = publish_packet(fd, "blender_transfer_group", _import_key(policy, group_id),
                                        {"manifest.json": encoded}, verify_published=True, durable=True)
            return outcome("Verified ordered transfer group.", {
                **parent, "receipt": {"path": f"{target}/manifest.json", "sha256": digest(encoded)},
            })
        except (ValueError, OSError) as exc:
            raise ActionableToolError(str(exc)) from exc

    @mcp.tool(annotations=annotations)
    def export_character_transfer(
        project_id: str, job_id: str, transfer_id: TransferId,
        artifacts: Annotated[list[OutboundArtifact], Field(min_length=1, max_length=128)],
        execution: Literal["plan", "write"] = "plan",
        expected_manifest_sha256: Sha256 | None = None,
    ) -> CallToolResult:
        """Seal exact Character files for the configured Blender workspace.

        Provide an ordered list of job/project-relative paths and exact SHA-256 pins.
        For approved project files, supply the operator-granted registry asset ID.
        Development exports require an exact operator path and hash grant. Plan first,
        then write with expected_manifest_sha256. Reuse
        the same UUID and inputs to verify an identical outbound transfer.
        """
        try:
            verify_ids(project_id, job_id)
            files = {}
            rows = []
            remaining = MAX_PACKET_BYTES
            registries = {}
            with ExitStack() as stack:
                fds = {"project": stack.enter_context(job.project_root.open()),
                       "job": stack.enter_context(job.job_root.open())}
                for source in artifacts:
                    if source.name in files:
                        raise ValueError("Use distinct transfer artifact names.")
                    if source.asset_id is not None:
                        authority = _registry_authority(job, fds["project"], policy, source, registries)
                    else:
                        grants = (policy.development_job_inputs if source.root == "job"
                                  else policy.development_project_inputs)
                        if grants.get(source.path) != source.sha256:
                            raise ValueError("Use an explicit development source path and hash grant.")
                        authority = {"kind": "development", "approval_status": "UNAPPROVED"}
                    data = read_pinned(fds[source.root], source.path, source.sha256, remaining)
                    files[source.name] = data
                    remaining -= len(data)
                    rows.append({
                        "name": source.name, "role": source.role, "size_bytes": len(data), "sha256": source.sha256,
                        "metadata": {"source": {"root": source.root, "path": source.path}, "authority": authority},
                    })
                for path, (_, pin) in registries.items():
                    read_pinned(fds["project"], path, pin, MAX_MANIFEST_BYTES)
                manifest = {
                    "schema": SCHEMA, "transfer_id": transfer_id,
                    "source_service": "character", "source_build": build, "source_workspace": f"{job.project_id}/{job.job_id}",
                    "destination": {"service": "blender", "workspace_id": policy.blender_workspace},
                    "artifacts": rows, "metadata": {"project_id": job.project_id, "job_id": job.job_id},
                }
                _verify_payloads(manifest, files)
                pin = digest(canonical(manifest))
                if execution == "plan":
                    if len(canonical(manifest)) + sum(map(len, files.values())) > MAX_PACKET_BYTES:
                        raise ValueError("Manifest and references exceed 64 MiB. Select smaller groups.")
                    return outcome("Review this exact Blender reference export.", {
                        "status": "planned", "transfer_id": transfer_id, "manifest_sha256": pin, "manifest": manifest,
                    })
                if expected_manifest_sha256 != pin:
                    raise ValueError("Plan the reverse export and supply its exact expected_manifest_sha256.")
                outbox_fd = stack.enter_context(outbox.open())
                receipt = seal_packet(outbox_fd, manifest, files)
            return outcome("Verified outbound Character transfer.", receipt)
        except (ValueError, OSError, SyntaxError) as exc:
            raise ActionableToolError(str(exc)) from exc


def _imported(fd, key):
    try:
        with _directory(fd, ["artifact-packets", FAMILY, key]):
            return True
    except FileNotFoundError:
        return False


def _read_imported(fd, receipt):
    files = {}
    remaining = MAX_PACKET_BYTES
    for artifact in receipt["artifacts"]:
        ref = artifact["ref"]
        raw = read_pinned(fd, ref["path"], ref["sha256"], remaining)
        if len(raw) != artifact["size_bytes"]:
            raise ValueError("An imported artifact differs from its recorded byte count.")
        files[f"files/{artifact['name']}"] = raw
        remaining -= len(raw)
    return files


def _job_ref(packet, pin):
    return {"path": f"{packet}/{pin['path']}", "sha256": pin["sha256"]}
