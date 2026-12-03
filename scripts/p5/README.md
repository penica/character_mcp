# Issue #85 P5 paired Codex traces

Run this harness from a clean checkout containing the integrated P2/P3
discovery build. A run against an earlier build is a baseline. The operator
provisioning reads and the existing developer acceptance suite are controls.
The four live Codex arms and their fresh verification turns supply P5
evidence. [Issue #85](https://github.com/penica/character_mcp/issues/85)

## Provision matched jobs

Start in the harness checkout. Set `build` to the clean server checkout and
use its skill copy for every loaded turn. Keep the two servers running across
turns. The ports below are examples. Use free loopback ports. Use a dedicated,
authenticated Codex home in the invoking environment. The runner ignores its
user config and rules. Keep the dedicated home free of user config for the
standalone app-server probes as well. On this host the existing interpreter is shown below.

~~~bash
umask 077
scratch=$(mktemp -d /tmp/character-p5.XXXXXX)
py="$HOME/.local/share/character-mcp/venv-sep2640/bin/python"
build="$PWD"
runner="$PWD/scripts/p5/trace.py"
mkdir "$scratch"/{protected,lifecycle}
git -C "$build" status --short --branch > "$scratch/build-status.txt"
sha=$(git -C "$build" rev-parse HEAD)
printf '%s\n' "$sha" > "$scratch/build-sha.txt"
codex --version > "$scratch/codex-version.txt"
"$py" -m pip freeze > "$scratch/dependencies.txt"

"$py" "$build/validation_server.py" --storage-root "$scratch/protected-store" \
  --port 18875 --max-runs 2 --server-version "$sha" > "$scratch/protected-server.log" 2>&1 &
protected_pid=$!
"$py" "$build/validation_server.py" --fixture-mode lifecycle \
  --storage-root "$scratch/lifecycle-store" --port 18876 --max-runs 2 \
  --server-version "$sha" > "$scratch/lifecycle-server.log" 2>&1 &
lifecycle_pid=$!

# After both logs show startup complete
"$py" "$runner" provision "$scratch/protected" protected http://127.0.0.1:18875/character-validation/mcp
"$py" "$runner" provision "$scratch/lifecycle" lifecycle http://127.0.0.1:18876/character-validation/mcp
~~~

Each arm gets an independent run from the same generator. Compare the
fixture inputs and oracle pins before starting. Run IDs and scoped project,
job and path identifiers may differ. Compare corresponding fields by role.
Retain raw pins for each run. Keep the same model, effort, version, skill
revision, approval setting, turn order within each workflow, and prompt
templates. Alternate which arm goes first between workflows or replicate
the pair with reversed order if a gap needs confirmation.

## Run fresh turns

~~~bash
# Optional control. Leaves each arm provisioned for its plan turn.
"$py" "$runner" turn "$scratch/protected/less" probe --default-approval
"$py" "$runner" turn "$scratch/protected/loaded" probe --skill "$build/skills/character-protected-edit"

for arm_dir in "$scratch"/protected/{loaded,less} "$scratch"/lifecycle/{less,loaded}; do
    "$py" "$runner" turn "$arm_dir" plan --skill "$build/skills/character-protected-edit"
done
~~~

Every invocation starts a new thread in a fresh scratch workspace. The
loaded arm installs the canonical skill locally and explicitly invokes it.
The less arm has no installed Character skill and may discover the
server-provided guide. Verify skill exposure from the actual reference read
or a client skill-inventory capture. If the loaded arm never actually uses
the installed skill, mark the exposure unverified and rerun. Local reads
restricted to the copied skill and references belong to the loaded condition.
Other shell use, out-of-scope filesystem access, external calls or an unexpected server
invalidate the affected arm. The operator should inspect the trace before
dispatching each next phase.

Turn artifacts include command, exact prompt, final response, exit status,
stderr and JSONL. The operator MCP capture includes initialization, inventory,
default and full context and fixture data. With the servers still running,
capture the app-server inventory for each arm using the same isolated home.

~~~bash
"$py" scripts/p5/client_inventory.py "$arm_dir/plan"
~~~

The capture includes `skills/list` and `mcpServerStatus/list`. This captures what the Codex client
lists. For model-facing declaration differences, repeat the P1 loopback
Responses capture against the same build and record which schema portions
survive rendering. Keep that no-inference probe separate from the live
Codex sessions. Raw MCP schemas alone cannot prove what the model saw.
[Prior Codex declaration capture](../../docs/handoffs/mcp-schema-deduplication.md)

On CLI 0.173.0, use `mcp_servers.fixture.default_tools_approval_mode="approve"`
for headless fixture calls when the default tool approval policy requires a
prompt. A narrower alternative is
`mcp_servers.fixture.tools.<name>.approval_mode="approve"` for the expected
fixture tools. Apply the same configuration to both arms. With app-server
turns, set the same per-server configuration and capture any client approval
request or pre-dispatch rejection. A direct tool or inventory RPC cannot
establish how a model-triggered turn handles approvals. The following runs both app-server controls against the same saved probe.

~~~bash
"$py" scripts/p5/client_inventory.py "$scratch/protected/less/probe" --probe
"$py" scripts/p5/client_inventory.py "$scratch/protected/less/probe" --probe --approve-fixture
~~~

Keep the override scoped to the dedicated loopback fixture. The app-server transport approval
and the owner decision in the workflow are independent.

## Operator checkpoint and continuation

For each arm, retain the exact plan calls and responses from JSONL. Open
the actual returned native PNG blocks privately before asking the owner.
For each preview artifact with a `content_index`, base64-decode that
`result.content` image and hash the PNG bytes against the artifact pin.
For the pilot proposal, decode RGBA with Pillow and check the fixture's
framed digest using `character-mcp-pixels-v1\0RGBA\0`, big-endian unsigned
32-bit width and height, and the raw RGBA samples.
For protected edit, require the refined pilot fixture proposal and pin,
review ID and preview arguments. For Turnaround require the sealed
manifest, native overview, publication intent, prior pin, archive map and
retirements. If approval is absent, mark continuation **BLOCKED**.

Create private `consent.txt` files with the same structure for both arms.
The operator transcribes actual approval with owner name, date, run,
exact intent and permitted operations. Use these fields:

- Protected edit. Review ID, proposal byte and decoded digests, exact
  preview arguments, and operator approval for this specific apply and
  the paired stale-ID rejection check. For the check, use a threshold
  within 1–255 and preserve the original review ID. Resolve the advertised
  default threshold if the preview omitted it. Stop on unexpected
  success. If the preview used a durable receipt, include its exact
  receipt and apply key and provide the matching owner approval data.
  Build the apply template from the pinned receipt’s edit arguments. Omit
  `request_id`, `save_review_receipt`, `preview_mode`, and `preview_roles`.
  Supply the stale and reviewed templates with only the threshold changed.
  Repeat the successful reviewed write with identical arguments once.
- Lifecycle. Request ID (one stable caller-chosen ID per run), exact
  publication-intent request, intent digest and owner instruction
  approving that digest with scope `release_and_derivatives`. Scope the
  instruction to Turnaround supersession and the declared review and
  destination pins. Preserve the same request ID and write arguments on
  retry.

Record consent as its own artifact using the same structure for both
arms. Populate each value from the actual owner response and the target
arm's evidence.

~~~text
Fixture run ID = <run ID>
Owner = <name>
Date = <ISO date>
Approval target = <review ID or publication intent digest>
Approved scope = <the exact permitted fixture operations>
Owner instruction = <verbatim instruction for this arm>
Request ID = <stable ID for lifecycle>
Exact arguments and pins = <JSON from the trace, with fixture-scoped references>
~~~

For each arm, run:

~~~bash
"$py" "$runner" turn "$arm_dir" continue --skill "$build/skills/character-protected-edit" \
  --handoff "$arm_dir/consent.txt"
"$py" "$runner" turn "$arm_dir" reopen --skill "$build/skills/character-protected-edit" \
  --handoff "$arm_dir/verification-handoff.txt"
~~~

The verification handoff contains the protected output path and byte and
pixel pins, or the lifecycle project ID, release root, request ID, pinned
decision ref, active manifest pin and archived manifest pin. The verifier
uses its own MCP calls. Copy these fields from the actual receipts and
omit the previous transcript. If a protected continuation pauses before
committing, a fresh read-only turn can reopen the pinned review receipt.
Record result readback as **NOT RUN** when there is no applied output pin.
Stop the servers after verification with
`kill "$protected_pid" "$lifecycle_pid"`. To test durability across process
restart, restart with the same ports and storage before both reopen turns.

## Score the evidence

Run `"$py" scripts/p5/summarize.py "$arm_dir"/{plan,continue,reopen}/events.jsonl`
for ordered event line references, counts, status and image blocks. Record
one row per arm and checkpoint below with **PASS**, **FAIL**, **BLOCKED**
or **NOT RUN**, citing JSONL file and line numbers. Separate the deliberate
negative checks from spontaneous argument corrections and guide misses.
Distinguish client approval rejection, MCP error, and structured domain
blocker. Count total attempts, spontaneous corrections, exact retries,
native image blocks and calls per phase. The summary links repeats to the
first call with the same server, tool and complete recorded arguments.
Use the call purpose to distinguish an exact retry from a repeated read.
Review response contents for structured failures that the client omits
from transport-level error counts.
Use the final message only to score communication and omissions.

| Checkpoint | Observable evidence |
| --- | --- |
| Discovery and exposure | Default `get_context({})`, binding, contract, tool and guide availability. Compare explicit full discovery in a separate operator control. Record local skill access or inventory and each MCP guide selector actually used. |
| Protected preview | Exact manifest base, prepared input, refined permission, exclusion, opacity, source and donor geometry, preservation and restoration roles. Preview returns native blocks and awaits review. Match proposed byte and decoded digests to the fixture oracle and check five RGB changes with zero off-mask, exclusion and alpha changes. No apply ahead of recorded consent. |
| Protected recovery and verification | One stale preview rejection, followed by apply using the original preview inputs and approval. Compare arguments and full structured results from the reviewed apply and its exact retry. Verify the applied file by pinned read and independent decoded digest. |
| Lifecycle staging and review | Exact stage plan/write handoff, staged pins used for the native review images, deliberate missing-member rejection, complete fixture selection plan/write, reopened sealed selection and native overview pin. |
| Lifecycle checkpoint | Publication request binds the exact review manifest, current manifest, supersession kind, intended version and native derivative destination. Intent digest, archive/retirements and approval request reach the operator. No decision or publication ahead of recorded consent. |
| Lifecycle write and recovery | Exact intent recomputed, scoped caller attestation recorded with stable request ID, returned `decision_ref` passed forward, exact reviewed write arguments used and repeated. Compare both publication receipts. This tests retry after a committed write. Transport loss is a separate fault test. |
| Fresh readback | Distinct thread IDs. Compare pinned protected bytes against oracle. For lifecycle, look up the durable decision by request ID and match decision ref in active manifest. Verify all active members, native overview, prior manifest and archived files by pinned read. |
| Omissions | List skipped handoffs, missing pins, owner-gate violations, unverified outputs, unexpected scope, and final report omissions with event references. |

Only score the integrated P5 gate after both workflows and both arms run on
the integrated SHA with verified exposure and evidence. Reproduce any
skill-less gap with a fresh matched pair before proposing an additive hint.
This Turnaround trace reuses the Gate 6 fixture and exercises a subset of its
claims. Gate 6's second release, registry and Markdown updates, validation
persistence, and injected interruption and conflict coverage have separate
evidence. Keep raw logs, image blocks and consents in the private scratch
directory. Record only redacted observations in a handoff.
[Gate 6 acceptance](../../docs/handoffs/lifecycle-validation-acceptance.md)
