# Fresh-client Character MCP acceptance

Source: maintainer handover, “make every tool discoverable and independently testable.” The live base at 14f3e2b advertises 13 tools. Case-sensitive guessed project and job IDs failed staging and preparation, with inconsistent structured errors. The production plan uses the existing pinned Daisy Back v1.2 body, rear Face v1.2 and Hair v1.1. The authoritative sequence below incorporates the maintainer's final corrections.

## Contracts and discovery

- Add read-only get_context({}) with build/contract versions, operator-assigned project/job IDs, environment, portable path bases and authorized destinations, actual generation capabilities, guide calls, and exact validation entry. Keep unset configuration explicit. Never expose absolute paths or credentials.
- Add read-only get_tool_guide({tool_name}) as a client-visible fallback to resources. Each guide states numeric geometry where used, mode-required/optional/forbidden arguments, path bases, status/blocker and exact response field paths, executable plan/write and retry examples. Explain structured, text and image channels. Use named response references for dynamic values. Test example calls against the final MCP surface.
- Fix binding errors consistently, preserving legacy fields/messages. Provide typed MCP output schemas for stable response envelopes, preserve compatible inputs and response data, and improve tool descriptions.
- Cover staging and all three artifact packet/replay tools; align landmark/placement, mask, generation, protected edit, image review; export and all three lifecycle tools. Staged API graph/prompt evidence does not imply it was submitted by comfy_generate. Give honest per-workflow availability and proof.

## Validation service

Use the same code and registrations as production. Add a separate opt-in operator-configured HTTPS validation service. Provide a callable on its bootstrap MCP endpoint to allocate a unique run, returning the run's MCP endpoint and exact first call. Bind every implicit-root tool to the selected run's immutable project/job roots. Use high-entropy run identifiers, no directory browsing or arbitrary paths, resource limits and a bounded run count, no deletion of previous evidence. Bind localhost; deployment may expose only the existing trusted LAN access path. Contain all writes under synthetic roots. Runtime acceptance must never run production writes.
   
Provide a callable fixture manifest plus a bounded regular-file inspector for validation root-relative files. Return stored file SHA-256, JSON manifests, decoded pixel evidence with mode and dimensions, and native MCP image content for PNG review artifacts. No symlinks, escapes or cross-run reads. Include independently computed expected pixels, source pins, graph and UTF-8 prompt job references, RGB and RGBA images, two references, opacity, two-member active release and old candidate/sidecar/unrelated document/review subdirectory, separate first release, carry-forward and prior derived overview. Add negative test fixtures or precise public request mutations. No fault injection in deployed tools.

## Ordered acceptance

1. Discover exact IDs, binding, guides and validation run. Read starting active manifest, member and previous candidate hashes.
2. Prepare the next revision, verify timestamped archive/sidecar and unchanged unrelated entries, then stage the actual returned seed along with references. Retry identical stage write and use returned job paths in a native source crop and inert staging packet.
3. Exercise landmark, direct 3×2 in 11×9 at [4,3,7,5], padded/resized placement, partial alpha and binary permission plus exclusions and inward opacity. Compare independent known pixels and decoded digests separately from file hashes.
4. Preview/apply, review and verify RGB replay and separate RGBA target alpha. Exercise a real solid_color donor through placement, protected edit, review and export. Poll the same submission key, verify live receipt, and trace generated, placed, edited and exported hashes. Exercise Qwen with ordered synthetic references if enabled and report its result separately.
5. Export the candidate under a fresh revision-qualified name with comparison and report, return native preview and independently reopen all outputs. Preserve seed/approved bytes. Review the very same exported candidate with one pinned carry-forward. Display overview, pause for actual owner approval tied to review digest/version/scope, and retain exact resume call. Exercise supersession and separate first publication, verify active and archived manifests/derivatives and idempotent retry. Never fabricate approval evidence or bypass production gates.
6. Cover a prop/wardrobe-style layout with a different member count/path layout. Test wrong binding/hash/missing/unsafe path, stale inputs/manifests/preview, known late conflict before first write, identical retry versus differing bytes, missing/duplicate/carry-forward mismatch, invalid approval/review pin, already prepared/same-minute/replay errors. Use automated harness for interruption, concurrency, clock boundaries; label public vs harness evidence. A negative case passing its expected blocker is PASS.
7. Only after disposable acceptance, use discovered production IDs to plan-only stage the exact three previously pinned Daisy inputs. Report drift. Leave existing production material untouched.

## Handback

Provide exact files, deployed build/inventory and fresh first call, validation connection/manifest/guides, per-step exact JSON and response-field handoffs, PASS/FAIL/BLOCKED/NOT RUN and evidence kind, representative receipts and an inline rendered preview example. Identify server-assigned IDs, prior-response values and caller-generated task IDs/UUIDs/member IDs and rules. Report deterministic pixels, generated-donor handoff, Qwen, lifecycle and Daisy plan separately. Preserve owner-gated artifacts and resume values when confirmation is pending.
