"""Reconcile SDK feature calls and submitted source with #410 activity and usage evidence."""
from pathlib import Path
import re
import sys

import compare
from report import COMMANDS, report, run_replays, trace_events


def calls(events):
    """Count CLI and MCP batch attempts separately from template generation and successful lookups."""
    cli = mcp = generated = returned = 0
    for event in events:
        if event["method"] != "item/completed":
            continue
        action = event["params"]["item"]
        if action["type"] == "commandExecution":
            cmd = action["command"].partition("<<")[0]
            count = COMMANDS.findall(cmd).count("lookup-many")
            cli += count
            if count and '"symbols":' in (action.get("aggregatedOutput") or ""):
                returned += 1
            if re.search(r"\bdotnet\s+new\s+cohesive-publication-test\b", cmd) and "--help" not in cmd:
                generated += 1
        elif action["type"] == "mcpToolCall" and action["tool"] == "lookup_many":
            mcp += 1
            if action.get("status") == "completed" and "symbols" in str(action.get("result")):
                returned += 1
    return dict(compactCli=cli, compactMcp=mcp, compactResponses=returned, templateCommands=generated)


def adoption(folder, item, events):
    """Check for assertion calls in submitted tests. Identify generated projects separately."""
    tests = folder / "runs" / item["id"] / "work/tests"
    source = "\n".join(p.read_text() for p in tests.rglob("*.cs") if not {"obj", "bin"}.intersection(p.parts))
    return dict(calls(trace_events(events)), typedDelivery=bool(re.search(r"\.AssertDelivery\s*[<(]", source)),
                retryAssertion=".AssertExportRetries(" in source)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    if sys.argv[2] == "report":
        report(root, Path(sys.argv[3]), campaign=compare, adoption=adoption)
    elif sys.argv[2] == "replay":
        run_replays(root, sys.argv[3:], compare)
    else:
        raise ValueError("Expected report or replay")
