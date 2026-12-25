"""Reconcile the saved source, private replay receipts and original stage 22 answer grades."""
import json
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
import read_layers
from replay_checks import verification
from scratch_lab import HERE, lab


def diagnostics(path):
    """Retain only diagnostic categories for failed verification commands, including failed edits."""
    failures = []
    for event in map(json.loads, path.read_text().splitlines()):
        if event["method"] != "item/completed":
            continue
        item = event["params"]["item"]
        if not verification(item) or item.get("exitCode") == 0:
            continue
        output = item.get("aggregatedOutput") or ""
        tags = []
        if "python3: not found" in output:
            tags.append("python3 unavailable")
        if "No sample table for UnitName" in output:
            tags.append("unregistered UnitName")
        failures.append(tags or ["other"])
    return failures


def lines(folder):
    """Count nonblank source lines across the entire archived check."""
    return sum(bool(line.strip()) for file in folder.rglob("*") if file.is_file()
               for line in file.read_text().splitlines())


def summary(rows):
    """Separate exact replay output from exact final answers and report observed effort."""
    result = {}
    for arm in ("Conventional", "Cohesive"):
        group = [row for row in rows if row["arm"] == arm]
        times = [row["replay"]["firstExactMs"] for row in group if row["replay"]["firstExactMs"] is not None]
        result[arm] = dict(
            exactOutput=sum(row["replay"]["outcome"] == "exact" for row in group),
            exactAnswer=sum(row["answer"] == read_layers.oracle() for row in group),
            charged=sum(row["charged"] for row in group),
            medianCharged=median(row["charged"] for row in group),
            medianLines=median(row["lines"] for row in group),
            timed=len(times), medianMs=median(times) if times else None,
            commands=sum(row["replay"]["commandCount"] for row in group),
            nonzero=sum(row["replay"]["nonzero"] for row in group))
    return result


def collect(root):
    """Reconcile usage against private traces and fail on any mismatched source or slot."""
    manifest = read_json(HERE / "manifest.json")
    with TemporaryDirectory() as folder, patch.object(read_layers, "HERE", Path(folder)):
        old = read_json(lab.BASE / "reading.json")
        dump(Path(folder) / "reading.json", dict(old, records=manifest["records"]))
        read_layers.collect(root)
        data = read_json(Path(folder) / "reviews.json")
    data["manifest"] = sha(HERE / "manifest.json")
    for row, slot in zip(data["runs"], manifest["records"], strict=True):
        name = slot["name"]
        replay = read_json(root / "replay" / name / "result.json")
        source = HERE / "checks" / name
        failures = diagnostics(root / "reviews" / name / "events.jsonl")
        if (row["name"] != name or replay["name"] != name or replay["files"] != lab.files(source)
                or len(failures) != replay["nonzero"]):
            raise ValueError(name)
        row.update(block=slot["block"], replay=replay, failures=failures, lines=lines(source))
    dump(HERE / "reviews.json", data)
    dump(HERE / "summary.json", summary(data["runs"]))


if __name__ == "__main__":
    collect(Path(sys.argv[1]))
