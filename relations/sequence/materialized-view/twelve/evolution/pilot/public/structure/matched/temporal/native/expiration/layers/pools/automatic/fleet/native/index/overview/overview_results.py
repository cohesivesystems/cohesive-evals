"""Measure overview discovery separately from the project comment and summarize matched effort."""
from collections import Counter
import json
from pathlib import Path
from statistics import median
import sys
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json
import fleet_results
import index_results
from overview_study import HERE


def visibility(path):
    """Distinguish file listings from returned content and identify the first entry source."""
    flags = dict(filename=False, overview=False, beforeEdit=False, firstEntry=None)
    edited = False
    for event in map(json.loads, path.read_text().splitlines()):
        if event["method"] != "item/completed":
            continue
        item = event["params"]["item"]
        if item["type"] == "fileChange":
            edited = True
        if item["type"] != "commandExecution":
            continue
        text = item.get("aggregatedOutput") or ""
        flags["filename"] |= "README.md" in text
        overview = "# Project overview" in text or "## " + index_results.HEADING in text
        comment = "<!-- " + index_results.HEADING in text
        flags["overview"] |= overview
        flags["beforeEdit"] |= overview and not edited
        if flags["firstEntry"] is None and index_results.ENTRY in text:
            flags["firstEntry"] = {(True, True): "both", (True, False): "overview",
                                   (False, True): "project", (False, False): "unknown"}[overview, comment]
    return flags


def adoption(root):
    """Extend existing indicator records without exporting raw commands or participant prompts."""
    with patch.object(index_results, "HERE", HERE):
        rows = index_results.adoption(root)
    for row in rows:
        for phase, turn in (("draft", "draft"), ("final", "verify")):
            path = root / "live" / row["name"] / turn / "events.jsonl"
            row[phase].update(visibility(path))
    return rows


def summarize():
    """Retain each matched group and separate successful allocations from all-session effort."""
    rows = read_json(HERE / "results/results.json")["runs"]
    metrics = read_json(HERE / "measurements.json")
    final = {m["name"]: m["allocatedBytes"] for m in metrics if m["phase"] == "final"}
    signals = {r["name"]: r for r in read_json(HERE / "adoption.json")}
    blocks = {}
    totals = {}
    for row in rows:
        key = (row["trial"], row["repeat"], row["condition"])
        block = blocks.setdefault(key, {})
        name = row["name"]
        used = signals[name]["final"]["apiInSource"] if name in signals else None
        if row["variant"] in block:
            raise ValueError(name)
        block[row["variant"]] = dict(**fleet_results.effort(row), allocatedBytes=final.get(name), used=used)
    variants = {r["variant"] for r in rows}
    if len(blocks) != 8 or any(set(block) != variants for block in blocks.values()):
        raise ValueError("Incomplete schedule")
    for variant in sorted(variants):
        runs = [r for r in rows if r["variant"] == variant]
        allocations = [final[r["name"]] for r in runs if r["name"] in final]
        totals[variant] = dict(
            outcomes={p: dict(Counter(r[p]["kind"] for r in runs)) for p in ("draft", "final")},
            revised=sum(r["draft"]["source"] != r["final"]["source"] for r in runs),
            medianTokens=median(r["charged"] for r in runs),
            medianAllocatedBytes=median(allocations) if allocations else None,
            effort={k: sum(block[variant][k] for block in blocks.values()) for k in fleet_results.effort(runs[0])})
    return dict(totals=totals, groups=[dict(trial=t, repeat=r, condition=c, **block)
                                      for (t, r, c), block in blocks.items()])


if __name__ == "__main__":
    root = Path(sys.argv[1])
    with patch.object(fleet_results, "HERE", HERE):
        dump(HERE / "measurements.json", fleet_results.collect(root))
    dump(HERE / "adoption.json", adoption(root))
    dump(HERE / "summary.json", summarize())
