"""Summarize command evidence from private event logs without copying command text."""
import argparse
import json
from pathlib import Path
import re

from cohesive_evals.evidence import dump, read_json, sha
from diagnostics import diagnostic


def activity(folder, row):
    """Record visible actions and outcomes, never inferring executed assertions from source mentions."""
    diagnostic(folder, row)
    if sha(folder / "initial.cs") != row["initial"]:
        raise ValueError(row["name"])
    runs = []
    docs = builds = 0
    mentions = set()
    for line in (folder / "events.jsonl").read_text().splitlines():
        event = json.loads(line)
        if event["method"] != "item/completed":
            continue
        item = event["params"]["item"]
        if item["type"] != "commandExecution":
            continue
        command = item["command"]
        output = item.get("aggregatedOutput") or ""
        docs += int(".xml" in command or "strings /feed/" in command)
        builds += int("dotnet build" in command)
        for marker in ("PreviewAsync", "AffectedRoots", ".Lookups", "LoadSearch.Open", "CopyLocalLockFileAssemblies"):
            if marker in command:
                mentions.add(marker)
        runner = bool(re.search(r"(?:\b(?:ba)?sh\s+(?:\./)?|\./)preview\.sh\b", command))
        if runner or "dotnet run" in command:
            missing = any("error CS" in s and ("Npgsql" in s or "MongoDB" in s) for s in output.splitlines())
            runs.append(dict(runner=runner, exit=item["exitCode"], missingDriver=missing))
    return dict(name=row["name"], docs=docs, builds=builds, mentions=sorted(mentions), attempts=runs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("live", type=Path)
    parser.add_argument("results", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rows = read_json(args.results)["runs"]
    dump(args.output, dict(results=sha(args.results),
                           runs=[activity(args.live / r["name"], r) for r in rows]))
