"""Reconcile archived publication controller usage by adjacent activity without exposing transcripts."""
from collections import Counter, defaultdict
import csv
from pathlib import Path
import re
import sys

from cohesive_evals.evidence import sha, trace_events
from cohesive_evals.harness.activity import category
from cohesive_evals.harness.budget import CALIBRATION, Meter, token_update

HERE = Path(__file__).resolve().parent


def kind(item):
    """Classify one completed action, keeping SDK probes separate from application commands."""
    if item["type"] == "mcpToolCall":
        if item.get("tool") in {"publication", "performance"}:
            return item["tool"]
        return "inspection" if item.get("tool") == "database" else "discovery"
    if item["type"] == "fileChange":
        return "edit"
    if item["type"] != "commandExecution":
        return None
    cmd = item.get("command", "").partition("<<")[0].lower()
    if re.search(r"\bcohesive\s+performance\b", cmd):
        return "mixed" if re.search(r"\bcohesive\s+(database|publication)\b", cmd) else "performance"
    if re.search(r"\bcohesive\s+publication\b", cmd):
        return "mixed" if re.search(r"\bcohesive\s+database\b", cmd) else "publication"
    if re.search(r"\bcohesive\s+database\b", cmd):
        return "inspection"
    if "/tmp/warehouse-probe" in cmd:
        return "database"
    if re.search(r"/tmp/[^ ]*reflect|/sdk-cli/|nuget_packages|\bcohesive (snippet|find|learn|lookup)", cmd):
        return "discovery"
    label = category(cmd)
    if label in {"catalog", "sdk", "example"}:
        return "discovery"
    if label in {"build", "run"}:
        return "verify"
    return label


def measure(events, classify=kind, *, policy=CALIBRATION):
    """Assign input to the preceding action and output to the current action. Retain mixed batches."""
    meter = Meter(policy, require_last=True)
    previous = "opening"
    actions = set()
    totals = defaultdict(Counter)
    for event in events:
        if event["method"] == "item/completed":
            activity = classify(event["params"]["item"])
            if activity:
                actions.add(activity)
        update = token_update(event)
        if not update:
            continue
        prior = meter.updates
        meter.update(*update)
        if meter.updates == prior:
            continue
        current = next(iter(actions), "unassigned") if len(actions) <= 1 else "mixed"
        delta = meter.delta
        totals[previous].update(uncached=delta["inputTokens"] - delta["cachedInputTokens"],
                                cached=delta["cachedInputTokens"])
        totals[current].update(output=delta["outputTokens"], requests=1)
        actions.clear()
        previous = current
    return totals


def report(root, campaign, classify=kind):
    """Verify the patch and both token totals against each published trial before yielding public rows."""
    with (HERE.parent / campaign / "results.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    if sorted(row["trial"] for row in rows) != list("12345"):
        raise ValueError("Expected five unique trial ids")
    for row in rows:
        trial = row["trial"]
        folder = root / "frozen" / f"gpt-6.2-sol-publication-telemetry-{trial}-cohesive-mcp"
        groups = measure(trace_events(folder / "events.jsonl.gz"), classify)
        total = sum(groups.values(), Counter())
        charged = total["uncached"] + total["output"]
        if (sha(folder / "submission.patch") != row["patch"] or charged != int(row["charged"])
                or charged + total["cached"] != int(row["gross"])):
            raise ValueError(f"Evidence mismatch in {campaign} trial {trial}")
        for activity, counts in sorted(groups.items()):
            yield [campaign, trial, activity, counts["requests"], counts["uncached"], counts["output"],
                   counts["cached"], counts["uncached"] + counts["output"]]


if __name__ == "__main__":
    roots = list(map(Path, sys.argv[1:]))
    if len(roots) not in (2, 3):
        raise ValueError("Expected #1060 and #375, optionally followed by #384")
    before, after = roots[:2]
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["campaign", "trial", "activity", "requests", "uncached", "output", "cached", "charged"])
    writer.writerows(report(before, "publication-observation-1060"))
    writer.writerows(report(after, "publication-context-375"))
    if len(roots) == 3:
        writer.writerows(report(roots[2], "publication-inspection-384"))
