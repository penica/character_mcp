"""Verify protected-preview recovery with disposable storage and a real MCP reconnect."""

from base64 import b64decode
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

import httpx2
from PIL import Image

from pixel_digest import decoded_pixel_sha256
import protected_edit
from project_config import ProtectedPreviewPolicy, load_project_config
from protected_receipts import REVIEW_FAMILY, Approval
from test_protected_receipts import ToolCapture
import test_streamable_http as http_fixture
from test_streamable_http import BOUND_TOOLS, ROOT_TOOLS, SERVER

PREVIEW = {
    "stage": "preview", "request_id": "request-01", "base_path": "base.png",
    "mask_path": "mask.png", "color": "#00AAFF", "preview_mode": "metadata",
}
RECOVER = {"stage": "recover_preview", "request_id": PREVIEW["request_id"], "preview_mode": "metadata"}


def fixture(root, *, max_response_bytes=16_384, max_image_blocks=1):
    job = root / "job"
    job.mkdir()
    project = root / "project"
    project.mkdir()
    config = root / "binding.json"
    config.write_text(json.dumps({
        "project_id": "sample", "job_id": "preview", "project_root": str(project),
        "candidate_dirs": [], "qc_dirs": [], "revision_roots": [],
        "protected_preview": {
            "max_response_bytes": max_response_bytes, "max_image_blocks": max_image_blocks,
        },
    }))
    Image.frombytes("RGB", (192, 192), Random(53).randbytes(192 * 192 * 3)).save(job / "base.png")
    mask = Image.new("L", (192, 192), 0)
    mask.putpixel((0, 0), 255)
    mask.save(job / "mask.png")
    return job, config


class RecoverablePreviewTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.job, self.config_path = fixture(self.root)
        self.config = load_project_config(self.config_path, self.job)
        self.tool = ToolCapture()
        protected_edit.register_protected_edit(self.tool, self.job, config=self.config)

    def test_retry_conflict_scope_and_explicit_approval(self):
        self.assertEqual(self.tool.call(**RECOVER).structured_content["recovery_status"], "missing")
        preview = self.tool.call(**PREVIEW).structured_content
        self.assertEqual(preview["recovery_status"], "completed")
        with patch("protected_edit.compose_edit", side_effect=AssertionError("recomposed")):
            identical = self.tool.call(**{**PREVIEW, "color": "#00aaff"}).structured_content
            self.assertEqual(identical, preview)
            self.assertEqual(self.tool.call(**PREVIEW, include_difference=True).structured_content[
                "recovery_status"
            ], "conflict")
            base = self.job / "base.png"
            raw = base.read_bytes()
            Image.new("RGB", (192, 192), "green").save(base)
            self.assertEqual(self.tool.call(**PREVIEW).structured_content["recovery_status"], "conflict")
            base.unlink()
            self.assertEqual(self.tool.call(**RECOVER).structured_content, preview)
            base.write_bytes(raw)

        fields = json.loads(self.config_path.read_text())
        self.config_path.write_text(json.dumps({**fields, "job_id": "other-job"}))
        other = ToolCapture()
        protected_edit.register_protected_edit(
            other, self.job, config=load_project_config(self.config_path, self.job),
        )
        self.assertEqual(other.call(**RECOVER).structured_content["recovery_status"], "missing")

        apply = {field: PREVIEW[field] for field in ("base_path", "mask_path", "color")}
        apply.update(stage="apply", confirmed=True, review_id=preview["review_id"])
        with self.assertRaises(protected_edit.ActionableToolError):
            self.tool.call(**apply)
        apply.update(apply_key=preview["apply_key"], review_receipt=preview["review_receipt"])
        with self.assertRaisesRegex(protected_edit.ActionableToolError, "explicit owner approval"):
            self.tool.call(**apply)
        approval = Approval(scope="reviewed_protected_edit", review_sha256=preview["review_receipt"]["sha256"],
                            evidence="Fixture owner approved the pinned review.")
        result = self.tool.call(**apply, owner_approval=approval).structured_content
        self.assertEqual(result["output_pixel_sha256"], preview["proposed_pixel_sha256"])
        self.assertEqual(result["changed_pixels_outside"], 0)

    def test_delivery_budgets_and_exact_pins(self):
        metadata = self.tool.call(**PREVIEW, review_boxes=[(0, 0, 4, 4)])
        self.assertEqual(len(metadata.content), 1)
        self.assertTrue(all(item["content_index"] is None for item in metadata.structured_content["artifacts"]))
        selected = self.tool.call(**{**RECOVER, "preview_mode": "selected"},
                                  preview_roles=["original", "detail-1-proposed", "detail-1-original"])
        details = selected.structured_content
        self.assertEqual(details["delivery"]["omitted_images"], 2)
        self.assertEqual(len(selected.content), 2)
        image = next(item for item in details["artifacts"] if item["content_index"] == 1)
        self.assertEqual(image["role"], "detail-1-proposed")
        self.assertEqual(sha256(b64decode(selected.content[1].data)).hexdigest(), image["sha256"])
        self.assertLessEqual(len(selected.model_dump_json(by_alias=True, exclude_none=True).encode()), 16_384)

        encoded_budget = 128 * 1024
        encoded = ToolCapture()
        protected_edit.register_protected_edit(encoded, self.job, config=replace(
            self.config, protected_preview=ProtectedPreviewPolicy(max_response_bytes=encoded_budget),
        ))
        original = next(item for item in details["artifacts"] if item["role"] == "original")
        raw_size = (self.job / original["path"]).stat().st_size
        self.assertLess(raw_size + len(metadata.model_dump_json().encode()), encoded_budget)
        self.assertGreater(4 * ((raw_size + 2) // 3), encoded_budget)
        omitted = encoded.call(**{**RECOVER, "preview_mode": "selected"}, preview_roles=["original"])
        self.assertEqual(len(omitted.content), 1)
        self.assertEqual(omitted.structured_content["delivery"]["omitted_images"], 1)

        low = ToolCapture()
        protected_edit.register_protected_edit(low, self.job, config=replace(
            self.config, protected_preview=ProtectedPreviewPolicy(max_response_bytes=4096, max_image_blocks=1),
        ))
        compact = low.call(**RECOVER)
        compact_body = compact.structured_content
        self.assertTrue(compact_body["delivery"]["compact"])
        self.assertLessEqual(len(compact.model_dump_json(by_alias=True, exclude_none=True).encode()), 4096)
        receipt = json.loads((self.job / compact_body["inspect_receipt"]["arguments"]["path"]).read_bytes())
        for artifact in receipt["preview_artifacts"].values():
            self.assertEqual(artifact["inspect"]["arguments"]["expected_sha256"], artifact["sha256"])
        damaged = self.job / image["path"]
        damaged.write_bytes(b"bad")
        with self.assertRaisesRegex(protected_edit.ActionableToolError, "SHA-256"):
            self.tool.call(**RECOVER)

    def test_locking_pending_and_retry_before_seal(self):
        compose = protected_edit.compose_edit
        entered, release = Event(), Event()

        def wait_then_fail(*args, **kwargs):
            if not entered.is_set():
                entered.set()
                if not release.wait(5):
                    raise AssertionError("Fixture lock was not released")
                raise OSError("interrupted before seal")
            return compose(*args, **kwargs)

        with patch("protected_edit.compose_edit", side_effect=wait_then_fail), ThreadPoolExecutor() as pool:
            writer = pool.submit(self.tool.call, **PREVIEW)
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(self.tool.call(**PREVIEW).structured_content["recovery_status"], "pending")
                self.assertEqual(self.tool.call(**RECOVER).structured_content["recovery_status"], "pending")
                other = self.tool.call(**{**PREVIEW, "request_id": "independent"})
                self.assertEqual(other.structured_content["recovery_status"], "completed")
            finally:
                release.set()
            with self.assertRaisesRegex(protected_edit.ActionableToolError, "retry the same preview"):
                writer.result(timeout=5)
        self.assertEqual(self.tool.call(**RECOVER).structured_content["recovery_status"], "pending")
        self.assertEqual(self.tool.call(**PREVIEW).structured_content["recovery_status"], "completed")
        packets = self.job / "artifact-packets" / REVIEW_FAMILY
        self.assertEqual(len(list(packets.iterdir())), 2)


class RecoverablePreviewHTTPTest(unittest.IsolatedAsyncioTestCase):
    # Reuse the repository's subprocess/client fixture without inheriting its test methods.
    server_url = http_fixture.StreamableHTTPTest.server_url
    wait_for_listener = http_fixture.StreamableHTTPTest.wait_for_listener
    session = http_fixture.StreamableHTTPTest.session

    async def test_disconnect_after_seal_then_inspect_on_fresh_session(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            job, config = fixture(root, max_response_bytes=128 * 1024)
            size = (192, 192)

            def pin(name, image):
                image.save(job / name)
                return {"path": name, "sha256": sha256((job / name).read_bytes()).hexdigest()}

            incoming = Image.new("L", size)
            incoming.putpixel((0, 0), 255)
            blend = pin("blend.png", incoming)
            incoming.putpixel((1, 0), 255)
            donor_feature = pin("incoming.png", incoming)
            roi = pin("roi.png", Image.new("L", size, 255))
            donor = pin("donor.png", Image.new("RGBA", size, (200, 100, 50, 128)))
            opacity = pin("opacity.png", Image.new("L", size, 128))
            outgoing_sha = sha256((job / "mask.png").read_bytes()).hexdigest()
            preview = {key: value for key, value in PREVIEW.items() if key != "color"} | {
                "donor_path": donor["path"], "opacity_path": opacity["path"],
                "source_feature_path": "mask.png", "donor_feature_path": donor_feature["path"],
                "coverage_inspection": {
                    "roi": roi, "outgoing_sha256": outgoing_sha, "incoming_sha256": donor_feature["sha256"],
                    "strands": {"samples": [[0, 0], [1, 0]], "deliberate_blend": blend},
                },
            }
            interrupt = root / "disconnect.py"
            interrupt.write_text(f"""
import os
import runpy
import sys
sys.path.insert(0, {str(SERVER.parent)!r})
import artifact_io
rename = artifact_io._rename_new

def disconnect(parent, staging, destination):
    rename(parent, staging, destination)
    if os.path.exists(f"/proc/self/fd/{{parent}}/{{destination}}/review.json"):
        os._exit(79)

artifact_io._rename_new = disconnect
runpy.run_path({str(SERVER)!r}, run_name="__main__")
""")
            args = ("--edit-root", str(job), "--project-config", str(config))
            async with self.server_url(*args, entrypoint=interrupt) as url, httpx2.AsyncClient(timeout=5) as client:
                headers = {"Accept": "application/json, text/event-stream"}
                initialized = await client.post(url, headers=headers, json={
                    "jsonrpc": "2.0", "id": 1, "method": "initialize",
                    "params": {"protocolVersion": "2025-11-25", "capabilities": {},
                               "clientInfo": {"name": "disconnect-fixture", "version": "1"}},
                })
                initialized.raise_for_status()
                headers["Mcp-Session-Id"] = initialized.headers["Mcp-Session-Id"]
                headers["MCP-Protocol-Version"] = "2025-11-25"
                response = await client.post(url, headers=headers, json={
                    "jsonrpc": "2.0", "method": "notifications/initialized",
                })
                self.assertEqual(response.status_code, 202)
                with self.assertRaises(httpx2.TransportError):
                    await client.post(url, headers=headers, json={
                        "jsonrpc": "2.0", "id": 2, "method": "tools/call",
                        "params": {"name": "protected_edit", "arguments": preview},
                    })

            async with self.session(*args) as session:
                self.assertEqual({tool.name for tool in (await session.list_tools()).tools}, ROOT_TOOLS | BOUND_TOOLS)
                recovered = await session.call_tool("protected_edit", RECOVER)
                self.assertFalse(recovered.is_error, recovered.content)
                body = recovered.structured_content
                self.assertEqual(body["recovery_status"], "completed")
                independent = body["feature_coverage"]["independent"]
                self.assertEqual(independent["inputs"]["deliberate_blend"], blend)
                permitted, clipped = independent["strands"]["samples"]
                self.assertEqual(permitted["weight"], {"numerator": 16384, "denominator": 65025})
                self.assertEqual(permitted["repeated_attenuation"], [["applied_alpha", "opacity"]])
                self.assertEqual(clipped["weight"], {"numerator": 0, "denominator": 65025})
                for call in [body["inspect_receipt"], *(item["inspect"] for item in body["artifacts"])]:
                    inspection = await session.call_tool(call["tool"], call["arguments"])
                    self.assertFalse(inspection.is_error, inspection.content)
                    self.assertEqual(inspection.structured_content["sha256"], call["arguments"]["expected_sha256"])
                role = "coverage-incoming_permission_additions-mask"
                crop = next(item for item in body["artifacts"] if item["role"] == role)
                self.assertEqual(crop["box"], [1, 0, 2, 1])
                selected = await session.call_tool("protected_edit", RECOVER | {
                    "preview_mode": "selected", "preview_roles": [role],
                })
                self.assertFalse(selected.is_error, selected.content)
                self.assertEqual(selected.structured_content["review_receipt"], body["review_receipt"])
                self.assertEqual(sha256(b64decode(selected.content[1].data)).hexdigest(), crop["sha256"])
                with Image.open(job / crop["path"]) as saved:
                    self.assertEqual(saved.getpixel((0, 0)), 255)
                    self.assertEqual(decoded_pixel_sha256(saved), crop["pixel_sha256"])
                retry = await session.call_tool("protected_edit", preview)
                self.assertEqual(retry.structured_content, body)
                apply = {key: value for key, value in preview.items() if key not in {"request_id", "preview_mode"}}
                applied = await session.call_tool("protected_edit", apply | {
                    "stage": "apply", "confirmed": True, "review_id": body["review_id"],
                    "review_receipt": body["review_receipt"], "apply_key": body["apply_key"],
                    "owner_approval": {"scope": "reviewed_protected_edit", "evidence": "Synthetic owner attestation",
                                       "review_sha256": body["review_receipt"]["sha256"]},
                })
                self.assertFalse(applied.is_error, applied.content)
                self.assertEqual(applied.structured_content["status"], "verified")
                self.assertEqual(applied.structured_content["counts"]["changed_pixels_outside"], 0)
                Image.new("L", size).save(job / blend["path"])
                conflict = await session.call_tool("protected_edit", preview)
                self.assertEqual(conflict.structured_content["recovery_status"], "conflict")
                recovered_again = await session.call_tool("protected_edit", RECOVER)
                self.assertEqual(recovered_again.structured_content, body)
                self.assertEqual(len(list((job / "artifact-packets" / REVIEW_FAMILY).iterdir())), 1)
