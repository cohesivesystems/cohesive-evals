"""Run planted C5 faults on disposable copies of the conventional application."""

import argparse
from dataclasses import replace
from pathlib import Path
import shutil

from qualify_transfer import GATEWAY, HERE, c2, c4, check, dump, prior, read_json, receivers


FAULTS = {
    "drift": ("reserve-lost", "input"),
    "invent": ("release-lost", "input"),
    "abandon": ("undo-lost", "sequence"),
}


def probe(root, previous, out, name):
    """Require a specific ledger mismatch. Build and setup failures never count as detection."""
    case, assertion = FAULTS[name]
    arm = "conventional"
    pin = c4.inputs(root, arm)
    sealed = read_json(c4.HERE / "policy/results.json")["references"][arm]
    if c2.parent.digest(previous / "reference") != sealed["source"]:
        raise ValueError("Expected the qualified conventional C4 source")
    work = out / name
    shutil.copytree(previous / "reference", work)
    for patch in (HERE / "conventional.patch", HERE / "controls" / (name + ".patch")):
        prior.i8.intake.history.overlay(work, patch)
    keys = read_json(c2.HERE.parent / "results.json")["references"][arm]["repeat"]["handoff"]["keys"]
    with c2.compiled(work, arm) as (host, runtime, tokens):
        program = ("env", "TRANSFER_URL=" + GATEWAY, *runtime.program)
        app = (host, replace(runtime, program=program), tokens)
        with c2.parent.carried_database(host, root / "r9.dump", pin["runs"]["9"]["archive"]) as db:
            with receivers(host) as (sink, provider):
                try:
                    check(app, db, sink, provider, arm, keys, case)
                except c2.i7.prior.WrongObservation as fault:
                    if fault.assertion != assertion:
                        raise
                    return fault.result
    raise AssertionError(f"Undetected {name}")


def main():
    """Record independent mismatches only if all three planted defects were detected."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("previous", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True)
    dump(args.out / "controls.json", {
        name: probe(args.root, args.previous, args.out, name) for name in FAULTS
    })


if __name__ == "__main__":
    main()
