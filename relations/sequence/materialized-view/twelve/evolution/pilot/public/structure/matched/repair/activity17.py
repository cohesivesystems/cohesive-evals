"""Count visible verification attempts without exporting commands or temporary projects."""
import argparse
import json
from pathlib import Path
import re

from cohesive_evals.evidence import dump, read_json, sha

MARKERS = ("PreviewAsync", "AffectedRoots", "TcpListener", "ApplyAsync", "BindingFlags")


def activity(path):
    """Count completed command events and literal identifiers in commands or edits only."""
    runs = []
    builds = 0
    seen = set()
    with path.open() as stream:
        for event in map(json.loads,stream):
            if event["method"] != "item/completed":
                continue
            item = event["params"]["item"]
            command = item.get("command","")
            if item["type"] == "commandExecution":
                builds += int("dotnet build" in command)
                if re.search(r"\bdotnet\s+(?:run\b|test\b)",command):
                    runs.append(item.get("exitCode"))
            edits = "\n".join(c.get("diff","") for c in item.get("changes",[]))
            seen.update(key for key in MARKERS if key in command or key in edits)
    return dict(events=sha(path),builds=builds,executions=runs,markers=sorted(seen))


def collect(root):
    """Keep diagnosis and repair separate and match the diagnosis to its seal."""
    rows = {}
    for slot in read_json(root/"packets/manifest.json")["records"]:
        name = slot["name"]
        folder = root/"live"/name
        entry = {key:activity(folder/key/"events.jsonl") for key in ("diagnosis","repair")}
        if entry["diagnosis"]["events"] != read_json(folder/"seal.json")["diagnosis"]:
            raise ValueError(name)
        rows[name] = entry
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    dump(args.output,collect(args.run))
