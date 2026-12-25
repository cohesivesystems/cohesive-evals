"""Attribute usage to adjacent command groups in the two GPT starter studies."""
import argparse
import json
import re
from collections import Counter
from pathlib import Path

from cohesive_evals.evidence import dump, read_json, sha
from diagnostics import diagnostic


def classify(items, edited):
    """Identify command groups by observed actions, retaining combined activities."""
    commands = [item["command"] for item in items if item["type"] == "commandExecution"]
    text = "\n".join(commands)
    if not commands:
        return "edit" if any(i["type"] == "fileChange" for i in items) else "finish"
    docs = bool(re.search(r'\.xml|strings .*\.dll', text))
    preview = "dotnet run" in text or "Program.cs" in text
    if docs and preview:
        return "mixed"
    if docs:
        return "docs"
    if preview:
        return "preview"
    if "dotnet build" in text or any(i["type"] == "fileChange" for i in items):
        return "edit"
    if re.search(r'Search\.cs\b|SDK\.md|Contract\.cs', text):
        return "reread" if edited else "packet"
    return "other"


def trace(folder, row):
    """Reconcile archived usage and assign uncached input to the preceding group."""
    diagnostic(folder, row)
    if sha(folder / "initial.cs") != row["initial"]:
        raise ValueError(f"Starter mismatch in {folder.name}")
    warning = False
    before = 0
    first = True
    result = Counter()
    previous = "opening"
    edited = False
    items = []
    for line in (folder / "events.jsonl").read_text().splitlines():
        event = json.loads(line)
        if event["method"] == "item/completed":
            item = event["params"]["item"]
            items.append(item)
            warning |= "warning CS9113" in (item.get("aggregatedOutput") or "")
        if event["method"] != "thread/tokenUsage/updated":
            continue
        usage = event["params"]["tokenUsage"]["last"]
        current = classify(items, edited)
        # Commands precede the usage update for the response issuing them.
        # Their results can enter the next request, alongside framing and other context.
        uncached = usage["inputTokens"] - usage["cachedInputTokens"]
        result[previous] += uncached
        if previous == "docs" and not edited:
            before += uncached
        if first and uncached != row["openingUncached"]:
            raise ValueError(f"Opening mismatch in {folder.name}")
        first = False
        result["out_" + current] += usage["outputTokens"]
        edited |= any(i["type"] == "fileChange" for i in items)
        previous = current
        items = []
    output = sum(v for k, v in result.items() if k.startswith("out_"))
    if result.total() != row["charged"] or output != row["output"] or items:
        raise ValueError(f"Usage mismatch in {folder.name}")
    return dict(name=folder.name, warning=warning, docsBeforeEdit=before, tokens=dict(+result))


def measure(study, live):
    """Read the 16 target sessions and retain only counts with an archive fingerprint."""
    results = study / "results" / "results.json"
    rows = {row["name"]: row for row in read_json(results)["runs"]}
    mode = "cumulative" if study.name == "chains" else "matched"
    records = []
    for arm in ("Conventional", "Cohesive"):
        for stage in (10, 11):
            for trial in range(1, 5):
                name = f"gpt-{arm}-{mode}-{stage}-{trial}"
                records.append(trace(live / name, rows[name]))
    return dict(results=sha(results), runs=records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matched", type=Path)
    parser.add_argument("reviewed_live", type=Path)
    parser.add_argument("cumulative_live", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    dump(args.output, dict(broad=measure(args.matched / "broad", args.reviewed_live),
                           chains=measure(args.matched / "chains", args.cumulative_live)))
