"""Add index retrieval indicators to the existing stage 24 source and guide checks."""
import json
from pathlib import Path
import sys
from unittest.mock import patch

from cohesive_evals.evidence import dump
import counts_results
import fleet_results
from index_study import HERE, HEADING

ENTRY = next(line for line in (HERE / "index.md").read_text().splitlines() if "IncrementalGroups" in line)


def index_exposure(path):
    """Count heading and complete entry separately from arbitrary mentions of the API."""
    flags = dict(indexInOutput=False, entryInOutput=False, projectInOutput=False)
    for event in map(json.loads, path.read_text().splitlines()):
        if event["method"] != "item/completed":
            continue
        item = event["params"]["item"]
        if item["type"] != "commandExecution":
            continue
        text = item.get("aggregatedOutput") or ""
        flags["indexInOutput"] |= HEADING in text
        flags["entryInOutput"] |= ENTRY in text
        flags["projectInOutput"] |= '<Project Sdk="Microsoft.NET.Sdk">' in text
    return flags


def adoption(root):
    """Attach per-turn observations without archiving commands or transcripts."""
    with patch.object(counts_results, "HERE", HERE):
        rows = counts_results.adoption(root)
    for row in rows:
        folder = root / "live" / row["name"]
        for phase, turn in (("draft", "draft"), ("final", "verify")):
            row[phase].update(index_exposure(folder / turn / "events.jsonl"))
    return rows


if __name__ == "__main__":
    root = Path(sys.argv[1])
    with patch.object(fleet_results, "HERE", HERE):
        dump(HERE / "measurements.json", fleet_results.collect(root))
        dump(HERE / "summary.json", fleet_results.summarize())
    dump(HERE / "adoption.json", adoption(root))
