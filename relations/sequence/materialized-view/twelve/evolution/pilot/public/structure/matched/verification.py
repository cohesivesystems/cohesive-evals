"""Measure stage 12 documentation and verification windows from private GPT events."""
import argparse
import json
from pathlib import Path

from budget import token_update
from cohesive_evals.evidence import dump, read_json, sha
from collect import counters


def split(folder, row):
    """Assign usage deltas around the first successful edited build and reconcile the sealed totals."""
    totals = counters(folder, read_json(folder / "session.json"))
    if sha(folder / "submission.cs") != row["source"] or any(
        totals[k] != row[k] for k in ("uncached", "output", "commands", "charged")
    ):
        raise ValueError(f"Changed session {folder.name}")
    edited = built = awaiting_build = False
    docs = pending = False
    charged = xml = searches = attempts = 0
    build = first_run = None
    outcomes = []
    for event in map(json.loads, (folder / "events.jsonl").read_text().splitlines()):
        usage = token_update(event)
        if usage:
            total = usage[0]
            current = total["inputTokens"] - total["cachedInputTokens"] + total["outputTokens"]
            # A command appears before its own usage update. Its output reaches the next request.
            if docs:
                xml += current - charged
            docs, pending = pending, False
            if awaiting_build:
                build = current
                built = True
                awaiting_build = False
            if attempts == 1 and first_run is None:
                first_run = current
            charged = current
        if event["method"] != "item/completed":
            continue
        item = event["params"]["item"]
        if item["type"] == "fileChange":
            edited = True
        if item["type"] != "commandExecution":
            continue
        command = item["command"]
        output = item.get("aggregatedOutput") or ""
        if "sed -i" in command and "Search.cs" in command:
            edited = True
        if edited and not built and "dotnet build" in command and "Build succeeded" in output:
            awaiting_build = True
        if not built and "/feed/lib/" in command and ".xml" in command:
            searches += 1
            pending = True
        if "dotnet run" in command:
            if not built:
                raise ValueError("Preview before build")
            attempts += 1
            if item["exitCode"] == 0:
                outcomes.append("ok")
            elif "same key has already been added" in output:
                outcomes.append("duplicate-table")
            elif "Enlist=false" in output:
                outcomes.append("lease")
            elif "CS1061" in output and "RootId" in output:
                outcomes.append("root")
            elif "CS1061" in output and "Owner" in output:
                outcomes.append("owner")
            elif "CS0019" in output:
                outcomes.append("count")
            else:
                outcomes.append("other")
    # One author edited with sed in the build command, outside the file-change event stream.
    if row["throughBuild"] is not None and build != row["throughBuild"]:
        raise ValueError(f"Edited build differs from archive for {folder.name}")
    if build is None or charged != row["charged"]:
        raise ValueError(f"Unreconciled usage {folder.name}")
    return dict(name=folder.name, throughBuild=build, afterBuild=charged-build,
                xmlCommands=searches, followingXml=xml, previewOutcomes=outcomes,
                afterFirstRun=charged-first_run if first_run is not None else None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("live", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--study", type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    results = args.study / "results" / "results.json"
    runs = [split(args.live / r["name"], r) for r in read_json(results)["runs"] if "-12-" in r["name"]]
    if len(runs) != 8:
        raise ValueError("Expected all four stage 12 pairs")
    dump(args.output, dict(results=sha(results), runs=runs))
