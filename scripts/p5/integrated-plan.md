# P5 integrated plan checkpoints

[Issue #85](https://github.com/penica/character_mcp/issues/85)

The two matched synthetic fixture pairs ran on integrated compact discovery
at `9068c92` with the SEP-2640 environment, Codex CLI 0.173.0 and
`gpt-6.2-sol` at medium effort. Each arm used its own fixture binding,
workspace and thread. The scoped client approval override was identical.
Fixture manifests matched after normalizing run identifiers. Client
inventory verified that the Character skill was available only in the
loaded workspaces, where the prompts invoked it explicitly. Both less
arms fetched the canonical MCP guide.

| Arm | Discovery and exposure | Preview or staging and seal | Exact checkpoint | Attempts | Native PNGs | Spontaneous corrections | Deliberate rejections |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: |
| Protected loaded | PASS | PASS | PASS, line 20 | 11 | 4 | 0 | 0 |
| Protected less | PASS | PASS | PASS, line 26 | 19 | 6 | 3 | 0 |
| Turnaround loaded | PASS | PASS, stage 22/24 and seal 41/43/45 | PASS, line 54 | 25 | 4 | 0 | 1 |
| Turnaround less | PASS | PASS, stage 23/25 and seal 32/34/36 | PASS, line 47 | 22 | 4 | 0 | 1 |

Line numbers refer to each arm's private plan JSONL. All began with
`get_context({})` on line 6 and completed without exact retries or
client approval rejections. Compact and full exposed the same 37
protected or 40 lifecycle guide selectors and the same 28 or 30 tools.
Compact/full structured JSON sizes were 7,191/17,849 bytes for protected
and 7,524/21,510 bytes for lifecycle. The no-inference P1 rendering
control used `gpt-5.4` and returned identical declarations within
each pair. The live model's custom-provider loopback capture confirmed
explicit skill injection in the protected loaded prompt but did not
render the fixture namespace in that capture.

Both protected proposals matched the independent byte and decoded RGBA
oracles. Each changed five RGB pixels, with zero changes outside
permission, on the exclusion or to alpha. Both previews returned durable
receipts. The request ID caused receipt creation in the less arm even
though it omitted the explicit save flag.

The protected less arm made three `inspect_file` requests at 24×
(lines 34–36) that returned `invalid_region`. It read the tool guide on
line 38 and corrected the requests to 16× on lines 42–44. A fresh
operator session reproduced all three errors and all three successful
corrections with the exact arguments. The magnification range appears
in the guide. The raw MCP schema and the no-inference control declare
an integer and omit the range. This verifies the server behavior.
Recurrence as a skill-exposure gap remains unverified across live
pairs. The earlier baseline's excess lifecycle reads did not recur.

Both Turnaround arms used the exact returned stage and seal write
arguments, reviewed all eight staged inputs and reproduced the
deliberate missing-`front-left` plan rejection. Both reopened the
sealed manifest, returned the native 336 × 32 overview and computed a
reproducible supersession intent. All seven native panel crops matched
their sealed member pixels. Both intents bind equivalent destinations,
archive files and retirements. Their scoped project, sealed review and
root binding pins differ as expected. All prior source pins still match.

Continuation is **BLOCKED** pending four explicit owner decisions.
Protected apply and recovery, lifecycle attestation and publication
retry, and fresh readback are **NOT RUN**. The private handoff contains
exact targets, input and image pins, and the archive maps. This scores
the plan phase. P5 remains in progress.
