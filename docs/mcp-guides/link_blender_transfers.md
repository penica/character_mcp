# Link verified Blender views

Call `link_blender_transfers` after individual transfers are committed through
`import_blender_transfer`. Supply the exact bound project and job, a fresh
group UUID, ordered expected view IDs and the ordered committed transfer
identities. The tool reopens the receipts and writes one job-relative parent
manifest. Set `allow_partial` only if a partial group is intended. An
unchanged retry verifies the same parent bytes. Use a new group ID for a
different selection.

[Exact workflow and examples](../handoffs/blender-character-exchange.md#independent-coordinator-procedure)
