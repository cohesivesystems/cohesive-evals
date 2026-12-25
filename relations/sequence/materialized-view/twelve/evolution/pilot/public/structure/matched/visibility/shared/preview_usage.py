"""Record observable Shared() use in verification tools without exporting commands or transcripts."""
import argparse
import json
from pathlib import Path
import re

from cohesive_evals.evidence import dump, read_json, sha
from evidence import build_activity


def visible(folder):
    """Count factory examples returned by tools separately from code written by authors."""
    for event in map(json.loads,(folder/"events.jsonl").read_text().splitlines()):
        if event["method"] == "item/completed":
            output = event["params"]["item"].get("aggregatedOutput") or ""
            if "RootedSamples.Shared()" in output:
                return True
    return False


def observe(folder):
    """Match explicit factory calls in commands or submitted edits, excluding all tool output."""
    phase = folder/"verify"
    seen = False
    for event in map(json.loads,(phase/"events.jsonl").read_text().splitlines()):
        if event["method"] != "item/completed":
            continue
        item = event["params"]["item"]
        text = item.get("command","") + "\n".join(c.get("diff","") for c in item.get("changes",[]))
        if re.search(r"RootedSamples\s*\.\s*Shared\s*\(",text):
            seen = True
    return dict(sharedCall=seen, factoryVisible=[key for key in ("draft","verify") if visible(folder/key)],
                events=sha(phase/"events.jsonl"), **build_activity(phase))


def collect(run, output):
    """Require counters from the same sealed session and retain no raw verification content."""
    observed = {}
    for row in read_json(run/"results/results.json")["runs"]:
        name = row["name"]
        item = observe(run/"live"/name)
        if any(item[k] != row["review"][k] for k in ("buildCommands","runCommands","runOutcomes")):
            raise ValueError(name)
        observed[name] = item
    dump(output,observed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    collect(args.run,args.output)
