"""Require named routing failures on private copies of three W2 references."""

import argparse
from pathlib import Path
import shutil

from qualify_subscriptions import WrongObservation, qualify, t


def inject(original, work, path, before, after):
    """Copy one verified reference, requiring a unique site for the planted defect."""
    shutil.copytree(original, work)
    source = work / path
    text = source.read_text()
    if text.count(before) != 1:
        raise ValueError(f"Expected one injection site for {work.name}")
    source.write_text(text.replace(before, after))


def challenge(root, output, arm, name, case, path, before, after, assertion):
    """Inject exactly one defect. A failed build or a different observation cannot satisfy it."""
    parent = root / arm
    work = output / name
    inject(parent / "work", work, path, before, after)
    try:
        report = qualify(arm, parent, work, [case])
    except WrongObservation as error:
        if error.assertion != assertion:
            raise
        return dict(arm=arm, variant=name, source=t.digest(work), schedule=case, detected=error.assertion)
    raise RuntimeError(f"{name} did not fail {assertion}: {report}")


def run(root, output):
    """Separate a missing grant, an ignored preference and per-customer identity drift."""
    config = Path(t.PROJECT) / "Subscribers.cs"
    return [
        challenge(root, output, "cohesive", "ignore-grant", "shared-shipment", config,
                  "Granted.Contains(topic) && ", "", "routing/authorized"),
        challenge(root, output, "conventional", "ignore-preference", "split-choice", config,
                  " && Requested.Contains(topic)", "", "routing/authorized"),
        challenge(root, output, "alchemy", "split-identity", "shared-cancellation", "src/order.ts",
                  "await Promise.all(targets.map(async target => {",
                  "const original = payload;\n  await Promise.all(targets.map(async target => {\n"
                  "    const payload = { ...original, eventId: original.eventId + target.id };",
                  "routing/identity"),
    ]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    t.record(args.output / "controls.json", run(args.root.resolve(), args.output.resolve()))
