# Daisy Production Tooling Handoff

Source: maintainer-supplied local-agent handoff. Tracking: [issue #1](https://github.com/penica/character_mcp/issues/1). Proposed contracts: [First four tools](../first-four-tools.md).

The agent proposed four capabilities that can be used across character masters, wardrobe, props, and cards. Jobs use the capabilities they need. A background change needs protected editing and review. An emblem transfer also needs alignment. A generated garment fitting may need all four.

| Capability | Source material in the Daisy project | Evidence and carry-forward work |
| --- | --- | --- |
| Protected editing and verification | Shared masking toolkit in `09_Utilities/Masking/`, principally `mask_tool.py` and `mask_helpers.py` | Reusable toolkit reported in use. Reuse its hand-picked mask, overlay, and exact-pixel verification behavior. |
| Reference alignment and resizing | Front-head case study in `Head_Integration_v1.2/Front/`, including `head_composite.py`, `head_r02.py`, and `head_r03.py` | The handoff reports placement, antialiased resizing, and hair-edge refinement in the front-view pilot. Generalize the job inputs and transformation. |
| Local ComfyUI generation | Front-head case study, including `head_run.py`, `Local_Qwen/Executed_API_Graph.json`, and `head_qwen_donor.py` | The handoff reports a local generation run and preservation of the executed graph. Generalize submission and provenance. Donor alignment belongs with reference alignment. |
| Review images and evidence | `mask_helpers.py` and the front-head case study | Shared pixel-difference and edge views exist. The pilot has view-specific comparison logic. Generalize inputs, crop geometry, and evidence output. |

The cited files were located in the local Daisy workspace during planning. The pilot was not rerun. The general-purpose interfaces remain proposals.
