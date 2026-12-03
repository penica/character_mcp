# Install Character MCP from a Git marketplace

The repository's [marketplace](../../.agents/plugins/marketplace.json) installs
`character-mcp@character-mcp` from the root of the selected Git snapshot. The
existing [Codex manifest](../../.codex-plugin/plugin.json) packages the
[canonical skill](../../skills/character-protected-edit/SKILL.md) and a
[production HTTPS connection](../../.mcp.production.json). It uses Codex's
native Streamable HTTP client.

## Install

Use Codex CLI 0.173.0 and set `marketplace_git_url` and `marketplace_ref` to
the Git URL and branch or tag supplied by the maintainer. The ref must
contain the marketplace file. Use a fresh Codex profile for acceptance and
run from an empty directory outside the checkout.

```bash
umask 077
scratch="$(mktemp -d)"
mkdir "$scratch/profile" "$scratch/workspace"
export CODEX_HOME="$scratch/profile"
cd "$scratch/workspace"

codex --version
codex plugin marketplace add "$marketplace_git_url" --ref "$marketplace_ref"
codex plugin add character-mcp@character-mcp
codex plugin list
```

Git fetch uses your existing Git access. The production endpoint requires
access through the authorized private network. The package contains only the
endpoint URL. Keep any credentials in their existing Git or client stores and
keep the production profile free of a manually registered `character-mcp`
server, which would take precedence over the bundled connection.

For a model-driven check, sign into Codex in that profile and start a new
session. Check `/mcp` for `character-mcp` and invoke the installed skill
with this read-only prompt.

> Use $character-mcp:character-protected-edit. Load the installed skill and
> call only Character MCP get_context with empty arguments. Report the
> contract version and whether applying an edit requires explicit owner
> approval of the preview. Leave the production job as it is.

Expect a successful native `get_context` result and a description of the
owner approval step. For local work, use the separate
[loopback setup](../../README.md#codex-cli-01730).

## Upgrade

For a tracked branch, publish subsequent revisions with a higher version in
the Codex manifest. In the same profile, refresh the marketplace and start
a new Codex session.

```bash
codex plugin marketplace upgrade character-mcp
codex plugin list
```

In CLI 0.173.0, marketplace upgrade also refreshed the installed plugin.
Recheck the skill and `get_context` in the new session. A fixed tag stays at
its selected revision. To move to a different tag, remove the configured
marketplace, add it with the new ref, and run the install command again.

[OpenAI plugin packaging](https://developers.openai.com/plugins/build/plugins) ·
[Codex MCP configuration](https://developers.openai.com/codex/mcp) ·
[Codex 0.173.0 marketplace upgrade source](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/core-plugins/src/marketplace_upgrade.rs)

## Issue #30 acceptance

Codex CLI 0.173.0 installed version `0.1.0` into an empty profile from a
disposable Git repository. The test gave Codex an HTTPS-shaped Git source
and mapped it to the local repository using Git URL rewriting. A second
fixture commit changed the plugin version to `0.1.1`. Marketplace upgrade
refreshed the installed cache, and a fresh Codex process discovered the
namespaced skill in the new cache. The test covered Git snapshot and upgrade
behavior. Remote Git hosting and its authentication were outside this test.
The model-driven session used the installed cache and reported a background
refresh warning when it tried to resolve the fixture URL without the rewrite.

From the authorized network, Codex's native app server listed 22 tools and
called only `get_context` on production build `3a6a2ededa6a`, contract
`1.0`, before and after the upgrade. Codex reported MCP OAuth status
`unsupported`. No MCP token or OAuth login was needed on this network.
Access from outside the authorized network was outside this test.

In a signed-in Codex turn with only `get_context` exposed from the plugin,
the model read the cached `SKILL.md`, called the native tool successfully,
and reported the contract version and exact-preview approval requirement.
A separate local profile verified that an explicit loopback server entry
overrides the plugin URL while retaining the namespaced skill.
