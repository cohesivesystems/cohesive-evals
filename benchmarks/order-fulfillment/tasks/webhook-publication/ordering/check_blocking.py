"""Reject preserving order by letting one blocked order hold back the entire customer."""

import argparse
from pathlib import Path

from qualify_ordering import exercise, t
from qualify_isolation import WrongObservation, qualify
from check_controls import inject


def check(parent, source, output):
    """Constrain a private outbox copy to its oldest order and require the progress failure."""
    worker = Path(t.PROJECT) / "ShipmentPublisher.cs"
    broken = output / "global-head"
    inject(source, broken, worker, "ORDER BY position LIMIT 64", "ORDER BY position LIMIT 1")
    try:
        report = qualify("conventional", parent, broken, "a", exercise)
    except WrongObservation as error:
        if error.assertion != "blocked/independent-progress":
            raise
        return dict(source=t.digest(broken), defect="global-head", detected=error.assertion)
    raise RuntimeError(f"Expected stalled unrelated delivery, got {report['kind']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = check(args.parent.resolve(), args.source.resolve(), args.output.resolve())
    t.record(args.output / "blocking.json", result)
    print(result)
