"""Verify the complete five-arm run and summarize publication costs by edit and size."""
import json
from math import ceil, isfinite
from pathlib import Path
from statistics import mean, median
import sys


def summarize(report):
    """Reject missing measurements and return per-turn medians, p95s and allocation means."""
    records = report["conditions"]["runs"]
    arms = ["conventional", "adapter", "fresh", "flat", "retained"]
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


if __name__ == "__main__":
    summarize(json.loads(Path(sys.argv[1]).read_text()))
