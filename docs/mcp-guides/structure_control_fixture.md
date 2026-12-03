# Disposable prepared structure controls

The opt-in validation fixture writes six 512 × 512 synthetic PNGs under
`fixtures/structure_control/` in the disposable job. The maps reproduce the
A/B geometry and prompts from the #87 synthetic study. Pose is RGB. Depth
and binary contour use grayscale (`L`).

| Control | A | B |
| --- | --- | --- |
| Contour | Circle left, square right | Square left, circle right |
| Pose | Image-left arm raised | Image-right arm raised |
| Depth | Circle in front | Square in front |

## Provision and call

The existing validation bootstrap provisions these controls for the
default fixture mode when the operator enables `--enable-structure-control`.
Use the bootstrap's `open_validation_run({})` and connect to the returned
`endpoint`. Each fresh run has its own paths, receipt store and keys.

Open a fresh validation run, connect to its endpoint, and check that
`get_context({})` advertises `structure_control` in `workflows`. Call
`get_fixture_manifest({})` and read `structure_control.<kind>.a` and
`structure_control.<kind>.b`. Each entry has a job-relative `ref` with the
exact file SHA-256, the expected map description, and a complete
`comfy_generate_arguments` object. Use `inspect_fixture_file` with the ref's
`root` and `path` and compare the reported hash, mode and dimensions.

For an authorized acceptance run, copy each `comfy_generate_arguments` object
directly into `comfy_generate`. Run the pair serially. Poll with
`{"action":"status","submission_key":"<same key>"}` until each job completes.
The pair holds prompt, seed 42, nine steps and strength 1 fixed. Each variant
has its own run-scoped key. Keep the key for retries and open a fresh run for
a fresh comparison.

Retain the input and output pins and use the completed receipt to verify the
executed graph. Review the circle/square swap, the raised-arm swap and the
depth overlap separately. Earlier qualification observed depth shading
changes with extra interior edges, so exact depth occlusion remains
unqualified. [#87 synthetic study and MCP qualification](../handoffs/structure-conditioning-readiness.md#disposable-public-mcp-qualification)
