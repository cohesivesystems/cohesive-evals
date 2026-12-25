"""Verify that making progress by dropping a failed delivery cannot pass W4."""

import argparse
from pathlib import Path

from qualify_isolation import WrongObservation, qualify, t
from check_controls import inject


def check(parent, work, output):
    """Discard timed-out deliveries after the first crash and require the drain check to catch it."""
    path = Path(t.PROJECT) / "ShipmentPublisher.cs"
    call = "await customer.Deliver(recipient, id.ToString(), notice, ct)"
    broken = output / "drop-failure"
    inject(work, broken, path, f"if (!{call}) continue;", call + ";")
    try:
        report = qualify("conventional", parent, broken, "a")
    except WrongObservation as error:
        if error.assertion != "recovery/drain":
            raise
        return dict(source=t.digest(broken), defect="drop-failure", detected=error.assertion)
    raise RuntimeError(f"Expected a lost delivery, got {report['kind']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = check(args.parent.resolve(), args.work.resolve(), args.output.resolve())
    t.record(args.output / "loss.json", result)
    print(result)
