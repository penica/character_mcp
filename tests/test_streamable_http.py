"""Exercise the server's command-line entry point with a real MCP client."""

import asyncio
from base64 import b64decode
from contextlib import asynccontextmanager
from hashlib import sha256
from io import BytesIO
from importlib.util import find_spec
import json
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from PIL import Image

import prepare_candidates as candidates
from skill_catalog import SKILL_FILES, SKILL_NAME, SKILL_URI
from validation_fixture import provision_fixture

SERVER = Path(__file__).resolve().parents[1] / "server.py"
HAS_SKILLS = find_spec("mcp.server.skills") is not None
DISCOVERY_TOOLS = {"get_context", "get_tool_guide"}
ROOT_TOOLS = DISCOVERY_TOOLS | {
    "protected_edit", "align_reference", "review_images", "build_edit_mask",
    "artifact_source_packet", "artifact_stage_packet", "artifact_verify_replay",
    "prepare_candidates", "prepare_approval_set", "publish_approved_set",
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
    async def session(self, *args):
        async with self.server_url(*args) as url:
            async with asyncio.timeout(10):
                async with streamable_http_client(url) as (read, write):
                    async with ClientSession(read, write) as session:
                        info = await session.initialize()
                        self.assertEqual(info.server_info.name, "Character MCP")
                        self.assertIn("call get_context first", info.instructions)
                        yield session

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
                        ROOT_TOOLS | {"comfy_generate", "inspect_file", "stage_project_inputs", "export_job_results"},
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

    async def test_explicit_version_and_validation_endpoint(self):
        endpoint = "https://validation.example/character-validation/mcp"
        async with self.session("--server-version", "fixture-build", "--validation-url", endpoint) as session:
            result = await session.call_tool("get_context", {})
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

    async def test_workflow_guide_discovery(self):
        canonical = SERVER.parent / "skills" / SKILL_NAME
        async with self.session() as session:
            context = (await session.call_tool("get_context", {})).structured_content
            self.assertNotIn(str(SERVER.parent), json.dumps(context))
            for path in SKILL_FILES:
                selector = SKILL_NAME if path == "SKILL.md" else f"{SKILL_NAME}/{path}"
                with self.subTest(selector=selector):
                    call = context["guides"][selector]["call"]
                    self.assertEqual(call, {
                        "name": "get_tool_guide", "arguments": {"tool_name": selector},
                    })
                    self.assertEqual(call, context["guide_calls"][selector])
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
                self.assertEqual(set(tools), ROOT_TOOLS | {
                    "inspect_file", "stage_project_inputs", "export_job_results",
                })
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
                self.assertEqual(set(tools), ROOT_TOOLS | {"inspect_file", "stage_project_inputs", "export_job_results"})
                schema = tools["protected_edit"].input_schema
                self.assertEqual(set(schema["required"]), {"stage", "base_path", "mask_path"})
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
                    plan = await call(session, tool, {
                        "release_root": "Release",
                        "review_manifest_path": review["review_manifest_path"],
                        "review_manifest_sha256": review_digest,
                        "release_version": version,
                        "publication_kind": "first" if minor == 1 else "supersession",
                        "expected_current_manifest_sha256": previous_digest,
                        "owner_approval": {
                            "mode": "caller_attested",
                            "review_manifest_sha256": review_digest,
                            "release_version": version,
                            "date": "2026-12-03",
                            "scope": "Front fixture",
                            "intended_use": "Disposable test release",
                            "limitations": ["Fixture only"],
                            "evidence_reference": f"synthetic-owner-decision/{version}",
                        },
                    })
                    self.assertEqual(plan["state"], "planned")
                    self.assertEqual(plan["previous_manifest_sha256"], previous_digest)
                    self.assertEqual(sorted(root.rglob("*")), before_plan)
                    self.assertEqual(active.read_bytes() if active.exists() else None, previous_bytes)
                    write = plan["write_arguments"]
                    self.assertEqual(write["expected_plan_sha256"], plan["plan_sha256"])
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
