# Character MCP

Character MCP is a standalone Streamable HTTP server for AI-assisted character production. Daisy is the first project informing its design. The server currently supports MCP initialization and advertises zero tools.

## Run locally

With Python 3.11 or later:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python server.py
```

Add `http://127.0.0.1:8765/mcp` to an MCP client using Streamable HTTP. Use `--port` to change the listening port. The server binds to loopback and writes request and lifecycle logs to the terminal. See [SECURITY.md](SECURITY.md) for network access and reporting.

## Proposed work

These capabilities could support character masters, wardrobe, props, and cards. Each job would use the capabilities its edit requires.

| Capability | Proposed scope |
| --- | --- |
| Protected editing and verification | Preview a hand-picked mask, save and reopen the output, and verify zero changed pixels outside the editable region. Evaluate reuse of Daisy’s existing masking toolkit. |
| Reference alignment and resizing | Align to a fixed canvas with job-supplied landmarks and transformations. Preserve detail when resizing and validate alignment on synthetic fixtures. |
| Local ComfyUI generation | Check the queue, submit a local workflow, and retain its input references, settings, executed graph, and raw output. Generalize the front-view pilot runner. |
| Review images and evidence | Generate same-scale comparisons, detail crops, file hashes, and verification reports from job inputs. Keep visual approval with the reviewer. |

The reusable masking toolkit and front-view pilot scripts live in the Daisy project share. General-purpose alignment, workflow submission, and review-sheet interfaces remain proposals.

See the [project records index](docs/README.md) for handoffs and tool plans. See [issues](https://github.com/penica/character_mcp/issues) for work tracking, [contributing](CONTRIBUTING.md) for the Git and release workflow, and [the changelog](CHANGELOG.md) for user-facing changes.
