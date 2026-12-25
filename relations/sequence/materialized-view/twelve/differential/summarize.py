"""Validate Load Search measurements and summarize publication costs by workload."""
import json
from math import ceil, isfinite
from pathlib import Path
from statistics import mean, median
import sys


def summarize(report):
    """Reject missing measurements and return per-turn medians, p95s and allocation means."""
    records = report["conditions"]["runs"]
    arms = ["conventional", "adapter", "fresh", "flat", "retained"]
    if report["conditions"].get("ordered"):
        arms = ["conventional", "adapter", "ordered", "previous", "retained"]
    edits = ["note", "stop", "carrier"]
    groups = {}
    for record in records:
        arm, size, turn = (record[field] for field in ("arm", "size", "turn"))
        if [row["kind"] for row in record["rows"]] != [kind for kind in edits for _ in range(48)]:
            raise ValueError(f"Unexpected edit schedule in {arm} {size} {turn}")
        for kind in edits:
            rows = [row for row in record["rows"] if row["kind"] == kind]
            times = sorted(row["us"] for row in rows)
            if not all(isfinite(t) and t > 0 for t in times) or min(row["bytes"] for row in rows) <= 0:
                raise ValueError("Invalid timing or allocation")
            key = size, kind, arm, turn
            if key in groups:
                raise ValueError(f"Duplicate {key}")
            groups[key] = (median(times), times[ceil(.95 * len(times)) - 1],
                           mean(row["bytes"] for row in rows) / 1024)
    if len(groups) != 150:
        raise ValueError("Expected 150 measurement groups")
    for size in (2, 96):
        for kind in edits:
            print(f"| {size} | {kind} |", end="")
            for arm in arms:
                metrics = [groups[size, kind, arm, turn] for turn in range(5)]
                p50, p95, kib = map(median, zip(*metrics))
                print(f" {p50 / 1000:.2f} / {p95 / 1000:.2f} / {kib:.1f} |", end="")
            print()


def phases(report):
    """Validate paired phase runs and show median per-process phase medians in microseconds."""
    groups = {}
    for run in report["conditions"]["runs"]:
        arm, turn = run["arm"], run["turn"]
        if run["size"] != 96 or len(run["rows"]) != 144:
            raise ValueError("Unexpected phase workload")
        for edit in ("note", "stop", "carrier"):
            rows = [r for r in run["rows"] if r["kind"] == edit]
            if len(rows) != 48 or any(r["providers"] for r in rows):
                raise ValueError("Incomplete or unexpected source reads")
            fields = ("evaluationUs", "jsonUs", "writeUs")
            for row in rows:
                times = [row[k] for k in fields]
                if not all(isfinite(t) and t >= 0 for t in times) or sum(times) > row["us"] + 1:
                    raise ValueError("Invalid phase accounting")
            key = arm, edit, turn
            if key in groups:
                raise ValueError(f"Duplicate {key}")
            groups[key] = [median(r[k] for r in rows) for k in fields]
    if len(groups) != 36:
        raise ValueError("Expected six paired process runs")
    for edit in ("note", "stop", "carrier"):
        for arm in ("flat", "retained"):
            columns = zip(*(groups[arm, edit, turn] for turn in range(6)))
            print(f"| {edit} | {arm} | " + " | ".join(f"{median(c):.1f}" for c in columns) + " |")


def interleaved(report):
    """Check both mirrored rounds and report pooled latency, allocations and heap growth."""
    from interleaved import validate

    data = report["conditions"]
    arms = ["conventional", "refresh", "256", "2048"]
    expected = [(turn, arm) for turn in (0, 1) for arm in (arms if turn == 0 else arms[::-1])]
    runs = data["runs"]
    if not report["passed"] or [(r["turn"], r["arm"]) for r in runs] != expected:
        raise ValueError("Missing or reordered interleaved runs")
    if (data["count"], data["window"]) != (2048, 128):
        raise ValueError("Unexpected interleaved workload")
    orders = [validate(r["arm"], r, r["arm"], 2048, 128) for r in runs]
    if any(order != orders[0] for order in orders):
        raise ValueError("Different root order across arms")
    for phase, label in enumerate(["First", "Near", "Wide", "All"]):
        print(f"| {label} |", end="")
        for arm in arms:
            rows = [row for r in runs if r["arm"] == arm for row in r["stats"]
                    if phase == 3 or row["Phase"] == phase]
            times = sorted(row["Us"] / 1000 for row in rows)
            if not all(map(isfinite, times)):
                raise ValueError(f"Non-finite time for {arm}")
            p95 = times[ceil(.95 * len(times)) - 1]
            kib = mean(row["Bytes"] for row in rows) / 1024
            print(f" {median(times):.2f} / {p95:.2f} / {kib:.1f} |", end="")
        print()
    for record in runs:
        medians = [median(row["Us"] for row in record["stats"] if row["Phase"] == phase)
                   for phase in range(3)]
        cells = " | ".join(f"{value / 1000:.2f}" for value in medians)
        print(f"| {record['turn'] + 1} | {record['arm']} | {cells} |")
    for arm in arms:
        records = [r for r in runs if r["arm"] == arm]
        seconds = [sum(row["Us"] for row in r["stats"]) / 1e6 for r in records]
        growth = [(r["live"] - r["baseline"]) / 2**20 for r in records]
        print(f"| {arm} | {seconds[0]:.2f} / {seconds[1]:.2f} | {mean(growth):.2f} |")


if __name__ == "__main__":
    data = json.loads(Path(sys.argv[1]).read_text())
    if "window" in data["conditions"]:
        interleaved(data)
    elif data["conditions"].get("phases"):
        phases(data)
    else:
        summarize(data)
