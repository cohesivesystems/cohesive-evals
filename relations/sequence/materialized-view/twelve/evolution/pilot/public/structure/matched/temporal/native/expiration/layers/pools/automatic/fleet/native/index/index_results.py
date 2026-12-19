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
    # A targeted search may start below the heading. Keep this supplementary
    # measure separate from the pre-existing section and entry indicators.
    flags.update(guideExampleInOutput=False, xmlApiInOutput=False, entryBeforeExample=False)
    # Supplementary chronology from recorded file changes, independent of the source check.
    flags.update(entryBeforeEdit=False, exampleBeforeEdit=False, xmlBeforeEdit=False)
    edited = False
    for event in map(json.loads, path.read_text().splitlines()):
        if event["method"] != "item/completed":
            continue
        item = event["params"]["item"]
        if item["type"] == "fileChange" and not edited:
            edited = True
            flags.update(entryBeforeEdit=flags["entryInOutput"], exampleBeforeEdit=flags["guideExampleInOutput"],
                         xmlBeforeEdit=flags["xmlApiInOutput"])
        if item["type"] != "commandExecution":
            continue
        text = item.get("aggregatedOutput") or ""
        example = "stock.CountDistinct" in text and "stock.CountWhere" in text
        if example and not flags["guideExampleInOutput"]:
            flags["entryBeforeExample"] = flags["entryInOutput"]
        flags["guideExampleInOutput"] |= example
        flags["xmlApiInOutput"] |= 'member name="T:Cohesive.Relations.Execution.IncrementalGroups' in text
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
