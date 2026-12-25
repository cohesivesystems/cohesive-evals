"""Extract limited guide exposure and setup evidence from local stage 23 logs."""
import json
from pathlib import Path
import sys

from cohesive_evals.evidence import dump, read_json, sha
from read_pools import HERE


def steps(path):
    """Record returned documentation, file edits and build command status in completion order."""
    result = []
    for event in map(json.loads, path.read_text().splitlines()):
        if event["method"] != "item/completed":
            continue
        item = event["params"]["item"]
        if item["type"] == "fileChange":
            result.append("edit")
        if item["type"] != "commandExecution":
            continue
        output = item.get("aggregatedOutput") or ""
        if "Computed document properties" in output and "Cohesive.Model.ShapeIgnore" in output:
            result.append("guide")
        if "dotnet build" in item["command"]:
            result.append("build" if item.get("exitCode") == 0 else "failed build command")
    return result


def extract(root):
    """Match diagnostics to official runtime outcomes without changing any grade."""
    records = []
    for row in read_json(HERE / "results/results.json")["runs"]:
        if row["arm"] != "Cohesive":
            continue
        name = row["name"]
        live = root / "live" / name
        if sha(live / "draft/events.jsonl") != row["seal"]["events"]:
            raise ValueError(name)
        failures = []
        for phase in ("draft", "final"):
            if row[phase]["kind"] == "runtime":
                log = (root / phase / "grades" / name / "runtime.log").read_text()
                if "Every nested result field must be mapped exactly once." in log and "LoadSearch.Build()" in log:
                    failures.append(phase)
        records.append(dict(name=name, mappingErrors=failures, draft=steps(live / "draft/events.jsonl"),
                            review=steps(live / "verify/events.jsonl")))
    dump(HERE / "guide.json", records)


if __name__ == "__main__":
    extract(Path(sys.argv[1]))
