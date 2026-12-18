"""Reconcile all twenty archived submissions, replays and token updates into aggregate-only evidence."""
from collections import Counter
import csv
from pathlib import Path
import sys

from matched import ARMS, BUDGET, HERE, read_json, rows, schedule

sys.path.insert(0, str(HERE.parent / "publication-inspection-384"))
from compare_activity import revised
from activities import measure
from cohesive_evals.evidence import trace_events


def summarize(root):
    """Return public rows and attribution details only when each archived submission and replay agrees."""
    order = list(schedule())
    grades = list(rows(root, order))
    if len(grades) != len(order):
        raise ValueError("Missing official grade")
    activity = []
    for grade, entry in zip(grades, order, strict=True):
        slot = grade["slot"]
        tests = read_json(root / f"tests-{slot}.json")
        if tests["slot"] != slot:
            raise ValueError("Replay id mismatch")
        grade.update(participant=tests["outcome"], dll=tests["dll"], integration=tests.get("integration", False))
        folder = root / ARMS[entry["condition"]][0] / "frozen" / entry["id"]
        groups = measure(trace_events(folder / "events.jsonl.gz"), revised, policy=BUDGET)
        total = sum(groups.values(), Counter())
        if (total["uncached"] + total["output"] != grade["charged"] or
                grade["gross"] != grade["charged"] + total["cached"]):
            raise ValueError(f"Usage mismatch in slot {slot}")
        grade.update(output=total["output"], uncached=total["uncached"], cached=total["cached"])
        for category, counts in sorted(groups.items()):
            activity.append(dict(slot=slot, condition=entry["condition"], activity=category,
                                 requests=counts["requests"], uncached=counts["uncached"],
                                 output=counts["output"], cached=counts["cached"],
                                 charged=counts["uncached"] + counts["output"]))
    return grades, activity


if __name__ == "__main__":
    results, details = summarize(Path(sys.argv[1]))
    for name, records in (("results", results), ("activities", details)):
        with (Path(sys.argv[2]) / f"{name}.csv").open("w") as stream:
            writer = csv.DictWriter(stream, fieldnames=records[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(records)
