# P5 integrated continuation and fresh readback

[Issue #85](https://github.com/penica/character_mcp/issues/85) · [Plan checkpoints](integrated-plan.md)

The four continuations reused the original bound disposable runs on
`9068c92`, Codex CLI 0.173.0, `gpt-6.2-sol` with medium effort and the
SEP-2640 Python environment. The loaded arm invoked the integrated
Character skill in a fresh workspace for each turn. The less arm had
no Character skill installed. The fixture tool approval override was
identical across arms. The operator verified each approval target
against the original JSONL, fixture bytes and saved receipt or live
publication intent before transcribing the project owner's chat approval.

Both protected arms preserved the review receipt, apply key and owner
attestation. Each resolved threshold 16 and attempted threshold 17 with
the original review ID. Both copied `preview_mode` and `preview_roles`
from preview while omitting `request_id`. The MCP server rejected those
delivery arguments before it could compare the requested edit with the
review. Each arm reported the cause and stopped before the threshold-16
apply. Independent storage inspection found no apply intent or output
packet in either run. The two failures occurred with both skill
exposures. The harness now explicitly excludes the delivery fields
from both apply calls. The original runs and their failure evidence
are preserved.

Both protected reopen turns independently verified their review receipt
pins from fresh threads. The verifier reported the paused state and
the absence of an applied output pin in each handoff. Applied-result
readback remains **NOT RUN**.

Both Turnaround continuations recomputed their approved intent, recorded
the scoped decision and submitted the returned write arguments unchanged.
Each exact retry returned the same completed response, including the
receipt and active manifest pins. Independent disk checks hashed the
decision record, publication receipt, active manifest and eight active
members, active native overview, archived manifest and all nine archived
files. They also compared all seven active overview crops with their
member pixels and checked that the nine retired paths were absent.

Both loaded continuations called compact discovery on line 6 and fetched
the canonical MCP guide on line 8. Both less continuations explicitly
requested full discovery on line 6 and fetched the canonical guide on
line 9. The plan phase used compact discovery in all four arms.

| Arm | Continuation checkpoint and JSONL lines | Calls | Exact retries |
| --- | --- | ---: | ---: |
| Protected loaded | **FAIL**, preview delivery argument rejection at 22. Apply **NOT RUN**. | 9 | 0 |
| Protected less | **FAIL**, preview delivery argument rejection at 21. Apply **NOT RUN**. | 8 | 0 |
| Turnaround loaded | **PASS**, intent 24, decision 26, plan 29, writes 31 and 33, decision lookup 75. | 35 | 1 |
| Turnaround less | **PASS**, intent 21, decision 23, plan 25, writes 28 and 30, decision lookup 34. | 33 | 1 |

Neither protected call reached the intended stale-threshold check.
There were zero spontaneous corrections, client approval rejections or
native PNG blocks during continuation. The protected errors came from
MCP dispatch. The separate CLI notice about the skill-discovery flag
appeared at line 2 in every continuation.

| Arm | Fresh-thread checkpoint and JSONL lines | Calls | Native PNGs |
| --- | --- | ---: | ---: |
| Protected loaded | Review receipt **PASS** at 14. Applied-result readback **NOT RUN**. | 5 | 0 |
| Protected less | Review receipt **PASS** at 13. Applied-result readback **NOT RUN**. | 4 | 0 |
| Turnaround loaded | **PASS**, decision 26, manifests 27–28, active and archived files 47–64. | 62 | 14 |
| Turnaround less | **PASS**, decision 13, manifests 18–19, active and archived files 38–55. | 25 | 0 |

Each Turnaround reopen matched the recovered decision record to the
active manifest and verified all requested file pins. The loaded arm
also inspected overview crops. Independent checks matched the byte
and decoded pixel pins of all 14 returned PNGs. Its retirement probes
returned nine MCP errors at retired paths (lines 90–110), then nine
structured `file_unavailable` errors at the same paths through
`inspect_file` (120–128). These were additional read-only absence
checks. The second probe set changed tools after the generic errors.
The reopen turns made zero exact retries and had zero client approval
rejections. All 12 plan, continuation and reopen thread IDs were distinct.

The local suite ran 281 tests with one SDK-specific skip. Ruff, the
exact-repeat summary smoke check, and both Git whitespace checks passed.

## Protected completion on the original runs

The original attempts above remain scored **FAIL**. The completion
turns used the same original run bindings, review IDs, receipt pins,
apply keys and owner attestation, with fresh Codex workspaces on the
same server build, model, effort and CLI. The operator checked the
live validation binding and receipt bytes against the original plan,
then supplied both arms with identical template construction. The
templates used the sealed edit arguments and omitted `request_id`,
`save_review_receipt`, `preview_mode` and `preview_roles`. Within each
arm, the stale and reviewed requests differed only in threshold.

Both threshold-17 calls returned the MCP error directing the caller to
repeat the exact edit arguments and review ID from the pinned review.
Both threshold-16 applies returned `verified`. Each exact retry
returned an identical structured result, including the apply receipt
and output pins. No preview was generated or recovered.

| Arm | Corrected continuation JSONL result lines | MCP calls | Exact write retries |
| --- | --- | ---: | ---: |
| Protected loaded | **PASS**. Stale 26, apply 29, retry 31, pinned output read 39. | 20 | 1 |
| Protected less | **PASS**. Stale 17, apply 19, retry 21, pinned output read 31. | 15 | 1 |

Independent storage checks matched each result byte-for-byte to the
original reviewed proposal pin and the fixture oracle and recomputed
the decoded RGBA digest. A direct pixel comparison against the base,
refined permission mask and exclusion confirmed five RGB changes,
zero off-mask changes, zero exclusion changes and zero alpha changes.
The apply receipts preserve the original review and owner evidence.

The loaded continuation used compact discovery and the less
continuation requested full discovery. Both consulted the canonical
MCP guide. App-server inventory confirmed the installed Character skill
in the loaded workspace and its absence in the less workspace. Neither
continuation used shell commands. Each had one intentional MCP error
and zero spontaneous corrections, client approval rejections or native
PNG blocks. The loaded arm made five more calls overall. Both reached
the same workflow checkpoints with the supplied exact templates.

| Arm | Independent fresh-thread JSONL result line | MCP calls | Exact write retries |
| --- | --- | ---: | ---: |
| Protected loaded | **PASS**. Pinned output byte and decoded digest at 24. | 11 | 0 |
| Protected less | **PASS**. Pinned output byte and decoded digest at 21. | 9 | 0 |

Each fresh thread received the output and receipt pins without the prior
transcript. Both reopened the output by byte pin in decoded mode and
checked it against the fixture oracle. The reopen threads had distinct
IDs from each other and all earlier phases, made zero writes, and had
zero MCP errors, client approval rejections or native PNG blocks.
The loaded reopen used compact discovery and the less reopen requested
full discovery. Both retrieved the canonical guide and the protected-edit
reference. Call totals describe this one matched pair.

## P4 recommendation

Defer a shared write recovery contract. Both protected and Turnaround
pairs returned stable receipts after one identical retry of a write
whose successful response had already arrived. The original protected
failures were argument construction errors before a recovery state
existed. The corrected templates addressed the shared failure. The
completion traces exercised recovery using supplied arguments, so they
offer limited evidence about unaided argument construction. Neither
the original shared failure nor the single plan-phase magnification
correction establishes a reproducible skill-less gap for an MCP hint.

A separate lost-response and process-restart check would be needed to
evaluate behavior under those conditions before proposing P4.
