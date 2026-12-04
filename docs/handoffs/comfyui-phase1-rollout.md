# ComfyUI Phase 1 production rollout and rollback

[Issue #129](https://github.com/penica/character_mcp/issues/129) ·
[Independent coordinator procedure](comfyui-phase1-coordinator.md)

The owner approved production deployment of
`a0034be447771bb0593210085fa90e799d585bea`. The starting production build
is `34009d30136602df411fa47e2884635f3a23eb01` with 32 tools, contract 1.0,
and the `daisy / master-body / production` binding. The production baseline
already includes the `comfy_generate` summary fix. Rollback must return to
that build using its retained service override.

## Production verification

Deployed on 2026-12-04 to the canonical Daisy HTTPS endpoint by restarting
only `character-mcp.service`. The effective drop-in is
`97-phase1-rollout.conf`. The previous release directory and the
`96-summary-workflow-choices.conf` baseline were retained. Only the release
path, reported build and the two requested feature flags changed.

- Exact target preflight passed Ruff, 369 regression tests with one skip,
  automatic disposable lifecycle acceptance and the combined fresh-client
  acceptance harness. The combined run used a synthetic backend and
  recovered autonomous batch progression across disconnect and restart.
- Live HTTPS negotiation reported the exact target and contract 1.0.
  All 32 previous tools kept their input schemas. The three additions,
  `compare_native_views`, `build_review_card` and `generation_batch`,
  brought the total to 35 and their guides resolved.
- All nine existing recipe IDs and their metadata, the Daisy binding,
  configured grants and project config hash matched the baseline. Standalone
  structural exchange and pinned readiness remain on separate profiles.
- Read-only Master Body release validation passed before and after the
  restart with zero errors, warnings or unavailable checks. The gateway
  reported zero running and pending ComfyUI jobs before and after cutover.
  The historical submitted receipt absent from the live queue and history
  was retained without retry. No production generation was submitted.
- The shared filesystem retained 88,772,751,360 available bytes after
  deployment. Existing models, services and the GPU handoff were retained.

### Effective tool inventory

`align_reference`, `analyze_image_region`, `artifact_source_packet`, `artifact_stage_packet`, `artifact_verify_replay`, `build_edit_mask`, `build_review_card`, `canvas_geometry`, `comfy_generate`, `compare_native_views`, `discover_artifacts`, `discover_project_reviews`, `export_job_results`, `generate_variations`, `generation_batch`, `get_context`, `get_project_owner_decision`, `get_tool_guide`, `govern_project`, `inspect_file`, `normalize_image_color`, `plan_publication_intent`, `prepare_approval_set`, `prepare_candidates`, `prepare_donor`, `protected_edit`, `publish_approved_set`, `record_edit`, `record_project_owner_decision`, `regional_generation`, `resume_protected_workflow`, `review_images`, `select_native_feature`, `stage_project_inputs`, `validate_project`.

## Release inputs and scope

| Profile | Change from current arguments | Expected discovery |
| --- | --- | --- |
| Canonical Daisy | Swap release directory, `server.py` path and `--server-version` together. Append `--enable-geometry-review --enable-generation-batches`. | Baseline plus `compare_native_views`, `build_review_card` and `generation_batch` (35 expected). |
| Disposable project job | Separate `--edit-root` and `--project-config`. Use the review and batch switches above, and optionally `--generation-readiness JOB_JSON SHA256`. | Existing guides for the three tools and a `generation_readiness` guide when pinned. Readiness adds no callable tool. |
| Standalone structural job | Separate `--edit-root` with `--enable-structural-exchange`. | `stage_structural_exchange` and `character://schemas/structural_exchange/v1`. |

Keep the canonical connection at `https://mcp.hp-z4.penic.net/character/mcp`.
Retain every existing binding and grant by reusing the exact project config
and job root. Keep port 8765, the current validation URL, `--serve-skills`,
the service user and interpreter, and the original gateway
`--comfy-url http://127.0.0.1:8188`. Keep `--enable-qwen-reference`,
`--enable-native-inpaint`, `--enable-text-to-image`,
`--enable-image-to-image`, `--enable-multi-reference-generate`,
`--enable-upscale-detail`, `--upscale-model-path` with its existing value,
and `--enable-structure-control`. The gateway supplies `solid_color` without
an extra recipe switch. All nine recipe IDs and all current project grants
must survive the swap. Publication and registry writes retain exact scopes
and owner approval requirements.

Keep the readiness and structural switches off the Daisy service. Structural
exchange rejects `--project-config` at startup. Readiness requires a
project-bound job and the staged report's exact job-relative path and hash.
See the [readiness report pin and guide call](../mcp-guides/get_context.md#pinned-generation-readiness).
The report is historical disposable evidence. Active backend installation,
testing, and production qualification remain unassessed by the report.

Reuse the existing ComfyUI runtime and installed nodes and weights. The
[qualification index](comfyui-phase1-evidence/qualification.json) pins the
model bytes, sizes, exact graph digests, inputs and outputs. The
[coordinator inventory](comfyui-phase1-coordinator.md#exact-model-filenames-in-the-qualification-evidence)
lists model filenames and SHA-256 values. In particular, keep the current
`RealESRGAN_x4plus.safetensors` path and verify SHA-256
`37f9a931c215f040aa6d50f711f2cb115f713c46df1d0d6469a8bd7bfe9a60bb`.
Keep the existing node revisions, gateway and GPU scheduling. SAM3.1,
BiRefNet and Qwen Edit 2511 multiple-angle runs supply experimental
evidence. The production recipe set remains the existing nine.

## Authorization and preflight

1. Review open issues and the exact release SHA's GitHub Actions results.
   Run Ruff, the full unittest suite and independent disposable MCP
   acceptance. Attach results to #129 with the build, fixture inputs,
   output pins and recovery checks. Obtain separate authorization for this
   release SHA and maintenance window.
2. On the host, capture the effective `systemctl show character-mcp.service
   -p FragmentPath -p DropInPaths -p ExecStart -p WorkingDirectory -p User`
   and `systemctl cat character-mcp.service` in a private operator record.
   Hash the current project config, Real-ESRGAN file and drop-in used below.
   Record the prior release directory and preserve it with the original
   interpreter and unit chain. Take a fresh read-only MCP baseline on the
   canonical route. Save initialized build and protocol, `tools/list`,
   full `get_context`, guide and resource inventories, and exact binding,
   recipe and grant fields. Keep project details private.
3. Check free bytes on each filesystem that holds release files, job data,
   gateway scratch or evidence using `df -B1`. Keep at least 23 GiB
   (24,696,061,952 bytes) free after peak estimated writes on the shared
   filesystem. The initial reading was 91,867,394,048 bytes available and
   the rollout planning reading was 88,854,130,688 bytes, leaving
   64,158,068,736 bytes above reserve at that moment. Budget the release
   tree, rollback copy if needed, fixtures, gateway scratch, PNGs, logs,
   staged packets and all retained snapshots. A batch export caps payload
   at 64 MiB per snapshot and a structural exchange caps each packet
   at 64 MiB including the manifest, sources, derivatives and receipt. Account for
   input files retained outside the packet and duplicated snapshots. Recheck before each group and stop new work when
   measurements exceed the estimate or the reserve would be breached.
4. Coordinate a quiet admission window with the gateway operator. Require
   an empty, readable running and pending queue and reconciliation of any
   outstanding generation journal before cutover. Retain all job evidence.
   Leave paused Daisy work paused and keep existing gateway users' jobs intact.

## Cutover after authorization

Use Bash in the accepted clean release checkout. The commands derive the
host-specific argument values from the current final drop-in. Stop on any
failed precondition. If the effective unit changed since inspection, review
the new live baseline and regenerate this proposal before proceeding.

```bash
set -euo pipefail
unit=character-mcp.service
dropdir=/etc/systemd/system/character-mcp.service.d
baseline="$dropdir/96-summary-workflow-choices.conf"
override="$dropdir/97-phase1-rollout.conf"
previous=34009d30136602df411fa47e2884635f3a23eb01
PHASE1_APPROVED_SHA=a0034be447771bb0593210085fa90e799d585bea
test "$(git rev-parse HEAD)" = "$PHASE1_APPROVED_SHA"
test -z "$(git status --porcelain)"
test ! -e "$override"
workdir=$(sed -n 's/^WorkingDirectory=//p' "$baseline")
exec_line=$(sed -n '/^ExecStart=./p' "$baseline")
test "$(systemctl show "$unit" -p WorkingDirectory --value)" = "$workdir"
test "${workdir##*/}" = "$previous"
test "${exec_line#*" --server-version $previous "}" != "$exec_line"
test "${exec_line#*"$workdir/server.py "}" != "$exec_line"
release="${workdir%/*}/$PHASE1_APPROVED_SHA"
test ! -e "$release"

mkdir "$release"
git archive "$PHASE1_APPROVED_SHA" | tar -xf - -C "$release"
test -r "$release/server.py"
stage=$(mktemp)
{
  printf '[Service]\nWorkingDirectory=%s\nExecStart=\n' "$release"
  new_exec=${exec_line/"$workdir/server.py"/"$release/server.py"}
  new_exec=${new_exec/"--server-version $previous"/"--server-version $PHASE1_APPROVED_SHA"}
  printf '%s --enable-geometry-review --enable-generation-batches\n' "$new_exec"
} > "$stage"
cat "$stage"
```

As the operator, compare the proposed `ExecStart` with the effective
baseline argument by argument and confirm only the three build substitutions
and two extra flags. Check that the release tree runs in the existing pinned
interpreter with the approved disposable fixture. Install the reviewed
override and restart only Character MCP.

```bash
sudo install -m 0644 "$stage" "$override"
sudo systemctl daemon-reload
systemctl show "$unit" -p DropInPaths -p ExecStart -p WorkingDirectory -p User
sudo systemctl restart "$unit"
systemctl is-active "$unit"
journalctl -u "$unit" -n 50 --no-pager
```

From a fresh client initialize on the canonical HTTPS URL. Confirm the
approved build and contract, preserved Daisy binding, nine recipe IDs,
unchanged grants and project-relative paths, and baseline tools plus the
three expected additions. Compare old tool contracts and guide behavior
with the accepted candidate. Call `get_context`, full context and the
returned guides for the additions. Read an already authorized file with a
known hash and run authorized discovery readbacks. Keep this verification
read-only and exercise batches and structural staging on disposable jobs.
Record the route, build, observed results and evidence in #129 before
reporting deployment verified.

## Rollback

Rollback triggers include startup failure, route or build mismatch, lost
tools, changed binding or grants, gateway regression, or unintended job
admission. Stop new submissions. If batch admission has been authorized
and the server responds, use `generation_batch` with
`{"request":{"action":"pause","batch_key":"<original UUID>"}}` for each
affected batch. Preserve journals and reconcile already accepted or ambiguous
prompts by UUID. If the process is unreachable, use the maintenance window
to revert promptly and reconcile from the retained receipts and gateway
history. A restart can leave accepted backend prompts running.

Remove only the Phase 1 override and restore the preserved unit chain.

```bash
sudo rm /etc/systemd/system/character-mcp.service.d/97-phase1-rollout.conf
sudo systemctl daemon-reload
systemctl show character-mcp.service -p DropInPaths -p ExecStart -p WorkingDirectory
sudo systemctl restart character-mcp.service
systemctl is-active character-mcp.service
```

Check the effective invocation against the saved baseline, then repeat fresh
canonical route discovery. Require the previous full build SHA, baseline
tool set, nine recipes, unchanged grants and read-only pin checks. Retain the
candidate release and both generations of job evidence. Recover submitted
attempts with `comfy_generate` status and their original submission keys.
Before re-enabling orchestration, review every retained authorized manifest.
The scheduler can continue a ready authorized batch on startup. Reconcile
ambiguous attempts before explicitly resuming paused work.
