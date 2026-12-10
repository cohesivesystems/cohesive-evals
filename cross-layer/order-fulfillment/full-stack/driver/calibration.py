"""Replay archived counters and audit matched partial-release rehearsals without scoring the stacks."""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
from statistics import median

from cohesive_evals.evidence import dump, sha
from cohesive_evals.fulfillment_history import ARMS, inventory
from budget import CALIBRATION, ORIGINAL, Meter

HERE = Path(__file__).resolve().parent
GRAPH = HERE.parent / "scoring/graph-v1.json"


def replay(trace, session, policy):
    """Confirm the first observed stop and count completed calls, including failed tool attempts."""
    meter = Meter(policy)
    alternate = Meter(ORIGINAL if policy == CALIBRATION else CALIBRATION)
    tools = Counter()
    terminal = None
    with gzip.open(trace) as stream:
        for line in stream:
            event = json.loads(line)
            params = event.get("params", {})
            if event["method"] == "thread/tokenUsage/updated":
                meter.update(params["tokenUsage"]["total"])
                alternate.update(meter.usage)
            elif event["method"] == "item/completed":
                tools[params["item"]["type"]] += 1
            elif event["method"] == "turn/completed":
                terminal = params["turn"]["status"]
    if session["stop"] == "wall-budget" and session["elapsedSeconds"] < 2700:
        raise ValueError(f"Premature wall stop at {trace}")
    if meter.usage != session["usage"]:
        raise ValueError(f"Final usage mismatch at {trace}")
    if terminal is not None and terminal != session["stop"]:
        raise ValueError(f"Unexpected terminal status at {trace}")
    if meter.crossing is not None:
        if meter.crossing != meter.updates or session["stop"] != "token-budget":
            raise ValueError(f"Missed first crossing at {trace}")
    elif session["stop"] != "wall-budget" and not (session["stop"] == terminal == "completed"):
        raise ValueError(f"Unconfirmed stop at {trace}")
    return dict(**meter.summary(), otherPolicyFirstCrossing=alternate.crossing,
                shell=tools["commandExecution"], mcp=tools["mcpToolCall"], edits=tools["fileChange"])


def history():
    """Measure only observed prefixes. No archived session reveals behavior beyond its cutoff."""
    rows = inventory(GRAPH)["sessions"]
    for row in rows:
        if row["limit"] != ORIGINAL.limit or row["wallLimitSeconds"] != 2700:
            raise ValueError("Mixed historical budgets")
        base = HERE if row["task"] == "partial-release" else HERE.parent / row["task"]
        folder = ("partial-release-01", row["arm"]) if base == HERE else (row["arm"], "session")
        trace = base.joinpath("evidence", *folder, "events.jsonl.gz")
        if sha(trace) != row["traceSha256"]:
            raise ValueError("Unexpected historical trace")
        row.update(replay(trace, row, ORIGINAL))
    costs = [CALIBRATION.charge(row["usage"]) for row in rows]
    return dict(sessions=len(rows), minCharged=min(costs), medianCharged=median(costs),
                maxCharged=max(costs), minUpdates=min(row["updates"] for row in rows),
                maxUpdates=max(row["updates"] for row in rows),
                reachedCandidate=sum(row["otherPolicyFirstCrossing"] is not None for row in rows))


def rehearsal(root, arm):
    """Bind a fresh run to the matching source, archive, task, controller and tool inventory."""
    old = HERE / "evidence/partial-release-01" / arm
    fresh = root / arm
    dispatch = json.loads((fresh / "dispatch.json").read_bytes())
    expected = json.loads((old / "dispatch.json").read_bytes())
    task = (HERE / "partial-release.md").read_text()
    expected.update(tokens=CALIBRATION.limit, tokenPolicy=CALIBRATION.name,
                    packet=CALIBRATION.prompt(task) + expected["packet"].removeprefix(task))
    session = json.loads((fresh / "session.json").read_bytes())
    before = json.loads((old / "session.json").read_bytes())
    if dispatch != expected or session["tools"] != before["tools"]:
        raise ValueError(f"Unmatched rehearsal for {arm}")
    if sha(fresh / "database.dump") != json.loads((fresh / "checkpoint.json").read_bytes())["databaseSha256"]:
        raise ValueError(f"Unmatched final database for {arm}")
    counts = replay(fresh / "events.jsonl.gz", session, CALIBRATION)
    if arm != "cohesive-mcp" and counts["mcp"]:
        raise ValueError(f"Unexpected semantic call for {arm}")
    if session["budget"] != {
        k: counts[k] for k in ("charged", "overrun", "updates", "firstCrossing")
    }:
        raise ValueError(f"Meter mismatch for {arm}")
    grade = json.loads((fresh / "grade.json").read_bytes())
    tests = json.loads((fresh / "submitted-tests.json").read_bytes())
    stages = ["restore", "build", "run"]
    if not tests or [t["command"][1] for t in tests] != stages[:len(tests)] or any(
        t["exitCode"] for t in tests[:-1]
    ):
        raise ValueError(f"Invalid submitted test sequence for {arm}")
    failed = tests[-1]["exitCode"] != 0
    if not failed and len(tests) != len(stages):
        raise ValueError(f"Incomplete submitted tests for {arm}")
    return dict(arm=arm, stop=session["stop"], seconds=session["elapsedSeconds"],
                submittedTests=tests[-1]["command"][1] + "-failed" if failed else "passed",
                usage=session["usage"], **counts, emptyPatch=not (fresh / "submission.patch").stat().st_size,
                grade=grade["kind"], passed=len(grade["passed"]) if "passed" in grade else None,
                evidence={p.name: sha(p) for p in sorted(fresh.iterdir()) if p.is_file()})


def report(root):
    """Audit the original campaign and all three new sessions as separate development evidence."""
    return dict(version=1, scope="partial-release-calibration", graphSha256=sha(GRAPH),
                tokenPolicy=CALIBRATION.name, limit=CALIBRATION.limit, wallSeconds=2700,
                historicalPrefixes=history(), sessions=[rehearsal(root, arm) for arm in ARMS])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    dump(args.output, report(args.root))
