# get_tool_guide

Send an exact call from `get_context` at `guide_calls[selector]`. The required `tool_name` accepts existing tool names and `acceptance` for the end-to-end guide. Use `character-protected-edit` for the canonical workflow.

```json
{"name":"get_tool_guide","arguments":{"tool_name":"character-protected-edit"}}
```

To read a reference linked from the workflow, prefix its relative link with `character-protected-edit/` and use the matching call from context.

```json
{"name":"get_tool_guide","arguments":{"tool_name":"character-protected-edit/references/protected-edit.md"}}
```

The workflow and references are served from a fixed catalog. Packaged Markdown is limited to 64 KiB per file.

Check `structuredContent.status`. When it is `available`, read `structuredContent.markdown` or the identical Markdown in the first text block. When it is `unavailable`, `structuredContent.markdown` is null and `structuredContent.message` and the text block explain how to look up guide calls. The call is read-only and can be repeated after a reconnect.
