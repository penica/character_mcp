# get_tool_guide

On the current Character MCP connection, send the exact call from `get_context` at `guides[tool_name].call`. The required `tool_name` is an exact tool name or `acceptance` for the end-to-end guide.

```json
{"name":"get_tool_guide","arguments":{"tool_name":"get_context"}}
```

Check `structuredContent.status`. When it is `available`, read `structuredContent.markdown` or the identical Markdown in the first text block. When it is `unavailable`, `structuredContent.markdown` is null and `structuredContent.message` and the text block explain how to look up guide calls. The call is read-only and can be repeated after a reconnect.
