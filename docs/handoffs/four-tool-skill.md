# Four-Tool Skill Handoff and Implementation Plan

Source: maintainer-supplied agent handoff for a unified Character MCP image workflow. [Tracking issue](https://github.com/penica/character_mcp/issues/10) · [Tool contracts](../first-four-tools.md).

The handoff proposed a short workflow selector and procedures for protected editing, alignment, ComfyUI generation, and visual evidence. It uses root-relative paths, reuses output paths across calls, and leaves artistic approval with the owner. The implementation uses one existing skill in the cross-agent bundle.

## Reviewed decisions

- Keep the `character-protected-edit` skill name and folder. Broaden the frontmatter description, include a routing table, and link to one reference per tool. Preserve shared path, authorization, output, timeout, and auth guidance in the entry point.
- Protected edit requires exact-preview approval and an unchanged request. A successful response already contains outside-mask verification. Review evidence is optional unless requested. Review counts with a mask must use the effective editable area after exclusions. If that mask is unavailable, use visual comparison and retain the original tool's containment result.
- Alignment returns RGBA. A donor must match the base size, mode, and ICC profile. Where donor preparation is needed, request a compatible donor or use a separately authorized preparation workflow. Do not imply that these four tools can prepare that donor automatically.
- The bundled ComfyUI workflow is `solid_color`. Preserve the exact submission key and settings for retries, distinguish busy and ambiguous outcomes, describe terminal failure, and use status polling without generation settings.
- Review preview and evidence remain distinct from visual approval. Reuse root-relative artifact paths, name relevant hashes, and report technical verification and visual findings separately.

## Acceptance

Validate portable YAML and local reference links, confirm every argument and result against the checked-in Python contracts, and verify one canonical skill remains discoverable under its existing name. Run the existing suite and Ruff. Verify representative routing for compare-only, exact-color editing, donor transfer, and solid-color generation. Keep code, manifests, endpoint, and deployment out of scope.
