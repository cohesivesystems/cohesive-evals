"""Audit SDK usage and replays without publishing private commands, fixture values or transcripts."""
from collections import Counter
from pathlib import Path
import json
import re
import sys

import entry
from evidence399 import inspection
from replay_telemetry import run_replays
from summarize import measure, revised, summarize, trace_events, write_tables

COMMANDS = re.compile(r"\bcohesive\s+(find|learn|snippet|lookup-many|lookup|example|database|publication|performance)\b")


def sdk_action(item):
    """Estimate whole batches containing SDK requests, including mixed shell commands."""
    if item["type"] == "mcpToolCall":
        return "sdkBatch"
    if item["type"] == "commandExecution" and COMMANDS.search(item["command"].partition("<<")[0]):
        return "sdkBatch"
    return revised(item)


def duplicate_guidance(events):
    """Count repeated guidance characters in fully captured single-line CLI JSON, excluding MCP."""
    seen = set()
    repeated = 0
    for event in events:
        if event["method"] != "item/completed":
            continue
        item = event["params"]["item"]
        if item["type"] != "commandExecution" or "cohesive lookup" not in item["command"]:
            continue
        for line in (item.get("aggregatedOutput") or "").splitlines():
            if not line.startswith('{"items"'):
                continue
            try:
                guide = json.loads(line).get("guidance")
            except json.JSONDecodeError:
                continue  # Captured output may truncate the last response.
            if guide:
                if guide in seen:
                    repeated += len(guide)
                seen.add(guide)
    return repeated


def usage(events):
    """Count literal CLI calls by name separately from MCP and database overview receipts."""
    counts = Counter()
    fixture = oversized = mcp_lookup = 0
    for event in events:
        if event["method"] != "item/completed":
            continue
        item = event["params"]["item"]
        if item["type"] == "commandExecution":
            cmd = item["command"].partition("<<")[0]
            counts.update(COMMANDS.findall(cmd))
            requests = re.findall(r"\bcohesive lookup ElasticPublicationFixture\b([^;|&\n]*)", cmd)
            fixture += len(requests)
            oversized += sum(int(value) > 10 for request in requests for value in re.findall(r"--limit (\d+)", request))
        elif item["type"] == "mcpToolCall" and item["tool"] == "lookup":
            mcp_lookup += 1
            args = item["arguments"]
            fixture += int(args.get("query", args.get("symbol")) == "ElasticPublicationFixture")
    counts.update(fixtureLookups=fixture, oversizedFixtureLimits=oversized, mcpLookup=mcp_lookup)
    return {name: counts[name] for name in ("fixtureLookups", "oversizedFixtureLimits", "mcpLookup", "find", "learn", "snippet", "lookup", "example", "publication", "performance")}


def report(root, output, *, campaign=entry, adoption=None):
    """Combine audited outcomes with separately reviewed probe indicators and sensitivity estimates."""
    grades, activities = summarize(root, campaign)
    probes = entry.read_json(output / "probe-review.json")
    if set(probes) != {str(row["slot"]) for row in grades} or not set(probes.values()) <= {"none", "probe", "probe-only"}:
        raise ValueError("Review the full archived author actions for every slot")
    for grade, item in zip(grades, campaign.schedule(), strict=True):
        folder = root / item["condition"]
        events = folder / "frozen" / item["id"] / "events.jsonl.gz"
        grade.update(inspection(trace_events(events)), **usage(trace_events(events)))
        if adoption:
            grade.update(adoption(folder, item, events))
        # Overlaps the historical activity attribution. Never add to primary usage.
        batch = measure(trace_events(events), sdk_action, policy=campaign.BUDGET)["sdkBatch"]
        grade["duplicateGuideChars"] = duplicate_guidance(trace_events(events))
        review = probes[str(grade["slot"])]
        # A zero exit from a standalone permission query verifies no publication behavior.
        grade["replay"] = grade["participant"]
        if review == "probe-only":
            grade["participant"] = "missing"
        grade.update(sdkBatches=batch["requests"], sdkBatchCharged=batch["uncached"] + batch["output"],
                     customProbe=review != "none")
    write_tables(output, grades, activities)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    if sys.argv[2] == "replay":
        run_replays(root, sys.argv[3:], entry)
    elif sys.argv[2] == "report":
        report(root, Path(sys.argv[3]))
    else:
        raise ValueError("Expected replay or report")
