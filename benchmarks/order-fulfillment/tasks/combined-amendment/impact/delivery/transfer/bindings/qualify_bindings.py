"""Qualify compact request and input bindings on the frozen durable C5 reference."""

import argparse
from dataclasses import replace
from pathlib import Path
import shutil
import sys

REPLAY = Path(__file__).resolve().parent
sys.path.insert(0, str(REPLAY.parent))
from qualify_c5 import (
    CASES, GATEWAY, HERE, c2, c3, c4, check, dump, prior, read_json, receivers, require, sha, trace, upgrade,
)

MANIFEST = "1fabc65001289725cda9e7cca27d1f423059a20c012a965397e80ae7a920e5ba"


def qualify(root, previous, out, feed, subset):
    """Verify C5 ancestry, upgrade a private copy and run each schedule on its original database."""
    arm = "cohesive"
    pin = c4.inputs(root, arm)
    durable = HERE / "durable"
    for base in (HERE, durable):
        frozen = read_json(base / "results.json")
        for path, digest in frozen["inputs"].items():
            if sha(base / path) != digest:
                raise ValueError(f"Changed C5 input: {path}")
    parent = c2.parent.digest(previous / "reference")
    if parent != frozen["references"][arm]["source"]:
        raise ValueError("Expected the exact durable Process reference")
    work = out / "reference"
    shutil.copytree(previous / "reference", work)
    upgrade(work, feed, frozen["sdk"][:8], MANIFEST)
    prior.i8.intake.history.overlay(work, REPLAY / "cohesive.patch")
    return measure(work, root, out, pin, parent, subset)


def measure(work, root, out, pin, parent, subset):
    """Run the original stock, preview and customer checks after staging an immutable application."""
    arm = "cohesive"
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
    parser.add_argument("root", type=Path)
    parser.add_argument("previous", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--feed", type=Path, required=True)
    parser.add_argument("--only", nargs="+", choices=[*CASES, "owner", "abort"])
    args = parser.parse_args()
    args.out.mkdir(parents=True)
    result = dict(kind="setup")
    try:
        result = qualify(args.root, args.previous, args.out, args.feed, args.only)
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
