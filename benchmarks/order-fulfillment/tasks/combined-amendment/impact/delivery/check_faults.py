"""Run deliberately broken C4 senders on the same independent crash and rollback fixtures."""

import argparse
from pathlib import Path
import shutil

from qualify_c4 import HERE, WEBHOOKS, c2, dump, inputs, prior, read_json, run_case

FAULTS = {"early": ("abort", "abort/silent"), "rotation": ("base", "r9-base/restart/stable")}


def exercise(root, out, name):
    """Require the intended live mismatch, propagating any setup, build or unrelated failure."""
    case, expected = FAULTS[name]
    pin = inputs(root, "conventional")
    work = out / name
    shutil.copytree(root / "reference", work)
    for path in (HERE / "conventional.patch", HERE / "controls" / f"{name}.patch"):
        prior.i8.intake.history.overlay(work, path)
    keys = read_json(c2.HERE.parent / "results.json")["references"]["conventional"]["repeat"]["handoff"]["keys"]
    with c2.compiled(work, "conventional") as app:
        with c2.parent.carried_database(app[0], root / "r9.dump", pin["runs"]["9"]["archive"]) as db:
            with c2.i7.external_service(app[0], HERE / "customer.py", 8587,
                                        modules=(WEBHOOKS / "receiver.py",)) as sink:
                try:
                    run_case(app, db, sink, "conventional", keys, 9, case)
                except c2.i7.prior.WrongObservation as fault:
                    if fault.assertion != expected:
                        raise
                    return fault.result
    raise AssertionError(f"Undetected {name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True)
    dump(args.out / "faults.json", {name: exercise(args.root, args.out, name) for name in FAULTS})
