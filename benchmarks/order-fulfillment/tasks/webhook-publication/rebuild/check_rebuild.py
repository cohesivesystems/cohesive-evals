"""Prove W10 catches missing facts, extra sends and synthetic identities on private copies."""

import argparse
from pathlib import Path

from qualify_rebuild import expect, qualify, register, restored, settings, t
from check_redelivery import check


def disabled(arm, parent, work):
    """Verify both register routes are absent without a token on a healthy host."""
    with restored(arm, parent, work, settings(("final", "all"))) as (host, runtime, database, build):
        if build.returncode:
            raise RuntimeError("Disabled-operator check could not build " + arm)
        with t.serve(host, runtime=runtime):
            expect("control/ready", t.http(host)[0], 200)
            register(host, 404, auth="absent")
            register(host, 404, refresh=True, auth="absent")
    return dict(source=t.digest(work), database=database, read=404, rebuild=404)


def controls(parents, references, output):
    """Require each defect to reach its named violation after successful startup."""
    def challenge(arm, label, path, target, replacement, expected):
        """Retain the altered tree digest and reject infrastructure failures as evidence."""
        return check(parents, references, output, arm, label, path, target, replacement, expected, grader=qualify)

    return [
        challenge("conventional", "final-only", Path(t.PROJECT) / "Program.cs",
                  "FROM shipment_outbox WHERE topic='shipment'", "FROM shipment_outbox WHERE topic='shipment' AND remaining=0",
                  "register/count"),
        challenge("cohesive", "notify-on-refresh", Path(t.PROJECT) / "WebhookOperations.cs",
                  "var rows = await shipments(ct);",
                  'var rows = await shipments(ct);\n            await resend("a", rows.First(x => x.Remaining == 0).EventId, ct);',
                  "rebuild/send"),
        challenge("alchemy", "invent-partial", Path("src/native.mjs"),
                  "entries.push({ eventId, orderId: id, quantity, remaining });",
                  'entries.push({ eventId: remaining ? "synthetic" : eventId, orderId: id, quantity, remaining });',
                  "replay/identity"),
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
    for name in ("conventional", "cohesive", "alchemy"):
        outcome = disabled(name, args.parents.resolve() / name, args.references.resolve() / name)
        t.record(args.output / f"{name}-disabled.json", outcome)
        print(name, outcome)
