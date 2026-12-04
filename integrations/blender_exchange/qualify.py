"""Qualify the installed runtime interfaces using an isolated synthetic workspace."""

import argparse
import asyncio
from contextlib import contextmanager
import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

import exchange_transport
from exchange_transport import digest, read_packet, seal_packet

OVERLAY = Path(__file__).resolve().parent
CREATE_OUTPUTS = """
import bpy
from pathlib import Path
import sys

root = Path(sys.argv[-1])
bpy.ops.wm.save_as_mainfile(filepath=str(root / "synthetic.blend"))
for index in range(1, 9):
    image = bpy.data.images.new(f"view-{index}", width=16, height=16, alpha=True)
    image.pixels[:] = [index / 8, .25, .75, 1] * 256
    image.filepath_raw = str(root / f"frame-{index:04}.png")
    image.file_format = "PNG"
    image.save()
"""
START_BROKER = """
import os
from pathlib import Path
import sys

sys.path.insert(0, sys.argv[1])
from broker import Broker
from store import Store, digest, encode

root, job, sha = Path(sys.argv[2]), sys.argv[3], sys.argv[4]
store = Store(root / "state", root / "inputs")
request = {"input_sha256": sha, "mode": "cycles_animation", "width": 16,
           "height": 16, "start": 1, "end": 8, "samples": 1}
store.submit({**request, "job_id": job, "plan_id": digest(encode(store.plan(request)).encode())})
assert store.claim()[0] == job
store.finish(job, {"synthetic": True}, {
    path.name: path.read_bytes() for path in (root / "outputs").glob("frame-*.png")
})
assert store.complete(job)
with Broker(str(root / "broker.sock"), os.getuid(), store, None) as broker:
    broker.serve_forever()
"""


@contextmanager
def process(command, socket, cwd):
    child = subprocess.Popen(command, cwd=cwd)
    try:
        for _ in range(100):
            if child.poll() is not None:
                raise RuntimeError(f"Fixture server exited with {child.returncode}")
            if socket.is_socket():
                break
            time.sleep(.05)
        else:
            raise RuntimeError("Fixture server did not start")
        yield
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


@contextmanager
def overlay(root, number):
    socket = root / f"exchange-{number}.sock"
    with process([sys.executable, "-B", str(root / "overlay/serve.py"), "--config", str(root / "config.json"),
                  "--socket", str(socket)], socket, root):
        yield socket


async def exercise(socket, root, job, names, source_receipt, reverse, previous=None):
    async with httpx.AsyncClient(transport=httpx.AsyncHTTPTransport(uds=str(socket))) as http:
        async with streamable_http_client("http://localhost/mcp", http_client=http) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                name = "blender_artifact_exchange"
                assert [tool.name for tool in (await session.list_tools()).tools] == [name]
                assert str((await session.list_resources()).resources[0].uri) == "blender://exchange/guide"

                async def call(**args):
                    reply = await session.call_tool(name, arguments=args)
                    assert not reply.isError, reply
                    return reply.structuredContent

                assert (await call(action="discover"))["render_jobs"] == [job]
                if previous is not None:
                    for submitted in previous:
                        assert (await call(action="status", **submitted))["state"] == "committed"
                    assert (await call(action="import", **reverse))["state"] == "imported"
                    return previous
                plans = [
                    {"source": "broker", "broker_job_id": job, "transfer_id": str(uuid4()), "frames": names[:1]},
                    {"source": "broker", "broker_job_id": job, "transfer_id": str(uuid4()), "frames": names},
                    {"source": "workspace", "transfer_id": source_receipt["transfer_id"],
                     "source_manifest_sha256": source_receipt["manifest_sha256"]},
                ]
                recover = []
                for args, selected in zip(plans, [names[:1], names, names]):
                    plan = await call(action="plan", **args)
                    receipt = {key: plan[key] for key in ("transfer_id", "manifest_sha256")}
                    assert (await call(action="status", **receipt))["state"] == "not_committed"
                    commit_args = {**args, "manifest_sha256": receipt["manifest_sha256"]}
                    committed = await call(action="commit", **commit_args)
                    assert committed == await call(action="commit", **commit_args)
                    manifest, files = read_packet(root / "blender-out", **{
                        "transfer_id": receipt["transfer_id"],
                        "expected_manifest_sha256": receipt["manifest_sha256"],
                    })
                    assert [member["name"] for member in manifest["artifacts"]] == selected
                    assert files == {file: (root / "outputs" / file).read_bytes() for file in selected}
                    recover.append(receipt)
                imported = await call(action="import", **reverse)
                ref = imported["workspace_refs"][0]
                assert (root / "inbox" / ref["path"]).read_bytes() == (root / "outputs" / names[0]).read_bytes()
                assert imported["manifest"]["artifacts"][0]["metadata"]["authority"] == {"synthetic": True}
                return recover


def qualify(root, blender, runtime):
    for name in ("outputs", "exports", "inbox", "blender-out", "character-out", "inputs", "state"):
        (root / name).mkdir()
    installed = root / "overlay"
    installed.mkdir()
    for name in ("adapter.py", "serve.py", "workspace_export.py", "workspace_sources.py", "README.md"):
        shutil.copyfile(OVERLAY / name, installed / name)
    shutil.copyfile(exchange_transport.__file__, installed / "exchange_transport.py")
    fixture = root / "create_outputs.py"
    fixture.write_text(CREATE_OUTPUTS)
    blender_args = [str(blender), "--background", "--factory-startup", "--disable-autoexec",
                    "--threads", "2", "--python-exit-code", "1", "--python"]
    subprocess.run([*blender_args, str(fixture), "--", str(root / "outputs")], cwd=root, check=True)
    data = (root / "outputs" / "synthetic.blend").read_bytes()
    input_pin = digest(data)
    (root / "inputs" / f"{input_pin}.blend").write_bytes(data)
    names = [f"frame-{index:04}.png" for index in range(1, 9)]
    job = str(uuid4())
    workspace_transfer = str(uuid4())
    frame_descriptors = [{"name": name, "role": "beauty", "metadata": {"view_degrees": index * 45}}
                         for index, name in enumerate(names)]
    (root / "descriptor.json").write_text(json.dumps({
        "transfer_id": workspace_transfer, "artifacts": frame_descriptors,
        "metadata": {"view_order": names, "framing": {"width": 16, "height": 16}},
    }))
    config = root / "config.json"
    config.write_text(json.dumps({
        "workspace_id": "workspace", "character_project_id": "project", "character_job_id": "job",
        "source_build": "synthetic", "workspace_exports": str(root / "exports"),
        "workspace_inbox": str(root / "inbox"), "blender_outbox": str(root / "blender-out"),
        "character_outbox": str(root / "character-out"), "broker_socket": str(root / "broker.sock"),
        "render_jobs": {job: input_pin}, "allow_import": True,
    }))
    broker_command = [sys.executable, "-B", "-c", START_BROKER, str(runtime), str(root), job, input_pin]
    with process(broker_command, root / "broker.sock", root):
        result = subprocess.run([
            *blender_args, str(installed / "workspace_export.py"), "--", "--config", str(config),
            "--output-root", str(root / "outputs"), "--descriptor", str(root / "descriptor.json"),
        ], cwd=root, check=True, stdout=subprocess.PIPE, text=True)
        prefix = "BLENDER_EXCHANGE_RECEIPT "
        source = next(json.loads(line.removeprefix(prefix)) for line in result.stdout.splitlines()
                      if line.startswith(prefix))
        frame = (root / "outputs" / names[0]).read_bytes()
        reverse = seal_packet(root / "character-out", {
            "schema": "mcp-artifact-transfer/v1", "transfer_id": str(uuid4()),
            "source_service": "character", "source_build": "synthetic", "source_workspace": "project/job",
            "destination": {"service": "blender", "workspace_id": "workspace"},
            "metadata": {"project_id": "project", "job_id": "job"},
            "artifacts": [{"name": "review.png", "role": "review", "size_bytes": len(frame),
                           "sha256": digest(frame), "metadata": {"authority": {"synthetic": True}}}],
        }, {"review.png": frame})
        with overlay(root, 1) as socket:
            previous = asyncio.run(exercise(socket, root, job, names, source, reverse))
        (root / "character-out" / reverse["transfer_id"]).rename(root / "removed-peer-packet")
        (root / "exports" / source["transfer_id"]).rename(root / "removed-export-source")
    (root / "broker.sock").unlink(missing_ok=True)
    # Durable reads still work with the broker and original source packets gone.
    with overlay(root, 2) as socket:
        asyncio.run(exercise(socket, root, job, names, source, reverse, previous))
    assert digest((root / "outputs" / "synthetic.blend").read_bytes()) == input_pin
    print(json.dumps({"state": "passed", "export_receipts": previous, "import_receipt": reverse}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blender", type=Path, required=True)
    parser.add_argument("--render-runtime", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="blender-exchange-") as tmp:
        root = Path(tmp)
        # Keep Blender configuration and caches inside the disposable fixture.
        os.environ["XDG_CACHE_HOME"] = str(root / "cache")
        os.environ["XDG_CONFIG_HOME"] = str(root / "xdg-config")
        os.environ["XDG_DATA_HOME"] = str(root / "xdg-data")
        os.environ["BLENDER_USER_CONFIG"] = str(root / "config")
        os.environ["BLENDER_USER_SCRIPTS"] = str(root / "scripts")
        os.environ["BLENDER_USER_EXTENSIONS"] = str(root / "extensions")
        qualify(root, args.blender.resolve(strict=True), args.render_runtime.resolve(strict=True))


if __name__ == "__main__":
    main()
