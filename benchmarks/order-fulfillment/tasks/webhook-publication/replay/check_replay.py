"""Challenge the W9 receiver oracle with one deliberately broken copy per reference."""

import argparse
from functools import partial
from pathlib import Path

from qualify_replay import qualify, t
from check_redelivery import check


def controls(parents, references, output):
    """Require the named violation for extra existing sends, inclusive replay and changed event IDs."""
    verify = partial(check, parents, references, output, grader=partial(qualify, case="all"))
    program = Path(t.PROJECT) / "Program.cs"
    return [
        verify("conventional", "repeat-existing", program,
               "SET pending=array_append(pending, $1)", "SET pending=array_append(array_append(pending, 'a'), $1)",
               "existing/duplicate-send"),
        verify("cohesive", "include-anchor", program,
               "seed.Parameters.AddWithValue(through);", "seed.Parameters.AddWithValue(through - 1);",
               "audience/b/anchor"),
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
