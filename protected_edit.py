"""Preview and verify lossless masked edits on local PNG files."""

from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import stat
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import uuid4

from mcp.server.mcpserver import Image as MCPImage
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent
from PIL import Image, ImageChops

MAX_BYTES = 32 * 1024 * 1024
MAX_PIXELS = 8_000_000


class ExpectedJobError(ValueError):
    """A job failure with an authored, client-safe recovery message."""


class ActionableToolError(ToolError, ValueError):
    """Expose expected failures through MCP and preserve direct-call compatibility."""


def load_png(root, name, modes):
    parts = name.split("/")
    if any(part in {"", ".", ".."} or "\\" in part or "\0" in part for part in parts):
        raise ExpectedJobError("Supply a root-relative PNG path without traversal.")
    directories = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        with ExitStack() as stack:
            fd = os.open(root, directories)
            stack.callback(os.close, fd)
            for part in parts[:-1]:
                fd = os.open(part, directories, dir_fd=fd)
                stack.callback(os.close, fd)
            file_fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            with os.fdopen(file_fd, "rb") as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
                    raise ExpectedJobError("Use a regular PNG file within the size limit.")
                raw = stream.read(MAX_BYTES + 1)
                if len(raw) != info.st_size:
                    raise ExpectedJobError("The PNG changed while reading. Retry with a stable source.")
        if raw[24:25] != b"\x08":
            raise ExpectedJobError("Use an 8-bit PNG.")
        with Image.open(BytesIO(raw), formats=["PNG"]) as image:
            if (image.mode not in modes or image.width * image.height > MAX_PIXELS
                    or getattr(image, "n_frames", 1) != 1
                    or "transparency" in image.info):
                raise ExpectedJobError("Use a single-frame PNG with the required mode and pixel limit.")
            return image.copy(), sha256(raw).hexdigest()
    except (OSError, Image.DecompressionBombError) as exc:
        raise ExpectedJobError("Use a readable PNG within the configured edit root, without symlinks.") from exc


def load_mask(root, path, size):
    mask, digest = load_png(root, path, {"L"})
    if mask.size != size or any(mask.histogram()[1:255]):
        raise ExpectedJobError("Use a native-size L-mode mask containing only 0 and 255.")
    return mask, digest


def outside_changes(base, result, editable):
    if base.mode != result.mode or base.size != result.size:
        raise ExpectedJobError("Saved PNG geometry or mode changed. Ask the operator to inspect verification before retrying.")
    channels = ImageChops.difference(base, result).split()
    changed = channels[0]
    for channel in channels[1:]:
        changed = ImageChops.lighter(changed, channel)
    protected_changes = ImageChops.multiply(changed, ImageChops.invert(editable))
    return base.width * base.height - protected_changes.histogram()[0]


def preview_image(base, editable, excluded):
    overlay = base.convert("RGBA")
    overlay.paste((0, 255, 255, 255), mask=editable.point(lambda value: value // 2))
    if excluded is not None:
        overlay.paste((255, 0, 255, 255), mask=excluded.point(lambda value: value // 2))
    overlay.thumbnail((768, 768))
    buffer = BytesIO()
    overlay.save(buffer, format="PNG")
    return MCPImage(data=buffer.getvalue(), format="png").to_image_content()


def save_verified(root, base, result, editable):
    with TemporaryDirectory(prefix=".character-mcp-", dir=root) as temporary:
        temporary = Path(temporary)
        path = temporary / "result.png"
        result.save(path, format="PNG", icc_profile=base.info.get("icc_profile"))
        with Image.open(path, formats=["PNG"]) as saved:
            saved.load()
            count = outside_changes(base, saved, editable)
        if count:
            raise ExpectedJobError("Protected pixels changed. Ask the operator to inspect verification before retrying.")
        digest = sha256(path.read_bytes()).hexdigest()
        job_name = f"character-mcp-edit-{uuid4().hex}"
        destination = root / job_name
        destination.mkdir(mode=0o700)
        try:
            path.replace(destination / "result.png")
        except OSError:
            destination.rmdir()
            raise
        return f"{job_name}/result.png", digest, count


def register_protected_edit(mcp, root: Path):
    @mcp.tool()
    def protected_edit(
        stage: Literal["preview", "apply"],
        base_path: str,
        mask_path: str,
        exclusions_path: str | None = None,
        donor_path: str | None = None,
        color: str | None = None,
        review_id: str | None = None,
        confirmed: bool = False,
    ) -> CallToolResult:
        """Preview a protected PNG edit, then apply after the owner reviews the overlay."""
        if (donor_path is None) == (color is None):
            raise ActionableToolError("Supply exactly one of donor_path or color.")
        if color is not None:
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
                raise ActionableToolError("Supply a solid color in #RRGGBB form.")
            color = color.lower()
        try:
            base, base_hash = load_png(root, base_path, {"RGB", "RGBA"})
            editable, mask_hash = load_mask(root, mask_path, base.size)
            excluded = None
            hashes = {"base": base_hash, "mask": mask_hash}
            if exclusions_path is not None:
                excluded, hashes["exclusions"] = load_mask(root, exclusions_path, base.size)
                editable = ImageChops.subtract(editable, excluded)
            if not editable.getbbox():
                raise ActionableToolError("Supply a mask with editable pixels after exclusions.")
            if donor_path is not None:
                donor, hashes["donor"] = load_png(root, donor_path, {base.mode})
                if donor.size != base.size or donor.info.get("icc_profile") != base.info.get("icc_profile"):
                    raise ActionableToolError("Use an aligned donor with the base dimensions and ICC profile.")
            else:
                donor = Image.new("RGB", base.size, color)
                if base.mode == "RGBA":
                    donor.putalpha(base.getchannel("A"))
        except ExpectedJobError as exc:
            raise ActionableToolError(str(exc)) from exc
        review = {"contract": 1, "inputs": hashes, "color": color}
        expected_id = sha256(json.dumps(review, sort_keys=True).encode()).hexdigest()
        metadata = {"review_id": expected_id, "input_sha256": hashes, "color": color}
        blocks = []
        if stage == "preview":
            metadata.update(status="awaiting_review", overlay={"editable": "cyan", "excluded": "magenta"})
            blocks.append(preview_image(base, editable, excluded))
        else:
            if not confirmed or review_id != expected_id:
                raise ActionableToolError("Run a fresh preview and obtain owner confirmation before applying.")
            result = base.copy()
            result.paste(donor, mask=editable)
            try:
                output, digest, count = save_verified(root, base, result, editable)
            except ExpectedJobError as exc:
                raise ActionableToolError(str(exc)) from exc
            except OSError as exc:
                raise ActionableToolError("Check free space and write access to the configured edit root.") from exc
            metadata.update(status="verified", confirmation="caller_attestation", output_path=output,
                            output_sha256=digest, changed_pixels_outside=count)
        return CallToolResult(
            content=[TextContent(type="text", text=json.dumps(metadata)), *blocks],
            structured_content=metadata,
        )
