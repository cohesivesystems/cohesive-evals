"""Audit frozen trial evidence and emit compact scores without sharing participant traces."""
import csv
import json
import shutil
import sys
import tempfile
from pathlib import Path

from cohesive_evals.evidence import trace_events
from cohesive_evals.harness.budget import uncached
from run import CS, MODEL, SEARCH, TOOLS, files, read_json, sha, sizes
from warehouse_replay import apply


def discovery(folder):
    """Record exposure to the compiled snippet, without attributing understanding to a tool call."""
    examples = set()
    for event in trace_events(folder / "events.jsonl.gz"):
        item = event["params"].get("item", {})
        if item.get("type") == "mcpToolCall":
            content = json.dumps(item.get("result"))
            channel = "mcp"
        elif item.get("type") == "commandExecution":
            content = item.get("aggregatedOutput") or ""
            channel = "shell"
        else:
            continue
        if "WatchMappedThrough<Booking, Show>" in content:
            examples.add(channel)
    return "+".join(sorted(examples)) or "unobserved"


def check_loc(metrics, totals, baseline):
    """Compare to the pre-freeze counts when available."""
    if totals["production"] != metrics["loc"] or totals["tests"] - baseline["tests"] != metrics["tests"]:
        raise ValueError("Patch replay changed LOC")


def score(root, index, block, task, arm):
    """Replay the patch against the dispatched files and validate usage, tools and source totals."""
    folder = root / "frozen" / f"{block}-{task}-{arm}"
    source = root / "trees" / task / arm / "work"
    baseline = sizes(source)
    session = read_json(folder / "session.json")
    dispatch = read_json(folder / "dispatch.json")
    grade = read_json(folder / "grade.json")
    if dispatch["source"] != files(source) or dispatch["model"] != MODEL:
        raise ValueError(f"Unexpected input at {index}")
    if session["tools"] != ({"cohesive": TOOLS} if arm == CS else {}):
        raise ValueError(f"Wrong tools at {index}")
    charged = session["budget"]["charged"]
    if uncached(session["usage"]) != charged:
        raise ValueError(f"Meter mismatch at {index}")
    patch = folder / "submission.patch"
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        work = Path(tmp) / "work"
        shutil.copytree(source, work)
        apply(work, patch)
        totals = sizes(work)
    if (folder / "metrics.json").exists():
        check_loc(read_json(folder / "metrics.json"), totals, baseline)
    return dict(index=index, trial=block, task=task, arm=arm, grade=grade["kind"],
                assertion=grade.get("assertion", ""), stop=session["stop"], charged=charged,
                gross=session["usage"]["totalTokens"], seconds=session["elapsedSeconds"],
                production=totals["production"], netProduction=totals["production"] - baseline["production"],
                netTests=totals["tests"] - baseline["tests"],
                example=discovery(folder) if arm == CS and task == SEARCH else "", patchSha256=sha(patch))


def report(root, path):
    """Require all slots in their original order before publishing a CSV."""
    order = read_json(root / "order.json")
    if order != read_json(Path(__file__).with_name("order.json")) or len(order) != 30:
        raise ValueError("Schedule drift")
    rows = [score(root, index, *slot) for index, slot in enumerate(order)]
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    report(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
