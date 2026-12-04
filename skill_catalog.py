"""Load and serve the canonical Character MCP skill as a startup snapshot."""

from contextlib import ExitStack
from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path
from stat import S_ISREG

SKILL_NAME = "character-protected-edit"
SKILL_URI = f"skill://{SKILL_NAME}/SKILL.md"
SKILL_FILES = (
    "SKILL.md",
    "references/align-reference.md",
    "references/asset-lifecycle.md",
    "references/build-edit-mask.md",
    "references/comfy-generate.md",
    "references/project-job.md",
    "references/protected-edit.md",
    "references/review-images.md",
)
MAX_FILE_BYTES = 64 * 1024


@dataclass(frozen=True)
class SkillFile:
    path: str
    data: bytes

    @property
    def uri(self) -> str:
        return f"skill://{SKILL_NAME}/{self.path}"


def read_packaged_file(root: Path, relative: str) -> bytes:
    """Read an internally selected relative file without following symlinks."""
    *directories, name = relative.split("/")
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as stack:
        directory = os.open(root, directory_flags)
        stack.callback(os.close, directory)
        for part in directories:
            directory = os.open(part, directory_flags, dir_fd=directory)
            stack.callback(os.close, directory)
        fd = os.open(
            name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory,
        )
        stack.callback(os.close, fd)
        if not S_ISREG(os.fstat(fd).st_mode):
            raise ValueError(f"{relative} must be a regular file")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            data = stream.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise ValueError(f"{relative} must contain at most {MAX_FILE_BYTES} bytes")
    return data


def load_catalog(repo_root: Path) -> tuple[str, tuple[SkillFile, ...]]:
    """Read only the pinned paths, rejecting symlinks at every catalog level."""
    files = []
    for relative in SKILL_FILES:
        data = read_packaged_file(repo_root, f"skills/{SKILL_NAME}/{relative}")
        if not data:
            raise ValueError(f"{relative} must contain at least one byte")
        data.decode("utf-8")
        files.append(SkillFile(relative, data))

    # The canonical frontmatter uses two plain scalar fields.
    opening, *lines = files[0].data.decode("utf-8").splitlines()
    fields = {}
    if opening != "---" or "---" not in lines:
        raise ValueError("SKILL.md must start with delimited frontmatter")
    for line in lines[:lines.index("---")]:
        key, separator, value = line.partition(": ")
        if not separator or key not in {"name", "description"} or key in fields:
            raise ValueError("SKILL.md frontmatter requires one name and one description")
        fields[key] = value
    if fields.get("name") != SKILL_NAME:
        raise ValueError(f"SKILL.md name must be {SKILL_NAME}")
    description = fields.get("description", "")
    if (
        not 0 < len(description) <= 1024
        or description != description.strip()
        or not description[0].isalpha()
        or description.casefold() in {"y", "n", "yes", "no", "true", "false", "on", "off", "null"}
        or not description.isprintable()
        or ": " in description
        or " #" in description
    ):
        raise ValueError("SKILL.md description must be a plain scalar of 1–1024 characters")
    return description, tuple(files)


def create_skills_server(repo_root: Path, *, version: str, instructions: str | None = None, lifespan=None):
    """Build the opt-in server using the upstream SEP-2640 extension."""
    try:
        from mcp.server.skills import Skills
    except ModuleNotFoundError as exc:
        if exc.name != "mcp.server.skills":
            raise
        raise ValueError(
            "installed MCP SDK lacks mcp.server.skills; see docs/skills-over-mcp.md "
            "for the pinned staging installation"
        ) from exc

    from mcp.server.mcpserver import MCPServer
    from mcp.server.mcpserver.resources import TextResource
    from mcp.shared.exceptions import MCPError
    from mcp.shared.skills import GetSkillResult, ListSkillsResult, Skill, SkillResource
    from mcp.types import INVALID_PARAMS

    description, files = load_catalog(repo_root)

    def build_manifest():
        return Skill(
            uri=SKILL_URI,
            frontmatter={"name": SKILL_NAME, "description": description},
            resources=[
                SkillResource(uri=file.uri, size=len(file.data), digest=f"sha256:{sha256(file.data).hexdigest()}")
                for file in files
            ],
        )

    async def list_skills(ctx, params):
        return ListSkillsResult(skills=[Skill.model_validate_json(manifest)])

    async def get_skill(ctx, params):
        if params.uri != SKILL_URI:
            raise MCPError(code=INVALID_PARAMS, message="Unknown skill URI")
        return GetSkillResult(skill=Skill.model_validate_json(manifest))

    manifest = build_manifest().model_dump_json()
    server = MCPServer(
        "Character MCP", version=version, instructions=instructions,
        extensions=[Skills(list_skills=list_skills, get_skill=get_skill)], lifespan=lifespan,
    )
    for file in files:
        server.add_resource(TextResource(
            uri=file.uri, name=file.path, mime_type="text/markdown", text=file.data.decode("utf-8"),
        ))
    return server
