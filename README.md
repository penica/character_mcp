# Character MCP

Character MCP is a standalone Streamable HTTP server for AI-assisted character production. Daisy is the first project informing its design. The default configuration advertises discovery tools. Image and artifact tools require an edit root.

## Daisy production deployment

On the authorized private network, connect to `https://mcp.hp-z4.penic.net/character/mcp` and call `get_context({})`. The latest [recorded production readback](docs/handoffs/121-scoped-documentation-production.md#final-engineering-acceptance) reported build `b92cfb87be075121ae825033287b515da80aefe3`, contract `1.0`, with 32 callable tools on the `daisy / master-body` binding. The production filename token is dotted. Project lifecycle writes are enabled for the authorized Master Body release root. Publication still requires explicit owner approval tied to the exact reviewed selection and publication plan. For effective permissions and detailed path conventions, call `get_context({"detail":"full"})`.

For the disposable acceptance workflow, see the [r02 runbook](docs/mcp-guides/r02_validation.md) and [verification matrix](docs/handoffs/daisy-back-r02-acceptance-matrix.md).

## Run locally

With Python 3.11 or later:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python server.py
```

Add `http://127.0.0.1:8765/mcp` to an MCP client using Streamable HTTP. Use `--port` to change the listening port. The server binds to loopback and writes request and lifecycle logs to the terminal. See [SECURITY.md](SECURITY.md) for network access and reporting.

For a disposable project lifecycle run, see the [gate 6 operator bootstrap and verification matrix](docs/handoffs/lifecycle-validation-acceptance.md) and [fresh-client MCP runbook](docs/mcp-guides/lifecycle_validation.md).

For the Phase 1 candidate, see the [rollout proposal](docs/handoffs/comfyui-phase1-rollout.md) and [independent acceptance procedure](docs/handoffs/comfyui-phase1-coordinator.md#independent-coordinator-acceptance).

For disposable generation, use the [validation bootstrap commands and discovery checks](docs/mcp-guides/comfy_generate.md#disposable-generation-validation).

## Tools

Start with `--edit-root /path/to/job-root` to enable the image and artifact tools. Use a dedicated directory containing the inputs intended for this server. Paths are relative to that directory.

| Tool | What to provide | What it returns |
| --- | --- | --- |
| `discover_artifacts` | Bound scope and optional authorized relative directory or exact mapped Asset ID. | Paged release members and declared scopes, candidate/QC/job listings, and verified file hashes. |
| `inspect_file` | Bound root, relative PNG, JSON or Markdown path, and optional hash or native pixel region. | Byte pin, PNG header and color declarations, document content or exact PNG samples and a native image preview. |
| [`normalize_image_color`](docs/mcp-guides/normalize_image_color.md) | Pinned job PNG and color reference, plus explicit sRGB assumptions for untagged inputs. | Read-only relabel or ICC conversion comparison and an optional verified job PNG. |
| [`validate_project`](docs/mcp-guides/validate_project.md) | Exact bound project ID and granted repository or release scope. | Static findings, archive and derivative verification, and optional pinned job evidence. |
| `stage_project_inputs` | Bound project and job IDs, ordered pinned project paths or mapped Asset MCP IDs. | A sealed job packet and verified job-relative input references. |
| `record_edit` | Bound IDs, record version, and structured provenance with pinned evidence. | Reviewed write arguments or an immutable job record with a file pin. |
| `export_job_results` | Bound IDs, job-relative outputs, and exact project-relative destinations. | A pinned export plan or verified batch receipt with an optional inline PNG preview. |
| [`build_edit_mask`](docs/mcp-guides/build_edit_mask.md) | Source PNG and editable marks or compact components, with optional exclusions and opacity. For refinements, include a pinned prior definition. | Binary permission mask, optional exclusions and opacity maps, overlay, and JSON evidence. |
| [`prepare_donor`](docs/mcp-guides/prepare_donor.md) | Pinned aligned donor, native feature and permission masks, and optional restoration source. | Prepared RGBA donor, restoration diagnostics, and protected preview arguments. |
| [`protected_edit`](docs/mcp-guides/protected_edit.md) | Base, mask, optional exclusions, and an aligned donor or solid color. Show the preview to the owner, then pass the review ID and `confirmed=true` with the same inputs. | Preview overlay and donor coverage, or verified PNG path, hashes, and protected-pixel count. Project-bound request IDs recover sealed previews with bounded image delivery. Pinned review and apply receipts support durable retries. |
| `align_reference` | Source, target canvas dimensions, and either a crop placement or corresponding landmarks. | Aligned transparent PNG path, transform, residuals, hashes, and placement geometry when used. |
| [`analyze_image_region`](docs/mcp-guides/analyze_image_region.md) | Pinned job PNG, optional native box, aligned comparison and binary mask. | Exact native statistics, tiled coverage, global differences and components, and optional pinned JSON and mismatch PNG evidence. |
| `review_images` | Base and result, with optional crop boxes, mask, ordered panels, or named pixel checks. | Comparison and diagnostic images, artifact pins, and JSON evidence. |
| `comfy_generate` | A submission UUID and settings for the selected workflow. | A job record and status, with the executed graph and raw output hash when the job completes. |
| [`generation_batch`](docs/mcp-guides/generation_batch.md) | A batch UUID and ordered enabled versioned recipe arguments. | A pinned plan, recoverable submission attempts, progress and sealed evidence. |
| [`canvas_geometry`](docs/mcp-guides/canvas_geometry.md) | Pinned job PNG and extension margins or enlargement method. | Pinned canvas and outpaint masks, regional or Real-ESRGAN handoff, or independent geometry verification. |
| [`regional_generation`](docs/mcp-guides/regional_generation.md) | Pinned native PNGs for prepare, or a prepare plan and completed Qwen receipt pin for restore. | Staged generation inputs or a verified aligned donor and protected-edit preview arguments. |
| `artifact_source_packet` | Pinned originals, piece IDs, and observations. | Source inventory, native crops, a contact sheet, and provenance. |
| `artifact_stage_packet` | Ordered pinned images, a UTF-8 prompt, an API graph, and graph bindings. | Byte-exact staged inputs and a bound graph for later use. |
| `artifact_verify_replay` | Pinned masked-edit fixtures or a completed ComfyUI receipt. | File and pixel comparisons for replay, or receipt reconciliation evidence. |
| `prepare_candidates` | An active release root, optional working folder, filename mappings or archive selectors, and `project_id` for a configured project. | Next-minor seed and archive plan, exact write or resume arguments, and a verified archive receipt. |
| `prepare_approval_set` | An intended release version, exact owner-selected members and hashes, an optional PNG overview, and an optional authorized project ID. | An immutable review packet with a selection ID and version 1 review manifest pending owner review. |
| `publish_approved_set` | A pinned review manifest, intended version, prior manifest pin for supersession, and optional authorized project ID. Writes require a pinned project decision or inline caller attestation for the exact publication review. | A publication plan or verified active manifest, archive evidence, and receipt. |

Add `--enable-geometry-review` with `--edit-root` to enable [native view comparisons](docs/mcp-guides/compare_native_views.md) and [regional and eight-view review cards](docs/mcp-guides/build_review_card.md). These tools use CPU processing and pinned job PNGs.

Enable `--enable-structural-exchange` on a standalone `--edit-root` to validate and stage pinned beauty, structural maps, and scene metadata. [Structural exchange guide and synthetic example](docs/mcp-guides/stage_structural_exchange.md)

Use `--blender-transfer-config` with an exact project and job binding to import pinned Blender renders, stage transferred structural maps and export authorized inputs back to Blender. Install the peer service independently from [Blender MCP](https://github.com/penica/blender-mcp). See the [Character opt-in setup](docs/mcp-guides/import_blender_transfer.md) and [two-endpoint acceptance procedure](docs/handoffs/blender-character-exchange.md#independent-coordinator-procedure).

Add `--comfy-url http://127.0.0.1:8188` to enable generation on a local ComfyUI instance. The default `solid_color` workflow is a connectivity probe that generates a solid-color PNG. Add `--enable-qwen-reference` with both `--edit-root` and `--comfy-url` to enable the reference-guided workflow. Add `--enable-native-inpaint` with the same bindings to enable `masked_inpaint` and `reference_inpaint`. [Native inpaint and receipts](docs/mcp-guides/comfy_generate.md#native-qwen-inpainting)

Enable fixed 4× model enlargement with `--enable-upscale-detail` and point `--upscale-model-path` at the approved Real-ESRGAN file served by ComfyUI. [Real-ESRGAN configuration and receipts](docs/mcp-guides/canvas_geometry.md#real-esrgan-detail-enlargement)

```bash
.venv/bin/python server.py --edit-root /path/to/job-root --comfy-url http://127.0.0.1:8188 --enable-qwen-reference
```

The tool references include JSON arguments and response fields for [building a mask](skills/character-protected-edit/references/build-edit-mask.md), [previewing and applying a donor with coverage evidence](skills/character-protected-edit/references/protected-edit.md#transparent-donor-example), and [submitting and polling qwen_reference](skills/character-protected-edit/references/comfy-generate.md#reference-guided-generation). Keep job artifacts until the operator removes them.

### Stage files from a configured project

Start the server with `--edit-root /path/to/isolated-job --project-config /path/to/project-job.json` to enable `stage_project_inputs` and `export_job_results`. Give the endpoint exclusive access to that job through the operator's access policy. Keep the edit root and project root disjoint and keep the configuration in an operator-controlled location outside both bound roots.

```json
{
  "project_id": "sample-project",
  "job_id": "rear-check",
  "project_root": "/path/to/project",
  "candidate_dirs": [],
  "qc_dirs": [],
  "revision_roots": [],
  "allow_markdown": false
}
```

The three directory lists are explicit and can be empty for a staging-only job. Entries are project-relative directories. The optional `assets` object maps exact asset IDs to `project_path` and `sha256` pairs. An entry can also supply `authority`, `authority_scope`, and `authority_status`. Use short IDs or exact path-shaped Asset MCP PNG IDs such as `characters/body/side.png`. If an asset ID has no configured mapping, use its exact project-relative path and hash.

```json
{
  "project_id": "sample-project",
  "job_id": "rear-check",
  "inputs": [
    {
      "role": "rear-original",
      "project_path": "originals/rear.png",
      "expected_sha256": "<64 lowercase hex characters from hashing rear.png>"
    }
  ]
}
```

Submit up to 128 single-frame PNG, JPEG, or WebP images in role order. Limits are 32 MiB per file, 128 MiB of file bytes per call, and 33,554,432 decoded pixels per call.

The default call plans the packet. Send the returned `write_arguments` to the same tool to seal the packet in the job root. A successful write returns `status: "verified"`, `byte_exact: true`, and an `evidence` path and hash for the readable JSON manifest. Copy each returned `inputs[].ref` directly into `artifact_source_packet.originals`. For an observation, use the matching `inputs[].job_path` as `source_path`. The stage result records the exact source path and role, byte count and hash, native image format, mode and dimensions, alpha, and ICC profile evidence. If a source has changed, use the role and path in the blocker to restore the pinned bytes or review a fresh plan.

After a successful stage, replaying the exact original write arguments verifies the sealed job packet even if the project source has moved.

### Discover artifacts in a bound project or job

Use [compact discovery](docs/mcp-guides/get_context.md#compact-discovery) for the binding and enabled operations. Use `get_context({"detail":"full"})` to see the exact scopes and grants the binding exposes. Call `discover_artifacts` with an exact release root, a configured candidate or QC directory or descendant, a job directory, or an exact mapped Asset ID. Use the returned path and hash to inspect or stage the file. [Discovery scopes, limits, and fixture calls](docs/mcp-guides/discover_artifacts.md)

### Inspect a bound file

With `--project-config`, use `inspect_file` to reopen an exact project or job
path, verify its SHA-256, sample native PNG pixels, or read JSON and Markdown.
Decoded PNG inspection can return a native preview or crop. Header and hash modes can pin larger encoded PNGs without decoding pixels. [Inspection contract and fixture calls](docs/mcp-guides/inspect_file.md)

### Export results to a configured project

List candidate directories in `candidate_dirs` and evidence directories in `qc_dirs`. Use the `candidate` role for PNGs destined for candidate directories. Other roles accept PNG or JSON evidence in QC directories. UTF-8 Markdown (`.md`) in QC directories requires `allow_markdown: true` in both the server configuration and the request. Paths use the exact configured directory spelling. Protected manifest, approval and archive paths are excluded throughout the project.

This plan exports a comparison and its report to a configured `QC` directory. Replace the illustrative paths with the tool's returned job-relative paths and supply any known hashes.

```json
{
  "project_id": "sample-project",
  "job_id": "rear-check",
  "outputs": [
    {
      "role": "comparison",
      "job_path": "review/comparison.png",
      "expected_sha256": "<64 lowercase hex characters from hashing comparison.png>",
      "destination": "QC/Rear view/comparison.png"
    },
    {
      "role": "report",
      "job_path": "review/evidence.json",
      "destination": "QC/Rear view/evidence.json"
    }
  ],
  "preview_role": "comparison"
}
```

The plan does not create directories or files. It discovers missing pins and returns all pins in `write_arguments`. Send that exact object after reviewing the plan. Export preflights the entire batch before installing any bytes and returns the actual hash of a differing destination within the read limit. On `complete`, each output has `state: "verified"` and the read-back `destination_sha256`. With `preview_role`, the result includes a native PNG image block up to 512 pixels on its longest side. The `preview` object records its `width`, `height`, and `reduced` flag along with the full-resolution `project_path` and `sha256`.

Keep the job files and original `write_arguments` through recovery. For interruption or brief lock contention, retry those arguments. Already identical outputs verify in place and the complete receipt and selected preview are stable on retry. Inspect per-output `state` and `blockers` on a failed call. If you change a source pin or destination, review a new plan. Each call accepts up to 128 outputs and reads up to 32 MiB per file and 128 MiB of source bytes total. Use a project filesystem that supports directory advisory locking, atomic no-replace rename and file and directory sync.

For the complete stage, place, edit, review, and export sequence, use the [project job workflow](skills/character-protected-edit/references/project-job.md).

### Keep an edit record and export a bundle

With a project binding, use `record_edit` to plan and write immutable JSON versions. Record technical checks and caller-attested owner decisions independently. Use the written record ref to reopen the next action with `inspect_file`. [Record contract and handoff](docs/mcp-guides/record_edit.md)

With an operator-configured `evidence_bundles` policy, `export_job_results` can group QC files, copy the exact record, generate a controlled Markdown summary, index member hashes, and return up to four named PNG previews. [Bundle configuration, readback and retry calls](docs/mcp-guides/export_job_results.md#indexed-evidence-bundles)

### Record scoped project governance

An operator binding can opt in to `govern_project` with exact targets, working evidence paths, and registry row grants. Review an exact plan before registering evidence, creating Markdown, updating an authorized section, appending a decision, recording a published registry transition or historical mapping, recording a completed publication’s verified owner decision, or changing an exact checksum entry. [Operator grants, disposable fixture, and recovery](docs/mcp-guides/govern_project.md)

### Plan and write artifact packets

Give each call a portable `task_id` of 1–64 characters, such as `rear-check`. Each pinned file reference is an object with `path` (relative to the job root) and `sha256` (64 lowercase hex characters from hashing the file bytes). Use `schema_version: "1.0"` and `execution: "plan"` or omit both to use those defaults. Review `blockers`, `metrics`, and `artifacts` from the read-only plan. To publish a successful plan, repeat the same inputs with `execution: "write"` and set `expected_plan_sha256` to the returned `plan_sha256`.

- **Source packet** accepts `originals` (pinned PNG, JPEG, or WebP), `piece_ids`, `observations`, and optional pinned `vendor_evidence`. Supply `feature_id`, `piece_id`, `view`, `purpose`, `certainty`, and `limitations` in each observation. For a supported observation, add `source_path` matching an original and a native `box` of `[left, top, right, bottom]` with the right and bottom edges excluded. Only observations with `certainty: "unknown"` may omit source support.
- **Stage packet** accepts `slots` with `slot` (consecutive integers from 1), `role`, `ref`, `expected_format` (`PNG`, `JPEG`, or `WEBP`), `node_id`, and `input_key`. Pass `expected_roles` in slot order, pinned `prompt_ref` and `workflow_ref`, and `prompt_binding` with `node_id` and `input_key`. Bind each slot and the prompt to a distinct existing string field under a graph node's `inputs`. Staging seals the files for later use.
- **Offline replay** uses `check_kind: "offline_fixture"` and `recipe_id: "masked_rgb_commit_v1"`. Pass equal-sized pinned PNGs as `base_ref` (RGB), `patch_ref` (RGBA), `mask_ref` (binary L), and `expected_ref` (RGB). Set `srgb_intent` if the expected PNG uses an sRGB intent. Optional guards include `frozen_from_row`, `expected_permission_pixels`, and `expected_changed_pixels`. A successful replay matches both the encoded PNG and decoded pixels.
- **Protected composite replay** uses `check_kind: "offline_fixture"` and `recipe_id: "protected_composite_v1"`. Use the original protected edit inputs and pin the applied RGB or RGBA result as `expected_ref`. The plan reports decoded equality, encoded equality, ICC, and protected-pixel and alpha counts. [Replay guide](docs/mcp-guides/artifact_verify_replay.md#protected-composite-replay)
- **Receipt verification** uses `check_kind: "live_receipt"`, a pinned completed `comfy_generate` job record as `receipt_ref`, and `expected_prompt_id`. It verifies retained local files by hash. With `--comfy-url` configured, `check_history: true` also reads the existing prompt's history using GET.

### Prepare candidates, review, and publish

Run `prepare_candidates` to plan the archive and next-minor seeds from the active release manifest. Run `prepare_approval_set` to plan an exact, pinned selection for owner review. For either tool, review the plan and call the tool again with its returned `write_arguments`. Keep those arguments for retries. The lifecycle reference contains runnable fixture calls, candidate recovery, receipt fields, and the version 1 review manifest contract. [Asset lifecycle tool reference](skills/character-protected-edit/references/asset-lifecycle.md)

For a configured project, pass the bound `project_id`, an exact configured `revision_roots` entry, and optionally `candidates_root`. List the effective working directory in `candidate_dirs`, including `<release>/Candidates` when using the default. Give only operators and callers authorized to prepare revisions access to that job endpoint. [Project-scoped plan and write example](skills/character-protected-edit/references/asset-lifecycle.md#prepare-a-configured-project-batch)

For `publish_approved_set`, plan without attestation first. Show the owner the sealed packet and exact publication review, including destinations, archive and retirements. Obtain approval for `publication_review_sha256`, repeat the plan with the caller-attested decision, then send the entire returned `write_arguments`. If interrupted, retry that exact object with the original prior manifest pin. The manifest switch commits the release. A reader that started on an older manifest can finish with verified open handles, resolve the exact pinned archive, or restart the whole read. Use a local filesystem that supports advisory locking, exclusive creation, atomic same-directory replacement, and file and directory sync. [Publication JSON and interrupted write recovery](skills/character-protected-edit/references/asset-lifecycle.md#publish-the-approved-set)

For project-relative approval and publication, set `"allow_project_lifecycle": true` in the operator's project config and pass the bound `project_id` to both tools. Grant access to that endpoint only to callers authorized for lifecycle operations. Use a release from `revision_roots` and a working directory from `candidate_dirs`. Review the exact file and SHA-256 from the verified export receipt. Requests without `project_id` keep the endpoint's default path base, which is the job root on the standard server. [Project lifecycle example and path restrictions](skills/character-protected-edit/references/asset-lifecycle.md#review-and-publish-a-configured-project)

With that lifecycle grant, use `discover_project_reviews` to reopen a sealed project selection, `plan_publication_intent` to preflight its exact destinations, and `record_project_owner_decision` after the owner responds. `get_project_owner_decision` recovers the durable record by request ID. Pass the pinned `decision_ref` to `publish_approved_set` and save its exact write arguments for recovery. [Project review and owner decision guide](docs/mcp-guides/project_owner_decision.md)

For project filename rules and migrated journals, see the [publication guide](docs/mcp-guides/publish_approved_set.md). For a declared overview outside the release directory, configure its exact project-relative path and SHA-256 for that release. [External overview setup and calls](docs/mcp-guides/publish_approved_set.md#external-overview-on-a-configured-project)

## Use the cross-agent bundle

The bundle contains one [Character MCP image workflow skill](skills/character-protected-edit/SKILL.md), Claude and Codex plugin manifests, and a private Pi package. All three clients use native Streamable HTTP. The skill is installed on the client. For server-hosted discovery in Claude Code beta, see the [opt-in Skills over MCP staging setup](docs/skills-over-mcp.md#run-the-staging-prototype). [Claude Code MCP documentation](https://code.claude.com/docs/en/mcp#use-skills-from-mcp-servers)

After installing the Python dependencies above, run these commands from the checkout root to start a local test server with synthetic PNGs:

```bash
bundle_root="$(pwd)"
bundle_demo="$(mktemp -d)"
mkdir -p "$bundle_demo"/{job,client,claude,codex,pi}
export CLAUDE_CONFIG_DIR="$bundle_demo/claude"
export CODEX_HOME="$bundle_demo/codex"
export PI_CODING_AGENT_DIR="$bundle_demo/pi"

"$bundle_root/.venv/bin/python" - "$bundle_demo/job" <<'PY'
from pathlib import Path
import sys
from PIL import Image

root = Path(sys.argv[1])
Image.new("RGB", (8, 8), "navy").save(root / "base.png")
mask = Image.new("L", (8, 8))
mask.paste(255, (2, 2, 6, 6))
mask.save(root / "mask.png")
PY

"$bundle_root/.venv/bin/python" "$bundle_root/server.py" --edit-root "$bundle_demo/job" &
bundle_server_pid=$!
cd "$bundle_demo/client"
```

The example uses port 8765. Choose a free port with `--port` and update the client URL if 8765 is already in use. For this alternate port, use the direct configuration paths below. Stop the test server afterward with `kill "$bundle_server_pid"`.

### Claude Code 2.1.334

Launch the local plugin with `claude --plugin-dir "$bundle_root"`. Look for `/character-mcp:character-protected-edit` in the slash menu and check the plugin server with `/mcp`.

Claude Code 2.1.334 requires a transport `type` on remote MCP entries. The [Claude manifest](.claude-plugin/plugin.json) supplies a minimal `type: "http"` entry and discovers the canonical skill in the default `skills/` directory. The runtime plugin connects through that typed entry. The repository-wide Claude validator still reports a schema error for the URL-only `.mcp.json` that Codex uses. Validate the skill separately with `claude plugin validate "$bundle_root/skills"` and verify the plugin connection with `claude --plugin-dir "$bundle_root" mcp list`. [Claude plugin manifest reference](https://code.claude.com/docs/en/plugins/manifest-reference)

For direct setup, use the following commands from the temporary client directory, then run `claude` and select `/character-protected-edit`:

```bash
mkdir -p .claude/skills
cp -R "$bundle_root/skills/character-protected-edit" .claude/skills/
claude mcp add --scope local --transport http character-mcp http://127.0.0.1:8765/mcp
claude mcp get character-mcp
```

### Codex CLI 0.173.0

For direct setup from the temporary client directory:

```bash
mkdir -p .agents/skills
cp -R "$bundle_root/skills/character-protected-edit" .agents/skills/
codex mcp add character-mcp --url http://127.0.0.1:8765/mcp
codex mcp get character-mcp
codex
```

Use `$character-protected-edit` and check `/mcp` in the session. Restart Codex after installing the plugin or changing MCP configuration. For a slow endpoint, add `startup_timeout_sec = 30` to `[mcp_servers.character-mcp]` in the isolated `$CODEX_HOME/config.toml`. [Codex MCP configuration](https://developers.openai.com/codex/mcp)

For local plugin development, use a separate Codex profile and register the
loopback server before starting a session with the plugin. The explicit local
server entry takes precedence over the bundled HTTPS connection in Codex CLI
0.173.0. Use the plugin skill with this setup and skip the direct skill copy
above.

```bash
codex mcp add character-mcp --url http://127.0.0.1:8765/mcp
codex plugin marketplace add "$bundle_root"
codex plugin add character-mcp@character-mcp
codex
```

Invoke the installed skill as `$character-mcp:character-protected-edit`.
For installation from Git and connection to the deployed service, see the
[Codex Git marketplace runbook](docs/mcp-guides/codex-git-marketplace.md).

To verify discovery with just the MCP connection and a disposable synthetic job, use the [MCP-only Codex acceptance runbook](docs/mcp-guides/codex-discovery-validation.md).

### Pi 1.7.0

Install the local skill package and register the URL separately in Pi's native MCP settings:

```bash
pi install "$bundle_root"
pi mcp add character-mcp --url http://127.0.0.1:8765/mcp
pi mcp list
pi
```

Use `/skill:character-protected-edit` and inspect the server and tools under `/mcp`. The built-in MCP integration exposes tools through codemode by default. To expose them directly, add `--exposure direct` to the `pi mcp add` command. [Pi packages](https://docs.pi.dev/latest/packages) · [Pi MCP](https://docs.pi.dev/latest/mcp)

To configure Pi manually, add the entry to `~/.pi/agent/mcp.json` or to `.pi/mcp.json` in a trusted project. Use `$PI_CODING_AGENT_DIR/mcp.json` for the isolated profile above.

```json
{
  "mcpServers": {
    "character-mcp": {
      "url": "https://your-mcp-host.example/mcp",
      "headers": {
        "Authorization": "Bearer ${CHARACTER_MCP_TOKEN}"
      }
    }
  }
}
```

Omit `headers` for the loopback example and for deployments that authenticate through OAuth. Run `/reload` in an open Pi session after editing the config.

### Deployed endpoints and authentication

Use the direct client setup with the operator's HTTPS MCP URL in place of `http://127.0.0.1:8765/mcp`. The deployed service needs the image tools enabled and a configured edit root. The checkout uses unauthenticated loopback for development. Keep credentials in the client environment, client credential store, or a private client config.

- For bearer authentication in Claude, use a private HTTP MCP JSON entry with `"type": "http"`, the HTTPS `url`, and `"headers": {"Authorization": "Bearer ${CHARACTER_MCP_TOKEN}"}`. Launch with `claude --mcp-config /path/to/private-mcp.json` and load the skill via the direct setup. For OAuth, use `claude mcp login character-mcp` with the direct server entry or sign in from `/mcp`. [Claude MCP authentication](https://code.claude.com/docs/en/mcp)
- For Codex and Pi, append `--bearer-token-env-var CHARACTER_MCP_TOKEN` to the corresponding HTTPS `mcp add` command for bearer auth. For OAuth deployments use `codex mcp login character-mcp` or `pi mcp login character-mcp`. OAuth sign-in requires browser authorization. [Codex MCP authentication](https://developers.openai.com/codex/mcp) · [Pi MCP authentication](https://docs.pi.dev/latest/mcp#authenticate-with-oauth)

Before setting up a deployed endpoint, confirm the HTTPS URL and the operator's auth method. Keep the server name `character-mcp` unless it conflicts with an existing entry. Set `CHARACTER_MCP_TOKEN` only for bearer authentication, or use the environment variable name your operator specifies.

### Run fresh-client acceptance

With a configured endpoint, start with `get_context({})` to discover the exact binding, advertised tools and workflows, and validation entry. For protected edits, send `guide_calls["character-protected-edit"]` from that response to load the canonical workflow, then fetch its named references as needed. Fetch the in-client runbook using the returned `guide_calls.acceptance`, or open the [acceptance runbook](docs/mcp-guides/acceptance.md). The runbook gives the endpoint switches, copyable MCP calls, readback checks, and owner approval and resume steps.

### Verify the workflow

Client configuration and skill discovery can be checked separately from model login. The interactive tool-call check requires a signed-in Claude or Codex session, or a configured Pi model provider. A deployed endpoint can also require MCP sign-in.

Confirm the server exposes the twelve tools that use only `--edit-root` alongside `get_context` and `get_tool_guide`. Invoke the skill and ask it to preview changing `base.png` to `#ee8833` through `mask.png`. Expect `awaiting_review` and a cyan overlay over the center 4×4 region. View the overlay and explicitly approve it before allowing apply. Expect `verified`, an output path and SHA-256, and `changed_pixels_outside: 0`. Request optional `review_images` evidence and check that it returns a comparison preview and evidence path.

## Production tool plans

The initial tools support jobs across character masters, wardrobe, props, and cards. The plan records their supported inputs, acceptance checks, and follow-up scope.

| Capability | Proposed scope |
| --- | --- |
| Protected editing and verification | Preview a hand-picked mask, save and reopen the output, and verify zero changed pixels outside the editable region. Evaluate reuse of Daisy’s existing masking toolkit. |
| Reference alignment and resizing | Align to a fixed canvas with job-supplied landmarks and transformations. Preserve detail when resizing and validate alignment on synthetic fixtures. |
| Local ComfyUI generation | Check the queue, submit a local workflow, and retain its input references, settings, executed graph, and raw output. Generalize the front-view pilot runner. |
| Review images and evidence | Generate same-scale comparisons, detail crops, file hashes, and verification reports from job inputs. Keep visual approval with the reviewer. |

The reusable masking toolkit and front-view pilot scripts live in the Daisy project share. General-purpose alignment, workflow submission, and review-sheet interfaces remain proposals.

See the [project records index](docs/README.md) for handoffs and tool plans. See [issues](https://github.com/penica/character_mcp/issues) for work tracking, [contributing](CONTRIBUTING.md) for the Git and release workflow, and [the changelog](CHANGELOG.md) for user-facing changes.
