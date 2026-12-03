# open_validation_run

Call this tool on the validation bootstrap endpoint advertised by get_context. It takes no arguments and allocates an isolated synthetic run. Keep the assigned run ID and endpoint for reconnects. Each successful call allocates another run, so reuse the saved endpoint when continuing a workflow.

~~~json
{"tool":"open_validation_run","save":"validation_run","arguments":{}}
~~~

Read structuredContent.run_id, structuredContent.endpoint and structuredContent.first_call. JSON text is also available in content. Connect and initialize an MCP session at endpoint, then send first_call.name with first_call.arguments on that session. The first call is get_context({}), which gives you the run's assigned binding and tool inventory. Call get_fixture_manifest on the same session for starting pins and expected results.

An MCP tool error carries text with the failure reason. If storage has reached its run limit, ask the operator for new storage.
