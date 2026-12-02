# Character MCP

Character MCP is a standalone Streamable HTTP server for AI-assisted character production. Daisy is the first project informing its design. The default configuration advertises zero tools.

## Run locally

With Python 3.11 or later:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python server.py
```

Add `http://127.0.0.1:8765/mcp` to an MCP client using Streamable HTTP. Use `--port` to change the listening port. The server binds to loopback and writes request and lifecycle logs to the terminal. See [SECURITY.md](SECURITY.md) for network access and reporting.

## Tools

Start with `--edit-root /path/to/job-root` to enable the image tools. Use a dedicated directory containing the inputs intended for this server. Paths are relative to that directory.

| Tool | What to provide | What it returns |
| --- | --- | --- |
| `protected_edit` | Base, mask, optional exclusions, and an aligned donor or solid color. Show the preview to the owner, then pass the review ID and `confirmed=true` with the same inputs. | Preview overlay or verified PNG path, hashes, and protected-pixel count. |
| `align_reference` | Source, target canvas dimensions, and corresponding landmarks. | Aligned transparent PNG path, transform, landmark residuals, and hashes. |
| `review_images` | Base and result, with optional crop boxes and mask. | Comparison preview, comparison and crop paths, and JSON evidence. |
| `comfy_generate` | A submission UUID and optional solid color and canvas dimensions. | A job record and status, with the executed graph and raw output hash when the job completes. |

Add `--comfy-url http://127.0.0.1:8188` to enable generation on a local ComfyUI instance. The bundled workflow generates a solid-color PNG. Poll status with the same UUID. Keep job artifacts until the operator removes them.

## Production tool plans

The initial tools support jobs across character masters, wardrobe, props, and cards. The plan records their supported inputs, acceptance checks, and follow-up scope.

| Capability | Proposed scope |
| --- | --- |
| Protected editing and verification | Preview a hand-picked mask, save and reopen the output, and verify zero changed pixels outside the editable region. Evaluate reuse of Daisy’s existing masking toolkit. |
| Reference alignment and resizing | Align to a fixed canvas with job-supplied landmarks and transformations. Preserve detail when resizing and validate alignment on synthetic fixtures. |
| Local ComfyUI generation | Check the queue, submit a local workflow, and retain its input references, settings, executed graph, and raw output. Generalize the front-view pilot runner. |
| Review images and evidence | Generate same-scale comparisons, detail crops, file hashes, and verification reports from job inputs. Keep visual approval with the reviewer. |

The reusable masking toolkit and front-view pilot scripts live in the Daisy project share. General-purpose alignment, workflow submission, and review-sheet interfaces remain proposals.

See the [project records index](docs/README.md) for handoffs and tool plans. See [issues](https://github.com/penica/character_mcp/issues) for work tracking, [contributing](CONTRIBUTING.md) for the Git and release workflow, and [the changelog](CHANGELOG.md) for user-facing changes.
