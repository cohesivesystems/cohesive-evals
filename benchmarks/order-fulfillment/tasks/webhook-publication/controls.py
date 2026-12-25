"""Require named failures from deliberately broken W1 applications on fresh restores."""

import argparse
from pathlib import Path
import shutil

from verify import WrongObservation, qualify, t


def challenge(arm, root, scratch, name, expected, file=None, before=None, after=None):
    """Compile a private variant and reject setup errors or failures at an unrelated assertion."""
    work = scratch / name
    shutil.copytree(root / ("work" if file else "parent"), work)
    if file:
        source = work / t.PROJECT / file
        text = source.read_text()
        if text.count(before) != 1:
            raise ValueError("Missing control injection site for " + name)
        source.write_text(text.replace(before, after))
    try:
        result = qualify(arm, root, work, False)
    except WrongObservation as error:
        if error.assertion != expected:
            raise
        return dict(arm=arm, variant=name, source=t.digest(work), detected=error.assertion)
    raise RuntimeError(f"{name} failed to trigger {expected} ({result})")


def run(args):
    """Check omission, rollback leakage, unstable replay identity and a pre-update amount."""
    return [
        challenge("alchemy", args.alchemy, args.output, "omitted", "customer/before-crash"),
        challenge("conventional", args.conventional, args.output, "leaked", "rollback/silent",
                  "OrderStore.cs", "await enqueue.ExecuteNonQueryAsync();",
                  """await enqueue.ExecuteNonQueryAsync();
                await using var leak = database.CreateCommand(
                    "INSERT INTO shipment_outbox(order_id,quantity,remaining) VALUES($1,$2,$3)");
                leak.Parameters.AddWithValue(id);
                leak.Parameters.AddWithValue(quantity);
                leak.Parameters.AddWithValue(next.Remaining);
                await leak.ExecuteNonQueryAsync();"""),
        challenge("conventional", args.conventional, args.output, "rotated", "customer/immutable",
                  "ShipmentPublisher.cs", "customer.Deliver(id.ToString()", "customer.Deliver(Guid.NewGuid().ToString()"),
        challenge("cohesive", args.cohesive, args.output, "before", "customer/amount",
                  "FulfillmentDomain.cs", "new ShipmentNotice(order.Id, input.Quantity, left.Value)",
                  "new ShipmentNotice(order.Id, input.Quantity, order.Remaining)"),
    ]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("conventional", "cohesive", "alchemy", "output"):
        parser.add_argument(name, type=lambda arg: Path(arg).resolve())
    args = parser.parse_args()
    t.record(args.output / "controls.json", run(args))
