# Skills over MCP Implementation Plan

Tracking: [issue #16](https://github.com/penica/character_mcp/issues/16). This change adds an opt-in SEP-2640 catalog to the existing Streamable HTTP endpoint. The bundled plugin and local installation methods remain available for clients without runtime support.

## Implementation contract

- Add `--serve-skills` and construct the MCP server with the Python SDK `Skills` extension only when the flag is enabled. Keep the existing transport, routes, eight tools and default behavior. Discover the versioned repository's canonical `skills/character-protected-edit/` directory, independently of `--edit-root`.
- Build an immutable in-memory catalog from the canonical `SKILL.md` and Markdown under its `references/` directory. Validate portable frontmatter, skill name and file bounds. Reject symlinks, path escapes, nonregular files and unknown resource URIs. Use explicitly registered `skill://` resources or an exact lookup of preloaded files. Calculate sizes and SHA-256 from the exact bytes that are served. Use the SDK wire models and capability negotiation for `skills/list` and `skills/get`. Refresh the catalog on process restart.
- Prefer a released compatible `mcp` SDK. At planning time the available PyPI release is 2.3.0 without `mcp.server.skills`. Upstream commit `77001c96f9507be0f4d009b83210a384a5e08bda` has the API. If PyPI remains behind, prototype and test against that exact commit in an isolated staging virtualenv and document the command. Keep the default production requirements unchanged, and make the opt-in flag fail with a clear message when the SDK lacks the extension. Never change the live service for this task.
- Document install and invocation for Claude Code beta. Keep the local bundle as the supported Codex and ChatGPT path until native runtime discovery is available. Report Pi support only if verified.

## Acceptance

Run Ruff and the current tests on the default environment. On a temporary Streamable HTTP server with a compatible SDK, verify the flag-off baseline, negotiated extension and unchanged eight-tool list with tools enabled, listing and fetching the canonical skill, reading the exact SKILL.md and reference bytes, matching sizes and hashes, and rejection of missing, traversal and symlink inputs. Verify Claude Code discovery or report the exact unsupported/authentication condition. Use an isolated profile and avoid changes to global client configuration. Record the SDK revision tested and keep production deployment pending use of a released, tested dependency.

Sources: [Python SDK](https://py.sdk.modelcontextprotocol.io/v2/api/mcp/server/skills/), [SEP-2640](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/seps/2640-skills-extension.md), [Claude Code](https://code.claude.com/docs/en/mcp#use-skills-from-mcp-servers), [client implementation tracker](https://github.com/modelcontextprotocol/ext-skills/blob/main/docs/implementations.md).
