"""Split GPT stage 10 charges using private session directories. Emit only numeric diagnostics."""
import argparse
import json
from pathlib import Path

from budget import token_update
from collect import counters
from cohesive_evals.evidence import read_json, sha


def phases(folder, row):
    """Verify the archived session and locate the first usage update after an edited build."""
    totals = counters(folder, read_json(folder / "session.json"))
    if sha(folder / "submission.cs") != row["source"] or any(
        totals[key] != row[key] for key in ("commands", "uncached", "output", "charged")
    ):
        raise ValueError(f"Session mismatch for {row['name']}")

    edited = False
    built = False
    boundary = None
    after = scratch = reflection = 0
    with (folder / "events.jsonl").open() as events:
        for line in events:
            event = json.loads(line)
            usage = token_update(event)
            if built and boundary is None and usage:
                total = usage[0]
                boundary = total["inputTokens"] - total["cachedInputTokens"] + total["outputTokens"]
            if event["method"] != "item/completed":
                continue
            item = event["params"]["item"]
            if item["type"] == "fileChange":
                edited = True
            if item["type"] != "commandExecution":
                continue
            command = item["command"]
            if not built:
                # A chained tool availability check can fail after a successful application build.
                output = item.get("aggregatedOutput") or ""
                built = edited and "dotnet build" in command and "Build succeeded" in output
                continue
            after += 1
            if "/tmp/" in command and ("dotnet run" in command or "Program.cs" in command):
                scratch += 1
            if any(marker in command for marker in ("GetType(", "GetField", "GetMethod", "BindingFlags", "Reflection")):
                reflection += 1
    if boundary is None or not 0 < boundary <= row["charged"]:
        raise ValueError(f"Missing or invalid build boundary for {row['name']}")
    return dict(throughBuild=boundary, afterBuild=row["charged"] - boundary,
                laterCommands=after, scratchMarkers=scratch, reflectionMarkers=reflection)


def main():
    """Read one sealed cohort and print its four verified GPT splits as JSON."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cohort", choices=("inline", "names"))
    parser.add_argument("live", type=Path)
    args = parser.parse_args()
    results = read_json(Path(__file__).parent / args.cohort / "results/results.json")
    print(json.dumps({r["name"]: phases(args.live / r["name"], r) for r in results["runs"]
                      if r["name"].startswith("gpt-") and r["name"].endswith("-10")}, indent=2))


if __name__ == "__main__":
    main()
