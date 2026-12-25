"""Stage each direct P1 successor and grade it against its predecessor's own frozen stores."""

import argparse
from contextlib import nullcontext
from pathlib import Path
import shutil
import subprocess
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import qualify_routing as p1
from alchemy import qualify_alchemy as native
import verify_race as race

REPORTS = {"cohesive": "atomic/results.json", "conventional": "conventional-results.json",
           "alchemy": "alchemy/results.json"}


def control(host, nodes, north, prior):
    """Prove that the earlier references still permit both actions in each ordering."""
    p1.configure(host, p1.SOUTH, p1.NORTH)
    with p1.v1.serve(host, site="A"):
        p1.recover(host, nodes, {p1.NORTH: north, p1.SOUTH: []}, p1.NORTH, "legacy")
        first = race.create(host)
        p1.v1.equal("cancel", race.cancelled(first), race.cancel(host, first))
        # Require the exact unwanted successes. A 500 or setup failure is inconclusive.
        accepted = p1.v1.post(host, p1.reservation(first), p1.INTENT)
        p1.v1.equal("unprotected-admit", (202, None), accepted)
        p1.committed("unprotected-wire", nodes[p1.SOUTH], [], first)
        p1.lose_next(nodes[p1.SOUTH], 1)
        second = p1.admit(host)
        p1.v1.within("second-commit", lambda: p1.v1.ledger(nodes[p1.SOUTH]),
                     lambda rows: len(rows) == 2 and rows[-1][1] == second)
        p1.v1.equal("pending", (200, p1.PENDING), p1.v1.app(host, p1.reservation(second)))
        cancelled = race.cancel(host, second)
        p1.v1.equal("unprotected-cancel", race.cancelled(second), cancelled)
        return dict(kind="detected", admissionAfterCancellation=accepted[0], cancellationWhilePending=cancelled[0])


def stage(arm, original, output, report):
    """Check source and migration identity, then add just the race patch in a clean directory."""
    tree = original if arm == "alchemy" else original / p1.PROJECT
    if p1.files(tree) != report["application"]:
        raise ValueError("Changed P1 source")
    if arm == "conventional" and p1.sha(original / "routing.sql") != report["inputs"]["routing.sql"]:
        raise ValueError("Changed conventional migration")
    if arm == "cohesive" and p1.sha(original / "routing.sql") != (
            "df58a71c5e4b51b767af328349ed4578f9cf6fe79e4435feaedd00b9e4f3b51f"):
        raise ValueError("Changed atomic migration")
    work = output / "work"
    shutil.copytree(original, work)
    subprocess.run(["git", "apply", "--no-index", str(HERE / (arm + ".patch"))], cwd=work, check=True)
    return work


def qualify(arm, original, handoff, output):
    """Use a private database per case. Keep infrastructure faults apart from behavioral failures."""
    report = p1.read_json(p1.HERE / REPORTS[arm])
    pin = p1.read_json(handoff / "pin.json")
    if report["handoff"] != pin:
        raise ValueError("Expected the archived P1 handoff")
    output.mkdir(parents=True)
    work = stage(arm, original, output, report)
    archive = p1.TASKS / "payment/evidence" / arm
    runtime = nullcontext()
    if arm == "alchemy":
        archive = handoff.parent / "single"
        native.previous(archive, report["image"])
        runtime = native.native(report["image"])
    with runtime:
        if arm == "alchemy":
            with p1.v1.compiled_host(work) as (host, build):
                native.build_tests(host, build)
        with patch.object(p1, "exercise", control):
            old = p1.grade(original, archive, handoff, pin)
        p1.dump(output / "control.json", old)
        if old["kind"] != "detected":
            raise RuntimeError(old)
        print(arm, "predecessor control detected", flush=True)
        result = race.grade(work, archive, handoff, pin)
        p1.dump(output / "grade.json", result)
        if result["kind"] != "passed":
            raise RuntimeError(result)
    inputs = ("task.md", arm + ".patch", "qualify_race.py", "verify_race.py", "../qualify_routing.py",
              "../observed_provider.py", "../south.py", "../" + REPORTS[arm])
    p1.dump(output / "results.json", dict(arm=arm, handoff=pin, control=old, result=result,
        inputs={name: p1.sha(HERE / name) for name in inputs}))
    print(arm, result, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=REPORTS)
    for argument in ("original", "handoff", "output"):
        parser.add_argument(argument, type=Path)
    options = parser.parse_args()
    qualify(options.arm, options.original.resolve(), options.handoff.resolve(), options.output.resolve())
