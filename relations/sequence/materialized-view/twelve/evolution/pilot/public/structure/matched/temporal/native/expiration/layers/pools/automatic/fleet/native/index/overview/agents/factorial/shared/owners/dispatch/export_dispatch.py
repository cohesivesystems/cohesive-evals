"""Export the sealed stage 26 cohort using scheduled identities for parent lookup."""
import argparse
from pathlib import Path

from cohesive_evals.evidence import sha
from dispatch_study import checks, parent, schedule, starter, validate
import evidence


def parent_source(matched, record):
    """Accept a schedule slot or a full manifest row, verifying all identity fields and the parent digest."""
    slot, = [s for s in schedule() if s["name"] == record["name"]]
    if any(record[key] != value for key, value in slot.items()):
        raise ValueError(record["name"])
    path = starter(matched, slot)
    if record != slot and record["starter"] != sha(path):
        raise ValueError("Parent digest mismatch")
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    args.archive = args.output / "results"
    with checks():
        evidence.export(args, schedule, parent_source, parent.original.result, validate)
