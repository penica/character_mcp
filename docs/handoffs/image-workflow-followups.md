# Image workflow follow-up design

Proposed contracts for maintainer review. The [task log](../../TASKS.md) tracks the two design entries. The baseline is the checked-in [server](../../server.py), [artifact packet handoff](daisy-artifact-packets.md), [protected image workflow](protected-image-workflow.md), and [project job handoff](project-job-files.md).

## Shared contract

The notation below uses closed records, `?` for optional fields, and ordered arrays. Validate strict integers, finite numbers, enum values, unique IDs, and cross-field constraints before rendering.

```text
Pin = {path: string, sha256: lowercase_hex64}
Id = portable string, 1..64 characters
Box = [int, int, int, int]                     # native, half-open xyxy
Size = [positive_int, positive_int]
Image = {ref: Pin, mode: RGB|RGBA|L, size: Size, pixel_sha256: lowercase_hex64}
Artifact = {role: Id, ref: Pin, image?: Image}
Blocker = {code: Id, field: string, recovery: string}
Request = {schema_version: "1.0", task_id: Id, execution?: plan|write,
           expected_plan_sha256?: lowercase_hex64, definition: Operation}
Result = {schema_version: "1.0", status: planned|written|blocked,
          plan_sha256?: lowercase_hex64, artifacts: Artifact[],
          metrics?: OperationMetrics, warnings: string[], blockers: Blocker[],
          write_arguments?: Request}
```

Default to plan. Resolve only staged job-relative pins with [artifact I/O](../../artifact_io.py). Hash the normalized request, ordered inputs and recipe versions into the plan digest, excluding execution fields. Include reviewed recipe choices in the digest. Plan reads, validates and computes prospective metrics in memory. Write requires the exact digest and explicit authorization to create a fresh job packet. Reopen outputs, verify dimensions, mode and decoded pixels, then seal with the shared packet publisher. A complete matching retry verifies the sealed evidence and returns the same result. On a stale pin or tampered packet, report the offending field and recovery action. A failed gate publishes no packet. Each successful packet has pinned JSON evidence, recording input hashes, decoded digests over row-major channel bytes, operation parameters, tool/recipe and encoder versions. Image mode and dimensions accompany every decoded digest.

Apply 32 MiB per file, 128 MiB source bytes, and 33,554,432 decoded pixels per call, including intermediate and output allocations in the pixel budget. Cap operation inputs at 128 pins. Reject escapes, symlinks, oversized inputs, unsupported profiles/modes and implicit EXIF orientation. Operators stage exact project files with `stage_project_inputs` where configured. The current staging tool admits images. For the proposed authority checks, operator-provision exact manifest JSON in the job root or add explicitly pinned JSON staging before enabling those skill routes. Explicit export uses `export_job_results` and configured candidate/QC destinations. Keep approved masters, release manifests and archives immutable. The existing approval and publication workflows retain their owner gates.

## Construction

```text
PixelPoint = [int, int]
Point = [finite_number, finite_number]
Layer = {id: Id, source: Pin, features: Id[], outline: PixelPoint[], holes?: Pin,
         opacity?: Pin}
Join = {front: Id, back: Id, front_point: Point, back_point: Point,
        max_gap_px: nonnegative_number}
Construction = {operation: isolate|assemble, recipe: "native_layers_v1",
                canvas: Size, source_packet: Pin, layers: Layer[], joins: Join[],
                required: Pin, allowed: Pin, excluded?: Pin}
ConstructionMetrics = {coverage_px: int, uncovered_required_px: int,
                       forbidden_overlap_px: int,
                       layers: {id: Id, footprint: Image, coverage_px: int}[],
                       joins: {front: Id, back: Id, gap_px: number}[]}
```

Proposed `artifact_construct_layers`. Sources are native PNGs registered to the declared canvas before construction, with exact source-packet feature attribution and transform provenance if aligned. Use [alignment](../../reference_alignment.py) for supported similarity transforms and [mask geometry](../../edit_mask.py) for explicit traced shapes. Use source-sized binary L masks for permission, required coverage and exclusions. Rasterize outlines with the shared integer polygon rasterizer, then subtract an optional binary hole mask drawn during source tracing. Reject hole pixels outside the outline. In isolation require one layer and no joins. In assembly composite back to front in array order with Pillow straight-RGBA source-over in declared sRGB. Each declared join names a front layer later in the array and supplies endpoints in target pixel-center coordinates. Require an endpoint on each layer's footprint and separation within tolerance. Require an explicit depth declaration for each overlapping pair through a join, and block contradictory order. An optional L opacity map multiplies source alpha inside the trace. Coverage is nonzero resulting alpha. Check it against required and allowed-minus-excluded masks before publishing. Clear RGB under zero alpha on newly constructed RGBA. Return the isolated piece or aligned patch, footprints and light/dark previews. Unobserved material routes remain unknown or explicitly inferred in the pinned evidence, with consequential inferred geometry requiring an owner decision before use.

## Protected material

```text
Material = {recipe: "protected_material_v1", base: Pin, donor: Pin, registration: Pin,
            source_packet: Pin, permission: Pin, guards: Pin[], frozen_from_row?: int,
            opacity?: Pin, max_residual_px: nonnegative_number,
            method: {kind: bounded_tone, sample_boxes: Box[], max_delta: number}
                  | {kind: matte_unmix, sample_boxes: Box[], backing: Pin,
                     material_alpha: Pin, alpha_floor: number, max_delta: number},
            preview_only?: bool}
MaterialMetrics = {max_residual_px: number, sample_pixels: int, guarded_px: int,
                   effective_px: int, proposed_changed_px: int, clamped_pixels: int}
```

Proposed `artifact_material_patch`. Use canvas-sized registered RGB(A) inputs and bind the registration evidence to the exact donor pixels, native origin, transform, kernel and residuals. Use an identity record for native inputs. Extract sample boxes natively and report sample support and per-channel ranges in evidence. For an initial bounded-tone recipe, constrain each donor channel to the intersection of its sampled target range and the base channel ± `max_delta` in linear sRGB. Empty intersection blocks. For matte unmix, estimate straight color per channel as `(donor - (1 - material_alpha) * backing) / material_alpha` in linear sRGB, then clamp to [0,1] and the base delta bound. Require an opaque donor and backing for unmix, with matte values in [0,1] and a strictly positive floor. Block selected pixels below the floor, empty sample support, invalid values or excessive drift. Record clamps and inferred backing assumptions. Encode RGB with nearest-integer sRGB quantization.

Compute effective permission as positive binary permission minus every binary guard and frozen row. Optional L opacity is authored inward and must be zero outside that effective region. Use donor alpha as source coverage and multiply by the optional edit opacity, rounding to the nearest byte. Preserve base alpha and retain its ICC bytes on the donor to satisfy protected edit. Return an aligned RGBA donor carrying edit coverage in its alpha and the effective permission mask, plus backed previews. Material alpha and engine inverse masks carry separate semantics. A preview-only write may seal review evidence and previews. For a commit, reuse [protected edit](../../protected_edit.py) with the pinned base, effective mask, and donor in `donor_blend: "alpha"` mode. Review its overlay and apply with the exact `review_id` and owner confirmation. Reopen and verify all native channels outside effective permission, every frozen row and guard, and base alpha globally. No automatic generation or commit in the patch endpoint.

## Turnaround

```text
Authority = {manifest: Pin, scope: Id}
Fitted = {angle: int, image: Pin, qc: Pin}
Turnaround = {recipe: "turnaround_v1", operation: route|assemble,
              base: Authority, pieces: {id: Id, authority: Authority}[],
              mask_definitions: {angle: int, definition: Pin}[],
              fitted?: Fitted[]}
TurnaroundMetrics = {routes: {angle: int, base: Pin, pieces: {id: Id, image: Pin}[],
                              mask_definition: Pin}[],
                     cells?: {angle: int, box: Box, pixel_sha256: lowercase_hex64}[]}
```

Proposed `artifact_route_turnaround`. Use the canonical order 0, 45, 90, 135, 180, 225, 270, 315. Resolve the 8 active base and N×8 approved-for-fitting piece pins from staged versioned manifests and enforce their recorded scope. Require one explicit mask definition per angle. Route returns the ordered matrix for independent per-view placement, mask review and protected editing. Assemble requires all eight QC records, each binding the route's base and piece pins, that angle's reviewed effective permission and the exact fitted output. Require zero protected and alpha changes against each original, equal size/mode across standalone images, and distinct angle entries. Reuse manifest validation from the [lifecycle workflow](asset-lifecycle.md) for supported manifest shapes and protected pixel logic from the image modules. Paste native pixels without resampling in an `[8*w,h]` strip, reopen, crop `[k*w,0,(k+1)*w,h)`, and compare every channel with the corresponding standalone. Return the strip and the eight standalone pins. A derived card cannot occupy a source slot. Missing angles, duplicate angles, wrong scope, stale QC, and crossed angle pins block assembly.

## Multi-image review

Preserve the current `review_images(base_path, result_path, crop_boxes?, mask_path?)` signature and behavior, including positional order, `verification.available`, legacy artifact paths, and its text, structured JSON and inline PNG blocks. Add a final optional `comparison_request` parameter for the following schema. Make the two existing path fields optional in the dispatch schema so the extended call can stand alone. Require both at runtime in the legacy branch and reject mixed forms. Defaults, existing crop semantics and dimension-mismatch handling in the legacy branch remain as implemented.

```text
Named = {id: Id, ref: Pin}
Reference = {id: Id, ref: Pin, authority: Authority}
Comparison = {original: Pin, candidates: Named[], approved_references?: Reference[],
              effective_mask?: Pin, crop_boxes?: Box[],
              overlays?: {candidate: Id, reference: Id}[]}
ReviewRequest = {schema_version: "1.0", task_id: Id, execution?: plan|write,
                 expected_plan_sha256?: lowercase_hex64, definition: Comparison}
Counts = {available: true, total_pixels: int, changed_pixels: int, unchanged_pixels: int,
          changed_alpha_pixels: int, changed_pixels_inside?: int,
          changed_pixels_outside?: int}
       | {available: false, reason: dimension_mismatch}
Pair = {candidate: Id, reference: Id, pixel_counts: Counts, overlay?: Artifact}
ReviewMetrics = {original_comparisons: {candidate: Id, counts: Counts}[],
                 reference_comparisons: Pair[]}
```

Return the shared result envelope with `ReviewMetrics`. Validate reference pins against staged authority manifests and scope. Reserve the ID `original`. Keep candidate and reference IDs unique across the call. Reuse [legacy comparison counts](../../review_images.py) on native data with RGB treated as opaque, including stored RGB beneath zero alpha. Original comparisons alone use the optional binary effective mask. Without it omit containment counts. Reference comparisons are per candidate/reference pair, unmasked and descriptive. Emit pairs in candidate order, then reference order. If dimensions differ, return `dimension_mismatch` for those counts. The extended path does not register or infer pixel correspondence. Callers may supply an explicitly staged same-grid reference derivative with its transform provenance bound in authority evidence.

Render separate original/candidate and reference/candidate panels using one scale for the call, at most 768 px per panel edge, with input IDs, panel bounds and scale in evidence. Native crops are separately saved source-mode PNGs at 1×. Require requested boxes to fit every image. For each requested overlay require identical dimensions and a shared coordinate frame attested by selecting that pair. Save the reference above the candidate with its existing alpha multiplied by 128/255, using Pillow source-over. Overlay opacity is display evidence. On write, return at most one inline thumbnail of the first original/candidate panel, at most 512 px per edge and 1 MiB, plus pinned saved artifacts. Cap candidates at four, references at two, crops at four, overlays at four, and structured response JSON at 64 KiB. Check the shared allocation budget before rendering. If the thumbnail exceeds its byte cap, omit it with a warning and retain the saved comparison. Keep exact pairs, crops and metrics available in the evidence packet. A technical review leaves visual acceptance with the owner.

## Synthetic acceptance gates

Fixtures are generated in disposable roots. Coordinates are zero-based. Unspecified mask pixels are zero. Each positive gate includes plan with no writes, digest-bound write, reopened verification, unchanged input hashes and matching sealed retry. Reject a changed input pin or plan digest before any new packet is visible.

| Gate | Fixture and exact assertion |
| --- | --- |
| Construction | On a 5×4 canvas, trace opaque red with vertices (0,0), (2,0), (2,2), (0,2) and a binary hole mask at (0,0). Trace alpha-128 blue above red with vertices (2,1), (3,1), (3,2), (2,2). Require pixel (3,1), allow the union, and join both at (2,1) with zero tolerance. Reopen RGBA with 10 covered pixels, zero uncovered/forbidden, overlap (2,1) = (127,0,128,255), blue-only (3,1) = (0,0,255,128), and hole (0,0) = (0,0,0,0). Reverse layer order or exclude (3,1) and assert blocking. |
| Material | 4×4 RGBA black base with alpha 64, opaque white donor, identity registration, one white sample at (0,0), max delta 1, permission `[1,1,3,3)`, guard (1,1), freeze from row 2. Use opacity 128 at (2,1) only. Expect one effective pixel, one RGB change to (128,128,128,64) after protected commit, zero outside changes and zero alpha changes. A residual of 1 with bound 0, a selected zero-matte pixel below floor, or a stale protected review ID all block the relevant step. |
| Matte unmix | Repeat the material fixture with an opaque white backing, matte L value 128 at (2,1) and floor 0.25. The straight target is white and the reopened commit remains (128,128,128,64) at that pixel. Replace matte 128 with 0 and require a blocker before patch publication. |
| Turnaround | Eight 2×1 RGBA views with distinct first pixels (k,0,0,255) and second pixels (0,k,1,128), k=0..7, plus one eight-view fitting-approved piece and eight valid zero-delta QC records. Expect 8 base and 8 piece pins, a 16×1 strip, and each decoded cell equal to its ordered standalone including alpha. Remove 315°, duplicate 90°, change scope, or swap two distinct output pins while keeping QC and assert blocking. |
| Review | 4×3 original opaque black except (0,0) = (0,0,0,0). Candidate A changes (0,0) to (1,0,0,0) and (1,1) to (0,0,0,128). Candidate B equals original. The approved reference equals A. Mask permits only (0,0). A vs original has 2 changes, 1 inside, 1 outside and 1 alpha; B has zero. Reference vs A has zero and reference vs B has 2, both omit inside/outside. Crop `[0,0,2,2)` reopens at 2×2 with exact stored RGBA. At a separate opaque pixel make reference white and both candidates black to check overlay = (128,128,128,255) in a second run. Include a 2×2 reference to exercise dimension mismatch, and reject five candidates, mixed request forms and invalid crop bounds. The legacy call with A returns identical counts and its original artifact keys and block order. |

## Skill design and delivery order

Keep the existing `character-protected-edit` entry point. For each proposed skill, keep the short entry point to trigger, prerequisites, route and stop conditions. Link to a focused reference for typed examples, evidence fields, recovery and fixture walkthroughs. At invocation check tool discovery. A missing capability yields a specific blocker. Use the existing references for available steps and require explicit authorization for generation, protected apply or export.

| Proposed skill | Entry point | Load on demand |
| --- | --- | --- |
| `build-source-backed-pieces` | Intake or reconstruct a piece. Pin source packet, reconcile features, plan construction, inspect backed previews and deliver candidate pins and unresolved observations. | Native trace, holes, joints, occlusion, opacity and provenance checks. |
| `refine-protected-material` | Local correction on an exact base. Trace permission and guards, plan the material donor, review and apply via protected edit, then review against the original. | Registration thresholds, sample and matte recipes, frozen-row and alpha gates, optional separately authorized generation using staged roles and an existing receipt. |
| `route-fit-turnaround` | Multi-angle fitting with scoped authorities. Route all angles, independently fit and verify each, build native strip, and hand off for owner review. | Manifest mappings, per-angle masks/QC, missing-angle recovery and strip proof. |
| `verify-image-replay` | Reproduction or provenance check. Default to the existing offline fixture mode. Use receipt reconciliation for existing live jobs. Report byte and pixel verdicts separately from owner approval. | `artifact_verify_replay` typed examples, archived raw and encoder pins, optional GET history, ambiguous receipt recovery. Never resubmit as verification. |

1. Review typed contracts and synthetic fixtures. Use existing P0 packets, project staging where available, and legacy MCP behavior as the baseline.
2. Implement one construction recipe, extended review and one material recipe with repository-owned Pillow/Pydantic primitives. Validate saved containment with protected edit and run both review forms through Streamable HTTP. Keep the optional matte recipe gated until its own tests pass.
3. Add turnaround once manifest scope, angle binding and per-view QC are stable. Verify discovery under configured roots and the empty default inventory.
4. Author and test skill dispatch and deferred references with the existing cross-agent bundle. Enable routes only after the corresponding capabilities pass acceptance. Independent coordinator review precedes integration.

## Daisy source map

Paths are relative to the Daisy root. The handover describes historical execution and limitations. Runtime implementations and synthetic fixtures belong in Character MCP.

| Daisy source | Design evidence |
| --- | --- |
| `AGENTS.md`, `05_Wardrobe/Tools/WARDROBE_MCP_HANDOVER.md` | Exact approval scope, immutable authorities, source provenance and proposed workflows. |
| `05_Wardrobe/Candidates/Lingerie/Elegant_Essence_Embroidery_Lingerie_Set/v1.0/Reproduction/build_phase1.py` | Native traces, evidence crops, isolated alpha and backed inspection. |
| `05_Wardrobe/Candidates/Lingerie/Azure_Dreams_Sheer_Lace_Lingerie_Set/v1.0/Reproduction/Original_Builders/dreams-reg-audit.py`, `05_Wardrobe/Candidates/Lingerie/Azure_Dreams_Sheer_Lace_Lingerie_Set/v1.0/Reproduction/Original_Builders/dreams-prepare-commit.py` | Drift-gated material estimates and bounded commit preparation. |
| `05_Wardrobe/Candidates/Lingerie/Elegant_Essence_Embroidery_Lingerie_Set/v1.0/Phase_3_Fitted_Views/Tests/Front/r01/compare_native.py` | Original comparison and display overlay. |
| `05_Wardrobe/PHASE_3_LINGERIE_FITTED_VIEWS_AND_TURNAROUND.md`, `09_Utilities/Masking/README.md`, `06_Production_Rules/PROTECTED_REGION_EDITING.md` | Native view routing, protected edit and verification procedure. |
