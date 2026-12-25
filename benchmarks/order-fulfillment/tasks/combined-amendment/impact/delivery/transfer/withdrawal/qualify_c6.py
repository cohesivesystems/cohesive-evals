"""Grade one C5 descendant against the independent withdrawal and inherited schedules."""

import argparse
from dataclasses import replace
from pathlib import Path
import shutil

from withdrawal_checks import HERE, SCHEDULE, c2, c3, c4, check, prior, require, stock, trace
import qualify_c5 as c5
from qualify_c5 import dump, read_json, receivers, sha


def stage(arm, previous, work, feed, baseline):
    """Verify the sealed application before applying an optional SDK pin and application overlay."""
    origin = c5.HERE / "bindings" if arm == "cohesive" else c5.HERE
    sealed = read_json(origin / "results.json")
    for name, digest in sealed["inputs"].items():
        if sha(origin / name) != digest:
            raise ValueError(f"Changed checkpoint input {name}")
    parent = c2.parent.digest(previous / "reference")
    if parent != sealed["references"][arm]["source"]:
        raise ValueError("Source differs from qualified C5")
    shutil.copytree(previous / "reference", work)
    if baseline:
        return parent
    if arm == "cohesive" and feed:
        c5.upgrade(work, feed, sealed["sdk"][:8], (HERE / "sdk.sha256").read_text().strip())
    prior.i8.intake.history.overlay(work, HERE / (arm + ".patch"))
    return parent


def inherited(app, arm, keys, restore, grade):
    """Use unchanged preview, delivery and transfer checks on separate original restores."""
    host = app[0]
    for label in (*stock.CASES, "owner", "abort"):
        current = 10 if label == "owner" else 9
        with restore(current) as db, receivers(host) as (sink, provider):
            result = stock.check(app, db, sink, provider, arm, keys, label)
            grade["transfers"][label] = result
    for current in c3.SCHEDULE:
        forecasts = {item.label: prior.expected(keys[prior.i8.POST], item)
                     for item in prior.CASES if item.current == current}
        with restore(current) as db, c2.i7.external_service(
            host, c5.HERE / "gateway.py", 8588, modules=(c4.WEBHOOKS / "receiver.py",)
        ) as provider:
            measured = c4.scenario(app, db, arm, keys, current, dict(forecasts=forecasts))
            require("preview/stock", trace(provider), [])
            grade["previews"][str(current)] = sum(
                len(measured["profiles"][p]["plans"]) for p in measured["schedule"])
    for current, profile in c4.SCHEDULE:
        with restore(current) as db, receivers(host) as (sink, provider):
            grade["delivery"][f"r{current}-{profile}"] = c4.run_case(app, db, sink, arm, keys, current, profile)
            if profile in ("split", "abort"):
                require("inactive/stock", trace(provider), [])


def qualify(args):
    """Run each timeline against its own database and two receivers, compiling only once."""
    pin = c4.inputs(args.root, args.arm)
    work = args.out / "reference"
    parent = stage(args.arm, args.previous, work, args.feed, args.baseline)
    keys = read_json(c2.HERE.parent / "results.json")["references"][args.arm]["repeat"]["handoff"]["keys"]
    grade = dict(arm=args.arm, parent=parent, source=c2.parent.digest(work), withdrawals={},
                 transfers={}, previews={}, delivery={})

    def restore(current):
        """Check the exact C3 dump before restoring it."""
        return c2.parent.carried_database(host, args.root / f"r{current}.dump", pin["runs"][str(current)]["archive"])

    with c2.compiled(work, args.arm) as (host, runtime, tokens):
        program = ("env", "TRANSFER_URL=" + stock.GATEWAY, *runtime.program)
        app = host, replace(runtime, program=program), tokens
        for label in args.only or SCHEDULE:
            with restore(9), receivers(host) as (customer, gateway):
                grade["withdrawals"][label] = check(app, customer, gateway, keys, label)
                dump(args.out / "progress.json", grade)
        if args.only or args.baseline:
            return dict(grade, kind="diagnostic")
        inherited(app, args.arm, keys, restore, grade)
    return dict(grade, kind="passed")


def main():
    """Preserve the distinction between setup, build and named behavioral failures."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=c4.ARMS)
    for name in ("root", "previous", "out"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--feed", type=Path)
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument("--only", nargs="+", choices=SCHEDULE)
    args = parser.parse_args()
    args.out.mkdir(parents=True)
    result = dict(kind="setup")
    try:
        result = qualify(args)
    except c2.parent.BuildFailure as error:
        result = dict(kind="build", detail=str(error))
    except c2.i7.prior.WrongObservation as error:
        result = error.result
    finally:
        dump(args.out / "result.json", result)
        print(result["kind"], result.get("assertion", ""))
    raise SystemExit(result["kind"] not in ("passed", "diagnostic"))


if __name__ == "__main__":
    main()
