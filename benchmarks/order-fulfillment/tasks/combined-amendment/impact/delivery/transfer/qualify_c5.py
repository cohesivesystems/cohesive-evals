"""Upgrade each sealed C4 application and rerun inherited checks plus C5 on isolated fixtures."""

import argparse
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
import shutil

from transfer_checks import CASES, GATEWAY, HERE, c2, c3, c4, check, prior, require, trace
from qualify_c3 import dump, read_json, sha, upgrade

MANIFEST = "9b33954ff08aa714cc56602bdfa40c3ff0522988290ff9dea98a4eea5fc569eb"


@contextmanager
def receivers(host):
    """Keep the webhook receiver and authoritative provider independent of application restarts."""
    modules = (c4.WEBHOOKS / "receiver.py",)
    with c2.i7.external_service(host, c4.HERE / "customer.py", 8587, modules=modules) as sink:
        with c2.i7.external_service(host, HERE / "gateway.py", 8588, modules=modules) as provider:
            yield sink, provider


def qualify(arm, root, previous, out, feed, subset):
    """Seal ancestry, compile once, and restore a clean parent database for each timeline."""
    pin = c4.inputs(root, arm)
    result = read_json(c4.HERE / "policy/results.json")["references"][arm]
    parent = c2.parent.digest(previous / "reference")
    if parent != result["source"] or result["kind"] != "passed":
        raise ValueError("Expected the exact qualified C4 application")
    work = out / "reference"
    shutil.copytree(previous / "reference", work)
    if arm == "cohesive":
        upgrade(work, feed, "766bfb77", MANIFEST)
    prior.i8.intake.history.overlay(work, HERE / (arm + ".patch"))
    keys = read_json(c2.HERE.parent / "results.json")["references"][arm]["repeat"]["handoff"]["keys"]
    grade = dict(arm=arm, parent=parent, source=c2.parent.digest(work), previews={}, cases={}, transfers={})

    def restore(current):
        """Match each disposable restore with its previously qualified database digest."""
        return c2.parent.carried_database(host, root / f"r{current}.dump", pin["runs"][str(current)]["archive"])

    with c2.compiled(work, arm) as (host, runtime, tokens):
        program = ("env", "TRANSFER_URL=" + GATEWAY, *runtime.program)
        app = (host, replace(runtime, program=program), tokens)
        for label in subset or [*CASES, "owner", "abort"]:
            current = 10 if label == "owner" else 9
            with restore(current) as db, receivers(host) as (sink, provider):
                grade["transfers"][label] = check(app, db, sink, provider, arm, keys, label)
                dump(out / "progress.json", grade)
        if subset:
            return dict(grade, kind="diagnostic")
        for current in c3.SCHEDULE:
            forecasts = {case.label: prior.expected(keys[prior.i8.POST], case)
                         for case in prior.CASES if case.current == current}
            # The inherited preview runner supplies its own customer witness on 8587.
            with restore(current) as db, c2.i7.external_service(
                host, HERE / "gateway.py", 8588, modules=(c4.WEBHOOKS / "receiver.py",)
            ) as provider:
                measured = c4.scenario(app, db, arm, keys, current, dict(forecasts=forecasts))
                count = sum(len(measured["profiles"][p]["plans"]) for p in measured["schedule"])
                require("preview/stock", trace(provider), [])
                grade["previews"][str(current)] = dict(count=count, archive=pin["runs"][str(current)]["archive"])
                dump(out / "progress.json", grade)
        for current, profile in c4.SCHEDULE:
            with restore(current) as db, receivers(host) as (sink, provider):
                case = c4.run_case(app, db, sink, arm, keys, current, profile)
                grade["cases"][f"r{current}-{profile}"] = case
                if profile in ("split", "abort"):
                    require("inactive/stock", trace(provider), [])
                dump(out / "progress.json", grade)
    return dict(grade, kind="passed")


def main():
    """Report build, setup, diagnostic and named behavioral outcomes separately."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=c4.ARMS)
    parser.add_argument("root", type=Path)
    parser.add_argument("previous", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--feed", type=Path)
    parser.add_argument("--only", nargs="+", choices=[*CASES, "owner", "abort"])
    args = parser.parse_args()
    args.out.mkdir(parents=True)
    result = dict(kind="setup")
    try:
        result = qualify(args.arm, args.root, args.previous, args.out, args.feed, args.only)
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
