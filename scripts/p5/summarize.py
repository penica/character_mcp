"""Summarize observable Codex events. Use the runbook to score semantic checks."""
import argparse
from collections import Counter
import json
from pathlib import Path


def summarize(path):
    counts = Counter()
    started = set()
    completed = set()
    calls = []
    first_call = {}
    thread_id = None
    for index, line in enumerate(path.read_text().splitlines(), 1):
        event = json.loads(line)
        if event["type"] == "thread.started":
            thread_id = event.get("thread_id")
        if event["type"] in {"error", "turn.failed"}:
            counts[event["type"]] += 1
        item = event.get("item", {})
        if event["type"] == "item.started" and item["type"] == "mcp_tool_call":
            started.add(item["id"])
        if event["type"] != "item.completed":
            continue
        counts[item["type"]] += 1
        if item["type"] != "mcp_tool_call":
            continue
        completed.add(item["id"])
        result = item.get("result") or {}
        structured = result.get("structured_content") or result.get("structuredContent") or {}
        state = (structured.get("status") or structured.get("state")) if isinstance(structured, dict) else None
        if item.get("error"):
            outcome = "client_error"
        elif (result.get("isError") or result.get("is_error")
              or (result and item.get("status") == "failed")):
            outcome = "mcp_error"
        elif item.get("status") == "failed":
            outcome = "failed"
        else:
            outcome = "response"
        counts[outcome] += 1
        images = sum(block["type"] == "image" for block in (result.get("content") or []))
        call = {"line": index, "server": item["server"], "tool": item["tool"],
                "outcome": outcome, "state": state, "images": images}
        if isinstance(item.get("arguments"), dict):
            arguments = json.dumps(item["arguments"], sort_keys=True)
            key = (item["server"], item["tool"], arguments)
            original_line = first_call.setdefault(key, index)
            if original_line != index:
                call["exact_repeat_of"] = original_line
        calls.append(call)
    return {"thread_id": thread_id, "counts": dict(counts),
            "uncompleted_mcp_calls": len(started - completed), "calls": calls}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("events", type=Path, nargs="+")
    args = parser.parse_args()
    print(json.dumps({str(path): summarize(path) for path in args.events}, indent=2))


if __name__ == "__main__":
    main()
