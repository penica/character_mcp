# Skills over MCP Implementation Plan

Tracking: [issue #16](https://github.com/penica/character_mcp/issues/16). This change adds an opt-in SEP-2640 catalog to the existing Streamable HTTP endpoint. The bundled plugin and local installation methods remain available for clients without runtime support.

## Implementation contract

- Add `--serve-skills` and construct the MCP server with the Python SDK `Skills` extension only when the flag is enabled. Keep the existing transport, routes, discovery, guides, validation, and all 15 tools in the fully configured server. Discover the versioned repository's canonical `skills/character-protected-edit/` directory, independently of `--edit-root`.
- Build an immutable in-memory catalog from the canonical `SKILL.md` and Markdown under its `references/` directory. Validate portable frontmatter, skill name and file bounds. Reject symlinks, path escapes, nonregular files and unknown resource URIs. Use explicitly registered `skill://` resources or an exact lookup of preloaded files. Calculate sizes and SHA-256 from the exact bytes that are served. Use the SDK wire models and capability negotiation for `skills/list` and `skills/get`. Refresh the catalog on process restart.
- Prefer a released compatible `mcp` SDK. At planning time the available PyPI release is 2.3.0 without `mcp.server.skills`. Upstream commit `77001c96f9507be0f4d009b83210a384a5e08bda` has the API. If PyPI remains behind, prototype and test against that exact commit in an isolated staging virtualenv and document the command. Keep the default production requirements unchanged, and make the opt-in flag fail with a clear message when the SDK lacks the extension. Never change the live service for this task.
- Document install and invocation for Claude Code beta. Keep the local bundle as the supported Codex and ChatGPT path until native runtime discovery is available. Report Pi support only if verified.

## Acceptance

Run Ruff and the current tests on the default environment. On a temporary Streamable HTTP server with a compatible SDK, verify the flag-off baseline, negotiated extension and unchanged 15-tool list and schemas with project binding and ComfyUI configured, listing and fetching the canonical skill, reading the exact SKILL.md and reference bytes, matching sizes and hashes, and rejection of missing, traversal and symlink inputs. Verify Claude Code discovery or report the exact unsupported/authentication condition. Use an isolated profile and avoid changes to global client configuration. Record the SDK revision tested and keep production deployment pending use of a released, tested dependency.

## Verification results

- The released SDK 2.3.0 and the isolated upstream pin each ran 149 tests with 148 passes and one dependency-specific skip. The pinned run verified negotiation, exact resource contents and digests, and identical declarations for all 15 fully configured tools.
- An authenticated interactive Claude Code 2.1.335 session showed `character-current:character-protected-edit` as an MCP skill in `/skills` against the isolated current build.
- The prototype remains opt-in. The verification covered isolated endpoints. Production rollout depends on a compatible released SDK and separate deployment verification.


Sources: [Python SDK](https://py.sdk.modelcontextprotocol.io/v2/api/mcp/server/skills/), [SEP-2640](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/seps/2640-skills-extension.md), [Claude Code](https://code.claude.com/docs/en/mcp#use-skills-from-mcp-servers), [client implementation tracker](https://github.com/modelcontextprotocol/ext-skills/blob/main/docs/implementations.md).

## Run the staging prototype

From the repository root, install the pinned SDK in a disposable virtualenv.
The released SDK 2.3.0 can run the standard server. With `--serve-skills`,
2.3.0 exits with a message pointing to the staging installation.

```bash
skills_demo="$(mktemp -d)"
git clone https://github.com/modelcontextprotocol/python-sdk.git "$skills_demo/python-sdk"
git -C "$skills_demo/python-sdk" checkout --detach 77001c96f9507be0f4d009b83210a384a5e08bda
python3 -m venv "$skills_demo/venv"
"$skills_demo/venv/bin/python" -m pip install -r requirements.txt \
  "$skills_demo/python-sdk" "$skills_demo/python-sdk/src/mcp-types"
mkdir "$skills_demo"/{job,project,client,claude}
"$skills_demo/venv/bin/python" - "$skills_demo" <<'PY_CONFIG'
import json
from pathlib import Path
import sys

root = Path(sys.argv[1])
(root / "project.json").write_text(json.dumps({
    "project_id": "sample-project",
    "job_id": "sample-job",
    "project_root": str(root / "project"),
    "candidate_dirs": [],
    "qc_dirs": [],
    "revision_roots": [],
}), encoding="utf-8")
PY_CONFIG
"$skills_demo/venv/bin/python" server.py --serve-skills --port 8876 \
  --edit-root "$skills_demo/job" --project-config "$skills_demo/project.json" \
  --comfy-url http://127.0.0.1:8188
```

Install both SDK packages from the same commit because the SDK requires a
matching `mcp-types` version. With only `--serve-skills`, the server offers the
catalog alongside `get_context` and `get_tool_guide`. The example configures
all 15 tools. A running ComfyUI instance is only needed when a tool calls it.
The catalog snapshots the canonical `SKILL.md` and seven allowlisted UTF-8
Markdown references, up to 64 KiB per file, when the server starts. Restart after
updating the checkout. The optional flag uses POSIX directory and
no-follow file operations.

Run the protocol check from the checkout with the same staging Python.
It starts its own temporary servers and uses an SDK client that requests
the Skills extension.

```bash
"$skills_demo/venv/bin/python" -m unittest discover -s tests -p test_streamable_http.py -v
```

## Discover in Claude Code beta

Use Claude Code 2.1.331 or later in a terminal session with an account and
model that support MCP skills. From a separate shell, set `skills_demo`
to the staging directory created above, then register only the test endpoint
in an isolated client profile.

```bash
cd "$skills_demo/client"
export CLAUDE_CONFIG_DIR="$skills_demo/claude"
claude mcp add --scope local --transport http character-mcp http://127.0.0.1:8876/mcp
claude
```

Check the connection with `/mcp`, then open `/skills` or the slash menu
and look for `character-mcp:character-protected-edit`. Invoke it with
`/character-mcp:character-protected-edit`. The beta depends on the
account's authentication and organization settings. [Claude Code MCP skills](https://code.claude.com/docs/en/mcp#use-skills-from-mcp-servers)

For Codex and ChatGPT, use the [local skill bundle](../README.md#use-the-cross-agent-bundle).
