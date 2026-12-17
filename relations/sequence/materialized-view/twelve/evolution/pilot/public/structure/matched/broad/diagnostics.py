"""Count offline check commands in the archived runs without exporting command text."""
import argparse
import json
from pathlib import Path

from cohesive_evals.evidence import dump, read_json, sha
from collect import counters


def diagnostic(folder, row):
    """Reconcile a sealed session and summarize command exit codes and duplicate registrations."""
    usage = counters(folder, read_json(folder / "session.json"))
    if (sha(folder / "submission.cs") != row["source"]
            or any(usage[k] != row[k] for k in ("commands", "charged", "output", "uncached"))):
        raise ValueError(f"Changed session {folder.name}")
    exits = []
    duplicate = False
    for event in map(json.loads, (folder / "events.jsonl").read_text().splitlines()):
        if event["method"] != "item/completed":
            continue
        item = event["params"]["item"]
        if item["type"] != "commandExecution":
            continue
        duplicate |= "same key has already been added" in (item.get("aggregatedOutput") or "")
        if "dotnet run" in item["command"]:
            exits.append(item["exitCode"])
    return dict(name=folder.name, exits=exits, duplicate=duplicate)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("live", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--study", type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    results = args.study / "results" / "results.json"
    rows = read_json(results)["runs"]
    records = [diagnostic(args.live / row["name"], row) for row in rows]
    dump(args.output, dict(results=sha(results), runs=records))
