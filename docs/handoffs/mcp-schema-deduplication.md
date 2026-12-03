# MCP schema deduplication P1

[Issue #85](https://github.com/penica/character_mcp/issues/85) · [Earlier geometry experiment](project-lifecycle-and-documentation.md#geometry-schema-experiment)

Pydantic emits named aliases as local definitions in each tool schema.
`select_native_feature` and `build_edit_mask` reuse the point, polygon and
stroke coordinate lists, polygon and stroke models, and legacy geometry list.
The mask builder shares the compact shape union across creation and revision.
Feature selection shares the color array across exact, range and distance
selectors and the discriminated predicate across the initial and composed
selectors. Its recipe output also uses the shared definitions.
The same color selector models are already used by `protected_edit` coverage
inspection, so its advertised input schema also picks up the color reference.

`record_edit` advertises its placement crop as a named four-integer,
half-open box. This field occurs once, so the definition adds bytes. It uses
the homogeneous coordinate schema format and retains its separate strict
integer tuple and crop ordering check. Selection and mask points and selection
color channels accept integral floats such as `1.0`, while record crops and
mask stroke widths require integer tokens. JSON Schema's `integer` includes
integral floats, so the server enforces the token distinction.

## Measurements

Baseline `f5e48df` and the P1 branch each ran with Python 3.14.4, MCP SDK
`2.3.1.dev20+77001c96`, Pydantic 2.14.4 and Codex CLI 0.173.0. A disposable
project and job root advertised 22 tools over protocol `2025-11-25`.

| UTF-8 bytes | Baseline | P1 | Change |
| --- | ---: | ---: | ---: |
| Raw HTTP `tools/list` SSE body | 130,525 | 127,932 | −2,593 |
| `select_native_feature` input schema | 6,369 | 5,700 | −669 |
| `select_native_feature` output schema | 8,078 | 7,409 | −669 |
| `build_edit_mask` input schema | 8,465 | 7,290 | −1,175 |
| `record_edit` input schema | 7,279 | 7,349 | +70 |
| `protected_edit` input schema | 5,474 | 5,324 | −150 |
| Codex Responses `select_native_feature` function | 4,824 | 4,541 | −283 |
| Codex Responses `build_edit_mask` function | 1,514 | 1,434 | −80 |
| Codex Responses `record_edit` function | 870 | 870 | 0 |

The SSE count includes event framing. The other rows use compact JSON.
Codex app-server `mcpServerStatus/list` returned structurally identical tool
entries to MCP. The Responses rows count each function entry inside the
`mcp__geometry` namespace in a locally captured `gpt-5.4` request. The
loopback provider returned HTTP 400 before inference.

The project-bound `get_context.tool_schema_sha256` changed from
`962714981eef22f6849d727c539ea6b598e4a7c320969dfed045f88e8b7fd44b` to
`f4e9229f0e093c4a7571f540b0db39cedb79597ec86e33bfd85d70c85009b0a5`.
Tool names stayed the same.

## Verification and client caveats

The 34 synthetic fixtures used a pinned 8 × 8 white PNG and a disposable
project binding. They covered selection polygons, exclusion strokes, seed
points, color predicates and compositions, legacy and compact masks, and
record placement plans. Direct HTTP and Codex app-server calls matched before
and after for successful selection and plan results, mask previews, and
validation errors. Cases included integral floats, fractions, booleans,
strings, malformed lengths, invalid selector tags, negative points and
reversed crops. Draft 2020-12 fixture outcomes matched, and every local
reference and discriminator mapping resolved in the advertised schemas.
After inlining the references, the baseline and P1 validation keywords
matched across the changed schemas once the equivalent four-integer tuple
and homogeneous array were normalized.

Codex's captured Responses declaration retained feature selection's local
references but omitted schema titles, discriminator metadata and some bounds.
For the mask builder and edit record, Codex omitted the definitions and
rendered nested branches as empty schema objects in both builds. A smaller
rendered declaration for the mask builder therefore measures byte savings
with limited schema detail. Use the MCP tool inventory and tool guides for
the full contract. The capture establishes declaration rendering and direct
Codex call compatibility. Live model argument generation, Claude Code and Pi
compatibility remain unverified.

An in-memory expansion probe recursively inlined the candidate input
references and omitted discriminator metadata while retaining the tagged
branches and runtime routing. All 34 fixtures retained their advertised
schema validity and call outcomes. The expanded SSE body grew to 142,640
bytes, and Codex still omitted nested details, including color arrays in
selection and placement fields in edit records. A client adapter could
perform this expansion for a consumer that requires inline schemas. The
probe did not justify enabling expansion on the server for Codex.
