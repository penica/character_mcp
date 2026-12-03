# Gate 6 disposable lifecycle acceptance

[Issue #72](https://github.com/penica/character_mcp/issues/72) covers the exact
project lifecycle. The synthetic lifecycle mode composes the existing stage,
review, approval, decision, publication, governance, validation and inspection
tools in one disposable binding. The fixture derives grants from inputs it
generated. The native strip oracle assembles and encodes the expected pixels
with Pillow independently of the approval renderer. Prior manifest and image
pins come from the original seed bytes.

## Operator bootstrap

Use a checkout with the dependencies from `requirements.txt` installed.

~~~bash
storage="$(mktemp -d)"
.venv/bin/python validation_server.py --fixture-mode lifecycle \
  --storage-root "$storage" --port 18876 --max-runs 2 \
  --server-version "$(git rev-parse --short HEAD)"
~~~

The bootstrap is `http://127.0.0.1:18876/character-validation/mcp`. The client
must be able to reach it and the returned run endpoint. Keep the same mode,
storage and port to resume after a restart. Each run has a distinct random
ID, project, job, fixture manifest and operator config. Storage is retained
and bounded by `--max-runs`. The operator manages its lifetime.

The CLI is the minimal configuration. It generates `project.json` outside
both bound roots. The config has the run's project and job IDs, project root,
two exact revision roots and their candidate directories, an empty QC list,
project lifecycle enabled and the dotted version token. Each native overview
destination has an exact path and SHA-256 grant under the owning release in
`external_release_derivatives`. The release validator has separate read
grants for the same roots and derivative pins. Governance grants cover
one status section and one registry per release, with exact asset IDs and
target paths. The unrelated validation section and registry data serve as
preservation checks. There are no repository validation, external source
or transport, ComfyUI, or automatic evidence bundle settings.

## Independent client procedure

1. Start a new MCP client with only the bootstrap connection and the
   copyable assignment. Record the negotiated MCP protocol, server build
   and Character contract reported by discovery, along with which guide
   and tools were available. Follow the [MCP-only runbook](../mcp-guides/lifecycle_validation.md).
2. At the checkpoint, inspect both intent digests, the pinned visuals,
   versions, archive plan and retirements. Record the decision and publication
   steps as BLOCKED pending explicit authorization for the two disposable
   intents. If the owner elects to proceed, supply the actual instruction
   for those exact fixture intents and save the resumed evidence.
3. Give the run URL and pinned handoff to a fresh verifier session. Check
   the active and archived files, native crop digests, governed document
   state and persisted validation report using the guide. Record outcome per
   step as PASS, FAIL, BLOCKED or NOT RUN, preserving the distinction between
   technical completion, attestation, publication, documentation and validation.
4. For interrupted documentation, use the saved write arguments for the
   interrupted operation and verify its receipt. A completed publication
   should keep the same manifest, decision and archive pins.

## Verification matrix

The developer column includes the new lifecycle fixture and existing targeted
regressions on smaller fixtures where indicated. Deployed and independent
columns require their own runs. Fresh SDK sessions and the local verifier
inside the harness are developer evidence.

Run the focused developer suite after installing `requirements-dev.txt`.

~~~bash
.venv/bin/python -m unittest discover -s tests -p test_validation_server.py -v
~~~

The standalone CLI smoke check initialized over loopback and listed
`get_context` and `get_tool_guide`. The two-set workflow also passed against
the validation CLI over loopback TCP, with a server process restart between
the checkpoint and synthetic developer authorization.

| Check | Developer | Deployed MCP | Independent client | Developer evidence |
| --- | --- | --- | --- | --- |
| Bootstrap, compact guide, exact grants, fresh sessions, restart and run isolation | PASS | PASS for HTTPS bootstrap and fresh sessions | PASS for bound run discovery | `test_lifecycle_fresh_client_stops_and_resumes_with_fixture_consent` |
| Eight mixed selections, two carry-forwards, distinct review sheets and seven native panels | PASS | PASS | PASS for sealed and published readback | Lifecycle fixture test |
| Independent three-member first release and two native panels | PASS | PASS | PASS | Lifecycle fixture test |
| Missing and duplicate members, unsupported version, unavailable authorization | PASS | NOT RUN | NOT RUN | Lifecycle fixture test |
| Decision and scope mismatch, candidate drift after selection and approval, stale manifest and destination conflicts | PASS | NOT RUN | NOT RUN | Lifecycle fixture decision mismatch plus `test_project_owner_decision_fault_restart_and_binding` and `test_decision_publication_native_archive_and_restart` |
| Occupied archive and third active manifest conflict | PASS | NOT RUN | NOT RUN | `test_occupied_archive_and_third_manifest_conflict` |
| Decision, publication and document interruption, retry after committed response loss, restart and contention | PASS | NOT RUN | NOT RUN | Decision and publication fault-and-restart regressions, `test_creation_interruption_retry_and_lost_response` and governance lock/recovery tests |
| Publication, complete archive, registry transitions and scoped status updates | PASS | PASS | PASS for committed bytes and document readback | Lifecycle fixture test with labeled developer-only synthetic consent |
| Independent MCP byte and crop readback inside the developer harness, release validation, persisted report and rerun | PASS | PASS | PASS | Lifecycle fixture test with a new MCP session |
| Corrupt data, unavailable checks and unrelated baseline findings | PASS | NOT RUN | NOT RUN | `test_project_validation.py` |
| Human fixture authorization and separately operated fresh-client acceptance | NOT RUN | PASS | PASS | Sealed review checkpoint, actual owner authorization and read-only Codex verification |

## Limits

The fixtures exercise publication and release-scoped validation with small
synthetic RGB canvases. The prior release is seeded and the smaller release
uses a separate first-publication sequence. Fault injection lives in developer
tests. The run mode adds no remote fault controls or synthetic attestation
tools. The existing decision tool trusts caller attestation. The checkpoint
therefore depends on the client relaying the actual explicit instruction.
Repository-wide audit, exported-set provenance, history maps and
checksum updates have separate developer coverage. The guide expects a client
that supports dynamic Streamable HTTP connections and renders native MCP
image content. Production compatibility and deployed verification require
separate evidence.

## Coordinator checkpoint

The disposable private HTTPS route was verified on build `0b807ea` with
Character contract `1.0`. The client discovered the fixture, staged exact
inputs, received three native MCP review image blocks, sealed both review
packets, verified the overview pins and obtained publication intents. A
fresh session recomputed both intent digests unchanged.

| Operation | Disposable HTTPS result |
| --- | --- |
| Discover, stage, review and seal Turnaround v1.2 and Kit v1.0 | PASS |
| Independent intent readback and matching digests | PASS |
| Record owner decisions, publish, and retry | PASS after explicit owner authorization for both exact intents |
| Reopen publication, archive, governance and validation in a fresh coordinator session | PASS |
| Separate Codex verifier using only the supplied MCP connection | PASS |

The private run and both exact intents are retained for review. GitHub
Actions and the HP Z4 local hook run the same synthetic acceptance entry
point. [GitHub disposable run](https://github.com/penica/character_mcp/actions/runs/47181690335).
The local acceptance run on merged main `5a04e27` recorded PASS. No Daisy
production data or configuration was changed.

## Owner-authorized HTTPS results

The coordinator bound the owner's explicit instruction to both sealed
publication intents with scope `release_and_derivatives`. The requests
were caller-attested. The server verified the content digests and release scope. The owner's
identity is supplied by the caller.

| Fixture | Active manifest SHA-256 | Verified results |
| --- | --- | --- |
| Turnaround v1.2 | `0f2763aae847e7d51bfb9b9d487e9494e736623fc37227caa6344be7aac48243` | 8 published members, 7 current native panels, 8 archived members and the archived external strip with 7 native panels, byte-identical prior manifest, retired old paths |
| Kit v1.0 | `f2cde903db0c76049831a8ba92b674ba9b47bf4bc93c90cdf0af23cf03fc96b33885` | 3 published members, 2 native panels, first publication with no prior archive |

The 134 post-approval calls include exact decision, publication and
document retries, two validation reports, fresh-session independent digest
readback, and two negative probes removing approved derivatives from the
publication call. Both probes were rejected. Registry readback confirmed
archived predecessor links and preserved unrelated entries. Both status
documents preserved the unrelated independent-validation section. The
coordinator reran scope validation without persistence after reopening each
report. Developer-only fault injection, an unavailable dependency check and
job filesystem isolation remain distinct from hosted checks.

The first independent Codex session reopened the ten supplied pins, all
current and archived members and derivative panels, and both saved
validation reports. Codex blocked three calls under its tool approval
policy. A second session enabled only the six relevant tools for the
disposable connection and reran validation with `persist=false`. Both
reports passed with zero findings, warnings, or unavailable checks.
The nine retired Turnaround paths returned `file_unavailable` with the
inspector's missing-file message. Their archived copies reopened with
the expected hashes.

For fresh Codex sessions, scope client tool permission overrides to the
disposable binding and the exact readback tools needed. Keep publication
writes and owner authorization under the existing project grants. The
verification used a fresh Codex client and the private HTTPS MCP service.
The ChatGPT user interface and subsequent Daisy production exercise
remain unverified.

### Implementation and rollout

The implementation changed project config and tool registration, approval
and publication, native overview assembly, governed documents, release and
repository validation, set provenance and compact discovery. The exact
file lists and reviews are in [PR #76](https://github.com/penica/character_mcp/pull/76),
[PR #77](https://github.com/penica/character_mcp/pull/77) and
[PR #78](https://github.com/penica/character_mcp/pull/78). The first preserves
inline approval, historical receipt replay and single-image provenance.
The second introduces a separate lifecycle fixture mode that retains
default, r02 and r03 behavior. The third adds a commit-pinned synthetic
automation and leaves the required CI check in place. The operator
bootstrap and generated fixture describe all validation-only grants.

No production rollout, publication capability enablement, or Daisy
configuration occurred. Production enabling requires separate approval
and an operator review of exact project release, derivative, governance
and validator grants. The independent coordinator can use the copyable
MCP-only runbook and the existing run's retained review and readback pins.

## Authorized production rollout

Daisy production now runs build `5a04e27e5efb3a4612d383a3060ce93689109033`
with contract `1.0`, 27 tools and the existing `daisy / master-body`
binding. The owner separately authorized rollout and enabling project
lifecycle writes. The operator enabled only the existing Master Body
release grant and retained the dotted naming policy. Extra derivative,
governance, Markdown and validation grants were unchanged. Exact owner
approval remains required before committing a production publication.

The staged release passed synthetic preflight using the existing
dependencies. A read-only post-rollout HTTPS check matched 26 baseline file
hashes, including both active manifests, eight working seeds and all eight
r04 candidates, and verified the r04 hashes against the export record. It
confirmed project-root review discovery, plan-only Back staging, existing
MCP tools and Qwen discovery. The existing ComfyUI API responded. No
production generation or publication was run. The old Back r01 candidate
path was unavailable before rollout. Its retained raw donor, alignment and
mask evidence remained readable.

Rollback uses the previous installed release and unchanged operator
configuration. Remove the newly added `60-lifecycle-rollout.conf` override,
reload the service manager, restart Character MCP and reverify the prior
build `3a6a2ed`, binding, tool inventory and file pins. The existing proxy,
network restrictions and disposable validation routes were preserved.
