"""Replay submitted suites or reconcile first-page discovery with controller and grade evidence."""
from pathlib import Path
import re
import sys

import paired
from replay_telemetry import run_replays
from summarize import measure, revised, summarize, trace_events, write_tables


def inspection(events):
    """Count literal database CLI invocations (including help) and MCP calls, retaining no row values."""
    cli = mcp = help_count = 0
    overview = False
    for event in events:
        if event["method"] != "item/completed":
            continue
        action = event["params"]["item"]
        if action["type"] == "commandExecution":
            command = action["command"].partition("<<")[0]
            hits = re.findall(r"\bcohesive\s+database\b(\s+--help\b)?", command)
            if not hits:
                continue
            cli += len(hits)
            help_count += sum(bool(hit) for hit in hits)
            output = action.get("aggregatedOutput") or ""
        elif action["type"] == "mcpToolCall" and action["tool"] == "database":
            mcp += 1
            output = str(action.get("result"))
        else:
            continue
        overview |= bool(re.search(r"""["']fixture["']\s*:\s*["']picking["']""", output))
    return dict(cliDatabase=cli, cliHelp=help_count, mcpDatabase=mcp, overviewObserved=overview)


def probe_activity(action):
    """Track whole batches referencing the observed .inspect utility as an exploratory upper estimate."""
    if ".inspect" in action.get("command", "").partition("<<")[0]:
        return "probe"
    if re.search(r"\bcohesive\s+database\b", action.get("command", "").partition("<<")[0]):
        return "withDatabase"
    return revised(action)


def report(root, directory):
    """Attach discovery and C# source adoption indicators to fully reconciled public measurements."""
    grades, activities = summarize(root, paired)
    for grade, entry in zip(grades, paired.schedule(), strict=True):
        folder = root / paired.ARMS[entry["condition"]][0]
        events = folder / "frozen" / entry["id"] / "events.jsonl.gz"
        work = folder / "runs" / entry["id"] / "work"
        tests = [file.read_text() for file in (work / "tests").rglob("*.cs")
                 if not {"obj", "bin"}.intersection(file.parts)]
        grade.update(inspection(trace_events(events)))
        # This overlaps primary categories. Never add it to the controller total.
        batches = measure(trace_events(events), probe_activity, policy=paired.BUDGET)
        probe = batches["probe"]
        database = batches["withDatabase"]
        grade.update(databaseBatches=database["requests"],
                     databaseBatchCharged=database["uncached"] + database["output"])
        grade.update(probeBatches=probe["requests"], probeCharged=probe["uncached"] + probe["output"])
        grade["retryAssertion"] = any(re.search(r"\.AssertExportRetries\s*\(", text) for text in tests)
        if grade["overviewObserved"] and entry["condition"] == "inventory":
            raise ValueError("Unexpected overview in inventory control")
    write_tables(directory, grades, activities)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    if sys.argv[2] == "report":
        report(root, Path(sys.argv[3]))
    elif sys.argv[2] == "replay":
        run_replays(root, sys.argv[3:], paired)
    else:
        raise ValueError("Expected report or replay")
