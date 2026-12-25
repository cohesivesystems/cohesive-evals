"""Verify that plausible balance and boundary errors trigger the intended W8 assertions."""

import argparse
from functools import partial
from pathlib import Path

from qualify_filters import qualify, t
from check_redelivery import check


def controls(parents, references, output):
    """Test pre-shipment balance, an inclusive boundary and current state on separate copies."""
    verify = partial(check, parents, references, output)
    completion = partial(qualify, case="completion")
    project = Path(t.PROJECT)
    return [
        verify("conventional", "before-shipment", project / "OrderStore.cs",
               "s.IncludesShipment(next.Remaining)", "s.IncludesShipment(order.Remaining)",
               "filter/a/last", grader=partial(qualify, case="progress")),
        verify("cohesive", "inclusive-final", project / "Program.cs",
               "fact.Remaining == 0", "fact.Remaining >= 0",
               "filter/b/first", grader=completion),
        verify("alchemy", "latest-order", Path("src/order.ts"),
               '"remaining" in fact ? fact.remaining : undefined',
               '"remaining" in fact ? state.remaining : undefined',
               "filter/b/first", grader=completion),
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
