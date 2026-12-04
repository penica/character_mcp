"""Generate a reviewable Blender runtime overlay without modifying its input."""

import argparse
from hashlib import sha256
from pathlib import Path

HOOK = "    render_tool.register(mcp)\n"
ADDITION = """
    if exchange_config := os.environ.get("BLENDER_MCP_EXCHANGE_CONFIG"):
        from adapter import Config, register as register_exchange

        register_exchange(mcp, Config.load(exchange_config))
"""


def build_runtime(raw, expected_sha256):
    if sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("The live Blender runtime no longer matches its reviewed source pin.")
    text = raw.decode("utf-8")
    if text.count(HOOK) != 1 or "BLENDER_MCP_EXCHANGE_CONFIG" in text:
        raise ValueError("Review the existing runtime registration and adapt the overlay to its exact hook.")
    updated = text.replace(HOOK, HOOK + ADDITION, 1)
    compile(updated, "<blender-exchange-runtime>", "exec")
    return updated


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", type=Path)
    parser.add_argument("expected_sha256")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    updated = build_runtime(args.runtime.read_bytes(), args.expected_sha256)
    with args.output.open("x", encoding="utf-8") as output:
        output.write(updated)


if __name__ == "__main__":
    main()
