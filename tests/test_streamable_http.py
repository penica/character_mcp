"""Exercise the server's command-line entry point with a real MCP client."""

import asyncio
from base64 import b64decode
from contextlib import asynccontextmanager
import fcntl
from hashlib import sha256
from io import BytesIO
from importlib.util import find_spec
import json
import os
from pathlib import Path
import re
import socket
from struct import pack, unpack_from
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch
from uuid import uuid4
from zlib import crc32

import httpx2
from jsonschema import Draft202012Validator
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from PIL import Image, ImageCms, PngImagePlugin


import prepare_candidates as candidates
from artifact_io import plan_sha256
from prepare_donor import write_packet
from project_owner_decision import DecisionRef, require_publication_decision
from skill_catalog import SKILL_FILES, SKILL_NAME, SKILL_URI
from validation_fixture import provision_fixture
from test_regional_generation import regional_fixture_backend, seed_public_fixture

SERVER = Path(__file__).resolve().parents[1] / "server.py"
HAS_SKILLS = find_spec("mcp.server.skills") is not None
DISCOVERY_TOOLS = {"get_context", "get_tool_guide"}
ROOT_TOOLS = DISCOVERY_TOOLS | {
    "protected_edit", "align_reference", "review_images", "build_edit_mask", "analyze_image_region", "select_native_feature",
    "artifact_source_packet", "artifact_stage_packet", "artifact_verify_replay", "canvas_geometry",
    "prepare_candidates", "prepare_approval_set", "publish_approved_set", "prepare_donor", "normalize_image_color",
}


BOUND_TOOLS = {
    "inspect_file", "stage_project_inputs", "export_job_results", "discover_artifacts", "record_edit",
    "resume_protected_workflow",
}


OWNER_TOOLS = {
    "discover_project_reviews", "plan_publication_intent", "record_project_owner_decision", "get_project_owner_decision",
}


class CommandLineTest(unittest.TestCase):
    @unittest.skipIf(HAS_SKILLS, "SDK supports Skills")
    def test_skills_flag_requires_compatible_sdk(self):
        result = subprocess.run(
            [sys.executable, str(SERVER), "--serve-skills"],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("installed MCP SDK lacks mcp.server.skills", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_donor_packet_write_fault_cleans_up_and_can_retry(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            base = Image.new("RGB", (4, 3), (10, 20, 30))
            artifacts = {"proposed": base}
            with patch("prepare_donor.save_pair", side_effect=OSError("interrupted comparison write")):
                with self.assertRaises(OSError):
                    write_packet(root, artifacts, base, base, {}, None)
            self.assertEqual(list(root.iterdir()), [])
            result = write_packet(root, artifacts, base, base, {}, None)
            evidence = result.structured_content["evidence"]
            self.assertEqual(sha256((root / evidence["path"]).read_bytes()).hexdigest(),
                             evidence["sha256"])

    def test_invalid_configuration(self):
        with TemporaryDirectory() as directory:
            qwen_error = "--enable-qwen-reference requires --edit-root and --comfy-url"
            for arguments, expected in (
                (["--enable-qwen-reference"], qwen_error),
                (["--enable-qwen-reference", "--comfy-url", "http://127.0.0.1:1"], qwen_error),
                (["--enable-qwen-reference", "--edit-root", directory], qwen_error),
                (["--comfy-url", "http://127.0.0.1:1"], "--comfy-url requires --edit-root"),
                (["--edit-root", str(Path(directory) / "missing")], "--edit-root must be"),
                (["--edit-root", directory, "--comfy-url", "http://example.com:1"], "--comfy-url:"),
                (["--edit-root", directory, "--comfy-url", "http://[::1"], "--comfy-url:"),
                (["--port", "65536"], "--port must be"),
            ):
                with self.subTest(arguments=arguments):
                    result = subprocess.run(
                        [sys.executable, str(SERVER), *arguments],
                        capture_output=True, text=True, timeout=10,
                    )
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn(expected, result.stderr)
                    self.assertNotIn("Traceback", result.stderr)


class StreamableHTTPTest(unittest.IsolatedAsyncioTestCase):
    @asynccontextmanager
    async def server_url(self, *args, entrypoint=SERVER):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]

        command = [sys.executable, str(entrypoint), "--port", str(port), *args]
        with subprocess.Popen(command) as process:
            try:
                await self.wait_for_listener(process, port)
                yield f"http://127.0.0.1:{port}/mcp"
            finally:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()

    @asynccontextmanager
    async def session(self, *args, entrypoint=SERVER):
        async with self.server_url(*args, entrypoint=entrypoint) as url:
            async with asyncio.timeout(10):
                async with streamable_http_client(url) as (read, write):
                    async with ClientSession(read, write) as session:
                        info = await session.initialize()
                        self.assertEqual(info.server_info.name, "Character MCP")
                        self.assertIn("call get_context first", info.instructions)
                        yield session

    async def test_opt_in_geometry_review_tools_and_guides(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "synthetic.png"
            image = Image.new("RGBA", (16, 16))
            image.putpixel((3, 5), (255, 0, 0, 255))
            image.save(path)
            pin = {"path": path.name, "sha256": sha256(path.read_bytes()).hexdigest()}
            views = [{"label": label, "reference": pin, "candidate": pin} for label in ("left", "front")]
            async with self.session("--edit-root", directory, "--enable-geometry-review") as session:
                tools = {tool.name: tool for tool in (await session.list_tools()).tools}
                names = {"compare_native_views", "build_review_card"}
                self.assertEqual(set(tools), ROOT_TOOLS | names)
                context = (await session.call_tool("get_context", {"detail": "full"})).structured_content
                self.assertTrue(context["capabilities"]["review_card"]["available"])
                self.assertEqual(context["capabilities"]["native_view_comparison"]["limits"]["views"], 8)
                for name in names:
                    self.assertEqual(context["path_bases"][name], "job_root")
                    Draft202012Validator.check_schema(tools[name].input_schema)
                    guide = context["guide_calls"][name]
                    reply = await session.call_tool(guide["name"], guide["arguments"])
                    self.assertFalse(reply.is_error, reply)
                    self.assertIn(name, reply.structured_content["markdown"])
                comparison = await session.call_tool(
                    "compare_native_views", {"views": views, "overlays": True, "save_maps": True},
                )
                self.assertFalse(comparison.is_error, comparison)
                report = comparison.structured_content
                self.assertEqual([view["inputs"]["label"] for view in report["views"]], ["left", "front"])
                self.assertEqual(report["views"][0]["boundary"]["hd95_px"], 0)
                self.assertIn("02-candidate-contour.png", report["artifacts"])
                card = await session.call_tool("build_review_card", {"views": views})
                self.assertFalse(card.is_error, card)
                artifact = card.structured_content["artifacts"]["card.png"]
                self.assertEqual(sha256((root / artifact["path"]).read_bytes()).hexdigest(), artifact["sha256"])
                views[0]["candidate"] = {**pin, "sha256": "0" * 64}
                invalid = await session.call_tool("build_review_card", {"views": views})
                self.assertTrue(invalid.is_error)
                self.assertEqual(invalid.structured_content["code"], "review_card_blocked")

    async def test_regional_generation_public_round_trip(self):
        with TemporaryDirectory() as directory, regional_fixture_backend() as backend:
            job = Path(directory)
            prepare = seed_public_fixture(job)
            args = ("--edit-root", directory, "--comfy-url", backend, "--enable-qwen-reference")
            async with self.session(*args) as session:
                async def call(name, arguments, error=None):
                    result = await session.call_tool(name, arguments)
                    if error:
                        self.assertTrue(result.is_error, result)
                        self.assertIn(error, result.content[0].text)
                    else:
                        self.assertFalse(result.is_error, result)
                    return result.structured_content

                inventory = {tool.name: tool for tool in (await session.list_tools()).tools}
                self.assertEqual(set(inventory), ROOT_TOOLS | {"comfy_generate", "regional_generation"})
                tool = inventory["regional_generation"]
                Draft202012Validator.check_schema(tool.input_schema)
                Draft202012Validator.check_schema(tool.output_schema)
                crop = tool.input_schema["$defs"]["PrepareRequest"]["properties"]["crop_box"]["anyOf"][0]
                self.assertEqual((crop["items"]["type"], crop["minItems"], crop["maxItems"]), ("integer", 4, 4))
                context = await call("get_context", {})
                guide = context["guide_calls"]["regional_generation"]
                self.assertEqual(guide, {
                    "name": "get_tool_guide", "arguments": {"tool_name": "regional_generation"},
                })
                self.assertEqual((await call(guide["name"], guide["arguments"]))["status"], "available")

                async def regional(request, error=None):
                    return await call("regional_generation", {"request": request}, error)

                prepared = await regional(prepare)
                self.assertEqual(prepared, await regional(prepare))
                Draft202012Validator(tool.output_schema).validate(prepared)
                self.assertEqual(prepared["transform"]["native_crop"], [0, 0, 25, 23])
                explicit = await regional({**prepare, "crop_box": [0, 0, 14, 12]})
                self.assertEqual(explicit["transform"]["native_crop"], [0, 0, 14, 12])
                self.assertEqual((await regional({**prepare, "context": 1}))["transform"]["native_crop"],
                                 [0, 0, 10, 8])
                await regional({**prepare, "context": 129}, "less than or equal to 128")
                await regional({**prepare, "crop_box": [1, 0, 14, 12]}, "all effective permission")
                await regional({**prepare, "crop_box": [0, 0, 14, 12], "context": 0}, "Choose crop_box or context")
                key = str(uuid4())
                submit = {**prepared["generation"], "action": "submit", "submission_key": key,
                          "prompt": "Make the synthetic patch green."}
                self.assertEqual((await call("comfy_generate", submit))["status"], "submitted")
                status = {"action": "status", "submission_key": key}
                completed = await call("comfy_generate", status)
                self.assertEqual(completed["status"], "completed")
                self.assertEqual(completed, await call("comfy_generate", status))
                restore = {"action": "restore", "plan_pin": prepared["plan"], "job_pin": completed["record_ref"]}
                await regional({**restore, "job_pin": {**restore["job_pin"], "sha256": "0" * 64}}, "SHA-256")
                await regional({**restore, "plan_pin": explicit["plan"]}, "staged regional inputs")
                record_raw = (job / completed["record_ref"]["path"]).read_bytes()
                self.assertEqual(completed["record_ref"]["sha256"], sha256(record_raw).hexdigest())
                (job / "copied-receipt.json").write_bytes(record_raw)
                await regional({**restore, "job_pin": {**restore["job_pin"], "path": "copied-receipt.json"}},
                               "record_ref from a completed")
                restored = await regional(restore)
                self.assertEqual(restored, await regional(restore))
                Draft202012Validator(tool.output_schema).validate(restored)
                preview = await call("protected_edit", {**restored["preview"], "include_proposed": True})
                self.assertEqual(preview["input_sha256"], {
                    "base": prepare["base"]["sha256"], "mask": prepare["permission"]["sha256"],
                    "exclusions": prepare["exclusions"]["sha256"], "donor": restored["donor"]["sha256"],
                })
                apply = {key: value for key, value in restored["preview"].items() if key != "save_review_receipt"}
                apply.update(stage="apply", confirmed=True, review_id=preview["review_id"],
                             apply_key=preview["apply_key"], review_receipt=preview["review_receipt"])
                await call("protected_edit", apply, "explicit owner approval")
                apply["owner_approval"] = {
                    "scope": "reviewed_protected_edit", "review_sha256": preview["review_receipt"]["sha256"],
                    "evidence": "Disposable synthetic fixture only.",
                }
                candidate = await call("protected_edit", apply)
                self.assertEqual(candidate, await call("protected_edit", apply))
                replay = await call("artifact_verify_replay", {
                    "task_id": "regional-public", "check_kind": "offline_fixture",
                    "recipe_id": "protected_composite_v1", "base_ref": prepare["base"],
                    "mask_ref": prepare["permission"], "exclusions_ref": prepare["exclusions"],
                    "patch_ref": restored["donor"], "donor_blend": "alpha",
                    "expected_ref": {"path": candidate["output_path"], "sha256": candidate["output_sha256"]},
                })
                self.assertEqual(replay["status"], "verified", replay)
                self.assertTrue(replay["metrics"]["file_match"])
                self.assertTrue(replay["metrics"]["pixel_match"])
                with Image.open(job / candidate["output_path"]) as image:
                    self.assertEqual(image.getpixel((1, 1)), (0, 255, 0, 120))
                    for point in [(0, 0), (3, 3), (30, 20)]:
                        self.assertEqual(image.getpixel(point), (25, 50, 75, 120))
                (job / completed["outputs"][0]["path"]).write_bytes(b"stale")
                await regional(restore, "exact SHA-256 for receipt outputs[0]")

    async def test_sealed_native_overview_reopens_over_project_mcp(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            job, project = root / "job", root / "project"
            job.mkdir()
            config = root / "project.json"
            config.write_text(json.dumps({
                "project_id": "native", "job_id": "review", "project_root": str(project),
                "revision_roots": ["body", "props"], "candidate_dirs": ["body/work", "props/work"],
                "qc_dirs": [], "allow_project_lifecycle": True,
            }))
            for release, ids, ordered, size in (
                ("body", [str(value) for value in range(0, 360, 45)],
                 ["90", "0", "45", "135", "180", "225", "270"], (1024, 1536)),
                ("props", ["left", "right", "base"], ["right", "left"], (7, 3)),
            ):
                candidates = project / release / "work"
                candidates.mkdir(parents=True)
                profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
                selection = []
                for index, key in enumerate(ids):
                    source = candidates / f"{key}.png"
                    with Image.new("RGBA", size, (index, 30, 20, 0)) as image:
                        image.putpixel((size[0] - 1, size[1] - 1), (255, index, 127, 255))
                        image.save(source, icc_profile=profile)
                    selection.append({
                        "member_id": key, "sha256": sha256(source.read_bytes()).hexdigest(),
                        "source_path": source.relative_to(project).as_posix(), "source_revision": "r01",
                        "published_filename": f"{key}_v.1.0.png",
                    })
                arguments = {
                    "project_id": "native", "release_root": release, "release_version": "v1.0",
                    "candidates_path": f"{release}/work", "expected_member_ids": ids,
                    "selection": selection, "native_overview_member_ids": ordered,
                    "overview": [{"member_id": ids[-1], "label": "Thumbnail"}],
                }
                tool = "prepare_approval_set"
                endpoint = ("--edit-root", str(job), "--project-config", str(config))
                async with self.session(*endpoint) as session:
                    tools = {item.name: item for item in (await session.list_tools()).tools}
                    self.assertEqual(set(tools), ROOT_TOOLS | BOUND_TOOLS | OWNER_TOOLS)
                    self.assertIn("native_overview_member_ids", tools[tool].input_schema["properties"])
                    plan = (await session.call_tool(tool, arguments)).structured_content
                    self.assertEqual(set(candidates.iterdir()), {project / row["source_path"] for row in selection})
                    write = await session.call_tool(tool, plan["write_arguments"])
                    self.assertFalse(write.is_error, write.content)
                    sealed = write.structured_content
                packet = project / sealed["packet_path"]
                manifest = sealed["manifest"]
                evidence = manifest["native_overview"]
                strip_path = packet / evidence["path"]
                self.assertEqual(len(manifest["members"]), len(ids))
                self.assertEqual([row["member_id"] for row in evidence["panels"]], ordered)
                self.assertEqual(manifest["overview"]["panels"], arguments["overview"])
                self.assertEqual(sha256(strip_path.read_bytes()).hexdigest(), evidence["sha256"])
                width, height = size
                with Image.open(strip_path) as strip:
                    self.assertEqual((strip.size, strip.mode), ((width * len(ordered), height), "RGBA"))
                    self.assertEqual(strip.info["icc_profile"], profile)
                    for index, panel in enumerate(evidence["panels"]):
                        box = (index * width, 0, (index + 1) * width, height)
                        self.assertEqual(panel["box"], list(box))
                        self.assertEqual(panel["changed_pixels"], 0)
                        source = packet / panel["review_copy_path"]
                        self.assertEqual(sha256(source.read_bytes()).hexdigest(), panel["source_sha256"])
                        with Image.open(source) as image, strip.crop(box) as crop:
                            self.assertEqual(crop.tobytes(), image.tobytes())

                for row in selection:
                    (project / row["source_path"]).unlink()
                async with self.session(*endpoint) as session:
                    retry = await session.call_tool(tool, plan["write_arguments"])
                    self.assertEqual(retry.structured_content, sealed)
                    inspect = await session.call_tool("inspect_file", {
                        "root": "project", "path": strip_path.relative_to(project).as_posix(),
                        "expected_sha256": evidence["sha256"], "mode": "hash",
                    })
                    self.assertFalse(inspect.is_error, inspect.content)
                    strip_path.write_bytes(b"tampered strip")
                    bad_retry = await session.call_tool(tool, plan["write_arguments"])
                    self.assertTrue(bad_retry.is_error, bad_retry.content)
                    self.assertIn("packet conflicts", bad_retry.content[0].text)

    async def test_full_image_region_analysis_against_independent_oracle(self):
        size = (1024, 1536)
        area = 1_572_864
        background = (11, 22, 33, 0)
        changed = (11, 22, 44, 0)
        close = (13, 22, 33, 0)
        # The main component crosses both 256-pixel seams. The diagonal point
        # touches its lower right corner and must form a separate component.
        main = {(x, y) for x in range(510, 514) for y in range(510, 514)}
        diagonal = {(514, 514)}
        strip = {(x, 900) for x in range(766, 771)}
        isolated = {(900, 12), (10, 13), (1023, 1535)}
        strong = main | diagonal | strip | isolated
        small = {(100, 100), (800, 1400)}
        excluded = {(768, 900)}
        masked_tile = (0, 0, 256, 256)

        def selected(point):
            x, y = point
            return point not in excluded and (x >= 256 or y >= 256)

        def bounds(points):
            if points:
                xs, ys = zip(*points)
                return [min(xs), min(ys), max(xs) + 1, max(ys) + 1]
            return None

        def component(points):
            return {"count": len(points), "bbox": bounds(points)}

        def native_digest(image):
            header = b"character-mcp-pixels-v1\0" + image.mode.encode("ascii") + b"\0"
            return sha256(header + pack(">II", *image.size) + image.tobytes()).hexdigest()

        with TemporaryDirectory() as directory:
            root = Path(directory)
            base = Image.new("RGBA", size, background)
            comparison = base.copy()
            mask = Image.new("L", size, 255)
            mask.paste(0, masked_tile)
            for point in excluded:
                mask.putpixel(point, 0)
            for point in strong:
                comparison.putpixel(point, changed)
            for point in small:
                comparison.putpixel(point, close)
            refs = {}
            images = {"source": base, "comparison": comparison, "mask": mask}
            for role, image in images.items():
                path = root / f"{role}.png"
                image.save(path)
                refs[role] = {"path": path.name, "sha256": sha256(path.read_bytes()).hexdigest()}

            for masked in (False, True):
                with self.subTest(masked=masked):
                    matches = {point for point in strong if not masked or selected(point)}
                    near = {point for point in small if not masked or selected(point)}
                    selected_count = area - (256 * 256 + len(excluded) if masked else 0)
                    args = {
                        "source": refs["source"], "comparison": refs["comparison"],
                        "tolerance": 2, "component_limit": 6 if masked else 4, "sample_limit": 5,
                        "diagnostic": masked, "save_report": masked,
                    }
                    if masked:
                        args["mask"] = refs["mask"]
                    async with self.session("--edit-root", directory) as session:
                        result = await session.call_tool("analyze_image_region", args)
                        self.assertFalse(result.is_error, result)
                        data = result.structured_content
                        if masked:
                            retry = await session.call_tool("analyze_image_region", args)
                            self.assertFalse(retry.is_error, retry)
                            self.assertEqual(retry.structured_content, data)
                    self.assertEqual(data["box"], [0, 0, *size])
                    self.assertEqual(data["covered_pixels"], area)
                    self.assertEqual(data["analyzed_pixels"], selected_count)
                    for role in images if masked else ("source", "comparison"):
                        self.assertEqual(data[role], {
                            **refs[role], "pixel_sha256": native_digest(images[role]),
                            "pixel_digest_version": "character-mcp-pixels-v1",
                            "mode": images[role].mode, "width": size[0], "height": size[1],
                        })
                    self.assertEqual(data["source_stats"]["dominant_colors"], [
                        {"value": list(background), "count": selected_count},
                    ])
                    self.assertEqual(data["comparison_stats"]["dominant_colors"], [
                        {"value": list(background), "count": selected_count - len(matches) - len(near)},
                        {"value": list(changed), "count": len(matches)},
                        {"value": list(close), "count": len(near)},
                    ])
                    self.assertEqual(data["comparison_stats"]["channels"], {
                        "R": {"min": 11, "max": 13, "mean": (11 * selected_count + 2 * len(near)) / selected_count},
                        "G": {"min": 22, "max": 22, "mean": 22},
                        "B": {"min": 33, "max": 44, "mean": (33 * selected_count + 11 * len(matches)) / selected_count},
                        "A": {"min": 0, "max": 0, "mean": 0},
                    })
                    self.assertEqual(data["source_stats"]["alpha"], {"min": 0, "max": 0, "mean": 0})
                    def samples(points):
                        ordered = sorted(points, key=lambda point: (point[1], point[0]))
                        return [
                            {"x": x, "y": y, "source": list(background),
                             "comparison": list(changed), "max_delta": 11}
                            for x, y in ordered[:5]
                        ]

                    self.assertEqual(data["difference"], {
                        "exact_mismatch_count": len(matches) + len(near),
                        "within_tolerance_count": selected_count - len(matches),
                        "mismatch_count": len(matches), "max_delta": 11, "bbox": bounds(matches),
                        "samples": samples(matches),
                    })
                    first_components = [{(900, 12)}]
                    if not masked:
                        first_components.append({(10, 13)})
                    first_components.extend([main, diagonal])
                    if masked:
                        first_components.extend([{(766, 900), (767, 900)}, {(769, 900), (770, 900)}])
                        first_components.append({(1023, 1535)})
                    self.assertEqual(data["components"], {
                        "connectivity": 4, "items": [component(points) for points in first_components],
                        "truncated": not masked,
                    })

                    coverage = Image.new("L", size)
                    self.assertGreater(len(data["tiles"]), 1)
                    origins = [(tile["box"][1], tile["box"][0]) for tile in data["tiles"]]
                    self.assertEqual(origins, sorted(origins))
                    for tile in data["tiles"]:
                        left, top, right, bottom = box = tile["box"]
                        self.assertTrue(0 <= left < right <= size[0] and 0 <= top < bottom <= size[1])
                        self.assertIsNone(coverage.crop(box).getbbox(), box)
                        coverage.paste(255, box)
                        covered = (right - left) * (bottom - top)
                        self.assertLessEqual(covered, 65_536)
                        self.assertEqual(tile["covered_pixels"], covered)
                        tile_count = mask.crop(box).histogram()[255] if masked else covered
                        self.assertEqual(tile["analyzed_pixels"], tile_count)

                        def inside(point):
                            x, y = point
                            return left <= x < right and top <= y < bottom

                        local_matches = set(filter(inside, matches))
                        local_near = set(filter(inside, near))
                        local_max = 11 if local_matches else 2 if local_near else 0 if tile_count else None
                        self.assertEqual(tile["difference"], {
                            "mismatch_count": len(local_matches),
                            "exact_mismatch_count": len(local_matches) + len(local_near),
                            "within_tolerance_count": tile_count - len(local_matches),
                            "max_delta": local_max,
                            "bbox": bounds(local_matches),
                            "samples": samples(local_matches),
                        })
                    self.assertEqual(coverage.histogram()[255], area)

                    if masked:
                        report_pin = data["report"]
                        raw_report = (root / report_pin["path"]).read_bytes()
                        self.assertEqual(sha256(raw_report).hexdigest(), report_pin["sha256"])
                        self.assertEqual(json.loads(raw_report), {key: value for key, value in data.items() if key != "report"})
                        diagnostic = data["diagnostic"]
                        raw_png = (root / diagnostic["path"]).read_bytes()
                        self.assertEqual(sha256(raw_png).hexdigest(), diagnostic["sha256"])
                        expected = Image.new("L", size)
                        for point in matches:
                            expected.putpixel(point, 255)
                        with Image.open(BytesIO(raw_png)) as actual:
                            self.assertEqual((actual.size, actual.mode), (size, "L"))
                            self.assertEqual(actual.tobytes(), expected.tobytes())
                        self.assertEqual(diagnostic["pixel_sha256"], native_digest(expected))
                    else:
                        self.assertNotIn("report", data)
                        self.assertNotIn("diagnostic", data)
                        self.assertFalse((root / "artifact-packets").exists())

    async def test_coordinate_schemas_publish_numeric_items_and_enforce_exact_sizes(self):
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            job = workspace / "job"
            project = workspace / "project"
            job.mkdir()
            project.mkdir()
            config = workspace / "binding.json"
            config.write_text(json.dumps({
                "project_id": "coordinates", "job_id": "coordinates", "project_root": str(project),
                "candidate_dirs": [], "qc_dirs": [], "revision_roots": [],
            }))
            Image.new("RGB", (4, 4), "navy").save(job / "base.png")
            Image.new("L", (4, 4), 255).save(job / "mask.png")
            source = {"path": "base.png", "sha256": sha256((job / "base.png").read_bytes()).hexdigest()}
            selection = {
                "source": source, "roi": [{"polygon": [[0.0, 0], [3, 0], [0, 3]]}], "exclusions": [],
                "selector": {"kind": "exact", "color": [0.0, 0, 128]},
                "refinements": [{
                    "operation": "intersect",
                    "selector": {"kind": "range", "minimum": [0, 0, 0], "maximum": [0, 0, 255]},
                }],
            }
            crop = [1, 1, 3, 3]
            record = {
                "project_id": "coordinates", "job_id": "coordinates", "record_id": "crop", "version": 1,
                "provenance": {
                    "phase": "drafted",
                    "placements": [{"source": {"root": "job", **source}, "crop": crop}],
                    "next_action": {"action": "verify-crop", "instruction": "Inspect the native crop."},
                },
            }

            cases = (
                ("inspect_file", {"root": "job", "path": "base.png", "crop": [1.0, 1, 3, 3]},
                 ("crop",), "integer"),
                ("inspect_file", {"root": "job", "path": "base.png", "pixels": [[1.0, 1]]},
                 ("pixels", 0), "integer"),
                ("build_edit_mask", {"source_path": "base.png",
                                     "editable": [{"polygon": [[0.0, 0], [3, 0], [0, 3]]}]},
                 ("editable", 0, "polygon", 0), "integer"),
                ("select_native_feature", selection, ("roi", 0, "polygon", 0), "integer"),
                ("record_edit", record, ("provenance", "placements", 0, "crop"), "integer"),
                ("protected_edit", {"stage": "preview", "base_path": "base.png", "mask_path": "mask.png",
                                    "color": "#ee8833", "review_boxes": [[1.0, 1, 3, 3]]},
                 ("review_boxes", 0), "integer"),
                ("review_images", {"base_path": "base.png", "result_path": "base.png",
                                   "crop_boxes": [[1.0, 1, 3, 3]]},
                 ("crop_boxes", 0), "integer"),
                ("align_reference", {"source_path": "base.png", "target_width": 6, "target_height": 6,
                                     "placement": {"crop_box": [1.0, 1, 5, 5]}},
                 ("placement", "crop_box"), "integer"),
                ("align_reference", {"source_path": "base.png", "target_width": 6, "target_height": 6,
                                     "landmarks": [{"source": [0.5, 0], "target": [1.5, 1]},
                                                   {"source": [1.5, 0], "target": [2.5, 1]}]},
                 ("landmarks", 0, "source"), "number"),
            )
            async with self.session("--edit-root", str(job), "--project-config", str(config)) as session:
                schemas = {tool.name: tool.input_schema for tool in (await session.list_tools()).tools}
                mask_defs = schemas["build_edit_mask"]["$defs"]
                select_defs = schemas["select_native_feature"]["$defs"]
                for name in ("Point", "PolygonPoints", "StrokePoints", "Geometry", "Polygon", "Stroke"):
                    self.assertEqual(mask_defs[name], select_defs[name])
                self.assertEqual(select_defs["Predicate"]["discriminator"]["propertyName"], "kind")
                self.assertEqual(select_defs["Compose"]["properties"]["selector"], {"$ref": "#/$defs/Predicate"})
                self.assertEqual(select_defs["ColorRange"]["properties"]["minimum"], {"$ref": "#/$defs/Color"})
                self.assertEqual(schemas["record_edit"]["$defs"]["Placement"]["properties"]["crop"]["anyOf"][0],
                                 {"$ref": "#/$defs/PlacementCrop"})
                for tool, arguments, path, item_type in cases:
                    with self.subTest(tool=tool, path=path):
                        schema = schemas[tool]
                        validator = Draft202012Validator(schema)
                        coordinate = arguments
                        for key in path:
                            coordinate = coordinate[key]
                        length = len(coordinate)

                        def has_coordinate_schema(node):
                            if isinstance(node, dict):
                                return (
                                    node.get("items") == {"type": item_type}
                                    and node.get("minItems") == node.get("maxItems") == length
                                    and "prefixItems" not in node
                                ) or any(has_coordinate_schema(value) for value in node.values())
                            if isinstance(node, list):
                                return any(has_coordinate_schema(value) for value in node)
                            return False

                        self.assertTrue(has_coordinate_schema(schema))
                        validator.validate(arguments)
                        valid = await session.call_tool(tool, arguments)
                        self.assertFalse(valid.is_error, valid)
                        self.assertTrue(valid.structured_content)
                        original = coordinate[:]
                        invalid_coordinates = [original[1:], [*original, 0]]
                        if item_type == "integer":
                            invalid_coordinates.extend(
                                [value, *original[1:]] for value in (0.25, "1", True)
                            )
                        for invalid in invalid_coordinates:
                            coordinate[:] = invalid
                            self.assertFalse(validator.is_valid(arguments))
                            self.assertTrue((await session.call_tool(tool, arguments)).is_error)
                        coordinate[:] = original

                self.assertEqual((await session.call_tool("record_edit", record)).structured_content["status"],
                                 "planned")
                crop[0] = 1.0
                Draft202012Validator(schemas["record_edit"]).validate(record)
                self.assertTrue((await session.call_tool("record_edit", record)).is_error)

    async def test_native_region_analysis_pins_mask_and_connected_components(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)

            def save(name, image):
                image.save(root / name)
                return {"path": name, "sha256": sha256((root / name).read_bytes()).hexdigest()}

            source = Image.new("RGBA", (8, 6), (10, 20, 30, 0))
            source.putpixel((3, 1), (10, 20, 30, 127))
            comparison = source.copy()
            comparison.putpixel((2, 1), (14, 20, 30, 0))
            comparison.putpixel((3, 1), (10, 20, 30, 130))
            comparison.putpixel((4, 2), (10, 20, 30, 20))
            comparison.putpixel((5, 3), (10, 20, 31, 0))
            comparison.putpixel((6, 4), (255, 255, 255, 255))
            mask = Image.new("L", source.size, 255)
            mask.putpixel((6, 4), 0)
            args = {
                "source": save("source.png", source), "comparison": save("aligned.png", comparison),
                "mask": save("mask.png", mask), "box": [2.0, 1, 7, 5], "tolerance": 1,
                "sample_limit": 2, "component_limit": 1,
            }
            originals = {path: path.read_bytes() for path in root.iterdir()}
            async with self.session("--edit-root", directory) as session:
                tools = {tool.name: tool for tool in (await session.list_tools()).tools}
                self.assertEqual(set(tools), ROOT_TOOLS)
                tool = tools["analyze_image_region"]
                Draft202012Validator.check_schema(tool.input_schema)
                context = (await session.call_tool("get_context", {"detail": "full"})).structured_content
                self.assertEqual(context["path_bases"][tool.name], "job_root")
                self.assertEqual(context["capabilities"]["region_analysis"]["limits"]["components"], 256)
                guide = await session.call_tool("get_tool_guide", {"tool_name": tool.name})
                self.assertFalse(guide.is_error, guide)
                result = await session.call_tool(tool.name, args)
                self.assertFalse(result.is_error, result)
                report = result.structured_content
                Draft202012Validator(tool.output_schema).validate(report)
                self.assertEqual(set(root.iterdir()), set(originals))
                self.assertEqual(report["analyzed_pixels"], 19)
                self.assertEqual(report["source_stats"]["alpha"], {"min": 0, "max": 127, "mean": 127 / 19})
                self.assertEqual(report["source_stats"]["dominant_colors"][0],
                                 {"value": [10, 20, 30, 0], "count": 18})
                self.assertEqual(report["comparison_stats"]["channels"]["R"]["mean"], 194 / 19)
                self.assertEqual(report["difference"], {
                    "exact_mismatch_count": 4, "within_tolerance_count": 16, "mismatch_count": 3,
                    "max_delta": 20, "bbox": [2, 1, 5, 3],
                    "samples": [
                        {"x": 2, "y": 1, "source": [10, 20, 30, 0],
                         "comparison": [14, 20, 30, 0], "max_delta": 4},
                        {"x": 3, "y": 1, "source": [10, 20, 30, 127],
                         "comparison": [10, 20, 30, 130], "max_delta": 3},
                    ],
                })
                self.assertEqual(report["components"], {
                    "items": [{"count": 2, "bbox": [2, 1, 4, 2]}], "connectivity": 4, "truncated": True,
                })
                written = await session.call_tool(tool.name, {**args, "diagnostic": True})
                self.assertFalse(written.is_error, written)
                pin = written.structured_content["diagnostic"]
                raw = (root / pin["path"]).read_bytes()
                self.assertEqual(sha256(raw).hexdigest(), pin["sha256"])
                expected = bytes([255, 255, 0, 0, 0, 0, 0, 255, 0, 0] + [0] * 10)
                with Image.open(BytesIO(raw)) as saved:
                    self.assertEqual((saved.mode, saved.size, saved.tobytes()), ("L", (5, 4), expected))
                pixel_header = b"character-mcp-pixels-v1\0L\0" + pack(">II", 5, 4)
                self.assertEqual(sha256(pixel_header + expected).hexdigest(), pin["pixel_sha256"])
                retry = await session.call_tool(tool.name, {**args, "diagnostic": True})
                self.assertEqual(retry.structured_content, written.structured_content)
                for path, data in originals.items():
                    self.assertEqual(path.read_bytes(), data)

    async def test_native_region_analysis_bounds_and_independent_rgb_grayscale(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)

            def save(name, image):
                image.save(root / name)
                return {"path": name, "sha256": sha256((root / name).read_bytes()).hexdigest()}

            rgb = Image.new("RGB", (1024, 1024), (5, 6, 7))
            rgb_ref = save("flat.png", rgb)
            rgb.putpixel((1023, 1023), (5, 6, 30))
            changed = save("changed.png", rgb)
            g16 = Image.new("I;16", (4, 2), 500)
            gray = save("gray.png", g16)
            g16.putpixel((1, 0), 65535)
            gray_changed = save("gray-changed.png", g16)
            scattered = Image.new("L", (64, 64))
            empty = save("empty.png", scattered)
            for y in range(0, 64, 2):
                for x in range(0, 64, 2):
                    scattered.putpixel((x, y), 255)
            many = save("many.png", scattered)
            invalid_mask = save("invalid.png", Image.new("L", (4, 2), 127))
            wide = save("wide.png", Image.new("L", (1026, 1026)))
            oversized_decode = save("oversized-decode.png", Image.new("L", (2049, 2048)))
            (root / "alias.png").symlink_to(root / "gray.png")

            async with self.session("--edit-root", directory) as session:
                async def call(**args):
                    result = await session.call_tool("analyze_image_region", args)
                    self.assertFalse(result.is_error, result)
                    return result.structured_content

                large = await call(source=rgb_ref, comparison=changed, box=[0, 0, 1024, 1024])
                self.assertEqual(large["analyzed_pixels"], 1024 ** 2)
                self.assertEqual(large["source_stats"]["dominant_colors"], [{"value": [5, 6, 7], "count": 1024 ** 2}])
                self.assertEqual(large["difference"]["bbox"], [1023, 1023, 1024, 1024])
                self.assertEqual(large["difference"]["max_delta"], 23)
                clipped = await call(source=wide, box=[1, 1, 1026, 1025])
                self.assertEqual(clipped["covered_pixels"], 1025 * 1024)
                self.assertEqual(sum(tile["covered_pixels"] for tile in clipped["tiles"]), 1025 * 1024)
                self.assertEqual(clipped["tiles"][-1], {
                    "box": [1025, 769, 1026, 1025], "covered_pixels": 256, "analyzed_pixels": 256,
                })
                gray_args = {"source": gray, "comparison": gray_changed, "box": [0, 0, 4, 2]}
                gray_report = await call(**gray_args)
                self.assertEqual(gray_report["difference"]["max_delta"], 65035)
                self.assertEqual(gray_report["comparison_stats"]["channels"]["I"]["mean"], (65535 + 3500) / 8)
                zero = await call(source=empty, comparison=many, mask=empty, box=[0, 0, 64, 64])
                self.assertEqual(zero["analyzed_pixels"], 0)
                self.assertEqual(zero["source_stats"]["channels"], {})
                self.assertIsNone(zero["difference"]["max_delta"])
                components = await call(source=empty, comparison=many, box=[0, 0, 64, 64], component_limit=256)
                self.assertEqual(components["difference"]["mismatch_count"], 1024)
                self.assertEqual(len(components["components"]["items"]), 256)
                self.assertTrue(components["components"]["truncated"])
                self.assertEqual(components["components"]["items"][-1], {"bbox": [62, 14, 63, 15], "count": 1})

                for invalid in (
                    {"box": [0, 0, 5, 2]}, {"box": [1, 0, 1, 2]}, {"box": [False, 0, 1, 1]},
                    {"box": [0.5, 0, 1, 1]}, {"source": {**gray, "sha256": "0" * 64}},
                    {"source": {**gray, "path": "alias.png"}}, {"source": {**gray, "path": "../gray.png"}},
                    {"mask": invalid_mask}, {"mask": empty}, {"comparison": rgb_ref},
                    {"comparison": None}, {"component_limit": 257}, {"tolerance": -1},
                    {"source": oversized_decode, "comparison": None, "diagnostic": False},
                ):
                    with self.subTest(invalid=invalid):
                        result = await session.call_tool("analyze_image_region", {
                            **gray_args, "diagnostic": True, **invalid,
                        })
                        self.assertTrue(result.is_error, result)
                self.assertFalse((root / "artifact-packets").exists())

    async def test_diagnostic_review_t12_t14_t20(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            base = Image.new("RGBA", (800, 4), (10, 20, 30, 0))
            clean = base.copy()
            clean.putpixel((3, 1), (12, 20, 30, 0))
            bad = clean.copy()
            bad.putpixel((1, 0), (11, 20, 30, 0))  # Stored RGB under zero alpha.
            bad.putpixel((4, 2), (10, 20, 30, 7))
            reference = Image.new("RGB", (400, 6), (50, 60, 70))
            reference.putpixel((12, 3), (71, 72, 73))
            for name, image in (("base", base), ("clean", clean), ("bad", bad), ("reference", reference)):
                image.save(root / f"{name}.png")
            for name, points in {
                "permit": [(3, 1), (4, 2)], "silhouette": [(1, 0), (2, 0)],
                "face": [(2, 0)], "exclusions": [(4, 2)], "background": [(1, 0), (5, 3)],
            }.items():
                mask = Image.new("L", base.size)
                for point in points:
                    mask.putpixel(point, 255)
                mask.save(root / f"{name}.png")
            originals = {path: path.read_bytes() for path in root.iterdir()}
            legacy = {
                "base_path": "base.png", "result_path": "clean.png",
                "crop_boxes": [[2.0, 0, 5, 3]], "mask_path": "permit.png",
            }
            advanced = {
                **legacy,
                "panels": [
                    {"label": "Candidate", "path": "clean.png"},
                    {"label": "Reference", "path": "reference.png"},
                    {"label": "Original", "path": "base.png"},
                ],
                "native_crops": [
                    {"label": "Reference detail", "path": "reference.png", "box": [11, 2, 14, 5]},
                    {"label": "Candidate detail", "path": "clean.png", "box": [3, 1, 4, 2]},
                ],
                "layout": "grid",
                "views": ["overlay", "difference", "amplified_difference", "change",
                          "permission", "exclusions", "alpha", "background_deviation"],
                "image_output": "native-1",
                "protected_masks": {"silhouette": "silhouette.png", "face": "face.png"},
                "exclusions_path": "exclusions.png",
                "background": {"mask_path": "background.png", "rgba": [10, 20, 30, 0]},
                "expected_size": [800, 4],
                "require_unchanged_alpha": True,
            }
            async with self.session("--edit-root", directory) as session:
                tools = {tool.name: tool for tool in (await session.list_tools()).tools}
                self.assertEqual(set(tools), ROOT_TOOLS)
                schema = tools["review_images"]
                self.assertEqual(schema.input_schema["required"], ["base_path", "result_path"])

                async def call(arguments):
                    Draft202012Validator(schema.input_schema).validate(arguments)
                    reply = await session.call_tool("review_images", arguments)
                    self.assertFalse(reply.is_error, reply)
                    report = reply.structured_content
                    Draft202012Validator(schema.output_schema).validate(report)
                    self.assertEqual(json.loads(reply.content[0].text), report)
                    self.assertEqual(json.loads((root / report["artifacts"]["evidence_path"]).read_bytes()), report)
                    return report, reply.content[1:]

                old, inline = await call(legacy)
                self.assertEqual(old["verification"], {
                    "available": True, "total_pixels": 3200, "changed_pixels": 1,
                    "unchanged_pixels": 3199, "changed_alpha_pixels": 0,
                    "changed_pixels_inside": 1, "changed_pixels_outside": 0,
                })
                self.assertEqual(set(old["artifacts"]), {"comparison", "crops", "evidence_path"})
                self.assertEqual(old["artifacts"]["crops"][0]["box"], [2, 0, 5, 3])
                self.assertEqual(inline[0].mime_type, "image/png")
                with Image.open(BytesIO(b64decode(inline[0].data))) as thumbnail:
                    self.assertEqual(thumbnail.width, 512)

                good, inline = await call(advanced)
                self.assertTrue(good["checks"]["passed"])
                self.assertTrue(good["checks"]["dimensions_match"])
                for key in ("outside_permission", "background", "exclusions", "alpha"):
                    self.assertEqual(good["checks"][key]["violation_pixels"], 0)
                    self.assertIsNone(good["checks"][key]["violation_box"])
                self.assertEqual(good["checks"]["protected_masks"]["silhouette"], {
                    "checked_pixels": 2, "violation_pixels": 0, "violation_box": None,
                })

                artifacts = good["artifacts"]
                for artifact in (artifacts["comparison"], artifacts["panels"], *artifacts["crops"],
                                 *artifacts["native_crops"], *artifacts["views"].values()):
                    raw = (root / artifact["path"]).read_bytes()
                    self.assertEqual(artifact["sha256"], sha256(raw).hexdigest())
                    with Image.open(BytesIO(raw)) as image:
                        self.assertEqual(artifact["size"], list(image.size))
                        self.assertEqual(artifact["mode"], image.mode)
                        digest_bytes = (
                            b"character-mcp-pixels-v1\0" + image.mode.encode("ascii") + b"\0"
                            + pack(">II", *image.size) + image.tobytes()
                        )
                        self.assertEqual(artifact["pixel_sha256"], sha256(digest_bytes).hexdigest())
                sheet = artifacts["panels"]
                placements = sheet["panels"]
                self.assertEqual([entry["label"] for entry in placements], ["Candidate", "Reference", "Original"])
                self.assertEqual(sheet["scale"], 0.96)
                self.assertEqual([x["box"][2] - x["box"][0] for x in placements], [768, 384, 768])
                self.assertGreater(placements[2]["box"][1], placements[0]["box"][1])
                for crop, source in zip(artifacts["native_crops"], (reference, clean)):
                    with Image.open(root / crop["path"]) as saved:
                        self.assertEqual(saved.mode, source.mode)
                        self.assertEqual(saved.tobytes(), source.crop(crop["box"]).tobytes())
                        self.assertEqual(crop["scale"], 1)
                self.assertEqual(inline[0].mime_type, "image/png")
                self.assertEqual(b64decode(inline[0].data), (root / artifacts["native_crops"][0]["path"]).read_bytes())

                failed, inline = await call({
                    **advanced, "result_path": "bad.png", "expected_size": [800, 5], "image_output": "change",
                    "layout": "side_by_side",
                })
                self.assertFalse(failed["checks"]["passed"])
                self.assertFalse(failed["checks"]["dimensions_match"])
                for metrics, box in (
                    (failed["checks"]["protected_masks"]["silhouette"], [1, 0, 2, 1]),
                    (failed["checks"]["outside_permission"], [1, 0, 2, 1]),
                    (failed["checks"]["exclusions"], [4, 2, 5, 3]),
                    (failed["checks"]["alpha"], [4, 2, 5, 3]),
                    (failed["checks"]["background"], [1, 0, 2, 1]),
                ):
                    self.assertEqual(metrics["violation_pixels"], 1)
                    self.assertEqual(metrics["violation_box"], box)
                self.assertEqual(failed["checks"]["protected_masks"]["face"]["violation_pixels"], 0)
                self.assertEqual(failed["verification"]["changed_pixels"], 3)
                for view, point, value in (
                    ("overlay", (4, 2), (10, 20, 30, 4)),
                    ("change", (1, 0), 255), ("change", (2, 0), 0),
                    ("alpha", (4, 2), 7), ("permission", (4, 2), 255),
                    ("exclusions", (1, 0), 0), ("background_deviation", (1, 0), 255),
                    ("difference", (3, 1), (2, 0, 0)),
                    ("amplified_difference", (3, 1), (16, 0, 0)),
                ):
                    with Image.open(root / failed["artifacts"]["views"][view]["path"]) as image:
                        self.assertEqual(image.getpixel(point), value)
                self.assertEqual(
                    b64decode(inline[0].data),
                    (root / failed["artifacts"]["views"]["change"]["path"]).read_bytes(),
                )
                self.assertEqual(
                    [item["box"][1] for item in failed["artifacts"]["panels"]["panels"]], [24, 24, 24],
                )

                mismatch, inline = await call({
                    "base_path": "base.png", "result_path": "reference.png",
                    "require_unchanged_alpha": True, "image_output": "none",
                })
                self.assertEqual(mismatch["verification"], {"available": False, "reason": "dimension_mismatch"})
                self.assertEqual(mismatch["checks"], {"passed": False, "unavailable": "dimension_mismatch"})
                self.assertEqual(inline, [])
                before = set(root.iterdir())
                rejected = await session.call_tool("review_images", {
                    **advanced, "native_crops": [{"label": "Outside", "path": "reference.png", "box": [0, 0, 401, 2]}],
                })
                self.assertTrue(rejected.is_error)
                self.assertIn("within its image", rejected.content[0].text)
                self.assertEqual(before, set(root.iterdir()))
            self.assertEqual({path: path.read_bytes() for path in originals}, originals)

    async def test_review_presentation_and_pinned_export(self):
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            job = workspace / "job"
            project = workspace / "project"
            job.mkdir()
            project.mkdir()
            config = workspace / "config.json"
            config.write_text(json.dumps({
                "project_id": "test", "job_id": "review", "project_root": str(project),
                "candidate_dirs": [], "qc_dirs": ["QC"], "revision_roots": [],
            }))
            original = Image.new("RGBA", (16, 8), (20, 40, 60, 255))
            current = original.copy()
            current.putpixel((3, 2), (24, 40, 60, 255))
            for name, image in (
                ("original", original), ("reference", original.crop((0, 0, 8, 4))),
                ("previous", original), ("current", current),
            ):
                image.save(job / f"{name}.png")

            async with self.session("--edit-root", str(job), "--project-config", str(config)) as session:
                tools = {tool.name: tool for tool in (await session.list_tools()).tools}
                self.assertEqual(set(tools), ROOT_TOOLS | BOUND_TOOLS)
                tool = tools["review_images"]
                definitions = tool.input_schema["$defs"]
                for geometry, length in (
                    (definitions["Presentation"]["properties"]["sheet_size"], 2),
                    (definitions["DefectBox"]["properties"]["box"], 4),
                ):
                    self.assertEqual(geometry["items"], {"type": "integer"})
                    self.assertEqual((geometry["minItems"], geometry["maxItems"]), (length, length))

                arguments = {
                    "base_path": "original.png", "result_path": "current.png",
                    "panels": [{"label": label.title(), "path": f"{label}.png"} for label in
                               ("original", "reference", "previous", "current")],
                    "views": ["overlay", "amplified_difference"], "image_output": "detail-1",
                    "presentation": {
                        "native_scale": True, "sheet_size": [320.0, 80], "magnification": 4,
                        "overlay_opacity": 0.25, "difference_gain": 3,
                        "defect_boxes": [{"label": "Verified boundary", "box": [2, 1, 5, 4]}],
                    },
                }
                Draft202012Validator(tool.input_schema).validate(arguments)

                async def review(request):
                    reply = await session.call_tool(tool.name, request)
                    self.assertFalse(reply.is_error, reply)
                    Draft202012Validator(tool.output_schema).validate(reply.structured_content)
                    return reply

                reply = await review(arguments)
                report = reply.structured_content
                self.assertEqual(json.loads(reply.content[0].text), report)
                self.assertEqual(report["verification"]["changed_pixels"], 1)
                artifacts = report["artifacts"]
                self.assertEqual([x["label"] for x in artifacts["panels"]["panels"]],
                                 ["Original", "Reference", "Previous", "Current"])
                self.assertEqual([x["box"][2] - x["box"][0] for x in artifacts["panels"]["panels"]],
                                 [16, 8, 16, 16])
                self.assertEqual(artifacts["panels"]["scale"], 1)
                self.assertEqual(artifacts["comparison"]["scale"], 1)
                defect, detail = artifacts["defects"][0], artifacts["details"][0]
                self.assertEqual((defect["scale"], detail["scale"]), (1, 4))
                self.assertEqual(defect["box"], [2, 1, 5, 4])
                self.assertEqual(detail["box"], defect["box"])
                for artifact in (artifacts["comparison"], artifacts["panels"], defect, detail,
                                 *artifacts["views"].values()):
                    raw_artifact = (job / artifact["path"]).read_bytes()
                    self.assertEqual(sha256(raw_artifact).hexdigest(), artifact["sha256"])
                    with Image.open(BytesIO(raw_artifact)) as image:
                        self.assertEqual(list(image.size), artifact["size"])
                        self.assertEqual(image.mode, artifact["mode"])
                        digest_bytes = (
                            b"character-mcp-pixels-v1\0" + image.mode.encode("ascii") + b"\0"
                            + pack(">II", *image.size) + image.tobytes()
                        )
                        self.assertEqual(sha256(digest_bytes).hexdigest(), artifact["pixel_sha256"])
                encoded = (job / detail["path"]).read_bytes()
                self.assertEqual(b64decode(reply.content[1].data), encoded)
                with Image.open(BytesIO(encoded)) as image:
                    self.assertEqual(image.crop(detail["panel_boxes"]["result"]).tobytes(),
                                     current.crop(detail["box"]).resize((12, 12), Image.Resampling.NEAREST).tobytes())
                for view, expected in (("overlay", (21, 40, 60, 255)), ("amplified_difference", (12, 0, 0))):
                    with Image.open(job / artifacts["views"][view]["path"]) as image:
                        self.assertEqual(image.getpixel((3, 2)), expected)
                evidence = report["evidence"]
                raw = (job / evidence["path"]).read_bytes()
                self.assertEqual(sha256(raw).hexdigest(), evidence["sha256"])
                manifest = dict(report)
                del manifest["evidence"]
                self.assertEqual(json.loads(raw), manifest)
                self.assertEqual((await review(arguments)).structured_content, report)

                decorated = (await review({
                    **arguments, "presentation": {**arguments["presentation"], "grid": True, "rulers": True},
                })).structured_content
                self.assertEqual(decorated["verification"], report["verification"])
                self.assertNotEqual(decorated["artifact_id"], report["artifact_id"])
                decorated_detail = decorated["artifacts"]["details"][0]
                x, y, _, _ = decorated_detail["panel_boxes"]["result"]
                with Image.open(job / decorated_detail["path"]) as image:
                    self.assertEqual(image.getpixel((x + 4, y + 3)), (120, 120, 120, 255))
                    self.assertEqual(image.getpixel((x + 5, y + 5)), (24, 40, 60, 255))
                    self.assertGreater(image.crop((x, 12, x + 12, 24)).getextrema()[0][1], 120)

                compact = (await review({
                    "base_path": "original.png", "result_path": "current.png",
                    "presentation": {"sheet_size": [120, 28]}, "image_output": "comparison",
                })).structured_content
                comparison = compact["artifacts"]["comparison"]
                self.assertEqual(comparison["scale"], 0.5)
                self.assertEqual(comparison["size"], [112, 28])
                self.assertEqual(compact["verification"], report["verification"])

                packets = job / "artifact-packets" / "image-review"
                before = set(packets.iterdir())
                for override in (
                    {"sheet_size": [4097, 80]}, {"sheet_size": [160, 30]}, {"sheet_size": [320.5, 80]},
                    {"magnification": 17}, {"overlay_opacity": -0.5}, {"difference_gain": 0},
                    {"defect_boxes": [{"label": "Invalid", "box": [1, 2, 17, 4]}]},
                    {"defect_boxes": [{"label": "Invalid", "box": [1, 2, 3]}]},
                ):
                    rejected = await session.call_tool(tool.name, {
                        **arguments, "presentation": {**arguments["presentation"], **override},
                    })
                    self.assertTrue(rejected.is_error, rejected)
                self.assertEqual(set(packets.iterdir()), before)

                outputs = [
                    {"job_path": pin["path"], "expected_sha256": pin["sha256"],
                     "destination": f"QC/{Path(pin['path']).name}", "role": role}
                    for pin, role in ((evidence, "review-report"), (detail, "boundary"))
                ]
                plan = await session.call_tool("export_job_results", {
                    "project_id": "test", "job_id": "review", "outputs": outputs, "preview_role": "boundary",
                })
                self.assertFalse(plan.is_error, plan)
                write = await session.call_tool("export_job_results", plan.structured_content["write_arguments"])
                self.assertFalse(write.is_error, write)
                self.assertEqual(write.structured_content["status"], "complete")
                self.assertEqual((project / "QC" / "evidence.json").read_bytes(), raw)
                self.assertEqual((project / "QC" / "detail-1.png").read_bytes(), encoded)

    async def test_prepare_donor_restoration_t09_to_t12(self):
        with TemporaryDirectory() as directory:
            root = Path(directory) / "job"
            project = Path(directory) / "project"
            root.mkdir()
            project.mkdir()
            config = Path(directory) / "binding.json"
            config.write_text(json.dumps({
                "project_id": "donor-fixture", "job_id": "restoration",
                "project_root": str(project), "candidate_dirs": [], "qc_dirs": [], "revision_roots": [],
            }))
            size = (8, 5)
            metadata = PngImagePlugin.PngInfo()
            metadata.add(b"sRGB", b"\x00")
            metadata.add(b"gAMA", pack(">I", 45455))
            chromaticity = (31270, 32900, 64000, 33000, 30000, 60000, 15000, 6000)
            metadata.add(b"cHRM", pack(">8I", *chromaticity))

            def png(name, mode, fill, samples=(), *, profile=False):
                image = Image.new(mode, size, fill)
                for point, value in samples:
                    image.putpixel(point, value)
                path = root / (name + ".png")
                image.save(path, pnginfo=metadata if profile else None)
                return {"path": path.name, "sha256": sha256(path.read_bytes()).hexdigest()}

            def binary(name, points):
                return png(name, "L", 0, [(point, 255) for point in points])

            donor_region = {(x, y) for x in range(1, 4) for y in range(1, 4)}
            extension, under_material, excluded, kept, clean = [(x, 2) for x in (4, 5, 6, 7, 0)]
            kept_overlap, excluded_overlap = (7, 3), (6, 1)
            source_region = donor_region | {extension, under_material, excluded, kept, kept_overlap}
            base_color = (10, 20, 30, 71)
            old_color = (99, 88, 77, 42)
            colored = [(point, old_color) for point in source_region - donor_region]
            args = {
                "base": png("base", "RGBA", base_color, colored, profile=True),
                "donor": png("donor", "RGBA", (250, 1, 3, 255), [
                    (point, (120, 90, 70, 129)) for point in donor_region
                ], profile=True),
                "permission": png("permission", "L", 255, [(clean, 0)]),
                "source_feature": binary("source", source_region),
                "donor_feature": binary("feature", donor_region | {kept_overlap, excluded_overlap, clean}),
                "preservation": binary("keep", (kept, kept_overlap)),
                "exclusions": binary("exclude", (excluded, excluded_overlap)),
                "matte": png("matte", "L", 255, [(point, 128) for point in donor_region]),
                "donor_background": "#14283c",
                "feather_width": 1,
            }
            external = binary("external", (extension, excluded, kept, clean, (0, 0)))
            support = binary("support", (extension, under_material, excluded, kept))
            plate = png("plate", "RGB", (43, 62, 81), profile=True)
            patch = png("patch", "RGBA", (192, 34, 65, 255), [
                (under_material, (33, 22, 11, 254)),
            ], profile=True)

            async with self.session("--edit-root", str(root), "--project-config", str(config)) as session:
                tools = {row.name: row for row in (await session.list_tools()).tools}
                self.assertEqual(set(tools), ROOT_TOOLS | BOUND_TOOLS)
                context = (await session.call_tool("get_context", {})).structured_content
                self.assertEqual(context["path_bases"]["prepare_donor"], "job_root")
                guide = context["guide_calls"]["prepare_donor"]
                loaded = await session.call_tool(guide["name"], guide["arguments"])
                self.assertFalse(loaded.is_error, loaded.content)
                self.assertEqual(loaded.structured_content["status"], "available")
                self.assertIn("restored_old_only", loaded.structured_content["markdown"])

                async def prepare(**options):
                    result = await session.call_tool("prepare_donor", {**args, **options})
                    self.assertFalse(result.is_error, result.content)
                    data = result.structured_content
                    evidence = data["evidence"]
                    record = (root / evidence["path"]).read_bytes()
                    self.assertEqual(sha256(record).hexdigest(), evidence["sha256"])
                    self.assertEqual(json.loads(record), {k: v for k, v in data.items() if k != "evidence"})
                    for artifact in data["artifacts"].values():
                        raw = (root / artifact["path"]).read_bytes()
                        self.assertEqual(artifact["sha256"], sha256(raw).hexdigest())
                    comp = data["artifacts"]["comparison"]
                    self.assertEqual(sha256(b64decode(result.content[comp["content_index"]].data)).hexdigest(),
                                     comp["sha256"])
                    return data

                def read(data, role):
                    with Image.open(root / data["artifacts"][role]["path"]) as saved:
                        return saved.copy()

                blocked = await prepare(strict=True)
                self.assertEqual(blocked["status"], "blocked")
                self.assertIsNone(blocked["next_call"])
                self.assertEqual(blocked["regions"]["unresolved"], {"pixels": 3, "bbox": [4, 2, 7, 3]})
                self.assertEqual(read(blocked, "proposed").getpixel(extension), old_color)
                empty = await prepare(permission=binary("empty", ()))
                self.assertEqual(empty["status"], "blocked")
                self.assertIsNone(empty["next_call"])
                self.assertEqual(empty["regions"]["unresolved"], blocked["regions"]["unresolved"])
                self.assertEqual(read(empty, "effective_alpha").getbbox(), None)
                for invalid in (
                    {"restoration": "solid_color", "solid_color": "#274057"},
                    {"donor": {**args["donor"], "sha256": "0" * 64}},
                    {"donor": png("wrong_profile", "RGB", (0, 0, 0))},
                ):
                    error = await session.call_tool("prepare_donor", {**args, **invalid})
                    self.assertTrue(error.is_error, error.content)

                plate_options = {"restoration": "reference_plate", "restoration_support": support,
                                 "restoration_image": plate}
                plated = await prepare(**plate_options)
                self.assertEqual(read(plated, "proposed").getpixel(under_material), (43, 62, 81, 42))
                self.assertEqual(plated["regions"]["restored"], {"pixels": 2, "bbox": [4, 2, 6, 3]})
                # Deliberately keep the excluded remnant to exercise strict success.
                strict = await prepare(**plate_options, strict=True,
                                       preservation=binary("keep_extra", (kept, kept_overlap, excluded)))
                self.assertEqual(strict["status"], "prepared")
                strict_call = strict["next_call"]
                strict_preview = await session.call_tool(strict_call["name"], strict_call["arguments"])
                self.assertFalse(strict_preview.is_error, strict_preview.content)
                strict_coverage = strict_preview.structured_content["feature_coverage"]
                self.assertEqual(strict_coverage["failures"], [])
                self.assertEqual(strict_coverage["regions"]["unresolved_old_only"]["pixels"], 0)

                patched = await prepare(restoration="explicit_patch", restoration_image=patch,
                                        restoration_support=support)
                self.assertEqual(read(patched, "proposed").getpixel(extension), (192, 34, 65, 42))
                self.assertEqual(read(patched, "proposed").getpixel(under_material), old_color)
                self.assertEqual(read(patched, "unresolved").getpixel(under_material), 255)

                baked = await prepare(matte_mode="unmix_only")
                self.assertEqual(read(baked, "prepared_donor").getpixel((2, 2)), (219, 140, 80, 129))

                solid_options = dict(restoration="solid_color", external_restoration=external,
                                     solid_color="#274057")
                solid, repeat = await asyncio.gather(prepare(**solid_options), prepare(**solid_options))
                first_donor = solid["artifacts"]["prepared_donor"]
                second_donor = repeat["artifacts"]["prepared_donor"]
                self.assertNotEqual(first_donor["path"], second_donor["path"])
                self.assertEqual(first_donor["sha256"], second_donor["sha256"])
                self.assertEqual(solid["regions"]["restored"], {"pixels": 1, "bbox": [4, 2, 5, 3]})
                alpha = read(solid, "effective_alpha")
                self.assertEqual(alpha.getpixel(extension), 255)
                self.assertEqual(alpha.getpixel((1, 1)), 33)
                self.assertEqual(alpha.getpixel((2, 2)), 65)
                prepared = read(solid, "prepared_donor")
                self.assertEqual(prepared.getpixel((1, 1)), (219, 140, 80, 33))
                self.assertEqual(prepared.getchannel("A").tobytes(), alpha.tobytes())
                next_call = solid["next_call"]
                self.assertNotIn("opacity_path", next_call["arguments"])
                preview = await session.call_tool(next_call["name"], next_call["arguments"])
                self.assertFalse(preview.is_error, preview.content)
                preview = preview.structured_content
                self.assertEqual(preview["input_sha256"], next_call["input_sha256"])
                self.assertEqual(preview["proposed_pixel_sha256"], next_call["proposed_pixel_sha256"])
                coverage = preview["feature_coverage"]
                regions = coverage["regions"]
                self.assertEqual(regions["old_only"], solid["regions"]["old_only"])
                self.assertEqual(regions["restored_old_only"], solid["regions"]["restored"])
                self.assertEqual(regions["unresolved_old_only"], solid["regions"]["unresolved"])
                for key, count in {
                    "S": len(source_region), "D": 12, "P": 39, "E": 2, "K": 2,
                    "incoming_over_exclusions": 1, "incoming_outside_effective_permission": 2,
                    "outgoing_blocked_by_exclusions": 1, "outgoing_outside_permission": 0,
                    "absent_effective_replacement": 2, "partial_effective_replacement": 9,
                    "preservation_changed": 0,
                }.items():
                    self.assertEqual(regions[key]["pixels"], count, key)
                preview_artifacts = {item["role"]: item for item in preview["artifacts"]}
                with Image.open(root / preview_artifacts["coverage_overlay"]["path"]) as overlay:
                    for point, condition in ((extension, "restored_old_only"), (under_material, "unresolved_old_only")):
                        self.assertEqual(overlay.getpixel(point)[:3],
                                         tuple(bytes.fromhex(preview["coverage_overlay_legend"][condition][1:])))

                async def call(tool, arguments):
                    reply = await session.call_tool(tool, arguments)
                    self.assertFalse(reply.is_error, reply.content)
                    return reply.structured_content

                gate_args = {**next_call["arguments"], "required_clear": ["unresolved_old_only"]}
                gated = await call("protected_edit", gate_args)
                self.assertEqual(gated["feature_coverage"]["failures"], ["unresolved_old_only"])
                before = set(root.iterdir())
                rejected = await session.call_tool("protected_edit", {
                    **gate_args, "stage": "apply", "confirmed": True, "review_id": gated["review_id"],
                })
                self.assertTrue(rejected.is_error)
                self.assertIn("Required coverage conditions failed", rejected.content[0].text)
                stale = await session.call_tool("protected_edit", {
                    **next_call["arguments"], "stage": "apply", "confirmed": True,
                    "review_id": preview["review_id"], "restoration_path": "external.png",
                })
                self.assertTrue(stale.is_error)
                self.assertIn("fresh preview", stale.content[0].text)
                self.assertEqual(set(root.iterdir()), before)

                applied = await session.call_tool(next_call["name"], {
                    **next_call["arguments"], "stage": "apply", "confirmed": True,
                    "review_id": preview["review_id"],
                })
                self.assertFalse(applied.is_error, applied.content)
                applied = applied.structured_content
                output_bytes = (root / applied["output_path"]).read_bytes()
                self.assertEqual(sha256(output_bytes).hexdigest(), applied["output_sha256"])
                self.assertEqual(applied["output_pixel_sha256"], next_call["proposed_pixel_sha256"])
                with Image.open(BytesIO(output_bytes)) as output:
                    self.assertEqual(output.info["srgb"], 0)
                    self.assertEqual(output.info["gamma"], 0.45455)
                    self.assertEqual(output.info["chromaticity"], tuple(v / 100000 for v in chromaticity))
                    self.assertEqual(output.tobytes(), read(solid, "proposed").tobytes())
                    for y in range(size[1]):
                        for x in range(size[0]):
                            point = (x, y)
                            expected = old_color if point in source_region - donor_region else base_color
                            if point in donor_region:
                                weight = 65 if point == (2, 2) else 33
                                rgb = tuple((foreground * weight + background * (255 - weight) + 127) // 255
                                            for foreground, background in zip((219, 140, 80), base_color[:3]))
                                expected = (*rgb, base_color[3])
                            if point == extension:
                                expected = (39, 64, 87, 42)
                            self.assertEqual(output.getpixel(point), expected, point)
                self.assertEqual(applied["feature_coverage"], coverage)
                for key in ("changed_exclusion_pixels", "changed_pixels_outside", "changed_alpha_pixels"):
                    self.assertEqual(applied["counts"][key], 0)

                output_ref = {"path": applied["output_path"], "sha256": applied["output_sha256"]}
                for artifact in (preview_artifacts["proposed"], output_ref):
                    inspected = await call("inspect_file", {
                        "root": "job", "path": artifact["path"], "expected_sha256": artifact["sha256"],
                        "pixels": [extension, under_material, kept, excluded, clean],
                    })
                    self.assertEqual(inspected["image"]["pixel_sha256"], next_call["proposed_pixel_sha256"])
                    self.assertEqual([sample["value"] for sample in inspected["image"]["samples"]],
                                     [[39, 64, 87, 42], *[list(old_color)] * 3, list(base_color)])

                replay = await call("artifact_verify_replay", {
                    "task_id": "prepared-donor", "check_kind": "offline_fixture",
                    "recipe_id": "protected_composite_v1", "donor_blend": "alpha",
                    "base_ref": args["base"], "patch_ref": {
                        key: first_donor[key] for key in ("path", "sha256")
                    },
                    "mask_ref": args["permission"], "exclusions_ref": args["exclusions"],
                    "expected_ref": output_ref,
                })
                self.assertEqual(replay["status"], "verified")
                self.assertTrue(replay["metrics"]["file_match"])
                self.assertTrue(replay["metrics"]["pixel_match"])
                self.assertEqual(replay["metrics"]["counts"], applied["counts"])

                diagnostic = await call("review_images", {
                    "base_path": args["base"]["path"], "result_path": output_ref["path"],
                    "mask_path": solid["artifacts"]["permission"]["path"],
                    "exclusions_path": args["exclusions"]["path"],
                    "protected_masks": {"preservation": args["preservation"]["path"]},
                    "require_unchanged_alpha": True, "views": ["change", "permission", "exclusions"],
                    "native_crops": [{"label": "Restoration", "path": output_ref["path"], "box": [4, 2, 8, 3]}],
                    "image_output": "native-1",
                })
                self.assertTrue(diagnostic["checks"]["passed"])
                self.assertEqual(diagnostic["checks"]["protected_masks"]["preservation"]["checked_pixels"], 2)
                crop = diagnostic["artifacts"]["native_crops"][0]
                with Image.open(root / crop["path"]) as detail:
                    self.assertEqual([detail.getpixel((x, 0)) for x in range(4)], [(39, 64, 87, 42), *[old_color] * 3])

                rgb = await prepare(base=png("rgb_base", "RGB", (10, 20, 30), profile=True))
                self.assertEqual(read(rgb, "proposed").mode, "RGB")

    @unittest.skipUnless(HAS_SKILLS, "Requires the pinned Skills SDK")
    async def test_skills_extension_and_exact_resource_bytes(self):
        from mcp import Client
        from mcp.client.extensions.skills import Skills
        from mcp.shared.exceptions import MCPError
        from mcp.shared.skills import EXTENSION_ID

        canonical = SERVER.parent / "skills" / SKILL_NAME
        uri_base = SKILL_URI.removesuffix("SKILL.md")
        with TemporaryDirectory() as directory:
            root = Path(directory)
            job = root / "job"
            project = root / "project"
            job.mkdir()
            project.mkdir()
            (job / "private.md").write_text("private job data")
            config = root / "project.json"
            config.write_text(json.dumps({
                "project_id": "sample-project", "job_id": "sample-job",
                "project_root": str(project),
                "candidate_dirs": [], "qc_dirs": [], "revision_roots": [],
            }))
            args = (
                "--edit-root", str(job), "--project-config", str(config),
                "--comfy-url", "http://127.0.0.1:1", "--enable-qwen-reference",
                "--server-version", "fixture-build",
                "--validation-url", "https://validation.example/character-validation/mcp",
            )
            async with self.server_url(*args) as url:
                async with asyncio.timeout(10), Client(url, extensions=[Skills()]) as client:
                    self.assertNotIn(EXTENSION_ID, client.server_capabilities.extensions or {})
                    baseline = (await client.list_tools()).tools
                    self.assertCountEqual(
                        [tool.name for tool in baseline],
                        ROOT_TOOLS | BOUND_TOOLS | {"comfy_generate", "regional_generation"},
                    )
                    baseline_context = (await client.call_tool("get_context", {})).structured_content
                    guide_call = baseline_context["guide_calls"]["acceptance"]
                    baseline_guide = await client.call_tool(guide_call["name"], guide_call["arguments"])
                    self.assertFalse(baseline_guide.is_error)
            async with self.server_url("--serve-skills", *args) as url:
                async with asyncio.timeout(10), Client(url, extensions=[Skills()]) as client:
                    self.assertIn(EXTENSION_ID, client.server_capabilities.extensions)
                    self.assertEqual((await client.list_tools()).tools, baseline)
                    context = (await client.call_tool("get_context", {})).structured_content
                    self.assertEqual(context, baseline_context)
                    self.assertEqual(context["server_version"], "fixture-build")
                    guide = await client.call_tool(guide_call["name"], guide_call["arguments"])
                    self.assertEqual(guide.structured_content, baseline_guide.structured_content)

                    skills = client.extension(Skills)
                    skill, = await skills.list_skills()
                    self.assertEqual(skill.uri, SKILL_URI)
                    self.assertEqual(skill.frontmatter["name"], SKILL_NAME)
                    self.assertEqual(await skills.get_skill(SKILL_URI), skill)
                    self.assertCountEqual([entry.uri for entry in skill.resources], [
                        uri_base + path for path in SKILL_FILES
                    ])
                    for entry in skill.resources:
                        content, = (await client.read_resource(entry.uri)).contents
                        expected = (canonical / entry.uri.removeprefix(uri_base)).read_bytes()
                        self.assertEqual(content.text.encode("utf-8"), expected)
                        self.assertEqual(entry.size, len(expected))
                        self.assertEqual(entry.digest, f"sha256:{sha256(expected).hexdigest()}")

                    for suffix in ("missing.md", "private.md", "references/../SKILL.md",
                                   "references/%2e%2e/SKILL.md"):
                        with self.subTest(suffix=suffix), self.assertRaises(MCPError):
                            await client.read_resource(uri_base + suffix)
                    for uri in ("skill://unknown/SKILL.md", uri_base + "references/../SKILL.md"):
                        with self.subTest(uri=uri), self.assertRaises(MCPError):
                            await skills.get_skill(uri)

    async def test_project_lifecycle_t17_t18_t20(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            provision_fixture(root, root, "lifecycle")
            job, project = root / "job", root / "project"
            config = root / "project.json"
            fields = json.loads(config.read_bytes())
            fixture = json.loads((root / "fixture.json").read_bytes())
            review = fixture["lifecycle"]["mixed_review"]
            release = review["release_root"]
            candidate, carry = review["selection"]
            destination = candidate["source_path"]
            prior_path = f"{release}/SET_MANIFEST.json"
            prior_bytes = (project / prior_path).read_bytes()
            prior = json.loads(prior_bytes)
            prior_paths = [f"{release}/{row['published_filename']}" for row in prior["members"]]
            prior_paths.extend(row["published_path"] for row in prior.get("derived_files", []))
            if "overview" in prior:
                prior_paths.append(f"{release}/{prior['overview']['published_filename']}")
            prior_files = {path: (project / path).read_bytes() for path in prior_paths}
            source = "fixtures/expected.png"
            exported = (job / source).read_bytes()
            candidate["sha256"] = sha256(exported).hexdigest()
            selector = {"project_id": fields["project_id"]}
            args = ("--edit-root", str(job), "--project-config", str(config))
            prepare, publish = "prepare_approval_set", "publish_approved_set"

            async def call(session, tool, arguments):
                reply = await session.call_tool(tool, arguments)
                self.assertFalse(reply.is_error, reply.content)
                return reply.structured_content

            async def reject(session, tool, arguments, message):
                reply = await session.call_tool(tool, arguments)
                self.assertTrue(reply.is_error, reply)
                self.assertIn(message, reply.content[0].text)

            async with self.session(*args) as session:
                baseline = (await session.list_tools()).tools
                await reject(session, prepare, {**review, **selector}, "authorized for project lifecycle")

            fields["allow_project_lifecycle"] = True
            config.write_text(json.dumps(fields))
            async with self.session(*args) as session:
                tools = (await session.list_tools()).tools
                self.assertEqual([tool for tool in tools if tool.name not in OWNER_TOOLS], baseline)
                self.assertEqual({tool.name for tool in tools}, ROOT_TOOLS | BOUND_TOOLS | OWNER_TOOLS)
                for tool in tools:
                    if tool.name in {prepare, publish}:
                        self.assertIn("project_id", tool.input_schema["properties"])
                        self.assertNotIn("project_id", tool.input_schema["required"])
                bases = (await call(session, "get_context", {}))["path_bases"]
                for name in (prepare, publish):
                    self.assertEqual(bases[name], "job_root")
                    self.assertEqual(bases[f"{name}.with_project_id"], "project_root")

                export = await call(session, "export_job_results", {
                    **selector, "job_id": fields["job_id"], "outputs": [{
                        "role": "candidate", "job_path": source, "destination": destination,
                    }],
                })
                receipt = await call(session, "export_job_results", export["write_arguments"])
                self.assertEqual(receipt["outputs"][0]["destination_sha256"], candidate["sha256"])
                read = await call(session, "inspect_file", {
                    "root": "project", "path": destination, "expected_sha256": candidate["sha256"],
                })
                self.assertEqual(read["sha256"], candidate["sha256"])
                self.assertEqual((project / destination).read_bytes(), exported)
                self.assertFalse((job / destination).exists())

                # A legacy call on the same endpoint reads the job fixture.
                legacy = await call(session, prepare, {
                    **review, "selection": [carry], "expected_member_ids": [carry["member_id"]], "overview": [],
                })
                self.assertNotIn("project_id", legacy["write_arguments"])
                self.assertNotIn("project_id", legacy["manifest"])
                await reject(session, prepare, {**review, "project_id": "wrong"}, "authorized for project lifecycle")
                await reject(session, prepare, {**review, **selector, "release_root": "."}, "revision_roots")
                await reject(session, prepare, {
                    **review, **selector, "candidates_path": "Originals",
                    "selection": [{**candidate, "source_path": "Originals/unrelated.png"}, carry],
                }, "candidate_dirs")
                plan = await call(session, prepare, {**review, **selector})
                self.assertFalse((project / plan["packet_path"]).exists())
                await reject(session, prepare, {
                    **plan["write_arguments"], "expected_plan_sha256": "0" * 64,
                }, "plan changed")
                packet = await call(session, prepare, plan["write_arguments"])
                self.assertEqual(packet, await call(session, prepare, plan["write_arguments"]))
                self.assertEqual((project / packet["packet_path"] / "members" / Path(destination).name).read_bytes(),
                                 exported)
                approval = {
                    "mode": "caller_attested", "review_manifest_sha256": packet["review_manifest_sha256"],
                    "release_version": review["release_version"], "date": "2026-01-03",
                    "scope": "Two selected fixture views", "intended_use": "Synthetic acceptance",
                    "limitations": ["Fixture only"], "evidence_reference": "Fixture owner decision A",
                }
                publication = {
                    **selector, "release_root": release, "release_version": review["release_version"],
                    "review_manifest_path": packet["review_manifest_path"],
                    "review_manifest_sha256": packet["review_manifest_sha256"],
                    "publication_kind": "supersession",
                    "expected_current_manifest_sha256": sha256(prior_bytes).hexdigest(),
                }
                await reject(session, publish, {**publication, "execution": "write",
                                                "expected_plan_sha256": "0" * 64}, "Owner approval")
                publication["owner_approval"] = approval
                await reject(session, publish, {
                    **publication, "review_manifest_path": "Originals/" + "/".join(
                        packet["review_manifest_path"].split("/")[-4:]
                    ),
                }, "candidate_dirs")
                await reject(session, publish, {
                    **publication, "derived_files": [{
                        "review_path": packet["manifest"]["overview"]["path"], "published_path": "Originals/overview.png",
                        "role": "overview", "sha256": packet["manifest"]["overview"]["sha256"],
                    }],
                }, "inside the authorized release")
                await reject(session, publish, {
                    **publication, "owner_approval": {**approval, "review_manifest_sha256": "0" * 64},
                }, "exact review manifest")
                overview = packet["manifest"]["overview"]
                rendered = await session.call_tool("inspect_file", {
                    "root": "project", "path": f"{packet['packet_path']}/{overview['path']}",
                    "expected_sha256": overview["sha256"],
                })
                self.assertFalse(rendered.is_error, rendered.content)
                image = next(block for block in rendered.content if block.type == "image")
                with Image.open(BytesIO(b64decode(image.data))) as preview:
                    self.assertEqual(preview.size, (512, 288))

                # Model a legacy overview under a sibling project directory.
                outside = "Turnarounds/overview_v1.0.png"
                outside_bytes = (project / "Originals/reference-a.png").read_bytes()
                (project / outside).parent.mkdir()
                (project / outside).write_bytes(outside_bytes)
                outside_pin = sha256(outside_bytes).hexdigest()
                external_prior = {**prior, "derived_overview": {
                    "path": outside, "sha256": outside_pin, "panels": [],
                }}
                external_bytes = json.dumps(external_prior).encode()
                external_pin = sha256(external_bytes).hexdigest()
                (project / prior_path).write_bytes(external_bytes)
                external_plan = await call(session, prepare, {
                    **review, **selector, "expected_current_manifest_sha256": external_pin,
                })
                external_packet = await call(session, prepare, external_plan["write_arguments"])
                external_review_pin = external_packet["review_manifest_sha256"]
                publication = {
                    **publication, "expected_current_manifest_sha256": external_pin,
                    "review_manifest_path": external_packet["review_manifest_path"],
                    "review_manifest_sha256": external_review_pin,
                    "owner_approval": {**approval, "review_manifest_sha256": external_review_pin},
                }
                await reject(session, publish, publication, "inside the authorized release")
                self.assertEqual((project / outside).read_bytes(), outside_bytes)
                self.assertEqual((project / prior_path).read_bytes(), external_bytes)

            prior_bytes = external_bytes
            prior_files[outside] = outside_bytes
            packet = external_packet
            approval = publication["owner_approval"]
            new_overview = "Turnarounds/overview_v." + review["release_version"][1:] + ".png"
            alternate_overview = "Turnarounds/alternate_v." + review["release_version"][1:] + ".png"
            other_overview = "Turnarounds/other-overview.png"
            derivative = {
                "review_path": overview["path"], "published_path": new_overview,
                "role": "overview", "sha256": overview["sha256"],
            }
            publication["derived_files"] = [derivative]
            fields["revision_roots"].append("Other Release")
            fields["external_release_derivatives"] = {
                release: {new_overview: overview["sha256"], alternate_overview: overview["sha256"]},
                "Other Release": {outside: outside_pin, other_overview: overview["sha256"]},
            }
            config.write_text(json.dumps(fields))
            async with self.session(*args) as session:
                await reject(session, publish, publication, "explicitly configured as an external derivative for this release")
            del fields["external_release_derivatives"]["Other Release"][outside]
            fields["external_release_derivatives"][release][outside] = "0" * 64
            config.write_text(json.dumps(fields))
            async with self.session(*args) as session:
                await reject(session, publish, publication, "operator-authorized external derivative SHA-256")
            fields["external_release_derivatives"][release][outside] = outside_pin
            config.write_text(json.dumps(fields))
            async with self.session(*args) as session:
                await reject(session, publish, {**publication, "derived_files": [
                    {**derivative, "published_path": other_overview},
                ]}, "explicitly configured as an external derivative for this release")
                old_overview = project / outside
                old_overview.write_bytes(b"stale overview")
                await reject(session, publish, publication, "SHA-256")
                old_overview.unlink()
                old_overview.symlink_to(project / "Originals/reference-a.png")
                await reject(session, publish, publication, "symbolic links")
                old_overview.unlink()
                old_overview.write_bytes(outside_bytes)
                legacy_draft = await call(session, publish, {
                    k: v for k, v in publication.items() if k != "owner_approval"
                })

            fields["publication_version_token"] = "dotted"
            undotted_overview = f"Turnarounds/overview_{review['release_version']}.png"
            fields["external_release_derivatives"][release][undotted_overview] = overview["sha256"]
            config.write_text(json.dumps(fields))
            async with self.session(*args) as session:
                await reject(session, publish, {**publication, "owner_approval": {
                    **approval, "publication_review_sha256": legacy_draft["publication_review_sha256"],
                }}, "publication plan changed")
                await reject(session, publish, {**publication, "derived_files": [
                    {**derivative, "published_path": undotted_overview},
                ]}, "one canonical v.")
                await reject(session, prepare, {
                    **review, **selector, "expected_current_manifest_sha256": external_pin,
                    "selection": [
                        {**candidate, "published_filename": candidate["published_filename"].replace("v.", "v")},
                        carry,
                    ],
                }, "one canonical v.")
                draft_args = {k: v for k, v in publication.items() if k != "owner_approval"}
                draft = await call(session, publish, draft_args)
                self.assertEqual(draft["publication_review"]["retire"][outside], outside_pin)
                self.assertEqual(draft["publication_review"]["policy"]["version_token"], "dotted")
                alternate = {**derivative, "published_path": alternate_overview}
                alternate_draft = await call(session, publish, {**draft_args, "derived_files": [alternate]})
                self.assertNotEqual(alternate_draft["publication_review_sha256"], draft["publication_review_sha256"])
                alternate_plan = await call(session, publish, {
                    **draft_args, "derived_files": [alternate], "owner_approval": {
                        **approval, "publication_review_sha256": alternate_draft["publication_review_sha256"],
                    },
                })
                for changed in (
                    {"derived_files": [derivative]},
                    {"derived_files": [{**alternate, "role": "alternate role"}]},
                    {"derived_files": []},
                ):
                    await reject(session, publish, {
                        **alternate_plan["write_arguments"], **changed,
                    }, "publication plan changed")
                self.assertFalse((project / release / ".publication").exists())
                self.assertFalse((project / alternate_overview).exists())
                self.assertFalse((project / new_overview).exists())
                self.assertEqual((project / prior_path).read_bytes(), prior_bytes)
                approval["publication_review_sha256"] = draft["publication_review_sha256"]
                pub = await call(session, publish, publication)
                project_fd = os.open(project, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    fcntl.flock(project_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    await reject(session, publish, pub["write_arguments"], "project lock")
                    await reject(session, prepare, packet["write_arguments"], "project lock")
                finally:
                    os.close(project_fd)
                self.assertEqual((project / prior_path).read_bytes(), prior_bytes)
                target = project / release / candidate["published_filename"]
                target.write_bytes(b"fixture collision")
                await reject(session, publish, pub["write_arguments"], "collision")
                self.assertEqual(target.read_bytes(), b"fixture collision")
                target.unlink()
                overview_target = project / new_overview
                overview_target.write_bytes((project / packet["packet_path"] / overview["path"]).read_bytes())
                await reject(session, publish, pub["write_arguments"], "Unpinned collision")
                overview_target.unlink()

            # Interrupt immediately before and immediately after the manifest switch.
            interrupted = root / "interrupt.py"
            before_switch = root / "before-switch"
            before_switch.touch()
            interrupted.write_text(
                "import runpy, sys\n"
                "from pathlib import Path\n"
                f"sys.path.insert(0, {str(SERVER.parent)!r})\n"
                "import publish_approved_set as publisher\n"
                "atomic = publisher._atomic_file\n"
                "def interrupt_switch(folder, name, data, **kwargs):\n"
                "    switching = name == publisher.CURRENT_MANIFEST and kwargs.get('replace')\n"
                f"    if switching and Path({str(before_switch)!r}).exists():\n"
                "        raise OSError('fixture interruption before switch')\n"
                "    atomic(folder, name, data, **kwargs)\n"
                "    if switching:\n"
                "        raise OSError('fixture interruption after switch')\n"
                "publisher._atomic_file = interrupt_switch\n"
                f"runpy.run_path({str(SERVER)!r}, run_name='__main__')\n"
            )
            async with self.server_url(*args, entrypoint=interrupted) as url:
                async with streamable_http_client(url) as (read, write), ClientSession(read, write) as session:
                    await session.initialize()
                    await reject(session, publish, pub["write_arguments"], "Retry the exact write_arguments")
            self.assertEqual((project / prior_path).read_bytes(), prior_bytes)
            self.assertEqual((project / outside).read_bytes(), outside_bytes)
            archived_overview = project / pub["archive"]["archived_files"][outside]["archived_path"]
            self.assertEqual(archived_overview.read_bytes(), outside_bytes)

            fields["external_release_derivatives"][release][new_overview] = "0" * 64
            config.write_text(json.dumps(fields))
            async with self.session(*args) as session:
                await reject(session, publish, pub["write_arguments"], "operator-authorized external derivative SHA-256")
            self.assertEqual((project / prior_path).read_bytes(), prior_bytes)
            self.assertEqual((project / outside).read_bytes(), outside_bytes)
            fields["external_release_derivatives"][release][new_overview] = derivative["sha256"]
            config.write_text(json.dumps(fields))

            async with self.session(*args) as session:
                (project / outside).write_bytes(b"stale overview after archiving")
                await reject(session, publish, pub["write_arguments"], "SHA-256")
                self.assertEqual((project / prior_path).read_bytes(), prior_bytes)
                (project / outside).write_bytes(outside_bytes)

            before_switch.unlink()
            async with self.server_url(*args, entrypoint=interrupted) as url:
                async with streamable_http_client(url) as (read, write), ClientSession(read, write) as session:
                    await session.initialize()
                    await reject(session, publish, pub["write_arguments"], "Retry the exact write_arguments")
            self.assertEqual(sha256((project / prior_path).read_bytes()).hexdigest(), pub["new_manifest_sha256"])
            self.assertTrue(all((project / path).exists() for path in prior_files))
            self.assertEqual(archived_overview.read_bytes(), outside_bytes)

            async with self.session(*args) as session:
                archived_overview.write_bytes(b"damaged archive")
                await reject(session, publish, pub["write_arguments"], "SHA-256")
                self.assertEqual((project / outside).read_bytes(), outside_bytes)
                archived_overview.write_bytes(outside_bytes)
                result = await call(session, publish, pub["write_arguments"])
                self.assertEqual(result, await call(session, publish, pub["write_arguments"]))
                self.assertEqual(packet, await call(session, prepare, packet["write_arguments"]))
                self.assertEqual(result["owner_approval"], approval)
                self.assertEqual(result["write_arguments"]["project_id"], selector["project_id"])
                archive = result["archive"]
                expected_files = {
                    prior_path: result["new_manifest_sha256"],
                    archive["archived_manifest_path"]: sha256(prior_bytes).hexdigest(),
                    **{row["archived_path"]: sha256(prior_files[path]).hexdigest()
                       for path, row in archive["archived_files"].items()},
                }
                self.assertEqual(set(archive["archived_files"]), set(prior_files))
                self.assertEqual(result["derived_files"], [derivative])
                expected_files[new_overview] = derivative["sha256"]
                for path, pin in expected_files.items():
                    read = await call(session, "inspect_file", {
                        "root": "project", "path": path, "expected_sha256": pin,
                    })
                    self.assertEqual(read["sha256"], pin)
                self.assertEqual(target.read_bytes(), exported)
                self.assertEqual((project / release / carry["published_filename"]).read_bytes(),
                                 prior_files[carry["source_path"]])
                self.assertTrue(all(not (project / path).exists() for path in prior_files))

    async def test_explicit_version_and_validation_endpoint(self):
        endpoint = "https://validation.example/character-validation/mcp"
        async with self.session("--server-version", "fixture-build", "--validation-url", endpoint) as session:
            result = await session.call_tool("get_context", {"detail": "full"})
            self.assertFalse(result.is_error, result)
            self.assertEqual(result.structured_content["server_version"], "fixture-build")
            self.assertEqual(result.structured_content["validation"], {
                "available": True,
                "reason": None,
                "connection": {"transport": "streamable-http", "url": endpoint},
                "url": endpoint,
                "call": {"name": "open_validation_run", "arguments": {}},
            })

    async def test_default_has_discovery_tools(self):
        async with self.session() as session:
            tools = {tool.name: tool for tool in (await session.list_tools()).tools}
            self.assertEqual(tools.keys(), DISCOVERY_TOOLS)
            for tool in tools.values():
                annotations = tool.model_dump(by_alias=True, exclude_none=True)["annotations"]
                self.assertIs(annotations["readOnlyHint"], True)

    async def test_pinned_mask_refinement_and_single_opacity_blend(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "project"
            project.mkdir()
            config = root / "binding.json"
            config.write_text(json.dumps({
                "project_id": "sample", "job_id": "mask",
                "project_root": str(project),
                "candidate_dirs": [], "qc_dirs": [], "revision_roots": [],
            }))
            job = root / "job"
            job.mkdir()
            Image.new("RGB", (10, 10)).save(job / "source.png")

            async with self.session("--edit-root", str(job), "--project-config", str(config)) as session:
                async def call(name, arguments):
                    result = await session.call_tool(name, arguments)
                    self.assertFalse(result.is_error, result)
                    return result

                async def inspect(metadata, role):
                    return await call("inspect_file", {
                        "path": metadata[f"{role}_path"], "root": "job",
                        "expected_sha256": metadata[f"{role}_sha256"],
                    })

                def pixels(content):
                    with Image.open(BytesIO(b64decode(content.data))) as image:
                        return image.copy()

                tools = {tool.name: tool for tool in (await session.list_tools()).tools}
                self.assertIn("prior_definition", tools["build_edit_mask"].input_schema["properties"])
                self.assertEqual(set(tools), ROOT_TOOLS | BOUND_TOOLS)
                source = {"source_path": "source.png"}
                exclusion = {"stroke": [[3, 0], [3, 7]], "width_px": 1}
                first = await call("build_edit_mask", {
                    **source, "editable": [{"polygon": [[1.0, 1], [6, 1], [6, 6], [1, 6]]}],
                    "exclusions": [exclusion],
                })
                prior = first.structured_content
                self.assertNotIn("opacity_path", prior)
                self.assertNotIn("definition_ref", prior)
                self.assertEqual(len(first.content), 2)
                self.assertEqual(pixels(first.content[1]).getpixel((3, 2)), (127, 0, 127, 255))

                pin = {"path": prior["evidence_path"], "sha256": prior["evidence_sha256"]}
                revision = {
                    **source, "prior_definition": pin,
                    "refinement": {
                        "add": [{"stroke": [[7, 1], [7, 6]], "width_px": 1}],
                        "subtract": [{"stroke": [[1, 1], [1, 6]], "width_px": 1}],
                        "feather_px": 3,
                        "feather_overrides": [{"stroke": [[5, 1], [5, 6]], "width_px": 1, "feather_px": 0}],
                    },
                    "opacity_marks": [
                        {"stroke": [[2, 2], [4, 2]], "width_px": 1, "opacity": 96},
                        {"stroke": [[7, 4], [8, 4]], "width_px": 1, "opacity": 0},
                    ],
                }
                revised = await call("build_edit_mask", revision)
                current = revised.structured_content
                mask = pixels((await inspect(current, "mask")).content[1])
                opacity = pixels((await inspect(current, "opacity")).content[1])
                difference = pixels((await inspect(current, "difference")).content[1])
                self.assertEqual(difference.tobytes(), pixels(revised.content[2]).tobytes())
                self.assertEqual(difference.getpixel((1, 4)), (255, 0, 0, 255))
                self.assertEqual(difference.getpixel((7, 3)), (0, 128, 0, 255))
                self.assertEqual(difference.getpixel((2, 2)), (255, 255, 0, 255))
                self.assertEqual(difference.getpixel((3, 2)), (0, 0, 0, 255))

                for y in range(10):
                    for x in range(10):
                        permitted = 2 <= x <= 7 and 1 <= y <= 6 and x != 3
                        expected_opacity = 0
                        if permitted:
                            distance = min(x - 3 if x >= 4 else 1, 8 - x, y, 7 - y)
                            expected_opacity = 255 if x == 5 else min(255, 85 * distance)
                            if y == 2 and x in (2, 4):
                                expected_opacity = 96
                            if (x, y) == (7, 4):
                                expected_opacity = 0
                        self.assertEqual(mask.getpixel((x, y)), 255 if permitted else 0)
                        self.assertEqual(opacity.getpixel((x, y)), expected_opacity)

                report = await inspect(current, "evidence")
                evidence = report.structured_content["json"]
                self.assertEqual(evidence["version"], 2)
                self.assertEqual(evidence["prior_definition"], pin)
                self.assertEqual(evidence["difference_counts"]["permission_added"], 6)
                self.assertEqual(evidence["difference_counts"]["permission_removed"], 6)
                self.assertEqual(evidence["verification"]["opacity_outside_permission"], 0)
                self.assertEqual((await inspect(prior, "evidence")).structured_content["json"]["version"], 1)
                await inspect(prior, "mask")

                # Reuse the version 2 recipe, replace editable geometry, clear inherited groups,
                # and dilate through an exclusion that must still win.
                replaced = (await call("build_edit_mask", {
                    **source, "prior_definition": current["definition_ref"],
                    "editable": [{"polygon": [[4, 3], [6, 3], [6, 5], [4, 5]]}],
                    "opacity_marks": [],
                    "refinement": {
                        "add": [], "subtract": [], "feather_overrides": [],
                        "morphology": [{"operation": "dilate", "radius_px": 1}],
                    },
                })).structured_content
                replaced_mask = pixels((await inspect(replaced, "mask")).content[1])
                for y in range(10):
                    for x in range(10):
                        self.assertEqual(replaced_mask.getpixel((x, y)),
                                         255 if 4 <= x <= 7 and 2 <= y <= 6 else 0)

                edit = {
                    "base_path": source["source_path"], "color": "#ffffff",
                    **{key: current[key] for key in ("mask_path", "opacity_path", "exclusions_path")},
                }
                preview = (await call("protected_edit", {**edit, "stage": "preview"})).structured_content
                applied = (await call("protected_edit", {
                    **edit, "stage": "apply", "review_id": preview["review_id"], "confirmed": True,
                })).structured_content
                output = pixels((await inspect(applied, "output")).content[1])
                self.assertEqual(output.tobytes(), Image.merge("RGB", (opacity, opacity, opacity)).tobytes())

                replay = (await call("artifact_verify_replay", {
                    "task_id": "refined-opacity",
                    "check_kind": "offline_fixture",
                    "recipe_id": "protected_composite_v1",
                    "color": edit["color"],
                    "base_ref": {
                        "path": edit["base_path"],
                        "sha256": sha256((job / edit["base_path"]).read_bytes()).hexdigest(),
                    },
                    "expected_ref": {"path": applied["output_path"], "sha256": applied["output_sha256"]},
                    **{
                        f"{role}_ref": {"path": current[f"{role}_path"], "sha256": current[f"{role}_sha256"]}
                        for role in ("mask", "opacity", "exclusions")
                    },
                })).structured_content
                self.assertEqual(replay["status"], "verified")
                self.assertTrue(replay["metrics"]["file_match"])
                self.assertTrue(replay["metrics"]["pixel_match"])

                before = set(job.iterdir())
                rejected = await session.call_tool("build_edit_mask", {
                    **revision, "prior_definition": {**pin, "sha256": "0" * 64},
                })
                self.assertTrue(rejected.is_error)
                self.assertEqual(set(job.iterdir()), before)

    async def test_workflow_guide_discovery(self):
        canonical = SERVER.parent / "skills" / SKILL_NAME
        async with self.session() as session:
            context = (await session.call_tool("get_context", {})).structured_content
            self.assertNotIn(str(SERVER.parent), json.dumps(context))
            for path in SKILL_FILES:
                selector = SKILL_NAME if path == "SKILL.md" else f"{SKILL_NAME}/{path}"
                with self.subTest(selector=selector):
                    call = context["guide_calls"][selector]
                    self.assertEqual(call, {
                        "name": "get_tool_guide", "arguments": {"tool_name": selector},
                    })
                    result = await session.call_tool(call["name"], call["arguments"])
                    expected = (canonical / path).read_bytes().decode("utf-8")
                    self.assertFalse(result.is_error)
                    self.assertEqual(result.content[0].text, expected)
                    self.assertEqual(result.structured_content, {
                        "status": "available", "tool_name": selector,
                        "markdown": expected, "message": None,
                    })
            for suffix in ("references/unknown.md", "references/../SKILL.md",
                           "references/%2e%2e/SKILL.md", "SKILL.md"):
                selector = f"{SKILL_NAME}/{suffix}"
                with self.subTest(selector=selector):
                    result = await session.call_tool("get_tool_guide", {"tool_name": selector})
                    self.assertEqual(result.structured_content["status"], "unavailable")
                    self.assertIsNone(result.structured_content["markdown"])
                    self.assertNotIn(str(SERVER.parent), result.content[0].text)

    async def test_t01_t19_t20_production_discovery(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            provision_fixture(root, root, "tcp-discovery")
            config_path = root / "project.json"
            config = json.loads(config_path.read_bytes())
            project, job = Path(config["project_root"]), root / "job"
            release, work = "Props/Travel Kit", "Working/Travel Kit"
            member_path = f"{release}/case_v.1.1.png"
            member_pin = sha256((project / member_path).read_bytes()).hexdigest()
            manifest_path = project / release / "SET_MANIFEST.json"
            manifest = json.loads(manifest_path.read_bytes())
            manifest["scope"] = ["travel-prop"]
            manifest["members"][0].update(view="case", approved_scope=["closed"])
            manifest["members"][1]["sha256"] = "0" * 64
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            inactive_root = next(path for path in config["revision_roots"] if path != release)
            inactive_manifest = project / inactive_root / "SET_MANIFEST.json"
            inactive = json.loads(inactive_manifest.read_bytes())
            inactive["active"] = False
            inactive_manifest.write_text(json.dumps(inactive), encoding="utf-8")
            asset_id = "props/case.png"
            config["assets"] = {
                asset_id: {"project_path": member_path, "sha256": member_pin, "authority_scope": "closed"},
                "stale-case": {"project_path": member_path, "sha256": "0" * 64},
            }
            config_path.write_text(json.dumps(config), encoding="utf-8")
            batch = project / work / "Batch 4" / "Lid View"
            batch.mkdir(parents=True)
            candidate = batch / "case-r04.png"
            candidate.write_bytes((project / member_path).read_bytes())
            qc = project / config["qc_dirs"][0]
            qc.mkdir(parents=True, exist_ok=True)
            (qc / "notes.md").write_text("# Synthetic QC", encoding="utf-8")
            (qc / "outside.png").symlink_to(project / member_path)
            (qc / "Twin.json").write_text("{}", encoding="utf-8")
            (qc / "twin.json").write_text("{}", encoding="utf-8")
            (job / "too-big.png").touch()
            with (job / "too-big.png").open("r+b") as stream:
                stream.truncate(16 * 1024 * 1024 + 1)
            before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
            async with self.session("--edit-root", str(job), "--project-config", str(config_path)) as session:
                tools = {tool.name: tool for tool in (await session.list_tools()).tools}
                self.assertEqual(set(tools), ROOT_TOOLS | BOUND_TOOLS)
                self.assertTrue(tools["discover_artifacts"].annotations.read_only_hint)
                self.assertIn("entries", tools["discover_artifacts"].output_schema["properties"])

                async def call(name, **args):
                    result = await session.call_tool(name, args)
                    self.assertFalse(result.is_error, result.content)
                    return result.structured_content

                async def discover(scope, **args):
                    return await call("discover_artifacts", scope=scope, **args)

                context = await call("get_context", detail="full")
                self.assertEqual(set(context["tools"]), set(tools))
                self.assertEqual(context["binding"]["job_id"], config["job_id"])
                self.assertEqual(context["job_retention"]["policy"], "operator_managed")
                self.assertNotIn(str(root), json.dumps(context))
                capabilities = context["capabilities"]
                for key in ("discovery", "inspection", "review", "exact_preview", "replay", "documentation", "record"):
                    self.assertTrue(capabilities[key]["available"])
                    self.assertIn(capabilities[key]["tool"], tools)
                self.assertFalse(capabilities["generation"]["available"])
                self.assertTrue(capabilities["generation"]["reason"])
                scopes = capabilities["discovery"]["scopes"]
                for scope in ("release", "candidate", "qc", "job", "asset"):
                    self.assertTrue(scopes[scope]["available"], scope)
                self.assertFalse(scopes["registry"]["available"])
                self.assertEqual((await discover("registry"))["entries"], [])
                guide = context["guide_calls"]["discover_artifacts"]
                self.assertEqual((await call(guide["name"], **guide["arguments"]))["status"], "available")

                page = await discover("release", path=release, limit=1)
                self.assertEqual(page["manifest"]["sha256"], sha256(manifest_path.read_bytes()).hexdigest())
                self.assertEqual(page["manifest"]["authority"]["scope"], ["travel-prop"])
                member, = page["entries"]
                self.assertEqual(member["authority"]["approved_scope"], ["closed"])
                self.assertEqual((member["path"], member["sha256"], member["verification"]),
                                 (member_path, member_pin, "verified"))
                second = await discover("release", path=release, offset=page["next_offset"])
                self.assertEqual([row["authority"]["member_id"] for row in second["entries"]], ["strap", "latch"])
                self.assertEqual(second["entries"][0]["verification"], "hash_mismatch")

                batches = await discover("candidate", path=work)
                self.assertIn({"kind": "directory", "path": f"{work}/Batch 4"}, batches["entries"])
                views = await discover("candidate", path=f"{work}/Batch 4")
                view, = views["entries"]
                revision, = (await discover("candidate", path=view["path"]))["entries"]
                self.assertEqual(revision["sha256"], member_pin)
                qc_rows = await discover("qc")
                self.assertGreaterEqual(qc_rows["skipped"], 3)
                note = next(row for row in qc_rows["entries"] if row["path"].endswith("/notes.md"))
                self.assertEqual(note["sha256"], sha256(b"# Synthetic QC").hexdigest())
                job_rows = await discover("job")
                self.assertIn({"kind": "file", "path": "too-big.png", "verification": "oversize"}, job_rows["entries"])
                donor = await discover("job", path="fixtures", limit=1)
                self.assertEqual(donor["path_base"], "job_root")
                self.assertEqual(donor["entries"][0]["verification"], "verified")

                mapped, = (await discover("asset", asset_id=asset_id))["entries"]
                self.assertEqual(mapped["sha256"], member_pin)
                staged = await call("stage_project_inputs", project_id=config["project_id"], job_id=config["job_id"],
                                    inputs=[{"role": "prop", "asset_id": asset_id, "expected_sha256": mapped["sha256"]}])
                self.assertEqual(staged["status"], "planned")
                stale, = (await discover("asset", asset_id="stale-case"))["entries"]
                self.assertEqual((stale["verification"], stale["sha256"]), ("hash_mismatch", member_pin))
                inspected = await call("inspect_file", root="project", path=member_path,
                                       expected_sha256=member_pin, preview=False)
                self.assertEqual(inspected["sha256"], member_pin)
                for args, code in (
                    ({"scope": "release", "path": work}, "unauthorized_path"),
                    ({"scope": "release", "path": inactive_root}, "inactive_release"),
                    ({"scope": "candidate", "path": f"{work}/../Travel Kit"}, "invalid_selector"),
                    ({"scope": "candidate", "path": f"{work}/Batch 4/Lid View/case-r04.png"}, "path_unavailable"),
                    ({"scope": "asset", "asset_id": "props/unmapped.png"}, "unmapped_asset"),
                ):
                    blocked = await session.call_tool("discover_artifacts", args)
                    self.assertTrue(blocked.is_error)
                    self.assertEqual(blocked.structured_content["code"], code)
            self.assertEqual({p: p.read_bytes() for p in root.rglob("*") if p.is_file()}, before)

        async with self.session() as session:
            context = (await session.call_tool("get_context", {"detail": "full"})).structured_content
            self.assertEqual(set(context["tools"]), DISCOVERY_TOOLS)
            self.assertFalse(context["capabilities"]["discovery"]["available"])
            self.assertTrue(context["job_retention"]["reason"])

    async def test_t19_completed_archive_sidecar_readback(self):
        for extension in ("json", "xmp"):
            with self.subTest(extension=extension), TemporaryDirectory() as directory:
                await self.check_archive_sidecar_readback(Path(directory), extension)

    async def check_archive_sidecar_readback(self, root, extension):
        provision_fixture(root, root, "tcp-archive")
        config_path = root / "project.json"
        config = json.loads(config_path.read_bytes())
        project, job = Path(config["project_root"]), root / "job"
        work = "Working/Travel Kit"
        asset = "old_v.1.1-r03.png"
        apple = "._" + asset
        ordinary_sidecar = f"{asset}.{extension}"
        if extension == "xmp":
            (project / work / f"{asset}.json").unlink()
            (project / work / ordinary_sidecar).write_bytes(b"<metadata>opaque XMP</metadata>")
        initial = {
            name: (project / work / name).read_bytes() for name in (asset, apple, ordinary_sidecar)
        }

        async with self.session("--edit-root", str(job), "--project-config", str(config_path)) as session:
            tools = {tool.name: tool for tool in (await session.list_tools()).tools}
            self.assertEqual(set(tools), ROOT_TOOLS | BOUND_TOOLS)
            self.assertIn("archive_sidecar", tools["inspect_file"].output_schema["properties"]["file_type"]["enum"])

            async def call(tool, **arguments):
                response = await session.call_tool(tool, arguments)
                self.assertFalse(response.is_error, response)
                return response

            plan = (await call(
                "prepare_candidates", project_id=config["project_id"], release_root="Props/Travel Kit",
                candidates_root=work, archive_names=[asset],
            )).structured_content
            self.assertEqual(plan["status"], "planned")
            completed = (await call("prepare_candidates", **plan["write_arguments"])).structured_content
            self.assertEqual((completed["status"], completed["verification"]), ("completed", "verified"))
            self.assertEqual(completed["verified_archive_count"], 3)
            rows = {row["filename"]: row for row in completed["files"]}
            self.assertEqual(set(rows), set(initial))
            archive = completed["archive_path"]
            for name, row in rows.items():
                with self.subTest(name=name):
                    path = row["archived_path"]
                    digest = sha256(initial[name]).hexdigest()
                    self.assertEqual((path, row["source_sha256"]), (f"{archive}/{name}", digest))
                    self.assertFalse((project / row["source_path"]).exists())
                    result = await call(
                        "inspect_file", root="project", path=path, expected_sha256=digest, preview=False,
                    )
                    data = result.structured_content
                    self.assertEqual((data["path"], data["sha256"], data["byte_count"]),
                                     (path, digest, len(initial[name])))
                    if name == apple or (extension == "xmp" and name == ordinary_sidecar):
                        self.assertEqual(data["file_type"], "archive_sidecar")
                        self.assertEqual(set(data), {"schema_version", "root", "path", "file_type", "sha256", "byte_count"})
                        self.assertEqual([block.type for block in result.content], ["text"])

            async def blocked(code, **arguments):
                response = await session.call_tool("inspect_file", {
                    "root": "project", "path": rows[apple]["archived_path"], "preview": False, **arguments,
                })
                self.assertTrue(response.is_error, response)
                self.assertEqual(response.structured_content["code"], code)
                self.assertTrue(response.structured_content["message"])

            (project / archive / ".hidden.png").write_bytes(initial[asset])
            (project / archive / "._unindexed.png").write_bytes(initial[apple])
            (project / work / apple).write_bytes(initial[apple])
            (job / archive).mkdir(parents=True)
            (job / archive / apple).write_bytes(initial[apple])
            for arguments, code in (
                ({"preview": True}, "archive_sidecar_metadata_only"),
                ({"pixels": [[0, 0]]}, "archive_sidecar_metadata_only"),
                ({"crop": [0, 0, 1, 1]}, "archive_sidecar_metadata_only"),
                ({"expected_sha256": "0" * 64}, "hash_mismatch"),
                ({"path": f"{archive}/.hidden.png"}, "forbidden_path"),
                ({"path": f"{archive}/._unindexed.png"}, "archive_sidecar_unverified"),
                ({"path": f"{work}/{apple}"}, "forbidden_path"),
                ({"path": f"{archive}/../{apple}"}, "forbidden_path"),
                ({"root": "job"}, "forbidden_path"),
            ):
                await blocked(code, **arguments)

            archived = project / rows[apple]["archived_path"]
            archived.write_bytes(b"changed")
            await blocked("hash_mismatch")
            archived.unlink()
            archived.symlink_to(project / work / apple)
            await blocked("forbidden_path")
            archived.unlink()
            archived.write_bytes(initial[apple])
            marker = project / archive / "PREPARE_COMPLETE.json"
            marker.write_text("{}", encoding="utf-8")
            await blocked("archive_sidecar_unverified")

    async def test_t02_t03_t20_bound_inspection(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            provision_fixture(root, root, "tcp-inspection")
            fixtures = json.loads((root / "fixture.json").read_bytes())
            evidence = b'{"changed_pixels":2,"off_mask_changed_pixels":0}'
            markdown = "# Review\nSynthetic fixture.\n".encode()
            (root / "job/fixtures/evidence.json").write_bytes(evidence)
            (root / "job/fixtures/review.md").write_bytes(markdown)
            before = {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}
            async with self.session("--edit-root", str(root / "job"), "--project-config", str(root / "project.json")) as session:
                tools = {tool.name: tool for tool in (await session.list_tools()).tools}
                self.assertEqual(set(tools), ROOT_TOOLS | BOUND_TOOLS)
                for tool in tools.values():
                    with self.subTest(schema=tool.name):
                        Draft202012Validator.check_schema(tool.input_schema)
                        if tool.output_schema is not None:
                            Draft202012Validator.check_schema(tool.output_schema)
                self.assertIsNotNone(tools["inspect_file"].output_schema)
                self.assertTrue(tools["inspect_file"].annotations.read_only_hint)
                self.assertEqual(tools["inspect_file"].input_schema["properties"]["magnification"]["type"], "integer")
                context = (await session.call_tool("get_context", {})).structured_content
                self.assertEqual(context["path_bases"]["inspect_file.job"], "job_root")
                self.assertEqual(context["path_bases"]["inspect_file.project"], "project_root")
                guide_call = context["guide_calls"]["inspect_file"]
                guide = await session.call_tool(guide_call["name"], guide_call["arguments"])
                self.assertEqual(guide.structured_content["status"], "available")

                async def inspect(scope, pin, **options):
                    result = await session.call_tool("inspect_file", {
                        "root": scope, "path": pin["path"], "expected_sha256": pin["sha256"], **options,
                    })
                    self.assertFalse(result.is_error, result)
                    data = result.structured_content
                    self.assertEqual((data["root"], data["path"], data["sha256"]), (scope, pin["path"], pin["sha256"]))
                    self.assertEqual(data["byte_count"], len(before[root / scope / pin["path"]]))
                    self.assertNotIn(directory, str(data))
                    return data, [block for block in result.content if block.type == "image"]

                data, blocks = await inspect("project", fixtures["references"][0], pixels=[[1.0, 0]])
                self.assertEqual(data["image"]["samples"][0]["value"], [200, 80, 16, 128])
                self.assertEqual(len(blocks), 1)
                self.assertEqual(blocks[0].mime_type, "image/png")
                with Image.open(BytesIO(b64decode(blocks[0].data))) as image:
                    self.assertEqual((image.mode, image.size), ("RGBA", (3, 2)))

                replay = fixtures["offline_replay"]
                data, blocks = await inspect(
                    "job", replay["patch_ref"], crop=[4, 3, 7, 5], magnification=2, pixels=[[6, 3]],
                )
                self.assertEqual(data["image"]["samples"][0]["value"], [200, 80, 16, 0])
                self.assertEqual((data["preview"]["box"], data["preview"]["origin"]), ([4, 3, 7, 5], [4, 3]))
                crop_bytes = b64decode(blocks[0].data)
                self.assertEqual(sha256(crop_bytes).hexdigest(), data["preview"]["sha256"])
                with Image.open(BytesIO(crop_bytes)) as image:
                    self.assertEqual(image.size, (6, 4))
                    pixel_pin = sha256(b"character-mcp-pixels-v1\0RGBA\0"
                                       + bytes.fromhex("0000000600000004") + image.tobytes()).hexdigest()
                    self.assertEqual(data["preview"]["pixel_sha256"], pixel_pin)
                    expected_alpha = ((255, 128, 0), (64, 255, 255))
                    self.assertEqual(
                        [image.getpixel((x, y)) for y in range(image.height) for x in range(image.width)],
                        [(200, 80, 16, expected_alpha[y // 2][x // 2]) for y in range(4) for x in range(6)],
                    )

                data, blocks = await inspect("job", replay["mask_ref"], pixels=[[4, 3], [6, 3]], preview=False)
                self.assertEqual([sample["value"] for sample in data["image"]["samples"]], [255, 0])
                self.assertEqual(blocks, [])
                for scope, pin in [
                    ("job", {"path": "fixtures/evidence.json", "sha256": sha256(evidence).hexdigest()}),
                    ("project", fixtures["lifecycle"]["release"]["active_manifest"]),
                ]:
                    data, blocks = await inspect(scope, pin)
                    self.assertEqual(data["json"], json.loads(before[root / scope / pin["path"]]))
                    self.assertEqual(blocks, [])
                data, blocks = await inspect(
                    "job", {"path": "fixtures/review.md", "sha256": sha256(markdown).hexdigest()},
                )
                self.assertEqual(data["markdown"], markdown.decode())
                self.assertEqual(blocks, [])

                for path, options, code in [
                    (replay["patch_ref"]["path"], {"expected_sha256": "0" * 64}, "hash_mismatch"),
                    ("../project/secret.png", {}, "forbidden_path"),
                ]:
                    error = await session.call_tool("inspect_file", {"root": "job", "path": path, **options})
                    self.assertTrue(error.is_error)
                    self.assertEqual(error.structured_content["code"], code)
                    self.assertNotIn(directory, error.content[0].text)
                wrong_type = await session.call_tool("inspect_file", {
                    "root": "job", "path": replay["patch_ref"]["path"], "pixels": [[4.5, 3]],
                })
                self.assertTrue(wrong_type.is_error)
            self.assertEqual({path: path.read_bytes() for path in root.rglob("*") if path.is_file()}, before)

    async def test_r02_color_and_encoded_inspection(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            provision_fixture(root, root, "tcp-color")
            job = root / "job"
            size = (2, 1)

            def pin(name, image, **options):
                path = job / name
                image.save(path, **options)
                return {"path": name, "sha256": sha256(path.read_bytes()).hexdigest()}

            def tags(*, srgb=None, gamma=None, chromaticity=None, cicp=None):
                metadata = PngImagePlugin.PngInfo()
                if srgb is not None:
                    metadata.add(b"sRGB", bytes([srgb]))
                if gamma is not None:
                    metadata.add(b"gAMA", pack(">I", gamma))
                if chromaticity is not None:
                    metadata.add(b"cHRM", pack(">8I", *chromaticity))
                if cicp is not None:
                    metadata.add(b"cICP", bytes(cicp))
                return metadata

            canonical = (31270, 32900, 64000, 33000, 30000, 60000, 15000, 6000)
            image = Image.new("RGBA", size, (128, 64, 32, 127))
            image.putpixel((1, 0), (0, 0, 0, 0))
            donor = pin("donor.png", image)
            base = pin("base.png", image, pnginfo=tags(srgb=0, gamma=45455, chromaticity=canonical))
            alternate = pin("alternate.png", image, pnginfo=tags(srgb=3))
            different_geometry = pin("other-canvas.png", Image.new("RGB", (4, 3)),
                                     pnginfo=tags(srgb=0, gamma=45455, chromaticity=canonical))
            bad_gamma = pin("gamma.png", image, pnginfo=tags(srgb=0, gamma=100000))
            bad_chrm = pin("chrm.png", image, pnginfo=tags(srgb=0, chromaticity=(*canonical[:-1], 6001)))
            gamma_only = pin("legacy.png", image, pnginfo=tags(gamma=100000))
            cicp = pin("cicp.png", image, pnginfo=tags(cicp=(12, 13, 0, 1)))
            bad_cicp = pin("bad-cicp.png", image, pnginfo=tags(cicp=(12, 13, 1, 1)))
            short_cicp = pin("short-cicp.png", image, pnginfo=tags(cicp=(12, 13, 0)))
            mask = pin("permission.png", Image.new("L", size, 255))
            wide = pin("large.png", Image.new("RGBA", (2049, 2048)), compress_level=0)
            malformed = job / "bad.png"
            malformed.write_bytes((job / "donor.png").read_bytes()[:32])
            unsupported = pin("gray.png", Image.new("I;16", size))
            palette = Image.new("P", size)
            palette.putpalette([0, 0, 0, 255, 0, 0])
            indexed = pin("indexed.png", palette, bits=1, transparency=b"\xff\x80")

            # Keep sRGB primaries and replace the three tone curves with identity.
            profile = bytearray(ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())
            for index in range(unpack_from(">I", profile, 128)[0]):
                position = 132 + 12 * index
                kind, offset, _ = unpack_from(">4sII", profile, position)
                if kind in {b"rTRC", b"gTRC", b"bTRC"}:
                    profile[position + 8:position + 12] = pack(">I", 16)
                    profile[offset:offset + 16] = pack(">4sIII", b"para", 0, 0, 65536)
            tagged = pin("linear.png", image, icc_profile=bytes(profile))
            icc_gamma = pin("icc-gamma.png", image, icc_profile=bytes(profile), pnginfo=tags(gamma=100000))
            icc_chrm = pin("icc-chrm.png", image, icc_profile=bytes(profile), pnginfo=tags(chromaticity=canonical))
            icc_both = pin("icc-both.png", image, icc_profile=bytes(profile),
                           pnginfo=tags(gamma=100000, chromaticity=canonical))
            icc_bad_chrm = pin("icc-bad-chrm.png", image, icc_profile=bytes(profile),
                               pnginfo=tags(chromaticity=(0,) * 8))
            icc_bad_gamma = pin("icc-bad-gamma.png", image, icc_profile=bytes(profile), pnginfo=tags(gamma=0))
            broken_icc = pin("broken-icc.png", image, icc_profile=b"bad profile")
            broken_fallback = pin("broken-fallback.png", image, icc_profile=b"bad profile", pnginfo=tags(gamma=100000))
            lab_profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("LAB")).tobytes()
            lab_fallback = pin("lab-fallback.png", image, icc_profile=lab_profile, pnginfo=tags(gamma=100000))
            icc_png = (job / icc_gamma["path"]).read_bytes()
            srgb_chunk = b"sRGB\0"
            mixed_png = icc_png[:33] + pack(">I", 1) + srgb_chunk + pack(">I", crc32(srgb_chunk)) + icc_png[33:]
            (job / "mixed.png").write_bytes(mixed_png)
            mixed = {"path": "mixed.png", "sha256": sha256(mixed_png).hexdigest()}
            before = {path: path.read_bytes() for path in job.glob("*.png")}

            async with self.session("--edit-root", str(job), "--project-config", str(root / "project.json")) as session:
                async def call(tool, **arguments):
                    result = await session.call_tool(tool, arguments)
                    self.assertFalse(result.is_error, result.content)
                    return result.structured_content

                async def inspect(ref, **options):
                    return await call("inspect_file", root="job", path=ref["path"],
                                      expected_sha256=ref["sha256"], **options)

                async def normalize(source, target=base, **options):
                    return await call("normalize_image_color", source=source, target=target, **options)

                header = (await inspect(base, mode="header"))["png_header"]
                self.assertEqual((header["bit_depth"], header["color_type"], header["alpha_representation"]),
                                 (8, 6, "channel"))
                self.assertEqual((header["srgb_intent"], header["gamma"]), (0, 0.45455))
                self.assertEqual(header["chromaticity"], [value / 100000 for value in canonical])
                self.assertEqual(header, (await inspect(base, preview=False))["image"]["png_header"])
                indexed_header = (await inspect(indexed, mode="header"))["png_header"]
                self.assertEqual((indexed_header["color_type"], indexed_header["bit_depth"],
                                  indexed_header["alpha_representation"]), (3, 1, "palette"))
                for mode in ("hash", "header"):
                    result = await session.call_tool("inspect_file", {
                        "root": "job", "path": wide["path"], "expected_sha256": wide["sha256"], "mode": mode,
                    })
                    self.assertFalse(result.is_error, result.content)
                    self.assertEqual([block.type for block in result.content], ["text"])
                    self.assertNotIn("image", result.structured_content)
                    self.assertNotIn("pixel_sha256", result.structured_content)
                    self.assertTrue(result.structured_content["notices"])
                self.assertEqual((await inspect(wide, mode="header"))["png_header"]["width"], 2049)
                self.assertNotIn("png_header", await inspect(wide, mode="hash"))
                self.assertEqual((await inspect(tagged, mode="header"))["png_header"]["icc_profile"],
                                 {"bytes": len(profile), "sha256": sha256(profile).hexdigest()})
                await inspect({"path": "bad.png", "sha256": sha256(malformed.read_bytes()).hexdigest()}, mode="hash")
                for path, options, code in (
                    ("bad.png", {"mode": "header"}, "invalid_content"),
                    ("large.png", {}, "oversize"),
                    ("large.png", {"mode": "hash", "expected_sha256": "0" * 64}, "hash_mismatch"),
                    ("large.png", {"mode": "header", "pixels": [[0, 0]]}, "invalid_region"),
                ):
                    result = await session.call_tool("inspect_file", {"root": "job", "path": path, **options})
                    self.assertTrue(result.is_error)
                    self.assertEqual(result.structured_content["code"], code)
                for source, options, reason in (
                    (donor, {}, "untagged"), (base, {"source_assumption": "srgb"}, "untagged"),
                    (bad_gamma, {}, "contradicts"), (bad_chrm, {}, "contradicts"),
                    (unsupported, {}, "8-bit RGB"), (bad_cicp, {}, "valid range flag"),
                    (short_cicp, {}, "valid declaration chunk lengths"),
                    (broken_icc, {}, "valid RGB ICC"), (mixed, {}, "mixed ICC"),
                    (broken_fallback, {}, "valid RGB ICC"), (lab_fallback, {}, "RGB color space"),
                    (icc_bad_chrm, {}, "valid cHRM"), (icc_bad_gamma, {}, "positive gamma"),
                    ({**donor, "sha256": "0" * 64}, {}, "SHA-256"),
                ):
                    failure = await session.call_tool("normalize_image_color", {
                        "source": source, "target": base, **options,
                    })
                    self.assertTrue(failure.is_error, (source, failure.structured_content))
                    self.assertIn(reason, failure.structured_content["message"])

                for source_pin, target_pin, key, values, reason in (
                    (gamma_only, base, "gamma", (1.0, 0.45455), "standalone"),
                    (icc_gamma, tagged, "gamma", (1.0, None), "ICC with gAMA/cHRM fallback"),
                    (tagged, icc_chrm, "chromaticity", (None, header["chromaticity"]), "ICC with gAMA/cHRM fallback"),
                    (icc_both, icc_both, None, None, "ICC with gAMA/cHRM fallback"),
                    (base, cicp, "cicp", (None, [12, 13, 0, 1]), "cICP"),
                    (cicp, cicp, None, None, "cICP"),
                ):
                    compared = await normalize(source_pin, target_pin)
                    self.assertEqual(compared["status"], "compared")
                    self.assertIn(reason, compared["blocked_reason"])
                    self.assertTrue({"source", "target", "metadata_mismatches"} <= compared.keys())
                    self.assertFalse({"output", "write_arguments", "plan_sha256", "artifact"} & compared.keys())
                    if key is not None:
                        self.assertIn(dict(field=key, source=values[0], target=values[1]),
                                      compared["metadata_mismatches"])
                    else:
                        self.assertEqual(compared["metadata_mismatches"], [])
                    failure = await session.call_tool("normalize_image_color", {
                        "source": source_pin, "target": target_pin, "execution": "write",
                        "expected_plan_sha256": "0" * 64,
                    })
                    self.assertTrue(failure.is_error)
                    self.assertIn(reason, failure.structured_content["message"])

                relabel = await normalize(donor, source_assumption="srgb")
                conversion = await normalize(tagged)
                self.assertEqual(relabel["metadata_mismatches"], [
                    {"field": key, "source": None, "target": header[key]}
                    for key in ("srgb_intent", "gamma", "chromaticity")
                ])
                self.assertIn({"field": "icc_profile", "source": {"bytes": len(profile), "sha256": sha256(profile).hexdigest()},
                               "target": None}, conversion["metadata_mismatches"])
                self.assertEqual((relabel["method"], relabel["changed_rgb_pixels"]), ("relabel", 0))
                self.assertEqual(relabel["source"]["pixel_sha256"], relabel["output"]["pixel_sha256"])
                self.assertNotEqual(relabel["source"]["sha256"], relabel["output"]["sha256"])
                self.assertEqual((await normalize(base, alternate))["method"], "relabel")
                self.assertEqual((await normalize(base, base))["method"], "unchanged")
                geometry = await normalize(base, different_geometry)
                self.assertEqual(geometry["method"], "unchanged")
                self.assertEqual({row["field"] for row in geometry["metadata_mismatches"]},
                                 {"width", "height", "alpha_representation", "color_type"})
                self.assertEqual(geometry["output"]["png_header"], header)
                self.assertEqual((conversion["method"], conversion["changed_rgb_pixels"]), ("icc_conversion", 1))
                self.assertNotEqual(conversion["source"]["pixel_sha256"], conversion["output"]["pixel_sha256"])
                self.assertFalse((job / "artifact-packets").exists())
                stale = await session.call_tool("normalize_image_color", {
                    **relabel["write_arguments"], "target": alternate,
                })
                self.assertTrue(stale.is_error)
                self.assertFalse((job / "artifact-packets").exists())
                for plan in (relabel, conversion):
                    written = await call("normalize_image_color", **plan["write_arguments"])
                    self.assertEqual(written["status"], "verified")
                    self.assertEqual(written, await call("normalize_image_color", **plan["write_arguments"]))
                    artifact = written["artifact"]
                    report = await inspect(artifact, preview=False, pixels=[[0, 0], [1, 0]])
                    self.assertEqual(report["image"]["pixel_sha256"], plan["output"]["pixel_sha256"])
                    self.assertEqual(report["image"]["png_header"], header)
                    samples = report["image"]["samples"]
                    self.assertEqual(samples[1]["value"], [0, 0, 0, 0])
                    expected = [128, 64, 32, 127] if plan is relabel else [188, 137, 99, 127]
                    self.assertEqual(samples[0]["value"], expected)
                    await call("prepare_donor", base=base, donor=artifact, permission=mask,
                               source_feature=mask, donor_feature=mask)
            self.assertEqual({path: path.read_bytes() for path in before}, before)

    async def test_travel_kit_pilot_over_validation_tcp(self):
        guide = SERVER.parent / "docs/mcp-guides/pilot-phase-4-acceptance.md"
        examples = {
            label: json.loads(block)
            for label, block in re.findall(
                r"<!-- phase-1:(\w+) -->\n```json\n(.*?)\n```", guide.read_text(), re.S,
            )
        }
        with TemporaryDirectory() as directory:
            async with asyncio.timeout(30), self.server_url(
                "--storage-root", directory, "--server-version", "pilot-test",
                entrypoint=SERVER.with_name("validation_server.py"),
            ) as url:
                bootstrap = url.removesuffix("/mcp") + "/character-validation/mcp"
                async with (
                    streamable_http_client(bootstrap) as (read, write),
                    ClientSession(read, write) as session,
                ):
                    await session.initialize()
                    self.assertEqual(
                        {tool.name for tool in (await session.list_tools()).tools},
                        {"get_context", "open_validation_run"},
                    )
                    boot = await session.call_tool("get_context", {})
                    self.assertFalse(boot.is_error, boot)
                    self.assertEqual(boot.structured_content["bootstrap_endpoint"], bootstrap)
                    opened = await session.call_tool(**boot.structured_content["first_call"])
                    self.assertFalse(opened.is_error, opened)
                run = opened.structured_content

                async with (
                    streamable_http_client(run["endpoint"]) as (read, write),
                    ClientSession(read, write) as session,
                ):
                    await session.initialize()
                    schemas = {tool.name: tool.input_schema for tool in (await session.list_tools()).tools}
                    values = {}

                    def resolve(value):
                        if isinstance(value, dict):
                            return {name: resolve(item) for name, item in value.items()}
                        if isinstance(value, list):
                            return [resolve(item) for item in value]
                        if isinstance(value, str) and value.startswith("@"):
                            item = values
                            for field in value[1:].split("."):
                                item = item[field]
                            return item
                        return value

                    async def call(name, arguments, *, error=False):
                        arguments = resolve(arguments)
                        Draft202012Validator(schemas[name]).validate(arguments)
                        result = await session.call_tool(name, arguments)
                        self.assertEqual(bool(result.is_error), error, result)
                        return result

                    context = (await call(**run["first_call"])).structured_content
                    self.assertEqual(context["binding"]["environment"], "validation")
                    self.assertEqual(context["server_version"], "pilot-test")
                    self.assertEqual(set(context["tools"]), set(schemas))
                    for selector in ("get_fixture_manifest", "inspect_file", "protected_edit", "export_job_results"):
                        result = await call(**context["guide_calls"][selector])
                        self.assertEqual(result.structured_content["status"], "available")
                    full = values["C"] = (await call("get_context", {"detail": "full"})).structured_content
                    self.assertEqual(full["capabilities"]["record"]["tool"], "record_edit")
                    self.assertEqual(context["path_bases"]["publish_approved_set.with_project_id"], "project_root")
                    fixture = values["F"] = (await call("get_fixture_manifest", {})).structured_content
                    self.assertEqual(fixture["run_id"], run["run_id"])
                    output = await self.check_travel_kit_pilot(call, values, examples)
                folder = Path(directory) / run["run_id"]
                await self.check_travel_kit_lifecycle(folder, context["binding"]["project_id"], fixture, output)

    async def check_travel_kit_pilot(self, call, values, examples):
        fixture = values["F"]
        pilot = fixture["pilot"]

        async def inspect(root, ref, **options):
            result = await call("inspect_file", {
                "root": root, "path": ref["path"], "expected_sha256": ref["sha256"], **options,
            })
            self.assertEqual(result.structured_content["sha256"], ref["sha256"])
            self.assertEqual(result.structured_content["path"], ref["path"])
            return result.structured_content

        def png(result, index, pin):
            block = result.content[index]
            self.assertEqual((block.type, block.mime_type), ("image", "image/png"))
            data = b64decode(block.data, validate=True)
            self.assertEqual(sha256(data).hexdigest(), pin)
            with Image.open(BytesIO(data), formats=["PNG"]) as image:
                return image.copy()

        crop_args = examples["crop"]
        magnified = await call("inspect_file", crop_args)
        native = await call("inspect_file", {**crop_args, "magnification": 1})
        expected_crop = [
            (0, 0, 0, 0), (240, 16, 192, 255), (240, 16, 192, 255),
            (200, 120, 20, 255), (200, 120, 20, 128), (240, 16, 192, 255),
        ]
        for reply, scale in ((native, 1), (magnified, 2)):
            result = reply.structured_content
            self.assertEqual(result["preview"]["origin"], [2, 1])
            self.assertEqual(result["sha256"], pilot["job"]["raw_donor"]["sha256"])
            self.assertEqual([row["value"] for row in result["image"]["samples"]],
                             [[200, 120, 20, 128], [240, 16, 192, 255]])
            image = png(reply, 1, result["preview"]["sha256"])
            self.assertEqual((image.mode, image.size), ("RGBA", (3 * scale, 2 * scale)))
            for y in range(image.height):
                for x in range(image.width):
                    self.assertEqual(image.getpixel((x, y)), expected_crop[(y // scale) * 3 + x // scale])
        wrong = await call("inspect_file", {
            **crop_args, "expected_sha256": "@F.negative_requests.wrong_sha256",
        }, error=True)
        self.assertEqual(wrong.structured_content["code"], "hash_mismatch")

        base = await inspect("project", pilot["project_base"])
        self.assertEqual(base["sha256"], pilot["job"]["base"]["sha256"])
        self.assertEqual((base["image"]["mode"], base["image"]["width"], base["image"]["height"]), ("RGBA", 7, 5))
        for name, samples in {
            "permission": [0, 255, 255], "refined_permission": [255, 255, 255],
            "exclusion": [0, 0, 255], "source_feature": [255, 255, 0],
            "donor_feature": [0, 255, 0], "deliberate_preservation": [0, 0, 0],
            "restoration_region": [255, 0, 0], "opacity": [255, 128, 255],
        }.items():
            mask = await inspect("job", pilot["job"][name], pixels=[[5, 2], [3, 2], [3, 1]])
            self.assertEqual([row["value"] for row in mask["image"]["samples"]], samples)
        expectations = await inspect("job", pilot["expectations_ref"])
        self.assertEqual(expectations["json"], pilot["expectations"])
        prop = fixture["lifecycle"]["prop_release"]
        manifest = await inspect("project", prop["active_manifest"])
        self.assertEqual([row["member_id"] for row in manifest["json"]["members"]], ["case", "strap", "latch"])
        self.assertEqual((prop["release_root"], prop["candidates_root"]), ("Props/Travel Kit", "Working/Travel Kit"))

        overlay_only = {key: value for key, value in examples["preview"].items()
                        if key not in {"include_proposed", "include_difference", "review_boxes"}}
        incoming = await call("protected_edit", {**overlay_only, "donor_path": "@F.pilot.job.raw_donor.path"})
        coverage = incoming.structured_content["donor_coverage"]
        self.assertEqual(coverage["meaningful_pixels"], 2)
        for key in ("outside_permission", "over_exclusions"):
            self.assertEqual(coverage[key], {"pixels": 0, "bbox": None})
        self.assertNotIn("artifacts", incoming.structured_content)
        self.assertEqual([block.type for block in incoming.content], ["text", "image"])

        for case, changed in (("initial", 4), ("restored", 5)):
            expected = pilot["expectations"][case]
            digest = expected["decoded_pixel_sha256"]
            points = [[int(axis) for axis in point.split(",")] for point in expected["samples"]]
            refs = pilot["job"]
            permission = refs["permission" if case == "initial" else "refined_permission"]
            prepared = (await call("prepare_donor", {
                "base": refs["base"], "donor": refs["raw_donor"], "permission": permission,
                "source_feature": refs["source_feature"], "donor_feature": refs["donor_feature"],
                "preservation": refs["deliberate_preservation"], "exclusions": refs["exclusion"],
                "matte": refs["opacity"], "restoration": "solid_color", "solid_color": "#14283c",
                "external_restoration": refs["restoration_region"], "strict": case == "restored",
            })).structured_content
            unresolved = {"pixels": 1, "bbox": [5, 2, 6, 3]} if case == "initial" else {"pixels": 0, "bbox": None}
            self.assertEqual(prepared["regions"]["unresolved"], unresolved)
            next_call = prepared["next_call"]
            self.assertEqual(next_call["proposed_pixel_sha256"], digest)
            args = {**next_call["arguments"], "include_difference": True, "review_boxes": [[0, 0, 6, 3]]}
            preview = await call(next_call["name"], args)
            proposal = preview.structured_content
            self.assertEqual(proposal["input_sha256"], next_call["input_sha256"])
            self.assertEqual(proposal["status"], "awaiting_review")
            self.assertEqual(proposal["proposed_pixel_sha256"], digest)
            self.assertEqual(proposal["pixel_digest_version"], "character-mcp-pixels-v1")
            counts = dict(changed_rgb_pixels=changed, changed_pixels_outside=0,
                          changed_exclusion_pixels=0, changed_alpha_pixels=0)
            self.assertEqual(proposal["counts"], counts)
            self.assertEqual([row["role"] for row in proposal["artifacts"]], [
                "original", "overlay", "proposed", "comparison", "difference",
                "detail-1-original", "detail-1-proposed", "coverage_overlay",
            ])
            for artifact in proposal["artifacts"]:
                image = png(preview, artifact["content_index"], artifact["sha256"])
                self.assertEqual([*image.size], artifact["size"])
                saved = await inspect("job", artifact, preview=False)
                self.assertEqual(saved["image"]["pixel_sha256"], artifact["pixel_sha256"])
                if artifact["role"].startswith("detail-"):
                    self.assertEqual(artifact["box"], [0, 0, 6, 3])
                    self.assertEqual(image.size, (6, 3))
                if artifact["role"] == "proposed":
                    self.assertEqual(artifact["pixel_sha256"], digest)
                    self.assertEqual([list(image.getpixel(tuple(point))) for point in points],
                                     list(expected["samples"].values()))
            apply_args = {**args, "stage": "apply", "confirmed": True, "review_id": proposal["review_id"]}
            stale = await call("protected_edit", {**apply_args, "coverage_threshold": 17}, error=True)
            self.assertIn("fresh preview", stale.content[0].text)
            applied = (await call("protected_edit", apply_args)).structured_content
            self.assertEqual(applied["status"], "verified")
            self.assertEqual(applied["output_pixel_sha256"], digest)
            self.assertEqual(applied["counts"], counts)
            pin = {"path": applied["output_path"], "sha256": applied["output_sha256"]}
            observed = await inspect("job", pin, pixels=points)
            self.assertEqual(observed["image"]["pixel_sha256"], digest)
            self.assertEqual([row["value"] for row in observed["image"]["samples"]],
                             list(expected["samples"].values()))
            legacy = await call("inspect_fixture_file", {"root": "job", "path": pin["path"], "pixels": points})
            self.assertEqual(legacy.structured_content["image"]["pixel_sha256"], expected["raw_pixel_sha256"])
            self.assertEqual(legacy.structured_content["sha256"], pin["sha256"])
            actual = png(legacy, 1, pin["sha256"])
            oracle = await call("inspect_fixture_file", {
                "root": "job", "path": pilot["job"][f"expected_{case}"]["path"],
            })
            expected_image = png(oracle, 1, pilot["job"][f"expected_{case}"]["sha256"])
            self.assertEqual((actual.mode, actual.size), (expected_image.mode, expected_image.size))
            self.assertEqual(actual.tobytes(), expected_image.tobytes())

            donor = prepared["artifacts"]["prepared_donor"]
            replay = (await call("artifact_verify_replay", {
                "task_id": f"travel-kit-{case}", "check_kind": "offline_fixture",
                "recipe_id": "protected_composite_v1", "donor_blend": "alpha",
                "base_ref": refs["base"], "patch_ref": {key: donor[key] for key in ("path", "sha256")},
                "mask_ref": permission, "exclusions_ref": refs["exclusion"], "expected_ref": pin,
            })).structured_content
            self.assertEqual(replay["status"], "verified")
            self.assertTrue(replay["metrics"]["file_match"])
            self.assertTrue(replay["metrics"]["pixel_match"])
            self.assertEqual(replay["metrics"]["counts"], counts)

        ids = {key: values["C"][key] for key in ("project_id", "job_id")}
        values["Apply"] = applied
        plan = (await call("export_job_results", examples["export"])).structured_content
        self.assertEqual(plan["status"], "planned")
        receipt = (await call("export_job_results", plan["write_arguments"])).structured_content
        self.assertEqual(receipt["status"], "complete")
        output, = receipt["outputs"]
        self.assertEqual(output["state"], "verified")
        self.assertEqual(output["destination_sha256"], pin["sha256"])
        exported = await inspect("project", {"path": output["destination"], "sha256": pin["sha256"]}, pixels=points)
        self.assertEqual(exported["image"], observed["image"])
        retry = await call("export_job_results", plan["write_arguments"])
        self.assertEqual(retry.structured_content, receipt)
        comparison = next(row for row in proposal["artifacts"] if row["role"] == "comparison")
        evidence = prepared["evidence"]
        donor_ref = {"root": "job", **{key: evidence[key] for key in ("path", "sha256")}}
        await self.check_pilot_record_bundle(call, inspect, ids, pin, comparison, output, values["C"], donor_ref)
        self.assertEqual(await inspect("project", prop["active_manifest"]), manifest)
        return output

    async def check_travel_kit_lifecycle(self, folder, project_id, fixture, output):
        prop = fixture["lifecycle"]["prop_release"]
        prior = prop["active_manifest"]
        config = json.loads((folder / "project.json").read_bytes())
        config["allow_project_lifecycle"] = True
        config_path = folder / "lifecycle-project.json"
        config_path.write_text(json.dumps(config))
        candidate_pin = output["destination_sha256"]
        case = {
            "member_id": "case", "source_path": output["destination"], "sha256": candidate_pin,
            "source_revision": "r02", "published_filename": "case_v.1.2.png",
        }
        carry = [{
            "member_id": row["member_id"], "source_path": row["path"], "sha256": row["sha256"],
            "source_revision": row["source_revision"], "published_filename": f'{row["member_id"]}_v.1.2.png',
            "carry_forward": True,
        } for row in prop["members"][1:]]
        release = {"project_id": project_id, "release_root": prop["release_root"], "release_version": "v1.2"}
        async with self.session("--edit-root", str(folder / "job"), "--project-config", str(config_path)) as session:
            async def call(name, arguments):
                reply = await session.call_tool(name, arguments)
                self.assertFalse(reply.is_error, reply)
                return reply.structured_content

            async def inspect(path, pin):
                return await call("inspect_file", {"root": "project", "path": path, "expected_sha256": pin})

            plan = await call("prepare_approval_set", {
                **release, "candidates_path": prop["candidates_root"],
                "expected_current_manifest_sha256": prior["sha256"],
                "expected_member_ids": ["case", "strap", "latch"], "selection": [case, *carry],
            })
            self.assertEqual(plan["state"], "planned")
            packet = await call("prepare_approval_set", plan["write_arguments"])
            self.assertEqual(packet["state"], "completed")
            await inspect(packet["review_manifest_path"], packet["review_manifest_sha256"])
            await inspect(prior["path"], prior["sha256"])
            approval = {
                "mode": "caller_attested", "review_manifest_sha256": packet["review_manifest_sha256"],
                "release_version": release["release_version"], "date": "2026-01-03",
                "scope": "Disposable Travel Kit fixture", "intended_use": "Synthetic acceptance",
                "limitations": ["Fixture only"], "evidence_reference": "Synthetic Travel Kit approval",
            }
            publication = {
                **release, "publication_kind": "supersession",
                "expected_current_manifest_sha256": prior["sha256"],
                "review_manifest_path": packet["review_manifest_path"],
                "review_manifest_sha256": packet["review_manifest_sha256"],
            }
            draft = await call("publish_approved_set", publication)
            selector = {key: publication[key] for key in ("project_id", "release_root")}
            inputs = {key: value for key, value in publication.items() if key not in selector}
            intent = await call("plan_publication_intent", {**selector, "publication": inputs})
            self.assertEqual(intent["publication_intent"], draft["publication_review"])
            self.assertEqual(intent["publication_intent_sha256"], draft["publication_review_sha256"])
            approval["publication_review_sha256"] = draft["publication_review_sha256"]
            plan = await call("publish_approved_set", {**publication, "owner_approval": approval})
            self.assertEqual(plan["state"], "planned")
            result = await call("publish_approved_set", plan["write_arguments"])
            self.assertEqual(result["state"], "completed")
            self.assertEqual(await call("publish_approved_set", plan["write_arguments"]), result)
            active = await inspect(result["manifest_path"], result["new_manifest_sha256"])
            self.assertEqual({row["member_id"]: row["sha256"] for row in active["json"]["members"]}, {
                "case": candidate_pin, **{row["member_id"]: row["sha256"] for row in carry},
            })
            published = await inspect(f'{prop["release_root"]}/{case["published_filename"]}', candidate_pin)
            self.assertEqual(published["image"]["pixel_sha256"],
                             fixture["pilot"]["expectations"]["restored"]["decoded_pixel_sha256"])
            await inspect(result["archive"]["archived_manifest_path"], prior["sha256"])

    async def check_pilot_record_bundle(self, call, inspect, ids, candidate, comparison, output, context, donor_ref):
        async def record(args):
            plan = (await call("record_edit", args)).structured_content
            self.assertEqual(plan["status"], "planned")
            write = plan["write_arguments"]
            result = (await call("record_edit", write)).structured_content
            self.assertEqual(result["status"], "written")
            self.assertEqual((await call("record_edit", write)).structured_content, result)
            return result["record_ref"]

        comparison_ref = {"root": "job", **{key: comparison[key] for key in ("path", "sha256")}}
        args = {
            **ids, "record_id": "travel-kit-case", "version": 1,
            "provenance": {
                "phase": "applied", "candidate": {"root": "job", **candidate},
                "donor_history": [donor_ref], "review_evidence": [comparison_ref],
                "next_action": {"action": "export-evidence", "instruction": "Export the pinned candidate and comparison."},
            },
        }
        record_ref = await record(args)
        policy = context["authorized_destinations"]["evidence_bundles"]
        comparison_path = f'{policy["qc_root"]}/case-restored/{policy["groups"]["review"]}/comparison.png'
        plan = (await call("export_job_results", {
            **ids,
            "outputs": [
                {"role": "candidate", "job_path": candidate["path"], "destination": output["destination"],
                 "expected_sha256": candidate["sha256"]},
                {"role": "comparison", "job_path": comparison["path"], "destination": comparison_path,
                 "expected_sha256": comparison["sha256"], "group": "review"},
            ],
            "bundle": {"bundle_id": "case-restored", "record_ref": record_ref, "generate_markdown": True},
            "preview_roles": ["comparison", "candidate"],
        })).structured_content
        self.assertEqual(plan["status"], "planned")
        write = plan["write_arguments"]
        result = await call("export_job_results", write)
        receipt = result.structured_content
        self.assertEqual(receipt["status"], "complete")
        self.assertEqual([row["role"] for row in receipt["previews"]], ["comparison", "candidate"])
        self.assertEqual([block.type for block in result.content], ["text", "image", "image"])
        self.assertEqual(await call("export_job_results", write), result)
        refs = {
            row["role"]: {"root": "project", "path": row["destination"], "sha256": row["destination_sha256"]}
            for row in receipt["outputs"]
        }
        readback = {role: await inspect("project", ref, preview=False) for role, ref in refs.items()}
        index = readback["bundle-index"]["json"]
        self.assertEqual(index["record_ref"], record_ref)
        self.assertEqual(
            {row["role"]: (row["path"], row["sha256"]) for row in index["members"]},
            {role: (ref["path"], ref["sha256"]) for role, ref in refs.items() if role != "bundle-index"},
        )
        self.assertEqual(readback["edit-record"]["sha256"], record_ref["sha256"])
        self.assertIn(record_ref["sha256"], readback["edit-summary"]["markdown"])
        self.assertEqual(readback["candidate"]["sha256"], candidate["sha256"])
        latest = await record({
            **args, "version": 2, "previous_sha256": record_ref["sha256"],
            "provenance": {
                **args["provenance"], "phase": "exported", "export_pins": list(refs.values()),
                "next_action": {"action": "request-owner-review", "instruction": "Present the pinned bundle for review."},
            },
        })
        provenance = (await inspect("job", latest))["json"]["provenance"]
        self.assertEqual(provenance["export_pins"], list(refs.values()))
        self.assertEqual(provenance["next_action"]["action"], "request-owner-review")

    async def test_t17_external_overview_over_validation_tcp(self):
        with TemporaryDirectory() as directory:
            async with asyncio.timeout(20), self.server_url(
                "--storage-root", directory, entrypoint=SERVER.with_name("validation_server.py"),
            ) as url:
                bootstrap = url.removesuffix("/mcp") + "/character-validation/mcp"
                async with streamable_http_client(bootstrap) as (read, write), ClientSession(read, write) as session:
                    await session.initialize()
                    boot = await session.call_tool("get_context", {})
                    self.assertFalse(boot.is_error, boot)
                    opened = await session.call_tool(**boot.structured_content["first_call"])
                    self.assertFalse(opened.is_error, opened)
                run = opened.structured_content

                async with streamable_http_client(run["endpoint"]) as (read, write), ClientSession(read, write) as session:
                    await session.initialize()

                    async def call(name, arguments, *, error=None):
                        result = await session.call_tool(name, arguments)
                        if error is not None:
                            self.assertTrue(result.is_error, result)
                            self.assertIn(error, result.content[0].text)
                        else:
                            self.assertFalse(result.is_error, result)
                            return result.structured_content

                    async def inspect(ref):
                        result = await call("inspect_file", {
                            "root": "project", "path": ref["path"], "expected_sha256": ref["sha256"],
                        })
                        self.assertEqual(result["sha256"], ref["sha256"])
                        return result

                    async def absent(path):
                        result = await session.call_tool("inspect_file", {"root": "project", "path": path})
                        self.assertTrue(result.is_error, result)
                        self.assertEqual(result.structured_content["code"], "file_unavailable")

                    context = await call(**run["first_call"])
                    fixture = await call("get_fixture_manifest", {})
                    self.assertEqual(fixture["run_id"], run["run_id"])
                    external = fixture["lifecycle"]["external_overview"]
                    previous = external["active_manifest"]
                    old_overview = external["prior_overview"]
                    replacement = external["replacement"]
                    destination = replacement["published_path"]
                    prior = await inspect(previous)
                    self.assertEqual(prior["json"]["derived_overview"], old_overview)
                    await inspect(old_overview)
                    await inspect(external["prior_member"])
                    await inspect(external["candidate"])
                    await absent(destination)

                    review = {"project_id": context["binding"]["project_id"], **external["review"]}
                    plan = await call("prepare_approval_set", review)
                    self.assertEqual(plan["state"], "planned")
                    seal = await call("prepare_approval_set", plan["write_arguments"])
                    self.assertEqual(seal["state"], "completed")
                    sealed_ref = {"path": seal["review_manifest_path"], "sha256": seal["review_manifest_sha256"]}
                    sealed = (await inspect(sealed_ref))["json"]
                    self.assertEqual(sealed["state"], "pending_owner_review")
                    overview = sealed["overview"]
                    self.assertEqual((overview["path"], overview["sha256"]),
                                     (replacement["review_path"], replacement["sha256"]))
                    await inspect({"path": f'{seal["packet_path"]}/{overview["path"]}', "sha256": overview["sha256"]})

                    publish = {
                        "project_id": review["project_id"], "release_root": review["release_root"],
                        "release_version": review["release_version"], "publication_kind": "supersession",
                        "review_manifest_path": sealed_ref["path"], "review_manifest_sha256": sealed_ref["sha256"],
                        "expected_current_manifest_sha256": previous["sha256"], "derived_files": [replacement],
                    }
                    await call("publish_approved_set", {
                        **publish, "execution": "write", "expected_plan_sha256": "0" * 64,
                    }, error="Owner approval")
                    publish["owner_approval"] = {
                        "mode": "caller_attested", "review_manifest_sha256": sealed_ref["sha256"],
                        "release_version": review["release_version"], "date": "2026-01-01",
                        "scope": "Synthetic external overview fixture supersession", "intended_use": "Automated testing",
                        "limitations": ["Disposable fixture only"], "evidence_reference": "test-harness:T17",
                    }
                    ungranted = destination + ".extra.png"
                    await call("publish_approved_set", {**publish, "derived_files": [
                        {**replacement, "published_path": ungranted},
                    ]}, error="explicitly configured as an external derivative for this release")
                    member, = sealed["members"]
                    await call("publish_approved_set", {**publish, "derived_files": [
                        {**replacement, "review_path": member["review_copy_path"], "sha256": member["sha256"]},
                    ]}, error="operator-authorized external derivative SHA-256")
                    self.assertEqual(await inspect(previous), prior)
                    await inspect(old_overview)
                    await absent(ungranted)
                    await absent(destination)

                    draft = await call("publish_approved_set", {k: v for k, v in publish.items() if k != "owner_approval"})
                    publish["owner_approval"]["publication_review_sha256"] = draft["publication_review_sha256"]
                    plan = await call("publish_approved_set", publish)
                    self.assertEqual(plan["state"], "planned")
                    archive = plan["archive"]
                    self.assertEqual(archive["archived_manifest_sha256"], previous["sha256"])
                    archived_overview = archive["archived_files"][old_overview["path"]]
                    self.assertEqual(archived_overview, {
                        "archived_path": f'{archive["archive_path"]}/_project_relative/{old_overview["path"]}',
                        "sha256": old_overview["sha256"],
                    })
                    await absent(destination)
                    receipt = await call("publish_approved_set", plan["write_arguments"])
                    self.assertEqual(receipt["state"], "completed")
                    self.assertEqual(receipt["archive"], archive)
                    active = (await inspect({
                        "path": receipt["manifest_path"], "sha256": receipt["new_manifest_sha256"],
                    }))["json"]
                    self.assertEqual((active["status"], active["release_version"]), ("approved_active", "v1.2"))
                    self.assertEqual(active["derived_files"], [replacement])
                    published_member, = active["members"]
                    self.assertEqual(published_member["sha256"], external["candidate"]["sha256"])
                    await inspect({
                        "path": f'{review["release_root"]}/{published_member["published_filename"]}',
                        "sha256": published_member["sha256"],
                    })
                    await inspect({"path": destination, "sha256": replacement["sha256"]})
                    archived = await inspect({"path": archive["archived_manifest_path"], "sha256": previous["sha256"]})
                    self.assertEqual(archived["json"], prior["json"])
                    for original in (old_overview, external["prior_member"]):
                        record = archive["archived_files"][original["path"]]
                        self.assertEqual(record["sha256"], original["sha256"])
                        await inspect({"path": record["archived_path"], "sha256": original["sha256"]})
                        await absent(original["path"])
                    await inspect(external["candidate"])
                    await inspect(sealed_ref)
                    self.assertEqual(await call("publish_approved_set", plan["write_arguments"]), receipt)

    async def test_t20_legacy_inspection_over_validation_tcp(self):
        with TemporaryDirectory() as directory:
            async with self.server_url(
                "--storage-root", directory, entrypoint=SERVER.with_name("validation_server.py"),
            ) as url:
                bootstrap = url.removesuffix("/mcp") + "/character-validation/mcp"
                async with (
                    streamable_http_client(bootstrap) as (read, write),
                    ClientSession(read, write) as session,
                ):
                    await session.initialize()
                    opened = await session.call_tool("open_validation_run", {})
                    self.assertFalse(opened.is_error, opened)

                async with (
                    streamable_http_client(opened.structured_content["endpoint"]) as (read, write),
                    ClientSession(read, write) as session,
                ):
                    await session.initialize()
                    tools = {tool.name: tool for tool in (await session.list_tools()).tools}
                    legacy = tools["inspect_fixture_file"]
                    self.assertEqual(set(legacy.input_schema["properties"]), {"root", "path", "pixels"})
                    self.assertEqual(set(legacy.input_schema["required"]), {"root", "path"})
                    manifest = (await session.call_tool("get_fixture_manifest", {})).structured_content
                    pin = manifest["offline_replay"]["base_ref"]
                    args = {"root": "job", "path": pin["path"], "pixels": [[0, 0]]}
                    old = await session.call_tool("inspect_fixture_file", args)
                    new = await session.call_tool("inspect_file", {**args, "expected_sha256": pin["sha256"]})
                    self.assertFalse(old.is_error, old)
                    self.assertFalse(new.is_error, new)
                    self.assertEqual(old.structured_content["image"]["samples"], new.structured_content["image"]["samples"])
                    self.assertEqual(old.structured_content["image"]["pixel_sha256"], sha256(bytes([24, 48, 72]) * 99).hexdigest())
                    self.assertEqual(sha256(b64decode(old.content[1].data)).hexdigest(), pin["sha256"])

    async def test_alignment_review_and_comfy_status(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            Image.new("RGBA", (400, 200), (10, 20, 30, 255)).save(root / "source.png")
            async with self.session("--edit-root", directory, "--comfy-url", "http://127.0.0.1:1") as session:
                tools = (await session.list_tools()).tools
                self.assertCountEqual([tool.name for tool in tools], ROOT_TOOLS | {"comfy_generate"})

                alignment = await session.call_tool("align_reference", {
                    "source_path": "source.png",
                    "target_width": 400,
                    "target_height": 200,
                    "landmarks": [
                        {"source": [0, 0], "target": [2, 0]},
                        {"source": [399, 0], "target": [401, 0]},
                    ],
                })
                self.assertFalse(alignment.is_error, alignment)
                aligned = alignment.structured_content
                self.assertEqual(aligned["status"], "aligned")
                self.assertEqual(aligned["transform"], [[1, 0, 2], [0, 1, 0]])
                self.assertEqual(aligned["landmark_residuals"], [0, 0])

                review = await session.call_tool("review_images", {
                    "base_path": "source.png",
                    "result_path": aligned["output_path"],
                })
                self.assertFalse(review.is_error, review)
                evidence = review.structured_content
                self.assertEqual(evidence["verification"]["changed_pixels"], 400)
                artifacts = evidence["artifacts"]
                self.assertEqual(json.loads((root / artifacts["evidence_path"]).read_text()), evidence)
                preview = review.content[1]
                self.assertEqual((preview.type, preview.mime_type), ("image", "image/png"))
                with (
                    Image.open(BytesIO(b64decode(preview.data))) as thumbnail,
                    Image.open(root / artifacts["comparison"]["path"]) as full,
                ):
                    self.assertEqual(full.size, (808, 224))
                    self.assertEqual(thumbnail.size, (512, 142))

                key = "12345678-1234-4234-8234-123456789abc"
                status = await session.call_tool("comfy_generate", {
                    "action": "status", "submission_key": key,
                })
                self.assertFalse(status.is_error, status)
                self.assertEqual(status.structured_content["status"], "unknown")
                self.assertEqual(status.structured_content["submission_key"], key)

    async def test_protected_edit(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            base = Image.new("RGBA", (3, 1), (10, 20, 30, 40))
            donor = Image.new("RGBA", base.size, (1, 2, 3, 4))
            mask = Image.new("L", base.size)
            mask.putdata([255, 255, 0])
            exclusions = Image.new("L", base.size)
            exclusions.putdata([0, 255, 0])
            for name, image in (("base", base), ("donor", donor), ("mask", mask),
                                ("exclusions", exclusions)):
                image.save(root / f"{name}.png")
            initial = {file.name: file.read_bytes() for file in root.glob("*.png")}
            (root / "link.png").symlink_to(root / "mask.png")
            Image.new("L", (1, 1), 255).save(root / "small.png")
            Image.new("L", base.size, 128).save(root / "nonbinary.png")

            async with self.session("--edit-root", directory) as session:
                self.assertCountEqual([tool.name for tool in (await session.list_tools()).tools],
                                      ROOT_TOOLS)

                async def call(**overrides):
                    arguments = dict(stage="preview", base_path="base.png", mask_path="mask.png",
                                     exclusions_path="exclusions.png", color="#aabbcc")
                    return await session.call_tool("protected_edit", {**arguments, **overrides})

                for bad_mask in ("../mask.png", "link.png", "small.png", "nonbinary.png"):
                    self.assertTrue((await call(mask_path=bad_mask)).is_error)
                self.assertTrue((await call(stage="apply", confirmed=True)).is_error)
                preview = await call()
                self.assertFalse(preview.is_error, preview)
                self.assertEqual(preview.content[1].type, "image")
                review_id = preview.structured_content["review_id"]
                self.assertTrue((await call(stage="apply", confirmed=True, review_id=review_id,
                                            color="#aabbcd")).is_error)
                base.save(root / "base.png", compress_level=0)
                self.assertNotEqual((root / "base.png").read_bytes(), initial["base.png"])
                self.assertTrue((await call(stage="apply", confirmed=True, review_id=review_id)).is_error)
                (root / "base.png").write_bytes(initial["base.png"])
                self.assertEqual(list(root.glob("character-mcp-edit-*")), [])
                result = await call(stage="apply", confirmed=True, review_id=review_id)
                self.assertFalse(result.is_error, result)
                data = result.structured_content
                self.assertEqual(data["changed_pixels_outside"], 0)
                with Image.open(root / data["output_path"]) as image:
                    self.assertEqual(image.getpixel((0, 0)), (170, 187, 204, 40))
                    self.assertEqual(image.getpixel((1, 0)), base.getpixel((1, 0)))
                    self.assertEqual(image.getpixel((2, 0)), base.getpixel((2, 0)))

                donor_options = dict(color=None, donor_path="donor.png")
                preview = await call(**donor_options)
                self.assertFalse(preview.is_error, preview)
                result = await call(stage="apply", confirmed=True,
                                    review_id=preview.structured_content["review_id"], **donor_options)
                self.assertFalse(result.is_error, result)
                with Image.open(root / result.structured_content["output_path"]) as image:
                    self.assertEqual(image.getpixel((0, 0)), donor.getpixel((0, 0)))
                    self.assertEqual(image.getpixel((2, 0)), base.getpixel((2, 0)))
            for name, raw in initial.items():
                self.assertEqual((root / name).read_bytes(), raw)

    async def test_pinned_protected_edit_receipts(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            Image.new("RGB", (2, 1), "black").save(root / "base.png")
            Image.new("L", (2, 1), 255).save(root / "mask.png")
            server_args = ("--edit-root", directory, "--server-version", "gate-3-fixture")
            async with self.session(*server_args) as session:
                tool = next(tool for tool in (await session.list_tools()).tools if tool.name == "protected_edit")
                inputs = {"base_path": "base.png", "mask_path": "mask.png", "color": "#aabbcc"}
                preview_args = {**inputs, "stage": "preview", "save_review_receipt": True}
                Draft202012Validator(tool.input_schema).validate(preview_args)
                preview = await session.call_tool("protected_edit", preview_args)
                self.assertFalse(preview.is_error, preview)
                data = preview.structured_content
                Draft202012Validator(tool.output_schema).validate(data)
                review = data["review_receipt"]
                self.assertEqual(sha256((root / review["path"]).read_bytes()).hexdigest(), review["sha256"])
                apply_args = {
                    **inputs, "stage": "apply", "confirmed": True, "review_id": data["review_id"],
                    "review_receipt": review, "apply_key": data["apply_key"],
                    "owner_approval": {"scope": "reviewed_protected_edit", "review_sha256": review["sha256"],
                                       "evidence": "Exact fixture preview approved."},
                }
                Draft202012Validator(tool.input_schema).validate(apply_args)
                rejected = await session.call_tool("protected_edit", {**apply_args, "apply_key": "0" * 64})
                self.assertTrue(rejected.is_error)
                applied = await session.call_tool("protected_edit", apply_args)
                self.assertFalse(applied.is_error, applied)
                Draft202012Validator(tool.output_schema).validate(applied.structured_content)
                ref = applied.structured_content["apply_receipt"]
                raw = (root / ref["path"]).read_bytes()
                self.assertEqual(sha256(raw).hexdigest(), ref["sha256"])
                self.assertEqual(json.loads(raw)["build"]["server_version"], "gate-3-fixture")
            (root / "base.png").unlink()
            async with self.session(*server_args) as session:
                replay = await session.call_tool("protected_edit", apply_args)
                self.assertFalse(replay.is_error, replay)
                self.assertEqual(replay.structured_content, applied.structured_content)

    async def test_exact_protected_preview_t08_t12_t20(self):
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            root = workspace / "job"
            project = workspace / "project"
            root.mkdir()
            project.mkdir()
            config = workspace / "project.json"
            config.write_text(json.dumps({
                "project_id": "preview-project", "job_id": "preview-job", "project_root": str(project),
                "candidate_dirs": [], "qc_dirs": [], "revision_roots": [],
            }))
            base = Image.new("RGBA", (4, 1), (10, 20, 30, 0))
            donor = Image.new("RGBA", base.size, (210, 220, 230, 128))
            mask = Image.new("L", base.size)
            mask.putdata([255, 255, 0, 255])
            exclusions = Image.new("L", base.size)
            exclusions.putdata([0, 255, 0, 0])
            opacity = Image.new("L", base.size)
            opacity.putdata([128, 255, 255, 0])
            for name, image in (("base", base), ("donor", donor), ("mask", mask),
                                ("exclusions", exclusions), ("opacity", opacity)):
                image.save(root / f"{name}.png")

            expected = bytes([60, 70, 80, 0] + [10, 20, 30, 0] * 3)
            pin = sha256(b"character-mcp-pixels-v1\0RGBA\0"
                         + bytes.fromhex("0000000400000001") + expected).hexdigest()
            counts = dict(changed_rgb_pixels=1, changed_pixels_outside=0,
                          changed_exclusion_pixels=0, changed_alpha_pixels=0)
            async with self.session("--edit-root", str(root), "--project-config", str(config)) as session:
                tools = {tool.name: tool for tool in (await session.list_tools()).tools}
                self.assertEqual(set(tools), ROOT_TOOLS | BOUND_TOOLS)
                schema = tools["protected_edit"].input_schema
                self.assertEqual(set(schema["required"]), {"stage"})
                for stage in ("preview", "apply"):
                    for path in ("base_path", "mask_path"):
                        incomplete = {"stage": stage, "base_path": "base.png", "mask_path": "mask.png"}
                        del incomplete[path]
                        error = await session.call_tool("protected_edit", incomplete)
                        self.assertTrue(error.is_error)
                        self.assertIn("Supply base_path and mask_path", error.content[0].text)
                self.assertFalse(schema["properties"]["include_proposed"]["default"])
                args = dict(stage="preview", base_path="base.png", mask_path="mask.png",
                            donor_path="donor.png", exclusions_path="exclusions.png",
                            opacity_path="opacity.png", donor_blend="alpha")

                async def call(**overrides):
                    return await session.call_tool("protected_edit", args | overrides)

                legacy = await call()
                self.assertFalse(legacy.is_error, legacy)
                self.assertEqual([block.type for block in legacy.content], ["text", "image"])
                self.assertNotIn("artifacts", legacy.structured_content)
                self.assertEqual(list(root.glob("character-mcp-preview-*")), [])
                for invalid in ([[0.5, 0, 2, 1]], [[0, 0, 5, 1]], [[0, 0, 1, 1]] * 5):
                    self.assertTrue((await call(review_boxes=invalid)).is_error)
                self.assertEqual(list(root.glob("character-mcp-preview-*")), [])

                preview = await call(include_proposed=True, include_difference=True,
                                     review_boxes=[[1.0, 0, 4, 1]])
                self.assertFalse(preview.is_error, preview)
                data = preview.structured_content
                self.assertEqual(data["review_id"], legacy.structured_content["review_id"])
                self.assertEqual(data["proposed_pixel_sha256"], pin)
                self.assertEqual(data["counts"], counts)
                artifacts = {artifact["role"]: artifact for artifact in data["artifacts"]}
                self.assertEqual(set(artifacts), {
                    "original", "overlay", "proposed", "comparison", "difference",
                    "detail-1-original", "detail-1-proposed",
                })
                for artifact in artifacts.values():
                    raw = (root / artifact["path"]).read_bytes()
                    self.assertEqual(sha256(raw).hexdigest(), artifact["sha256"])
                    block = preview.content[artifact["content_index"]]
                    self.assertEqual(block.mime_type, "image/png")
                    self.assertEqual(b64decode(block.data), raw)
                proposed = artifacts["proposed"]
                self.assertEqual(proposed["pixel_sha256"], pin)
                with Image.open(root / proposed["path"]) as image:
                    self.assertEqual(image.tobytes(), expected)
                detail = artifacts["detail-1-proposed"]
                self.assertEqual(detail["box"], [1, 0, 4, 1])
                with Image.open(root / detail["path"]) as image:
                    self.assertEqual(image.tobytes(), expected[4:])
                with Image.open(root / artifacts["difference"]["path"]) as image:
                    self.assertEqual(image.tobytes(), bytes([50, 50, 50] + [0] * 9))

                pinned = (root / "opacity.png").read_bytes()
                opacity.putpixel((0, 0), 255)
                opacity.save(root / "opacity.png")
                apply = dict(stage="apply", review_id=data["review_id"])
                self.assertTrue((await call(**apply, confirmed=True)).is_error)
                (root / "opacity.png").write_bytes(pinned)
                self.assertTrue((await call(**apply)).is_error)
                self.assertEqual(list(root.glob("character-mcp-edit-*")), [])
                result = await call(**apply, confirmed=True)
                self.assertFalse(result.is_error, result)
                saved = result.structured_content
                self.assertEqual(saved["output_pixel_sha256"], pin)
                self.assertEqual(saved["counts"], counts)
                output = root / saved["output_path"]
                self.assertEqual(sha256(output.read_bytes()).hexdigest(), saved["output_sha256"])
                with Image.open(output) as image:
                    self.assertEqual(image.tobytes(), expected)

                async def inspect(path, file_pin):
                    readback = await session.call_tool("inspect_file", {
                        "root": "job", "path": path, "expected_sha256": file_pin, "preview": False,
                    })
                    self.assertFalse(readback.is_error, readback)
                    return readback.structured_content["image"]["pixel_sha256"]

                self.assertEqual(await inspect(proposed["path"], proposed["sha256"]), pin)
                self.assertEqual(await inspect(saved["output_path"], saved["output_sha256"]), pin)
                review = await session.call_tool("review_images", {
                    "base_path": "base.png", "result_path": saved["output_path"], "crop_boxes": [[1, 0, 4, 1]],
                })
                self.assertFalse(review.is_error, review)
                evidence = review.structured_content
                self.assertEqual(evidence["inputs"]["result"]["pixel_sha256"], pin)
                for artifact in [evidence["artifacts"]["comparison"], *evidence["artifacts"]["crops"]]:
                    self.assertEqual(await inspect(artifact["path"], artifact["sha256"]), artifact["pixel_sha256"])

    async def test_bidirectional_feature_coverage(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            base = Image.new("RGBA", (10, 3), (10, 20, 30, 77))
            donor = Image.new("RGBA", base.size)
            for x, pixel in {
                1: (210, 220, 230, 255), 2: (210, 220, 230, 128),
                3: (210, 220, 230, 1), 4: (40, 50, 60, 255),
                5: (210, 220, 230, 255), 6: (210, 220, 230, 255),
                8: (10, 20, 30, 255),
            }.items():
                donor.putpixel((x, 1), pixel)
            opacity = Image.new("L", base.size, 255)
            opacity.putpixel((3, 1), 1)
            for name, image in (("base", base), ("donor", donor), ("opacity", opacity)):
                image.save(root / f"{name}.png")

            def mask(name, xs):
                image = Image.new("L", base.size)
                for x in xs:
                    image.putpixel((x, 1), 255)
                image.save(root / f"{name}.png")

            mask("permission", [1, 2, 3, 4, 5, 7, 8])
            mask("excluded", [5])
            mask("source", range(1, 9))
            mask("feature", [1, 2, 3])
            mask("preserve", [8])
            args = dict(stage="preview", base_path="base.png", donor_path="donor.png",
                        donor_blend="alpha", opacity_path="opacity.png", mask_path="permission.png",
                        exclusions_path="excluded.png", donor_feature_path="feature.png")
            coverage = dict(source_feature_path="source.png", preserve_feature_path="preserve.png")
            async with self.session("--edit-root", directory) as session:
                tools = {tool.name: tool for tool in (await session.list_tools()).tools}
                self.assertEqual(set(tools), ROOT_TOOLS)
                schema = tools["protected_edit"].input_schema
                self.assertEqual(schema["properties"]["coverage_threshold"]["default"], 16)
                protected_edit = tools["protected_edit"].model_dump(by_alias=True, exclude_none=True)
                self.assertFalse(protected_edit.get("annotations", {}).get("readOnlyHint", False))

                async def call(**overrides):
                    return await session.call_tool("protected_edit", args | overrides)

                legacy = await call()
                self.assertFalse(legacy.is_error, legacy)
                self.assertEqual([block.type for block in legacy.content], ["text", "image"])
                self.assertNotIn("feature_coverage", legacy.structured_content)
                self.assertEqual(legacy.structured_content["donor_coverage"], {
                    "threshold": 16, "available": True, "meaningful_pixels": 2,
                    "outside_permission": {"pixels": 0, "bbox": None},
                    "over_exclusions": {"pixels": 0, "bbox": None},
                })

                explicit_default = await call(coverage_threshold=16)
                self.assertFalse(explicit_default.is_error, explicit_default)
                self.assertEqual(explicit_default.structured_content, legacy.structured_content)

                preview = await call(**coverage, include_proposed=True)
                self.assertFalse(preview.is_error, preview)
                data = preview.structured_content
                report = data["feature_coverage"]
                self.assertEqual(report["version"], 1)
                self.assertEqual(report["required_clear"], [])
                self.assertEqual(report["failures"], [])
                expected = {
                    "S": (8, 1, 9), "D": (3, 1, 4), "P": (7, 1, 9),
                    "E": (1, 5, 6), "W": (5, 1, 9), "K": (1, 8, 9),
                    "effective_permission": (6, 1, 9), "full_weight": (3, 1, 9),
                    "changed": (3, 1, 5),
                    "outgoing_outside_permission": (1, 6, 7),
                    "outgoing_blocked_by_exclusions": (1, 5, 6),
                    "absent_effective_replacement": (4, 4, 8),
                    "partial_effective_replacement": (2, 2, 4),
                    "old_only": (4, 4, 8),
                    "preservation_intersects_edit": (1, 8, 9),
                }
                empty = {"pixels": 0, "bbox": None}
                self.assertEqual(report["regions"], {
                    **{name: {"pixels": count, "bbox": [left, 1, right, 2]}
                       for name, (count, left, right) in expected.items()},
                    "incoming_outside_effective_permission": empty,
                    "incoming_over_exclusions": empty,
                    "preservation_changed": empty,
                })
                self.assertEqual(set(report["warnings"]), set(expected) - {
                    "S", "D", "P", "E", "W", "K", "effective_permission", "full_weight", "changed",
                })
                artifact = next(a for a in data["artifacts"] if a["role"] == "coverage_overlay")
                raw = (root / artifact["path"]).read_bytes()
                self.assertEqual(sha256(raw).hexdigest(), artifact["sha256"])
                self.assertEqual(b64decode(preview.content[artifact["content_index"]].data), raw)
                self.assertEqual(data["coverage_overlay_legend"]["old_only"], "#ff6688")
                with Image.open(BytesIO(raw)) as overlay:
                    self.assertEqual(overlay.getpixel((4, 1)), (255, 102, 136, 255))

                # With no explicit D, the legacy threshold infers geometry from alpha.
                inferred = await call(**coverage, donor_feature_path=None, include_overlay=False)
                self.assertFalse(inferred.is_error, inferred)
                regions = inferred.structured_content["feature_coverage"]["regions"]
                self.assertEqual(regions["incoming_outside_effective_permission"],
                                 {"pixels": 2, "bbox": [5, 1, 7, 2]})
                self.assertEqual(regions["incoming_over_exclusions"],
                                 {"pixels": 1, "bbox": [5, 1, 6, 2]})
                invalid = await call(required_clear=["unknown"])
                self.assertTrue(invalid.is_error)
                invalid = await call(required_clear=["old_only"])
                self.assertTrue(invalid.is_error)

                strict = ["old_only", "preservation_intersects_edit"]
                blocked = await call(**coverage, required_clear=strict, include_overlay=False)
                self.assertFalse(blocked.is_error, blocked)
                blocked_data = blocked.structured_content
                self.assertEqual(blocked_data["feature_coverage"]["failures"], strict)
                self.assertNotIn("artifacts", blocked_data)
                apply = dict(stage="apply", confirmed=True, review_id=blocked_data["review_id"])
                failure = await call(**coverage, required_clear=strict, **apply)
                self.assertTrue(failure.is_error)
                self.assertIn("Required coverage conditions failed: old_only", failure.content[0].text)
                for conditions in ([], ["old_only"]):
                    stale = await call(**coverage, required_clear=conditions, **apply)
                    self.assertTrue(stale.is_error)
                    self.assertIn("fresh preview", stale.content[0].text)
                self.assertEqual(list(root.glob("character-mcp-edit-*")), [])

                clear = ["incoming_outside_effective_permission", "incoming_over_exclusions"]
                allowed = await call(**coverage, required_clear=clear)
                self.assertFalse(allowed.is_error, allowed)
                allowed_data = allowed.structured_content
                self.assertEqual(allowed_data["feature_coverage"]["failures"], [])
                apply["review_id"] = allowed_data["review_id"]
                for name, replacement in (("source", [1, 2, 3]), ("preserve", [7])):
                    path = root / f"{name}.png"
                    original = path.read_bytes()
                    mask(name, replacement)
                    stale = await call(**coverage, required_clear=clear, **apply)
                    self.assertTrue(stale.is_error)
                    self.assertIn("fresh preview", stale.content[0].text)
                    path.write_bytes(original)

                saved = await call(**coverage, required_clear=clear[::-1], **apply)
                self.assertFalse(saved.is_error, saved)
                output = saved.structured_content
                self.assertEqual(output["proposed_pixel_sha256"], data["proposed_pixel_sha256"])
                self.assertEqual(output["output_pixel_sha256"], data["proposed_pixel_sha256"])
                self.assertEqual(output["feature_coverage"], allowed_data["feature_coverage"])
                self.assertEqual(output["counts"], dict(
                    changed_rgb_pixels=3, changed_pixels_outside=0,
                    changed_exclusion_pixels=0, changed_alpha_pixels=0,
                ))
                expected_pixels = base.copy()
                expected_pixels.putpixel((1, 1), (210, 220, 230, 77))
                expected_pixels.putpixel((2, 1), (110, 120, 130, 77))
                expected_pixels.putpixel((4, 1), (40, 50, 60, 77))
                path = root / output["output_path"]
                self.assertEqual(sha256(path.read_bytes()).hexdigest(), output["output_sha256"])
                with Image.open(path) as decoded:
                    self.assertEqual(decoded.tobytes(), expected_pixels.tobytes())

                legacy_apply = await call(stage="apply", confirmed=True,
                                          review_id=legacy.structured_content["review_id"])
                self.assertFalse(legacy_apply.is_error, legacy_apply)
                self.assertNotIn("feature_coverage", legacy_apply.structured_content)
                self.assertEqual(legacy_apply.structured_content["output_pixel_sha256"],
                                 output["output_pixel_sha256"])

    async def test_protected_composite_replay(self):
        for mode, blend in (("RGB", "replace"), ("RGBA", "alpha"), ("RGBA", "replace"), ("solid", "replace")):
            with self.subTest(mode=mode, donor_blend=blend), TemporaryDirectory() as directory:
                await self.check_protected_composite_replay(Path(directory), mode, blend)

    async def check_protected_composite_replay(self, root, mode, blend):
        color = "#c86eb4" if mode == "solid" else None
        mode = "RGBA" if color else mode
        profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()

        def save(name, image, **options):
            image.save(root / name, **options)
            return pin(name)

        def pin(name):
            return {"path": name, "sha256": sha256((root / name).read_bytes()).hexdigest()}

        base_pixel = (20, 40, 60, 0) if mode == "RGBA" else (20, 40, 60)
        base = Image.new(mode, (5, 1), base_pixel)
        donor = Image.new("RGBA", base.size, (200, 110, 180, 128))
        donor.putpixel((1, 0), (200, 110, 180, 0))
        mask = Image.new("L", base.size, 255)
        mask.putpixel((4, 0), 0)
        exclusions = Image.new("L", base.size)
        exclusions.putpixel((3, 0), 255)
        opacity = Image.new("L", base.size, 255)
        opacity.putdata([99, 255, 0, 255, 255])
        has_opacity = blend == "alpha"
        edit = {
            "base_path": "base.png", "mask_path": "mask.png",
            "exclusions_path": "exclusions.png", "donor_blend": blend,
            **({"color": color} if color else {"donor_path": "donor.png"}),
            **({"opacity_path": "opacity.png"} if has_opacity else {}),
        }
        args = {
            "task_id": "protected-replay", "check_kind": "offline_fixture",
            "recipe_id": "protected_composite_v1", "donor_blend": blend,
            "base_ref": save("base.png", base, icc_profile=profile),
            "mask_ref": save("mask.png", mask),
            "exclusions_ref": save("exclusions.png", exclusions),
            **({"color": color} if color else {"patch_ref": save("donor.png", donor, icc_profile=profile)}),
            **({"opacity_ref": save("opacity.png", opacity)} if has_opacity else {}),
        }
        # Independent sample arithmetic and digest, including RGB under zero base alpha.
        weights = [128 * 255, 0, 128 * 255] if mode == "RGB" else [128 * 99, 0, 0]
        if mode == "RGBA" and not has_opacity:
            weights = [65025] * 3
        expected = []
        for x, weight in enumerate([*weights, 0, 0]):
            rgb = tuple((d * weight + b * (65025 - weight) + 32512) // 65025
                        for b, d in zip(base_pixel[:3], (200, 110, 180), strict=True))
            alpha = (donor.getpixel((x, 0))[3],) if weight and not color and not has_opacity else (0,)
            expected.append(rgb if mode == "RGB" else rgb + alpha)
        samples = bytes(channel for pixel in expected for channel in pixel)
        digest = sha256(b"character-mcp-pixels-v1\0" + mode.encode() + b"\0" + pack(">II", 5, 1) + samples)
        counts = {
            "changed_rgb_pixels": sum(pixel[:3] != base_pixel[:3] for pixel in expected),
            "changed_pixels_outside": 0, "changed_exclusion_pixels": 0,
            "changed_alpha_pixels": sum(pixel[3:] != base_pixel[3:] for pixel in expected),
        }

        async with self.session("--edit-root", str(root)) as session:
            tools = {tool.name: tool for tool in (await session.list_tools()).tools}
            self.assertEqual(set(tools), ROOT_TOOLS)
            self.assertIn("masked_rgb_commit_v1", str(tools["artifact_verify_replay"].input_schema))
            self.assertIn("protected_composite_v1", str(tools["artifact_verify_replay"].input_schema))

            async def call(tool, **arguments):
                reply = await session.call_tool(tool, arguments)
                self.assertFalse(reply.is_error, reply)
                return reply.structured_content

            preview = await call("protected_edit", stage="preview", include_proposed=True, **edit)
            applied = await call("protected_edit", stage="apply", review_id=preview["review_id"],
                                 confirmed=True, **edit)
            self.assertEqual(applied["counts"], counts)
            self.assertEqual(applied["output_pixel_sha256"], digest.hexdigest())
            self.assertEqual(preview["proposed_pixel_sha256"], digest.hexdigest())
            with Image.open(root / applied["output_path"]) as image:
                self.assertEqual(image.tobytes(), samples)
                self.assertEqual(image.info["icc_profile"], profile)

            args["expected_ref"] = pin(applied["output_path"])
            self.assertEqual(args["expected_ref"]["sha256"], applied["output_sha256"])

            async def replay(status, **overrides):
                data = await call("artifact_verify_replay", **(args | overrides))
                self.assertEqual(data["status"], status, data)
                return data

            plan = await replay("verified")
            metrics = plan["metrics"]
            for key in ("input_integrity", "pixel_match", "file_match", "icc_profile_match"):
                self.assertTrue(metrics[key])
            self.assertEqual(metrics["pixel_sha256"], digest.hexdigest())
            self.assertEqual(metrics["counts"], counts)
            self.assertEqual(metrics["expected_counts"], counts)
            self.assertEqual(metrics["icc_profile_sha256"], sha256(profile).hexdigest())
            self.assertEqual(metrics["effective_permission_pixels"], 3)
            self.assertFalse((root / "artifact-packets").exists())

            expected_image = Image.frombytes(mode, base.size, samples)
            metadata = PngImagePlugin.PngInfo()
            metadata.add_text("fixture", "different encoding")
            reencoded = save("reencoded.png", expected_image, icc_profile=profile, pnginfo=metadata)
            alternative = await replay("verified", expected_ref=reencoded)
            self.assertTrue(alternative["metrics"]["pixel_match"])
            self.assertFalse(alternative["metrics"]["file_match"])
            self.assertTrue(alternative["warnings"])
            stale = await replay("blocked", expected_ref=reencoded, execution="write",
                                 expected_plan_sha256=plan["plan_sha256"])
            self.assertEqual(stale["artifacts"], {})
            write_args = {"execution": "write", "expected_plan_sha256": alternative["plan_sha256"],
                          "expected_ref": reencoded}
            written = await replay("written", **write_args)
            self.assertEqual(await replay("written", **write_args), written)
            self.assertEqual((root / written["artifacts"]["replay.png"]).read_bytes(),
                             (root / applied["output_path"]).read_bytes())

            wrong_profile = await replay("blocked", expected_ref=save("no-profile.png", expected_image))
            self.assertTrue(wrong_profile["metrics"]["pixel_match"])
            self.assertFalse(wrong_profile["metrics"]["icc_profile_match"])
            changed = expected_image.copy()
            changed.putpixel((3, 0), (0, 1, 2, 255) if mode == "RGBA" else (0, 1, 2))
            wrong_pixels = await replay("blocked", expected_ref=save("wrong-pixels.png", changed, icc_profile=profile))
            self.assertFalse(wrong_pixels["metrics"]["pixel_match"])
            self.assertEqual(wrong_pixels["metrics"]["expected_counts"]["changed_pixels_outside"], 1)
            self.assertEqual(wrong_pixels["metrics"]["expected_counts"]["changed_exclusion_pixels"], 1)
            if mode == "RGBA" and (has_opacity or color):
                self.assertIn("Base alpha changed.", wrong_pixels["blockers"])
            if not color:
                mismatched = save("wrong-donor-profile.png", donor)
                bad = await replay("blocked", patch_ref=mismatched)
                self.assertIn("ICC profile", bad["blockers"][0])

            await replay("blocked", expected_ref=save("small.png", expected_image.crop((0, 0, 4, 1))))
            await replay("blocked", mask_ref=save("gray.png", Image.new("L", base.size, 1)))
            await replay("blocked", base_ref=save("oversize.png", Image.new("RGB", (4001, 2000))))
            await replay("blocked", base_ref={**args["base_ref"], "path": "../base.png"})
            with (root / "base.png").open("ab") as stream:
                stream.write(b"changed")
            changed_input = await replay("blocked", execution="write", expected_plan_sha256=plan["plan_sha256"])
            self.assertFalse(changed_input["metrics"]["input_integrity"])
            self.assertIn("base_ref", changed_input["blockers"][0])
            updated_plan = await replay("verified", base_ref=pin("base.png"))
            self.assertNotEqual(updated_plan["plan_sha256"], plan["plan_sha256"])
            self.assertTrue(updated_plan["metrics"]["file_match"])
            await replay("blocked", base_ref=pin("base.png"), execution="write",
                         expected_plan_sha256=plan["plan_sha256"])

    async def test_artifact_packets(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            base = Image.new("RGB", (2, 1), "navy")
            patch = Image.new("RGBA", base.size, (255, 0, 0, 128))
            mask = Image.new("L", base.size)
            mask.putpixel((0, 0), 255)
            expected = base.copy()
            expected.putpixel((0, 0), (255, 0, 0))
            for name, image in (("base", base), ("patch", patch), ("mask", mask), ("expected", expected)):
                image.save(root / f"{name}.png")
            (root / "prompt.txt").write_bytes(b"synthetic prompt\n")
            (root / "graph.json").write_text(json.dumps({
                "1": {"class_type": "LoadImage", "inputs": {"image": "placeholder.png"}},
                "2": {"class_type": "CLIPTextEncode", "inputs": {"text": ""}},
            }), encoding="utf-8")
            initial = {file.name: file.read_bytes() for file in root.iterdir()}

            def ref(name):
                return {"path": name, "sha256": sha256(initial[name]).hexdigest()}

            async with self.session("--edit-root", directory) as session:
                async def call(tool, **arguments):
                    result = await session.call_tool(tool, {"task_id": "http-smoke", **arguments})
                    self.assertFalse(result.is_error, result)
                    data = result.structured_content
                    self.assertEqual(data["blockers"], [])
                    self.assertRegex(data["plan_sha256"], r"^[0-9a-f]{64}$")
                    return data

                source = await call(
                    "artifact_source_packet", originals=[ref("base.png")], piece_ids=["piece"],
                    observations=[{
                        "feature_id": "edge", "piece_id": "piece", "view": "front",
                        "source_path": "base.png", "box": [0, 0, 1, 1],
                        "purpose": "Inspect crop", "certainty": "observed", "limitations": [],
                    }],
                )
                self.assertEqual(source["status"], "planned")
                self.assertEqual(source["metrics"]["crop_count"], 1)

                stage = await call(
                    "artifact_stage_packet", expected_roles=["target"],
                    slots=[{
                        "slot": 1, "role": "target", "ref": ref("base.png"), "expected_format": "PNG",
                        "node_id": "1", "input_key": "image",
                    }],
                    prompt_ref=ref("prompt.txt"), workflow_ref=ref("graph.json"),
                    prompt_binding={"node_id": "2", "input_key": "text"},
                )
                self.assertEqual(stage["status"], "planned")
                self.assertEqual(stage["artifacts"]["slots"][0]["sha256"], ref("base.png")["sha256"])

                replay_args = {
                    "check_kind": "offline_fixture", "recipe_id": "masked_rgb_commit_v1",
                    **{f"{name}_ref": ref(f"{name}.png") for name in ("base", "patch", "mask", "expected")},
                    "expected_permission_pixels": 1, "expected_changed_pixels": 1,
                }
                plan = await call("artifact_verify_replay", **replay_args)
                self.assertEqual(plan["status"], "verified")
                self.assertTrue(plan["metrics"]["file_match"])
                self.assertTrue(plan["metrics"]["pixel_match"])
                self.assertEqual(plan["metrics"]["changed_pixels_outside"], 0)
                self.assertEqual({file.name for file in root.iterdir()}, set(initial))
                for name, raw in initial.items():
                    self.assertEqual((root / name).read_bytes(), raw)

                written = await call(
                    "artifact_verify_replay", **replay_args, execution="write",
                    expected_plan_sha256=plan["plan_sha256"],
                )
                self.assertEqual(written["status"], "written")
                self.assertEqual((root / written["artifacts"]["replay.png"]).read_bytes(), initial["expected.png"])
                self.assertTrue((root / written["artifacts"]["evidence.json"]).is_file())

                receipt_path = root / "receipt.json"
                receipt_path.write_text(json.dumps({
                    "status": "completed", "prompt_id": "archived-prompt",
                    "graph": json.loads(initial["graph.json"]), "inputs": [],
                    "outputs": [ref("expected.png")],
                }), encoding="utf-8")
                receipt = await call(
                    "artifact_verify_replay", check_kind="live_receipt",
                    receipt_ref={"path": receipt_path.name, "sha256": sha256(receipt_path.read_bytes()).hexdigest()},
                    expected_prompt_id="archived-prompt", check_history=True,
                )
                self.assertEqual(receipt["status"], "verified")
                self.assertEqual(receipt["metrics"]["local_check"], "verified")
                self.assertEqual(receipt["live_history"], {"status": "unchecked"})
                self.assertTrue(receipt["warnings"])

    async def test_asset_lifecycle(self):
        for interrupted in (False, True):
            with self.subTest(interrupted=interrupted), TemporaryDirectory() as directory:
                await self.check_asset_lifecycle(Path(directory), interrupted)

    async def check_asset_lifecycle(self, root, interrupted):
        release = root / "Release"
        work = release / "Candidates"
        work.mkdir(parents=True)
        approved = release / "front_v.1.1.png"
        Image.new("RGB", (4, 3), "navy").save(approved)
        approved_bytes = approved.read_bytes()
        approved_hash = sha256(approved_bytes).hexdigest()
        active_manifest = release / "SET_MANIFEST.json"
        active_manifest.write_text(json.dumps({
            "release_version": "v1.1",
            "status": "approved_active",
            "members": [{
                "member_id": "front", "published_filename": approved.name, "sha256": approved_hash,
            }],
        }), encoding="utf-8")
        active_bytes = active_manifest.read_bytes()
        old = work / "old.png"
        Image.new("RGB", (4, 3), "orange").save(old)
        old_bytes = old.read_bytes()

        def snapshot():
            return {
                path.relative_to(root): path.read_bytes() if path.is_file() else None
                for path in root.rglob("*")
            }

        async def call(session, tool, arguments):
            response = await session.call_tool(tool, arguments)
            self.assertFalse(response.is_error, response)
            return response.structured_content

        prepare = "prepare_candidates"
        approval = "prepare_approval_set"
        async with self.session("--edit-root", str(root)) as session:
            initial = snapshot()
            candidate_plan = await call(session, prepare, {
                "release_root": "Release",
            })
            self.assertEqual(candidate_plan["status"], "planned")
            self.assertEqual((candidate_plan["archive_count"], candidate_plan["seed_count"]), (1, 1))
            self.assertEqual(snapshot(), initial)
            write = candidate_plan["write_arguments"]
            if interrupted:
                # Leave the real durable journal before reconnecting through HTTP to recover it.
                request = {
                    key: value for key, value in write.items()
                    if key not in {"execution", "action", "archive_timestamp", "expected_plan_sha256"}
                }
                with patch.object(candidates, "copy_verified", side_effect=OSError("interrupted copy")):
                    with self.assertRaisesRegex(OSError, "interrupted copy"):
                        candidates.run_preparation(
                            root, request, "write", "prepare",
                            write["archive_timestamp"], write["expected_plan_sha256"],
                        )
                pending = snapshot()
                recovery = await call(session, prepare, write)
                self.assertEqual(recovery["status"], "resume_required")
                self.assertEqual(recovery["write_arguments"], {**write, "action": "resume"})
                self.assertEqual(snapshot(), pending)
                write = recovery["write_arguments"]
            candidate = await call(session, prepare, write)
            self.assertEqual(candidate["status"], "completed")
            self.assertEqual(candidate["verification"], "verified")
            self.assertEqual(candidate["plan_sha256"], candidate_plan["plan_sha256"])
            self.assertFalse(old.exists())
            self.assertEqual((root / candidate["files"][0]["archived_path"]).read_bytes(), old_bytes)
            seed_path = candidate["seeds"][0]["seed_path"]
            self.assertEqual((root / seed_path).read_bytes(), approved_bytes)
            index = root / candidate["archive_index_path"]
            self.assertEqual(sha256(index.read_bytes()).hexdigest(), candidate["archive_index_sha256"])

            before_review = snapshot()
            review_plan = await call(session, approval, {
                "release_root": "Release",
                "release_version": "v1.2",
                "expected_member_ids": ["front"],
                "selection": [{
                    "member_id": "front", "source_path": seed_path, "source_revision": "seed",
                    "sha256": approved_hash, "published_filename": "front-final_v.1.2.png",
                }],
                "overview": [{"member_id": "front", "label": "Front"}],
            })
            self.assertEqual(review_plan["state"], "planned")
            self.assertEqual(snapshot(), before_review)
            write_review = review_plan["write_arguments"]
            review = await call(session, approval, write_review)
            self.assertEqual(review, {**review_plan, "state": "completed"})
            packet = work / "_For_Approval" / "v1.2" / review["selection_id"]
            self.assertEqual(root / review["packet_path"], packet)
            manifest_path = root / review["review_manifest_path"]
            self.assertEqual(manifest_path, packet / "REVIEW_MANIFEST.json")
            raw_manifest = manifest_path.read_bytes()
            self.assertEqual(sha256(raw_manifest).hexdigest(), review["review_manifest_sha256"])
            manifest = json.loads(raw_manifest)
            self.assertEqual(manifest, review["manifest"])
            overview = manifest["overview"]
            overview_file = packet / "OVERVIEW.png"
            with Image.open(overview_file) as image:
                width, height = image.size
            self.assertEqual(overview, {
                "panels": [{"member_id": "front", "label": "Front"}],
                "path": "OVERVIEW.png", "width": width, "height": height,
                "sha256": sha256(overview_file.read_bytes()).hexdigest(),
            })
            review_copy = f"members/{Path(seed_path).name}"
            self.assertEqual(manifest, {
                "schema_version": 1,
                "state": "pending_owner_review",
                "selection_id": review["selection_id"],
                "release_root": "Release",
                "candidates_path": "Release/Candidates",
                "release_version": "v1.2",
                "expected_member_ids": ["front"],
                "expected_current_manifest_sha256": None,
                "members": [{
                    "member_id": "front", "source_path": seed_path, "source_revision": "seed",
                    "sha256": approved_hash, "published_filename": "front-final_v.1.2.png",
                    "carry_forward": False, "size_bytes": len(approved_bytes),
                    "review_copy_path": review_copy,
                }],
                "overview": overview,
            })
            self.assertEqual((packet / review_copy).read_bytes(), approved_bytes)

        after_write = snapshot()
        async with self.session("--edit-root", str(root)) as session:
            self.assertEqual(await call(session, prepare, write), candidate)
            self.assertEqual(await call(session, approval, write_review), review)
        self.assertEqual(snapshot(), after_write)
        self.assertEqual(approved.read_bytes(), approved_bytes)
        self.assertEqual(active_manifest.read_bytes(), active_bytes)

    async def test_project_owner_decision_fault_restart_and_binding(self):
        async def call(session, tool, args, error=None):
            result = await session.call_tool(tool, args)
            if error is not None:
                self.assertTrue(result.is_error, result)
                self.assertIn(error, result.content[0].text)
                return None
            self.assertFalse(result.is_error, result)
            return result.structured_content

        with TemporaryDirectory() as directory:
            base = Path(directory)
            project, job, config = base / "project", base / "job", base / "config.json"
            release, working = project / "Release", project / "Release/Candidates"
            working.mkdir(parents=True)
            job.mkdir()
            config.write_text(json.dumps({
                "project_id": "fixture", "job_id": "job", "project_root": str(project),
                "revision_roots": ["Release"], "candidate_dirs": ["Release/Candidates"],
                "qc_dirs": [], "allow_project_lifecycle": True, "publication_version_token": "undotted",
            }))
            selector = {"project_id": "fixture", "release_root": "Release"}
            discovery = {**selector, "candidates_path": "Release/Candidates", "release_version": "v1.0"}
            selection = []
            for name, color in (("rear", "navy"), ("side", "orange")):
                source = working / f"{name}.png"
                Image.new("RGB", (4, 3), color).save(source)
                selection.append({
                    "source_path": str(source.relative_to(project)), "member_id": name, "source_revision": "r01",
                    "sha256": sha256(source.read_bytes()).hexdigest(), "published_filename": f"{name}_v1.0.png",
                })
            record_tool = "record_project_owner_decision"
            plan_tool = "plan_publication_intent"
            get_tool = "get_project_owner_decision"
            server_args = ("--edit-root", str(job), "--project-config", str(config))
            async with self.session(*server_args) as session:
                context = await call(session, "get_context", {})
                for name in OWNER_TOOLS:
                    self.assertEqual(context["path_bases"][name], "project_root")
                guide = await call(session, "get_tool_guide", {"tool_name": plan_tool})
                self.assertEqual(guide["status"], "available")
                draft = await call(session, "prepare_approval_set", {
                    **discovery, "expected_member_ids": ["rear", "side"], "selection": selection,
                })
                sealed = await call(session, "prepare_approval_set", draft["write_arguments"])
                second = await call(session, "prepare_approval_set", {
                    **discovery, "expected_member_ids": ["side"], "selection": selection[1:],
                })
                await call(session, "prepare_approval_set", second["write_arguments"])
                reviews = await call(session, "discover_project_reviews", {**discovery, "limit": 1})
                page2 = await call(session, "discover_project_reviews", {**discovery, "after": reviews["next_after"]})
                self.assertEqual(
                    {row["selection_id"] for row in reviews["reviews"] + page2["reviews"]},
                    {sealed["selection_id"], second["selection_id"]},
                )
                opened = await call(session, "discover_project_reviews", {
                    **discovery, "selection_id": sealed["selection_id"],
                    "expected_review_manifest_sha256": sealed["review_manifest_sha256"],
                })
                self.assertIsNone(opened["active_manifest_sha256"])
                self.assertEqual(opened["reviews"][0]["manifest"], sealed["manifest"])
                self.assertTrue(opened["reviews"][0]["sealed_bytes_verified"])
                publication = {
                    **{key: sealed[key] for key in ("review_manifest_path", "review_manifest_sha256")},
                    "release_version": "v1.0", "publication_kind": "first", "derived_files": [{
                        "review_path": "members/side.png", "published_path": "Release/preview_v1.0.png",
                        "sha256": selection[1]["sha256"], "role": "preview",
                    }],
                }
                req = {**selector, "publication": publication}
                before = {path: path.read_bytes() if path.is_file() else None for path in project.rglob("*")}
                plan = await call(session, plan_tool, req)
                self.assertEqual(await call(session, plan_tool, req), plan)
                self.assertEqual(
                    {path: path.read_bytes() if path.is_file() else None for path in project.rglob("*")}, before,
                )
                existing = await call(session, "publish_approved_set", {**selector, **publication})
                self.assertEqual(existing["publication_review"], plan["publication_intent"])
                legacy = await call(session, "publish_approved_set", {**selector, **publication, "owner_approval": {
                    "mode": "caller_attested", "review_manifest_sha256": publication["review_manifest_sha256"],
                    "release_version": "v1.0", "date": "2026-01-03", "scope": "exact fixture release",
                    "intended_use": "fixture", "limitations": [], "evidence_reference": "fixture attestation",
                    "publication_review_sha256": plan["publication_intent_sha256"],
                }})
                write = {
                    **req, "request_id": "owner-1", "publication_intent_sha256": plan["publication_intent_sha256"],
                    "attestation": {"mode": "caller_attested", "decision": "approve", "owner": "Fixture owner",
                                    "scope": "release_and_derivatives", "date": "2026-01-03",
                                    "instruction": "Release the selected rear and side images.\nInclude the side preview."},
                }
                get = {**selector, "request_id": write["request_id"]}
                changed = {**publication, "derived_files": [
                    {**publication["derived_files"][0], "published_path": "Release/other_v1.0.png"},
                ]}
                stale = {**write, "publication": changed}
                await call(session, record_tool, stale, "intent changed")
                await call(session, record_tool, {**write, "request_id": "../outside"}, "pattern")
                await call(session, record_tool, {**write, "release_root": "Release/Candidates"}, "revision_roots")
                await call(session, plan_tool, {**req, "project_id": "other"}, "authorized for project lifecycle")
                await call(session, plan_tool, {**req, "publication": {
                    **publication, "review_manifest_sha256": "0" * 64,
                }}, "SHA-256 mismatch")
                await call(session, record_tool, {**write, "publication": {
                    **publication, **{key: second[key] for key in ("review_manifest_path", "review_manifest_sha256")},
                }}, "intent changed")
                self.assertEqual(await call(session, get_tool, get), {"state": "not_found"})

            fault_server = base / "fault_server.py"
            for fault, committed in (("before", False), ("after", True)):
                fault_server.write_text(
                    "import runpy, sys\n"
                    f"sys.path.insert(0, {str(SERVER.parent)!r})\n"
                    "import project_owner_decision as decisions\n"
                    "import publish_approved_set as publisher\n"
                    "atomic_file = decisions._atomic_file\n"
                    "def fail(*args, **kwargs):\n"
                    + ("    atomic_file(*args, **kwargs)\n" if committed else "")
                    + "    raise OSError('injected decision interruption')\n"
                    + ("decisions._atomic_file = fail\n" if committed else "publisher._rename_new = fail\n")
                    + f"runpy.run_path({str(SERVER)!r}, run_name='__main__')\n"
                )
                async with self.session(*server_args, entrypoint=fault_server) as session:
                    await call(session, record_tool, write, "I/O failed")
                expected_files = ["owner-1.json"] if committed else []
                self.assertEqual(sorted(path.name for path in (release / "_Owner_Approval").iterdir()),
                                 expected_files, fault)

            async with self.session(*server_args) as session:
                recovered = await call(session, get_tool, get)
                self.assertEqual(await call(session, record_tool, write), recovered)
                await call(session, record_tool, stale, "different owner decision or publication intent")
                concurrent = {**write, "request_id": "concurrent"}
                replies = await asyncio.gather(*(session.call_tool(record_tool, concurrent) for _ in range(2)))
                winner = await call(session, record_tool, concurrent)
                self.assertTrue(any(not reply.is_error for reply in replies))
                for reply in replies:
                    if reply.is_error:
                        self.assertIn("lock", reply.content[0].text)
                    else:
                        self.assertEqual(reply.structured_content, winner)
                for choice, scope in (("reject", "release_and_derivatives"), ("approve", "art_only"),
                                      ("approve", "release")):
                    attestation = {**write["attestation"], "decision": choice, "scope": scope}
                    await call(session, record_tool, {**write, "attestation": attestation}, "already records")
                    if choice == "reject":
                        attestation["instruction"] = "Keep this selection out of the release."
                    result = await call(session, record_tool, {
                        **write, "request_id": f"{choice}-{scope}", "attestation": attestation,
                    })
                    self.assertEqual(result["record"]["attestation"], attestation)
                    with (
                        self.subTest(scope=scope),
                        self.assertRaisesRegex(ValueError, "does not authorize"),
                    ):
                        fd = os.open(release, os.O_DIRECTORY)
                        try:
                            require_publication_decision(fd, "fixture", "Release",
                                                         DecisionRef(**result["decision_ref"]),
                                                         plan["publication_intent"])
                        finally:
                            os.close(fd)
                decision_file = project / recovered["decision_path"]
                self.assertEqual(sha256(decision_file.read_bytes()).hexdigest(), recovered["decision_ref"]["sha256"])
                self.assertEqual(plan_sha256(plan["publication_intent"]), plan["publication_intent_sha256"])
                ref = DecisionRef(**recovered["decision_ref"])
                changed_plan = await call(session, plan_tool, {**req, "publication": changed})
                fd = os.open(release, os.O_DIRECTORY)
                try:
                    self.assertEqual(require_publication_decision(
                        fd, "fixture", "Release", ref, plan["publication_intent"],
                    ), recovered["record"])
                    with self.assertRaisesRegex(ValueError, "different publication intent"):
                        require_publication_decision(fd, "fixture", "Release", ref, changed_plan["publication_intent"])
                    with self.assertRaisesRegex(ValueError, "exact pinned project owner decision"):
                        require_publication_decision(
                            fd, "fixture", "Release", DecisionRef(request_id=ref.request_id, sha256="0" * 64),
                            plan["publication_intent"],
                        )
                finally:
                    os.close(fd)

                candidate = project / selection[0]["source_path"]
                candidate_bytes = candidate.read_bytes()
                candidate.write_bytes(b"changed")
                await call(session, plan_tool, req, "SHA-256 mismatch")
                await call(session, "publish_approved_set", legacy["write_arguments"], "SHA-256 mismatch")
                await call(session, record_tool, {**write, "request_id": "new-drifted"}, "SHA-256 mismatch")
                self.assertEqual(await call(session, record_tool, write), recovered)
                candidate.write_bytes(candidate_bytes)
                active = release / "SET_MANIFEST.json"
                active.write_bytes(b"{}")
                await call(session, plan_tool, req, "active manifest changed")
                await call(session, record_tool, {**write, "request_id": "new-stale"}, "active manifest changed")
                active.unlink()
                (release / "preview_v1.0.png").write_bytes(b"occupied")
                await call(session, plan_tool, req, "Unpinned collision")
                self.assertEqual(await call(session, get_tool, get), recovered)
                self.assertFalse((release / ".publication").exists())
                self.assertEqual(list(job.iterdir()), [])

    async def test_decision_publication_native_archive_and_restart(self):
        async def call(session, tool, args, error=None):
            response = await session.call_tool(tool, args)
            if error is not None:
                self.assertTrue(response.is_error, response)
                self.assertIn(error, response.content[0].text)
                return None
            self.assertFalse(response.is_error, response)
            return response.structured_content

        with TemporaryDirectory() as directory:
            root = Path(directory)
            project, job, config = root / "project", root / "job", root / "config.json"
            release = project / "Release"
            working = release / "Candidates"
            working.mkdir(parents=True)
            job.mkdir()
            (project / "QC").mkdir()
            (project / "Previews").mkdir()
            settings = {
                "project_id": "fixture", "job_id": "job", "project_root": str(project),
                "revision_roots": ["Release"], "candidate_dirs": ["Release/Candidates"],
                "qc_dirs": [], "allow_project_lifecycle": True, "publication_version_token": "undotted",
                "validation": {"release_roots": ["Release"]},
                "governance": {
                    "targets": {"record_release_transition": ["registry.json"],
                                "update_markdown_section": ["STATUS.md"]},
                    "markdown_sections": {"STATUS.md": ["Release"]},
                    "release_registries": {"registry.json": {
                        "release_root": "Release",
                        "rows": {"rear-first": ["Release/rear_v1.0.png", "Release/Approved/v1.0/rear_v1.0.png"],
                                 "rear-next": ["Release/rear_v1.1.png"],
                                 "side": ["Release/side_v1.0.png", "Release/side_v1.1.png"]},
                        "new_rows": {
                            asset_id: {"category": "fixture", "companion_documentation": ["STATUS.md"]}
                            for asset_id in ("rear-first", "rear-next", "side")
                        },
                    }},
                },
            }
            (project / "registry.json").write_text("[]\n")
            (project / "STATUS.md").write_text("# Release\n\nPending.\n\n# Other\n\nKeep this.\n")
            config.write_text(json.dumps(settings))
            endpoint = ("--edit-root", str(job), "--project-config", str(config))
            selector = {"project_id": "fixture", "release_root": "Release"}
            prepare, publish = "prepare_approval_set", "publish_approved_set"
            active = release / "SET_MANIFEST.json"
            source = working / "rear.png"
            side = working / "side.png"
            Image.new("RGB", (4, 3), "navy").save(source)
            Image.new("RGB", (4, 3), "white").save(side)
            candidate = source.read_bytes()
            pins = {path.stem: sha256(path.read_bytes()).hexdigest() for path in (source, side)}

            async def seal(version, order, prior=None):
                selection = [
                    {"member_id": name, "source_path": f"Release/Candidates/{name}.png",
                     "source_revision": "r01", "sha256": pins[name], "published_filename": f"{name}_{version}.png"}
                    for name in ("rear", "side")
                ]
                if prior:
                    selection[1].update(source_path="Release/side_v1.0.png", source_revision="v1.0",
                                        carry_forward=True)
                async with self.session(*endpoint) as session:
                    plan = await call(session, prepare, {
                        **selector, "release_version": version, "expected_member_ids": ["rear", "side"],
                        "selection": selection, "native_overview_member_ids": order,
                        "expected_current_manifest_sha256": prior,
                    })
                    sealed = await call(session, prepare, plan["write_arguments"])
                native = sealed["manifest"]["native_overview"]
                path = f"Previews/overview_{version}.png"
                settings.setdefault("external_release_derivatives", {}).setdefault("Release", {})[path] = native["sha256"]
                settings["validation"]["external_derivatives"] = settings["external_release_derivatives"]
                config.write_text(json.dumps(settings))
                publication = {
                    "review_manifest_path": sealed["review_manifest_path"],
                    "review_manifest_sha256": sealed["review_manifest_sha256"],
                    "release_version": version, "publication_kind": "supersession" if prior else "first",
                    "expected_current_manifest_sha256": prior,
                    "derived_files": [{"review_path": native["path"], "published_path": path,
                                       "sha256": native["sha256"], "role": "native overview"}],
                }
                return publication, project / path, project / sealed["packet_path"] / native["path"]

            async def decide(session, publication, request_id, *, scope="release_and_derivatives", choice="approve"):
                request = {**selector, "publication": publication}
                intent = await call(session, "plan_publication_intent", request)
                return await call(session, "record_project_owner_decision", {
                    **request, "request_id": request_id, "publication_intent_sha256": intent["publication_intent_sha256"],
                    "attestation": {"mode": "caller_attested", "decision": choice, "scope": scope, "owner": "Fixture owner",
                                    "date": "2026-01-03", "instruction": f"Fixture instruction {request_id}"},
                })

            async def document_release(session, publication, version, rows):
                async def govern(operation):
                    target = operation["target"]
                    before = sha256((project / target).read_bytes()).hexdigest()
                    request = {"project_id": "fixture", "job_id": "job", "operation": operation,
                               "expected_before_sha256": before}
                    plan = await call(session, "govern_project", request)
                    result = await call(session, "govern_project", plan["write_arguments"])
                    self.assertEqual(await call(session, "govern_project", plan["write_arguments"]), result)
                    pin = result["readback"]
                    await call(session, "inspect_file", {"root": "project", "path": pin["path"],
                                                        "expected_sha256": pin["sha256"], "preview": False})

                manifest = {"path": publication["manifest_path"], "sha256": publication["new_manifest_sha256"]}
                for member_id, asset_id, previous in rows:
                    operation = {
                        "kind": "record_release_transition", "target": "registry.json", "manifest": manifest,
                        "member": {"asset_id": asset_id, "artifact": {
                            "path": f"Release/{member_id}_{version}.png", "sha256": pins[member_id],
                        }},
                    }
                    if previous:
                        operation["previous"] = previous
                    await govern(operation)
                await govern({"kind": "update_markdown_section", "target": "STATUS.md",
                              "heading": "Release", "body": f"Published {version}."})
                validation = await call(session, "validate_project", {
                    "project_id": "fixture", "scope": {"mode": "release", "release_root": "Release"}, "persist": True,
                })
                self.assertEqual(validation["status"], "pass", validation)
                for key in ("release_panels", "archive_panels") if version == "v1.1" else ("release_panels",):
                    self.assertEqual(validation["checks"][key]["checked"], 3)
                report = validation["evidence"]
                await call(session, "inspect_file", {"root": "job", "path": report["path"],
                                                    "expected_sha256": report["sha256"], "preview": False})

            first, external_old, strip = await seal("v1.0", ["side", "rear"])
            strip_bytes = strip.read_bytes()
            async with self.session(*endpoint) as session:
                tools = {tool.name for tool in (await session.list_tools()).tools}
                self.assertTrue({
                    prepare, publish, "plan_publication_intent", "record_project_owner_decision",
                    "govern_project", "validate_project", "record_edit", "inspect_file",
                } <= tools)
                full = await call(session, "get_context", {"detail": "full"})
                compact = await call(session, "get_context", {})
                self.assertEqual(full["binding"], compact["binding"])
                guide_call = compact["first_call"]
                await call(session, guide_call["name"], guide_call["arguments"])
                decision = await decide(session, first, "first")
                args = {**selector, **first, "decision_ref": decision["decision_ref"]}
                await call(session, publish, {**args, "project_id": None}, "only on the project route")
                await call(session, publish, {**args, "decision_ref": {**decision["decision_ref"], "sha256": "0" * 64}},
                           "exact pinned project owner decision")
                for choice, scope, error in (
                    ("reject", "release_and_derivatives", "does not authorize publication"),
                    ("approve", "art_only", "does not authorize publication"),
                    ("approve", "release", "does not authorize the selected derivatives"),
                ):
                    denied = await decide(session, first, f"{choice}-{scope}", scope=scope, choice=choice)
                    await call(session, publish, {**args, "decision_ref": denied["decision_ref"]}, error)
                await call(session, publish, {**args, "derived_files": []}, "different publication intent")
                await call(session, publish, {**args, "owner_approval": {
                    "mode": "caller_attested", "review_manifest_sha256": first["review_manifest_sha256"],
                    "release_version": "v1.0", "date": "2026-01-03", "scope": "fixture",
                    "intended_use": "fixture", "limitations": [], "evidence_reference": "fixture",
                }}, "without inline owner_approval")
                alternate = await decide(session, first, "changed-instruction")
                plan = await call(session, publish, args)
                self.assertEqual(plan["publication_review"], decision["record"]["publication_intent"])
                write = plan["write_arguments"]
                self.assertNotIn("owner_approval", write)
                source.write_bytes(b"candidate drift")
                await call(session, publish, write, "SHA-256 mismatch")
                source.write_bytes(candidate)
                strip.write_bytes(b"derivative drift")
                await call(session, publish, write, "SHA-256 mismatch")
                strip.write_bytes(strip_bytes)
                self.assertFalse(active.exists())
                self.assertFalse((release / ".publication").exists())

            fault = root / "fault.py"
            fault.write_text(
                "import runpy, sys\n"
                f"sys.path.insert(0, {str(SERVER.parent)!r})\n"
                "import publish_approved_set as publisher\n"
                "install = publisher._install\n"
                "def fail(*args, **kwargs):\n"
                "    install(*args, **kwargs)\n"
                "    raise OSError('injected pre-switch interruption')\n"
                "publisher._install = fail\n"
                f"runpy.run_path({str(SERVER)!r}, run_name='__main__')\n"
            )
            async with self.session(*endpoint, entrypoint=fault) as session:
                await call(session, publish, write, "Publication I/O failed")
            self.assertFalse(active.exists())
            self.assertEqual(len(list((release / ".publication").glob("*.intent.json"))), 1)
            settings["qc_dirs"] = ["QC"]
            config.write_text(json.dumps(settings))
            async with self.session(*endpoint) as session:
                await call(session, publish, write, "publication policy changed")
            settings["qc_dirs"] = []
            config.write_text(json.dumps(settings))
            async with self.session(*endpoint) as session:
                source.write_bytes(b"candidate drift after journal")
                await call(session, publish, write, "SHA-256 mismatch")
                source.write_bytes(candidate)
                strip.write_bytes(b"derivative drift after journal")
                await call(session, publish, write, "SHA-256 mismatch")
                strip.write_bytes(strip_bytes)
                await call(session, publish, {**write, "decision_ref": alternate["decision_ref"]},
                           "conflicts with the supplied write arguments")
                first_result = await call(session, publish, write)
                self.assertEqual(await call(session, publish, write), first_result)
                await document_release(session, first_result, "v1.0",
                                       [("rear", "rear-first", None), ("side", "side", None)])
            old_manifest = active.read_bytes()
            old_pin = sha256(old_manifest).hexdigest()
            self.assertEqual(external_old.read_bytes(), strip_bytes)
            self.assertEqual(json.loads(old_manifest)["approval"], decision["record"]["attestation"])

            Image.new("RGB", (4, 3), "red").save(source)
            pins["rear"] = sha256(source.read_bytes()).hexdigest()
            second, external_new, second_strip = await seal("v1.1", ["rear", "side"], old_pin)
            async with self.session(*endpoint) as session:
                await call(session, publish, {**selector, **second, "decision_ref": decision["decision_ref"]},
                           "different publication intent")
                next_decision = await decide(session, second, "supersession")
                plan = await call(session, publish, {**selector, **second, "decision_ref": next_decision["decision_ref"]})
                next_write = plan["write_arguments"]
                (release / "Approved" / "v1.0").mkdir(parents=True)
                await call(session, publish, next_write, "already occupied")
                (release / "Approved" / "v1.0").rmdir()
                self.assertEqual(active.read_bytes(), old_manifest)

            for suffix in ("SET_MANIFEST.json", ".receipt.json"):
                fault.write_text(
                    "import os, runpy, sys\n"
                    f"sys.path.insert(0, {str(SERVER.parent)!r})\n"
                    "import publish_approved_set as publisher\n"
                    "atomic_file = publisher._atomic_file\n"
                    "def fail(folder, name, data, **kwargs):\n"
                    "    atomic_file(folder, name, data, **kwargs)\n"
                    f"    if name.endswith({suffix!r}):\n"
                    + ("        os._exit(77)\n" if suffix == ".receipt.json" else
                       "        raise OSError('injected interruption after manifest switch')\n")
                    + "publisher._atomic_file = fail\n"
                    f"runpy.run_path({str(SERVER)!r}, run_name='__main__')\n"
                )
                if suffix == ".receipt.json":
                    async with self.server_url(*endpoint, entrypoint=fault) as url:
                        async with httpx2.AsyncClient(headers={"Accept": "application/json, text/event-stream"}) as client:
                            init = await client.post(url, json={
                                "jsonrpc": "2.0", "id": 0, "method": "initialize",
                                "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                                           "clientInfo": {"name": "lost-response-test", "version": "1"}},
                            })
                            init.raise_for_status()
                            client.headers["Mcp-Session-Id"] = init.headers["Mcp-Session-Id"]
                            ready = await client.post(url, json={"jsonrpc": "2.0", "method": "notifications/initialized"})
                            ready.raise_for_status()
                            with self.assertRaises(httpx2.RemoteProtocolError):
                                await client.post(url, json={
                                    "jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                    "params": {"name": publish, "arguments": next_write},
                                })
                    self.assertTrue((release / ".publication" / f"{plan['plan_sha256']}.receipt.json").is_file())
                else:
                    async with self.session(*endpoint, entrypoint=fault) as session:
                        await call(session, publish, next_write, "Publication I/O failed")
                self.assertEqual(sha256(active.read_bytes()).hexdigest(), plan["new_manifest_sha256"])
                # After the switch, the old carry-forward source can be retired and the sealed packet can drift.
                source.write_bytes(b"post-switch candidate drift")
                next_strip_bytes = external_new.read_bytes()
                second_strip.write_bytes(b"post-switch derivative source drift")

            archive = plan["archive"]
            archived_manifest = project / archive["archived_manifest_path"]
            self.assertEqual(archived_manifest.read_bytes(), old_manifest)
            async with self.session(*endpoint) as session:
                decision_path = project / next_decision["decision_path"]
                decision_bytes = decision_path.read_bytes()
                decision_path.write_bytes(b"decision drift")
                await call(session, publish, next_write, "exact pinned project owner decision")
                decision_path.write_bytes(decision_bytes)
                await call(session, publish, write, "different active manifest")
                archived_manifest.write_bytes(b"archive drift")
                await call(session, publish, next_write, "SHA-256 mismatch")
                archived_manifest.write_bytes(old_manifest)
                external_new.write_bytes(b"active derivative drift")
                await call(session, publish, next_write, "SHA-256 mismatch")
                external_new.write_bytes(next_strip_bytes)
                result = await call(session, publish, next_write)
                self.assertEqual(await call(session, publish, next_write), result)
                old_rear = archive["archived_files"]["Release/rear_v1.0.png"]
                await document_release(session, result, "v1.1", [
                    ("rear", "rear-next", {"asset_id": "rear-first", "artifact": {
                        "path": old_rear["archived_path"], "sha256": old_rear["sha256"],
                    }}),
                    ("side", "side", None),
                ])
            self.assertEqual(result["decision_ref"], next_decision["decision_ref"])
            self.assertEqual(result["decision_attestation"], next_decision["record"]["attestation"])
            self.assertTrue(all(result["verification"].values()))
            self.assertFalse(external_old.exists())
            for path, row in archive["archived_files"].items():
                self.assertEqual(sha256((project / row["archived_path"]).read_bytes()).hexdigest(), row["sha256"])
                self.assertFalse((project / path).exists())
            for row in result["members"]:
                self.assertEqual(sha256((release / row["published_filename"]).read_bytes()).hexdigest(), row["sha256"])
            self.assertEqual(sha256(external_new.read_bytes()).hexdigest(), second["derived_files"][0]["sha256"])
            self.assertEqual(len(list((release / ".publication").glob("*.receipt.json"))), 2)
            self.assertEqual(len(list((release / "_Owner_Approval").glob("*.json"))), 6)
            registry = {row["asset_id"]: row for row in json.loads((project / "registry.json").read_bytes())}
            self.assertEqual(registry["rear-first"]["superseded_by"], "rear-next")
            self.assertEqual(registry["rear-next"]["supersedes"], ["rear-first"])
            self.assertEqual(len(registry["side"]["approval_evidence"]), 2)
            self.assertEqual((project / "STATUS.md").read_text(),
                             "# Release\n\nPublished v1&#46;1&#46;\n\n# Other\n\nKeep this.\n")

    async def test_publish_first_release_and_supersession(self):
        async def call(session, tool, arguments):
            response = await session.call_tool(tool, arguments)
            self.assertFalse(response.is_error, response)
            return response.structured_content

        with TemporaryDirectory() as directory:
            root = Path(directory)
            release = root / "Release"
            work = release / "Candidates"
            work.mkdir(parents=True)
            active = release / "SET_MANIFEST.json"
            tool = "publish_approved_set"
            previous_digest = None
            previous_bytes = None
            previous_member = None

            for minor, color in ((1, "navy"), (2, "orange")):
                version = f"v1.{minor}"
                name = f"front_v.1.{minor}.png"
                candidate = work / name
                Image.new("RGB", (4, 3), color).save(candidate)
                data = candidate.read_bytes()
                digest = sha256(data).hexdigest()

                async with self.session("--edit-root", directory) as session:
                    self.assertCountEqual([row.name for row in (await session.list_tools()).tools], ROOT_TOOLS)
                    review_plan = await call(session, "prepare_approval_set", {
                        "release_root": "Release",
                        "release_version": version,
                        "expected_current_manifest_sha256": previous_digest,
                        "expected_member_ids": ["front"],
                        "selection": [{
                            "member_id": "front",
                            "source_path": candidate.relative_to(root).as_posix(),
                            "source_revision": "fixture",
                            "sha256": digest,
                            "published_filename": f"front-final_v.1.{minor}.png",
                        }],
                    })
                    review = await call(session, "prepare_approval_set", review_plan["write_arguments"])
                    review_manifest = root / review["review_manifest_path"]
                    review_bytes = review_manifest.read_bytes()
                    review_digest = sha256(review_bytes).hexdigest()
                    self.assertEqual(review_digest, review["review_manifest_sha256"])
                    before_plan = sorted(root.rglob("*"))
                    publication = {
                        "release_root": "Release",
                        "review_manifest_path": review["review_manifest_path"],
                        "review_manifest_sha256": review_digest,
                        "release_version": version,
                        "publication_kind": "first" if minor == 1 else "supersession",
                        "expected_current_manifest_sha256": previous_digest,
                    }
                    draft = await call(session, tool, publication)
                    self.assertIsNone(draft["write_arguments"])
                    self.assertIsNone(draft["new_manifest_sha256"])
                    approval = {
                        "mode": "caller_attested",
                        "review_manifest_sha256": review_digest,
                        "publication_review_sha256": draft["publication_review_sha256"],
                        "release_version": version,
                        "date": "2026-12-03",
                        "scope": "Front fixture",
                        "intended_use": "Disposable test release",
                        "limitations": ["Fixture only"],
                        "evidence_reference": f"synthetic-owner-decision/{version}",
                    }
                    plan = await call(session, tool, {**publication, "owner_approval": approval})
                    canonical_review = json.dumps(
                        draft["publication_review"], ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                    ).encode("utf-8")
                    self.assertEqual(sha256(canonical_review).hexdigest(), draft["publication_review_sha256"])
                    amended = await call(session, tool, {**publication, "owner_approval": {
                        **approval, "evidence_reference": "same decision, updated recording location",
                    }})
                    self.assertEqual(draft["publication_review_sha256"], amended["publication_review_sha256"])
                    self.assertNotEqual(plan["plan_sha256"], amended["plan_sha256"])
                    self.assertEqual(draft["publication_review"], plan["publication_review"])
                    self.assertEqual(draft["publication_review_sha256"], plan["publication_review_sha256"])
                    self.assertEqual(plan["state"], "planned")
                    self.assertEqual(plan["previous_manifest_sha256"], previous_digest)
                    self.assertEqual(sorted(root.rglob("*")), before_plan)
                    self.assertEqual(active.read_bytes() if active.exists() else None, previous_bytes)
                    write = plan["write_arguments"]
                    self.assertEqual(write["expected_plan_sha256"], plan["plan_sha256"])
                    if minor == 1:
                        legacy_approval = {key: value for key, value in approval.items()
                                           if key != "publication_review_sha256"}
                        blocked = await session.call_tool(tool, {**write, "owner_approval": legacy_approval})
                        self.assertTrue(blocked.is_error, blocked)
                        self.assertIn("publication_review_sha256", blocked.content[0].text)
                        for change in (
                            {"derived_files": [{"review_path": review["manifest"]["members"][0]["review_copy_path"],
                                                "published_path": "Release/extra.png", "role": "copy",
                                                "sha256": digest}]},
                            {"release_version": "v1.9", "owner_approval": {**approval, "release_version": "v1.9"}},
                        ):
                            blocked = await session.call_tool(tool, {**write, **change})
                            self.assertTrue(blocked.is_error, blocked)
                        self.assertEqual(sorted(root.rglob("*")), before_plan)
                    result = await call(session, tool, write)

                async with self.session("--edit-root", directory) as session:
                    self.assertEqual(await call(session, tool, write), result)

                self.assertEqual(result["state"], "completed")
                self.assertEqual(result["manifest_path"], "Release/SET_MANIFEST.json")
                self.assertEqual(result["previous_manifest_sha256"], previous_digest)
                self.assertEqual(result["new_manifest_sha256"], plan["new_manifest_sha256"])
                self.assertTrue(result["verification"]["active_files"])
                self.assertTrue(result["verification"]["retirement"])
                self.assertTrue((root / result["receipt_path"]).is_file())
                current_bytes = active.read_bytes()
                current_digest = sha256(current_bytes).hexdigest()
                self.assertEqual(current_digest, result["new_manifest_sha256"])
                manifest = json.loads(current_bytes)
                self.assertEqual(manifest["release_version"], version)
                self.assertEqual(manifest["review_packet"]["sha256"], review_digest)
                self.assertEqual(manifest["approval"], write["owner_approval"])
                self.assertEqual(review_manifest.read_bytes(), review_bytes)
                member, = manifest["members"]
                published = release / f"front-final_v.1.{minor}.png"
                self.assertEqual(member["published_filename"], published.name)
                self.assertEqual(sha256(published.read_bytes()).hexdigest(), member["sha256"])
                self.assertEqual(published.read_bytes(), data)
                if previous_member is None:
                    self.assertIsNone(result["archive"])
                else:
                    archive = result["archive"]
                    self.assertTrue(result["verification"]["prior_archive"])
                    self.assertEqual(archive["archived_manifest_sha256"], previous_digest)
                    self.assertEqual((root / archive["archived_manifest_path"]).read_bytes(), previous_bytes)
                    old_entry = archive["archived_files"][previous_member.relative_to(root).as_posix()]
                    old_member, = json.loads(previous_bytes)["members"]
                    self.assertEqual(old_entry["sha256"], old_member["sha256"])
                    archived_bytes = (root / old_entry["archived_path"]).read_bytes()
                    self.assertEqual(sha256(archived_bytes).hexdigest(), old_member["sha256"])
                    self.assertFalse(previous_member.exists())
                previous_bytes = current_bytes
                previous_digest = current_digest
                previous_member = published

    async def test_thin_donor_workflow(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            donor = Image.new("RGBA", (8, 5))
            for x in range(6):
                donor.putpixel((x, 2), (220, 220, 220, 128))
            donor.save(root / "strand.png")

            async with self.session("--edit-root", directory) as session:
                for mode in ("RGB", "RGBA"):
                    with self.subTest(mode=mode):
                        await self.check_thin_donor(session, root, donor.size, mode)

    async def check_thin_donor(self, session, root, size, mode):
        async def call(name, arguments):
            result = await session.call_tool(name, arguments)
            self.assertFalse(result.is_error, result)
            return result

        base_path = f"base-{mode}.png"
        base = Image.new(mode, size, (20, 20, 20) if mode == "RGB" else (20, 20, 20, 37))
        if mode == "RGBA":
            base.putpixel((3, 2), (20, 20, 20, 191))
        base.save(root / base_path)
        editable = [{"polygon": [[2, 1], [5, 1], [5, 3], [2, 3]]}]
        mask_result = await call("build_edit_mask", {
            "source_path": base_path,
            "editable": editable,
            "exclusions": [{"stroke": [[4, 1], [4, 3]], "width_px": 1}],
            "opacity_marks": [{**editable[0], "opacity": 128}],
        })
        mask = mask_result.structured_content
        self.assertEqual(mask["status"], "built")
        self.assertEqual(mask["source_dimensions"], list(size))
        self.assertEqual(mask_result.content[1].type, "image")

        alignment = await call("align_reference", {
            "source_path": "strand.png",
            "target_width": size[0],
            "target_height": size[1],
            "landmarks": [
                {"source": [0, 0], "target": [1, 0]},
                {"source": [6, 0], "target": [7, 0]},
            ],
        })
        aligned = alignment.structured_content
        self.assertEqual(aligned["transform"], [[1, 0, 1], [0, 1, 0]])
        edit = {
            "base_path": base_path,
            "mask_path": mask["mask_path"],
            "exclusions_path": mask["exclusions_path"],
            "donor_path": aligned["output_path"],
            "coverage_threshold": 64,
        }
        if mode == "RGBA":
            edit.update(donor_blend="alpha", opacity_path=mask["opacity_path"])
        preview = await call("protected_edit", {**edit, "stage": "preview"})
        data = preview.structured_content
        self.assertEqual(data["status"], "awaiting_review")
        self.assertEqual(preview.content[1].type, "image")
        self.assertEqual(data["overlay"]["clipped_donor"], "orange")
        self.assertEqual(data["donor_coverage"], {
            "threshold": 64, "available": True, "meaningful_pixels": 6,
            "outside_permission": {"pixels": 3, "bbox": [1, 2, 7, 3]},
            "over_exclusions": {"pixels": 1, "bbox": [4, 2, 5, 3]},
        })

        applied = await call("protected_edit", {
            **edit, "stage": "apply", "confirmed": True, "review_id": data["review_id"],
        })
        output = applied.structured_content
        self.assertEqual(output["status"], "verified")
        self.assertEqual(output["changed_pixels_outside"], 0)
        expected = base.copy()
        for x in (2, 3, 5):
            pixel = (120, 120, 120) if mode == "RGB" else (70, 70, 70, base.getpixel((x, 2))[3])
            expected.putpixel((x, 2), pixel)
        with Image.open(root / output["output_path"]) as saved:
            self.assertEqual(saved.mode, mode)
            self.assertEqual(saved.tobytes(), expected.tobytes())

        reviewed = await call("review_images", {
            "base_path": base_path, "result_path": output["output_path"], "mask_path": mask["mask_path"],
        })
        review = reviewed.structured_content
        self.assertEqual(review["status"], "complete")
        self.assertEqual(review["verification"]["changed_pixels_inside"], 3)
        self.assertEqual(review["verification"]["changed_alpha_pixels"], 0)
        self.assertEqual(review["verification"]["changed_pixels_outside"], 0)
        self.assertEqual(json.loads((root / review["artifacts"]["evidence_path"]).read_text()), review)

    async def wait_for_listener(self, process, port):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if process.poll() is not None:
                self.fail(f"Character MCP exited during startup ({process.returncode})")
            try:
                _, writer = await asyncio.open_connection("127.0.0.1", port)
            except OSError:
                await asyncio.sleep(0.1)
            else:
                writer.close()
                await writer.wait_closed()
                return
        self.fail("Character MCP did not start within 10 seconds")
