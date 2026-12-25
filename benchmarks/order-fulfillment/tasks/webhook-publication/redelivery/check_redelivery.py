"""Check that specific W6 defects fail behavioral assertions on private reference copies."""

import argparse
from pathlib import Path

from qualify_redelivery import WrongObservation, qualify, t
from check_controls import inject


def check(parents, references, output, arm, defect, path, before, after, assertion, *, grader=qualify):
    """Reject build errors, infrastructure failures and unrelated observations as control evidence."""
    work = output / defect
    inject(references / arm, work, path, before, after)
    try:
        result = grader(arm, parents / arm, work)
    except WrongObservation as error:
        if error.assertion != assertion:
            raise
        return dict(arm=arm, defect=defect, source=t.digest(work), detected=assertion)
    raise RuntimeError(f"{defect} did not trigger {assertion}, got {result['kind']}")


def controls(parents, references, output):
    """Omit manual attempts, resend to an extra customer and re-encode an otherwise valid payload."""
    project = Path(t.PROJECT)
    return [
        check(parents, references, output, "conventional", "missing-history", project / "ShipmentCustomer.cs",
              "destination=$3 ORDER BY position", "destination=$3 AND NOT manual ORDER BY position", "history/count"),
        check(parents, references, output, "cohesive", "extra-customer", project / "Program.cs",
              "(customer, id, ct) => history.RedeliverAsync(customer, new(id), ct)",
              """async (customer, id, ct) =>
    {
        var result = await history.RedeliverAsync(customer, new(id), ct);
        if (customer == "b" && result.HasValue) await history.RedeliverAsync("a", new(id), ct);
        return result;
    }""", "target/only"),
        check(parents, references, output, "alchemy", "changed-bytes", Path("src/order.ts"),
              "original.body, true, req.signal", 'original.body + " ", true, req.signal', "target/bytes"),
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
