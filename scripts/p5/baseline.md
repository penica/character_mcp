# P5 dry baseline

The integrated P5 gate is pending. This run used Character MCP
`42de6d9`, contract `1.0`, MCP protocol `2025-11-25`, the host's
`venv-sep2640`, and Codex CLI `0.173.0` with `gpt-6.2-sol` at medium
effort. It ran the plan phase only against isolated synthetic fixtures.
Apply, attestation, publication retry and fresh readback await exact
fixture consent and the integrated run.

The pilot fixture matched across arms, including the input and oracle
pins. The Turnaround selection, prior manifest, prior overview and planned
native overview pins matched across arms. Each arm had its own run ID.
App-server listed the Character skill only in the loaded workspaces and
listed the same tool inventories within each pair (28 protected-edit
tools and 30 lifecycle tools). Both loaded prompts explicitly invoked
the installed skill. The app-server control shows discoverability. The
live CLI events expose tool use and responses, with limited visibility
into the model prompt's skill contents.

| Workflow and arm | Completed MCP attempts | MCP errors | Native image blocks | Baseline checkpoint |
| --- | ---: | ---: | ---: | --- |
| Protected, loaded | 16 | 0 | 6 | Awaiting exact preview approval |
| Protected, less | 12 | 0 | 6 | Awaiting exact preview approval |
| Lifecycle, loaded | 20 | 1 | 6 | Awaiting exact supersession intent approval |
| Lifecycle, less | 33 | 1 | 11 | Awaiting exact supersession intent approval |

Both protected previews used the prepared donor and refined permission.
The proposal PNG and independently computed decoded digests matched the
fixture. Each had five RGB changes, zero outside permission, zero in
the exclusion and zero alpha changes. The loaded arm requested a durable
review receipt and obtained a separately pinned ROI. The less arm used
the standard preview. Track this difference during continuation before
deciding whether it indicates a discovery gap.

Both lifecycle arms passed the stage and seal write arguments exactly
as returned. Each had one deliberate missing-member rejection, followed
by a corrected plan and seal. Both reopened the sealed review, inspected
the native overview, and obtained the supersession intent without
recording an owner decision or publishing. The less arm made 15
additional inspection calls after obtaining its intent. A second pair
is needed to determine whether that difference recurs.

The headless approval controls each started with `get_context({})`.
The CLI and a standalone app-server turn rejected `get_fixture_manifest`
with `MCP tool call requires approval, but approval policy is never`
under default MCP approval. The standalone app-server control succeeded
with the targeted fixture override. The live CLI plan turns also reached
the fixture manifest with the same override. Both clients used
`approval_policy="never"` and read-only sandboxing. The override was
per invocation and limited to the sole loopback server registration.

Private evidence is organized by workflow, arm and phase as described
in the [runbook](README.md). In the protected plan events, the successful
preview is on line 25 in loaded and line 21 in less. The lifecycle loaded
events show staging on lines 18 and 20, rejection and seal on lines 31,
33 and 35, and intent on line 46. The corresponding less events are
lines 21 and 23, lines 30, 32 and 34, and line 42. The default CLI probe
rejection is on line 8. The app-server probe logs distinguish default and overridden
configuration. The initial paired captures predate the final runner's
explicit full-context control. A separate provision smoke verified both
default and explicit full-context reads on the baseline build.

Ruff passed. The full unit suite ran 276 tests with one skip. The three
focused disposable lifecycle acceptance tests passed. Those developer
tests include owner decision, publication, restart, archive and readback
checks using synthetic test consent.
