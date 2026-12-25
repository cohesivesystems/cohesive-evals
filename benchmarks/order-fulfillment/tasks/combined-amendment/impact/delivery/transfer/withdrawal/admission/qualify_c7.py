"""Build a sealed C6 application once, then check C7 and all inherited schedules."""

import argparse
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
import shutil

from admission_checks import HERE, SCHEDULE, c2, c4, c6, check, prior, stock
import qualify_c6 as previous
from qualify_c6 import dump, read_json, sha


@contextmanager
def receivers(host):
    """Use the C4 customer and gate only the C5 gateway's admission of external operations."""
    modules = (c4.WEBHOOKS / "receiver.py",)
    with c2.i7.external_service(host, c4.HERE / "customer.py", 8587, modules=modules) as customer:
        with c2.i7.external_service(host, HERE / "closed_gateway.py", 8588,
                                    modules=(*modules, stock.HERE / "gateway.py")) as gateway:
            yield customer, gateway


def qualify(args):
    """Require the C6 source hash and both original C3 database hashes before any restore."""
    pin = c4.inputs(args.root, args.arm)
    seal = read_json(c6.HERE / "results.json")
    for name, digest in seal["inputs"].items():
        if sha(c6.HERE / name) != digest:
            raise ValueError("Changed C6 input " + name)
    parent = args.previous / "reference"
    expected = seal["references"][args.arm]["source"]
    if c2.parent.digest(parent) != expected:
        raise ValueError("Changed C6 application")
    work = args.out / "reference"
    shutil.copytree(parent, work)
    if args.overlay:
        prior.i8.intake.history.overlay(work, args.overlay.resolve())
    grade = dict(arm=args.arm, parent=expected, source=c2.parent.digest(work),
                 overlay=sha(args.overlay) if args.overlay else None,
                 admissions={}, withdrawals={}, transfers={}, previews={}, delivery={})
    keys = read_json(c2.HERE.parent / "results.json")["references"][args.arm]["repeat"]["handoff"]["keys"]

    def restore(current):
        """Restore the same source database for every independent scenario."""
        return c2.parent.carried_database(host, args.root / f"r{current}.dump", pin["runs"][str(current)]["archive"])

    with c2.compiled(work, args.arm) as (host, runtime, tokens):
        app = host, replace(runtime, program=("env", "TRANSFER_URL=" + stock.GATEWAY, *runtime.program)), tokens
        for label in args.only or SCHEDULE:
            with restore(9) as db, receivers(host) as (customer, provider):
                grade["admissions"][label] = check(app, db, customer, provider, args.arm, keys, label)
                dump(args.out / "progress.json", grade)
        if args.only:
            return dict(grade, kind="diagnostic")
        for label in c6.SCHEDULE:
            with restore(9), previous.receivers(host) as (customer, provider):
                grade["withdrawals"][label] = c6.check(app, customer, provider, keys, label)
                dump(args.out / "progress.json", grade)
        previous.inherited(app, args.arm, keys, restore, grade)
    grade["cases"] = grade.pop("delivery")
    return dict(grade, kind="passed")


def main():
    """Record named failures separately from build or setup errors and unscored probes."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=c4.ARMS)
    for name in ("root", "previous", "out"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--only", nargs="+", choices=SCHEDULE)
    parser.add_argument("--overlay", type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True)
    grade = dict(kind="setup")
    try:
        grade = qualify(args)
    except c2.parent.BuildFailure as error:
        grade = dict(kind="build", detail=str(error))
    except c2.i7.prior.WrongObservation as error:
        grade = error.result
    finally:
        dump(args.out / "result.json", grade)
        print(grade["kind"], grade.get("assertion", ""))
    raise SystemExit(grade["kind"] not in ("passed", "diagnostic"))


if __name__ == "__main__":
    main()
