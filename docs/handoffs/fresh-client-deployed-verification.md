# Fresh-client deployment verification

The Character MCP build `17161a4ed0defb1f3479192539fdd720df7f9c6c` was verified through native Streamable HTTP. Production uses the existing LAN endpoint. An independent validation service runs the same build with synthetic project and job roots. Discover its bootstrap endpoint and allocation call from production `get_context({})`. Connect to the returned run endpoint and call `get_context({})` again. Retrieve `get_tool_guide({"tool_name":"acceptance"})` for the ordered calls.

| Acceptance | Verdict at the owner gate | Evidence |
| --- | --- | --- |
| Context, guides, schemas and initial binding errors | PASS | Deployed HTTPS advertised 15 tools and 15 typed output schemas. All 13 existing tool guides were retrieved by name. Both staging and preparation returned structured `binding_mismatch` with the callable recovery hint. |
| Fresh fixture and independent readback | PASS | A second HTTPS run retained its original candidate hash and refused the first run's generated artifact path. Restart persistence also passed in the integration harness. |
| Initial release readback, revision preparation and staged seed | PASS | Deployed HTTPS reopened the active manifest and member hashes, archived the old candidate and sidecars, verified both seeds and untouched evidence, and reproduced the same revision and staging receipts on retry. |
| Source and generation input packets | PASS | Deployed HTTPS consumed the staged job paths, reopened a native crop, and verified the inert graph, ordered image slots and prompt. The inert packet is separate from evidence of actual ComfyUI submission. |
| Alignment, mask and RGB replay | PASS | Deployed HTTPS verified exact six-pixel RGBA placement, landmarks, padded geometry with transparent outside samples, native mask preview and the supported masked RGB replay. An incorrect expected change count produced the expected blocker. |
| Deterministic protected pixel edit and RGBA alpha | PASS | After owner confirmation, deployed HTTPS applied the exact preview. Independent PNG readback verified one changed RGB pixel, zero changes outside permission or inside the exclusion, the expected half-opacity color, and identical alpha bytes. |
| Generated-donor handoff | PASS | Reconciled the actual solid-color receipt and live graph. Placed, applied after confirmation, independently read back, reviewed and exported the PNG. The reopened export matched the edited candidate hash. |
| Qwen reference generation | PASS | Deployed HTTPS ran the synthetic target with primary and secondary references in order. Raw SHA-256 `1401cfe8af2b91b3279f30b264f7c6c3e9f8b19edab9a3473047486e8177723d`. Live graph matched the recorded receipt. |
| Export and owner review packet preparation | PASS | Export retry returned the same receipt. Independent reads verified all destinations and the unchanged seed and approved files. Sealed and reopened the mixed supersession and separate first-publication review manifests. |
| Validation publication | BLOCKED | Both sealed packets await an owner decision. Automated first-publication, supersession and retry fixtures passed. |
| Alternate asset layout | PASS | Deployed HTTPS prepared and verified three seeds in the synthetic prop set's distinct working directory. |
| Public negative cases | PASS | Wrong binding, wrong hash, missing/unsafe path, stale preview inputs, wrong RGB replay count, existing seed, missing and duplicate review members, and missing publication approval all produced the expected blocker or legacy MCP text error. |
| Developer-only fault cases | PASS | 142 tests and Ruff passed. The suite includes minute rollover, archive collision, interrupted preparation/publication, stale plans, competing writes and interrupted or late-conflicting export. |
| Production Daisy plan-only staging | NOT RUN | The handover requires this after the disposable lifecycle passes. The deployed production smoke used discovery and guide calls only. |

The LAN access policy remains the network boundary for the production and bootstrap endpoints. An individual validation run has a distinct capability URL. A client must open that URL as a separate Streamable HTTP connection. Keep the run URL and exact review receipts private.
