"""Compare the two inspection arms using both the prespecified rules and a manual probe-name sensitivity check."""
from collections import Counter
import csv
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "publication-execution-382"))
from activities import kind, report
from cohesive_evals.evidence import trace_events


def revised(item):
    """Recognize database utilities missed by the original path rule. Preserve ambiguous tool combinations."""
    if item["type"] != "commandExecution":
        return kind(item)
    cmd = item.get("command", "").partition("<<")[0].lower()
    probe = re.search(r"/tmp/warehouse-(?:probe|db|inspect|sql|query)\b", cmd)
    if not probe:
        return kind(item)
    if kind(item) == "inspection":
        return "mixed"
    return "database"


def adoption(root, trial):
    """Count completed database requests and shell batches without exposing commands or fixture values."""
    folder = root / "frozen" / f"gpt-6.2-sol-publication-telemetry-{trial}-cohesive-mcp"
    calls = Counter()
    for event in trace_events(folder / "events.jsonl.gz"):
        if event["method"] != "item/completed":
            continue
        item = event["params"]["item"]
        if item["type"] == "mcpToolCall" and item.get("tool") == "database":
            calls["mcp" if item["status"] == "completed" else "failed"] += 1
            if "fixture" in item["arguments"]:
                calls["fixture"] += 1
        elif item["type"] == "commandExecution":
            cmd = item["command"].partition("<<")[0]
            if kind(item) == "inspection":
                calls["cli"] += 1
                if "--fixture" in cmd:
                    calls["fixture"] += 1
            if revised(item) == "database":
                calls["probe"] += 1
    return [calls[key] for key in ("mcp", "failed", "cli", "fixture", "probe")]


def compare(before, after, destination):
    """Write aggregate-only evidence and retain the original accounting for reproducibility."""
    arms = [(before, "publication-context-375"), (after, HERE.name)]
    for name, classifier in (("original", kind), ("revised", revised)):
        with (destination / f"{name}.csv").open("w") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(["campaign", "trial", "activity", "requests", "uncached", "output", "cached", "charged"])
            for root, arm in arms:
                writer.writerows(report(root, arm, classifier))
    with (destination / "adoption.csv").open("w") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["campaign", "trial", "mcpSuccess", "mcpFailed", "cliBatches", "fixtureMentions", "probeBatches"])
        for root, arm in arms:
            for trial in range(1, 6):
                writer.writerow([arm, trial, *adoption(root, trial)])


if __name__ == "__main__":
    compare(*map(Path, sys.argv[1:]))
