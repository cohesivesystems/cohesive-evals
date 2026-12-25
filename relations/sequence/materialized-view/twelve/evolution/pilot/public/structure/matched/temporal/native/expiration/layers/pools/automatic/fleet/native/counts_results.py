"""Reuse fleet measurements and record only observable SDK discovery and source markers."""
import json
from pathlib import Path
import sys
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
from counts_study import HERE
import fleet_results


def exposure(path):
    """Detect guide mentions and returned text without retaining commands or raw outputs."""
    guide = mentioned = shown = search = contract = False
    for event in map(json.loads, path.read_text().splitlines()):
        if event["method"] != "item/completed":
            continue
        item = event["params"]["item"]
        if item["type"] != "commandExecution":
            continue
        text = item.get("aggregatedOutput") or ""
        search |= "Search.cs" in item["command"]
        contract |= "Contract.cs" in item["command"]
        mentioned |= "SDK.md" in item["command"]
        guide |= "Incremental grouped counts over published rows" in text
        shown |= "IncrementalGroups" in text
    return dict(guideInCommand=mentioned, sectionInOutput=guide, apiInOutput=shown,
                searchInCommand=search, contractInCommand=contract)


def adoption(root):
    """Return per-checkpoint source evidence and retrieval indicators for the SDK arm."""
    rows = []
    for row in read_json(HERE / "results/results.json")["runs"]:
        if row["arm"] != "Cohesive":
            continue
        name = row["name"]
        record = dict(name=name)
        for phase, turn in (("draft", "draft"), ("final", "verify")):
            events = root / "live" / name / turn / "events.jsonl"
            source = HERE / "results" / f"{name}-{phase}.cs"
            if sha(source) != row[phase]["source"] or (phase == "draft" and sha(events) != row["seal"]["events"]):
                raise ValueError(name)
            record[phase] = dict(apiInSource="IncrementalGroups" in source.read_text(), **exposure(events))
        rows.append(record)
    return rows


if __name__ == "__main__":
    root = Path(sys.argv[1])
    with patch.object(fleet_results, "HERE", HERE):
        dump(HERE / "measurements.json", fleet_results.collect(root))
        dump(HERE / "summary.json", fleet_results.summarize())
    dump(HERE / "adoption.json", adoption(root))
