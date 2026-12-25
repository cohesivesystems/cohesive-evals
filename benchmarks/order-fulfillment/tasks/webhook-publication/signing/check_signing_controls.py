"""Check that independently built senders fail on the intended W3 receiver observation."""

import argparse
from pathlib import Path

from qualify_signing import WrongObservation, qualify, t
from check_controls import inject


def controls(parents, references, output):
    """Run one isolated bad implementation per stack, refusing unrelated errors and timeouts."""
    cases = [
        ("cohesive", "unsigned-b", Path(t.PROJECT) / "Subscribers.cs",
         "signingKey is null ?", 'Id == "b" || signingKey is null ?', "b", "key-id"),
        ("conventional", "shared-secret", Path(t.PROJECT) / "Credentials.cs",
         "GetProperty(subscriber.Id)", 'GetProperty("a")', "b", "signature"),
        ("alchemy", "rewrite-after-signing", "src/order.ts",
         "headers, body", 'headers, body: target.id === "a" ? body + " " : body', "a", "signature"),
    ]
    for arm, name, path, original, replacement, recipient, cause in cases:
        work = output / name
        inject(references / arm, work, path, original, replacement)
        try:
            report = qualify(arm, parents / arm, work)
        except WrongObservation as error:
            if error.assertion != "authentication/" + recipient or error.result["observed"] != cause:
                raise
            yield dict(arm=arm, defect=name, source=t.digest(work), detected=error.assertion, cause=cause)
        else:
            raise RuntimeError(f"{name} did not trigger authentication failure: {report['kind']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parents", type=Path)
    parser.add_argument("references", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    t.record(args.output / "controls.json", list(controls(
        args.parents.resolve(), args.references.resolve(), args.output.resolve())))
