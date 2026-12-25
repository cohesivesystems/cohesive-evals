"""Exercise the C1 upgrade and all C2 commitments with a graded C3 binary on separate restores."""

import argparse
from dataclasses import replace
import json
from pathlib import Path

from qualify_c3 import HERE, SCHEDULE, c2, dump, inputs, policy, read_json, require


def recheck(first, second, work):
    """Return the inherited observations, raising on source drift, fixture or behavioral failure."""
    grade = read_json(work / "result.json")
    arm = grade["arm"]
    parent = inputs(second, arm)
    source = work / "reference"
    if grade["kind"] != "passed" or grade["source"] != c2.parent.digest(source):
        raise ValueError("A passing C3 grade and its exact source are required")
    if grade["priorSource"] != parent["source"]:
        raise ValueError("Unexpected C2 application")
    handoff = read_json(first / "handoff.json")
    if handoff["arm"] != arm or c2.parent.digest(first / "parent") != handoff["source"]:
        raise ValueError("Unexpected C1 handoff")
    keys = handoff["keys"]
    committed = {}
    with c2.compiled(source, arm) as (host, runtime, tokens):
        args = ("env", "AMENDMENT_POLICY=" + json.dumps(policy("base")), *runtime.program)
        runtime = replace(runtime, program=args)
        with c2.i7.external_service(host, HERE / "witness.py", 8587) as sink:
            with c2.parent.carried_database(host, first / "parent.dump", handoff["parent"]):
                upgraded = replace(runtime, program=("env", "Coverage__Manifest=" + c2.manifest(9), *args))
                regression = c2.c1.exercise(host, upgraded, tokens, keys)
            for current in SCHEDULE:
                run = grade["runs"][str(current)]
                seal = parent["runs"][str(current)]
                require("parent", run["parent"], seal["archive"])
                base = second / f"r{current}.dump", run["parent"]
                plans = run["profiles"]["base"]["plans"]
                predictions = {key: plan["preview"] for key, plan in plans.items()}
                receipts = c2.compare_commits((host, runtime, tokens), base, keys, current, predictions)
                require("inherited/assignments", receipts, seal["committed"])
                committed.update(receipts)
            require("inherited/calls", c2.first.trace(sink), [])
    return dict(source=grade["source"], upgrade=regression, assignments=committed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("handoff", type=Path)
    parser.add_argument("c2", type=Path)
    parser.add_argument("c3", type=Path)
    args = parser.parse_args()
    result = recheck(args.handoff, args.c2, args.c3)
    dump(args.c3 / "inherited.json", result)
    print(result)
