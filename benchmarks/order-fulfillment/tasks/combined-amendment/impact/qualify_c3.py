"""Qualify C3 on per-arm C2 restores, tracking calls, physical writes and policy replacement."""

import argparse
from dataclasses import replace
import json
from pathlib import Path
import shutil

from impact_checks import BASE, HERE, SCHEDULE, observe, policy, prior, require
import qualify_c2 as c2
from cohesive_evals.evidence import dump, read_json, sha
from sdk_release import upgrade

MANIFEST = "49f7abb414c73b5bd192d17c6082c3863a7ff75dd53158eccfab9c5b96c0b7ff"
CONTROLS = {"preference": "cohesive", "leak": "alchemy", "owner": "conventional",
            "write": "conventional", "probe": "cohesive"}


def inputs(root, arm):
    """Bind each C2 source to its own two output archives and committed assignment witnesses."""
    grade = read_json(root / "result.json")
    sealed = read_json(c2.HERE / "results.json")["references"][arm]
    if grade["arm"] != arm or grade["kind"] != "passed" or grade["source"] != sealed["source"]:
        raise ValueError("Unexpected C2 grade")
    if c2.parent.digest(root / "reference") != grade["source"]:
        raise ValueError("Unexpected C2 application")
    for current in SCHEDULE:
        run = grade["runs"][str(current)]
        if sha(root / f"r{current}.dump") != run["archive"]:
            raise ValueError("Unexpected C2 database")
        for case in prior.CASES:
            if case.current == current:
                key = run["forecasts"][case.label]["orderId"]
                expected = prior.expected(key, case)
                if run["forecasts"][case.label] != expected or run["committed"][case.label] != expected["after"]:
                    raise ValueError("Invalid C2 assignment evidence")
    return grade


def prepare(root, arm, work, feed, control):
    """Patch a clean copy, using the verified W10 feed only for the Cohesive reference."""
    shutil.copytree(root / "reference", work)
    if arm == "cohesive":
        # The C2 archive includes two unused packages outside W10's dependency closure.
        for name in ("Cohesive.AI", "Cohesive.Adapters.Cosmos"):
            (work / "packages" / f"{name}.0.1.0-eval.9c40c031.nupkg").unlink()
        upgrade(work, feed, "9c40c031", MANIFEST)
    prior.i8.intake.history.overlay(work, HERE / (arm + ".patch"))
    if control:
        prior.i8.intake.history.overlay(work, HERE / "controls" / (control + ".patch"))


def evidence(host, tokens, keys, current):
    """Check C1 stock, overrides, issue evidence and coverage around each forecast batch."""
    prior.history(host, tokens, keys, current, dict(
        warehouse="west" if current == 9 else "east", protectedBy="operator-a"))


def measure(app, db, sink, arm, keys, current, profile, baseline):
    """Keep normal startup polls outside the read window and require the old C2 response too."""
    host, runtime, tokens = app
    args = ("env", "AMENDMENT_POLICY=" + json.dumps(policy(profile)), *runtime.program)
    with c2.running(host, replace(runtime, program=args), current) as feeds:
        evidence(host, tokens, keys, current)
        snapshot = c2.witness(db, arm)
        counts = [len(c2.first.trace(feed)) for feed in feeds]
        require("inherit/preview", prior.inspect(host, tokens, keys, current), baseline["forecasts"])
        plans = observe(host, tokens, keys, current, profile)
        calls = [len(c2.first.trace(feed)) - count for feed, count in zip(feeds, counts, strict=True)]
        c2.check_silence(snapshot, c2.witness(db, arm), calls)
        require("impact/calls", c2.first.trace(sink), [["POST", "/canary"]])
        evidence(host, tokens, keys, current)
    return dict(plans=plans, checked=sorted(snapshot), feedCalls=calls)


def scenario(app, db, arm, keys, current, baseline):
    """Run policy changes against the same database. A witness must see its own probe first."""
    host = app[0]
    runs = {}
    with c2.i7.external_service(host, HERE / "witness.py", 8587) as sink:
        c2.c1.command(host, "curl", "-qsS", "-X", "POST", BASE + "canary")
        canary = [["POST", "/canary"]]
        if c2.first.trace(sink) != canary:
            raise RuntimeError("Downstream witness unavailable")
        for profile in SCHEDULE[current]:
            answer = measure(app, db, sink, arm, keys, current, profile, baseline)
            if profile in runs:
                require("restart/" + profile, answer, runs[profile])
            runs[profile] = answer
        traffic = c2.first.trace(sink)
        require("impact/calls", traffic, canary)
    return dict(profiles=runs, attempts=traffic[1:], schedule=SCHEDULE[current])


def qualify(root, arm, output, feed, control):
    """Retain the main continuation separately from the disposable second-decision branch."""
    grade = inputs(root, arm)
    work = output / "reference"
    prepare(root, arm, work, feed, control)
    results = {}
    with c2.compiled(work, arm) as app:
        for current in SCHEDULE:
            path = f"r{current}.dump"
            baseline = grade["runs"][str(current)]
            keys = read_json(root / "keys.json") if (root / "keys.json").exists() else None
            if keys is None:
                keys = read_json(c2.HERE.parent / "results.json")["references"][arm]["repeat"]["handoff"]["keys"]
            if any(row["orderId"] != keys[prior.i8.POST] for row in baseline["forecasts"].values()):
                raise ValueError("Supply C1 partner IDs in keys.json beside the regenerated C2 grade")
            with c2.parent.carried_database(app[0], root / path, baseline["archive"], output / path) as db:
                result = scenario(app, db, arm, keys, current, baseline)
            results[str(current)] = result | dict(parent=baseline["archive"], archive=sha(output / path))
    return dict(arm=arm, kind="passed", priorSource=grade["source"], source=c2.parent.digest(work), runs=results)


def main():
    """Record setup, compilation and independent behavioral failures as different outcomes."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=("conventional", "cohesive", "alchemy"))
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--feed", type=Path)
    parser.add_argument("--control", choices=CONTROLS)
    args = parser.parse_args()
    if (args.arm == "cohesive") != bool(args.feed):
        parser.error("Only Cohesive requires the W10 feed")
    if args.control and CONTROLS[args.control] != args.arm:
        parser.error("Use the corresponding reference for this control")
    out = args.output.resolve()
    out.mkdir(parents=True)
    grade = dict(kind="setup")
    try:
        grade = qualify(args.root.resolve(), args.arm, out, args.feed, args.control)
    except c2.parent.BuildFailure as error:
        grade = dict(kind="build", detail=str(error))
    except c2.i7.prior.WrongObservation as error:
        grade = error.result
    finally:
        dump(out / "result.json", grade)
        print(args.arm, grade["kind"], grade.get("assertion", ""))
    raise SystemExit(grade["kind"] != "passed")


if __name__ == "__main__":
    main()
