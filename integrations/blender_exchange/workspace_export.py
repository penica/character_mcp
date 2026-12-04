"""Generate a pinned workspace packet from existing Blender output files."""

import argparse
import json
import os
from pathlib import Path
import re
import stat
import sys

if __package__:
    from .adapter import Config, LIMIT, SCHEMA, require_uuid, scoped_directory
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from adapter import Config, LIMIT, SCHEMA, require_uuid, scoped_directory

from exchange_transport import digest, seal_packet

BASENAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,254}")


def read_outputs(output_root, members):
    if not isinstance(members, list) or not 1 <= len(members) <= 1024:
        raise ValueError("Supply an ordered list of 1–1024 output members.")
    artifacts = []
    files = {}
    remaining = LIMIT
    root_fd = os.open(scoped_directory(output_root), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for member in members:
            name = member["name"]
            if not BASENAME.fullmatch(name) or name.endswith(".") or name in files:
                raise ValueError("Supply distinct, safe output basenames.")
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=root_fd)
            with os.fdopen(fd, "rb") as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_size > remaining:
                    raise ValueError("Use regular output files within the packet size limit.")
                raw = stream.read(info.st_size + 1)
                if len(raw) != info.st_size:
                    raise ValueError("An output changed during capture. Finish writing it and retry.")
            remaining -= len(raw)
            files[name] = raw
            artifacts.append({"name": name, "size_bytes": len(raw), "sha256": digest(raw),
                              "role": member["role"], "metadata": member.get("metadata", {})})
    finally:
        os.close(root_fd)
    return artifacts, files


def generate(config, output_root, transfer_id, members, metadata):
    """Call from trusted Blender code after output files are complete."""
    import bpy

    require_uuid(transfer_id)
    artifacts, files = read_outputs(output_root, members)
    manifest = {
        "schema": SCHEMA, "transfer_id": transfer_id, "source_service": "blender",
        "source_workspace": config.workspace_id, "source_build": config.source_build,
        "destination": config.destination, "artifacts": artifacts,
        "metadata": {**metadata, "blender_version": bpy.app.version_string},
    }
    return seal_packet(config.workspace_exports, manifest, files)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--descriptor", type=Path, required=True)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    with args.descriptor.open("rb") as stream:
        raw = stream.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError("Output descriptor exceeds 1 MiB.")
    descriptor = json.loads(raw)
    receipt = generate(Config.load(args.config), args.output_root, descriptor["transfer_id"],
                       descriptor["artifacts"], descriptor.get("metadata", {}))
    print("BLENDER_EXCHANGE_RECEIPT", json.dumps(receipt), flush=True)


if __name__ == "__main__":
    main()
