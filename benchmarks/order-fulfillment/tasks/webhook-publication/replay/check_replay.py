"""Challenge the W9 receiver oracle with four deliberately broken reference copies."""

import argparse
from functools import partial
from pathlib import Path

from qualify_replay import WrongObservation, qualify, t
from check_redelivery import check, inject


def missing_position(parents, references, output, program):
    """Either excluded shipment can arrive first because the orders dispatch independently."""
    defect = "omit-position"
    work = output / defect
    inject(references / "cohesive", work, program,
           "if (replay is not null) shipments = shipments.After(new(replay));", "")
    try:
        result = qualify("cohesive", parents / "cohesive", work, "all")
    except WrongObservation as error:
        if error.assertion not in {"audience/b/older", "audience/b/anchor"}:
            raise
        return dict(arm="cohesive", defect=defect, source=t.digest(work), detected=error.assertion)
    raise RuntimeError(f"Missing position did not leak the excluded prefix, got {result['kind']}")


def controls(parents, references, output):
    """Require the named violation for duplicate sends, replay scope, grant enforcement and event IDs."""
    verify = partial(check, parents, references, output, grader=partial(qualify, case="all"))
    program = Path(t.PROJECT) / "Program.cs"
    return [
        verify("conventional", "repeat-existing", program,
               "SET pending=array_append(pending, $1)", "SET pending=array_append(array_append(pending, 'a'), $1)",
               "existing/duplicate-send"),
        missing_position(parents, references, output, program),
        check(parents, references, output, "cohesive", "ignore-history-grant", program,
              "subscriber.HistoryAfter != replay || ", "",
              "grant/earlier", grader=partial(qualify, case="final")),
        verify("alchemy", "replace-id", Path("src/order.ts"),
               "...n, waiting: [event.recipient]", '...n, eventId: n.eventId + "-copy", waiting: [event.recipient]',
               "replay/original-id"),
    ]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parents", type=Path)
    parser.add_argument("references", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = controls(args.parents.resolve(), args.references.resolve(), args.output.resolve())
    t.record(args.output / "controls.json", result)
    print(result)
