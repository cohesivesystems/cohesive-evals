"""Repeat C3 on a disposable copy of its qualified Cohesive reference with a new evaluation SDK."""

import argparse
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import qualify_c3 as c3
from qualify_c3 import SCHEDULE, c2, dump, prior, read_json, sha, upgrade

MANIFEST = "5a363c53f750f69f0563c9f095305be6d766c7c5bc25ac86ec6973127390bf77"


def prepare(reference, work, feed, control):
    """Verify the original C3 application, relock only the copy and replace just the planner."""
    original = read_json(c3.HERE / "results.json")["references"]["cohesive"]["source"]
    if c2.parent.digest(reference) != original:
        raise ValueError("Expected the frozen C3 Cohesive reference")
    shutil.copytree(reference, work)
    upgrade(work, feed, "69646b81", MANIFEST)
    shutil.copyfile(HERE / "Impact.cs", work / "src/Fulfillment.Application/Impact.cs")
    if control:
        prior.i8.intake.history.overlay(work, c3.HERE / "controls" / (control + ".patch"))


def replay(first, second, reference, feed, out, control):
    """Drive the original C3 scenarios on their C2 inputs and retain both resulting archives."""
    baseline = c3.inputs(second, "cohesive")
    keys = read_json(first / "handoff.json")["keys"]
    work = out / "reference"
    prepare(reference, work, feed, control)
    runs = {}
    with c2.compiled(work, "cohesive") as app:
        for current in SCHEDULE:
            source = baseline["runs"][str(current)]
            if any(row["orderId"] != keys[prior.i8.POST] for row in source["forecasts"].values()):
                raise ValueError("Mismatched C1 and C2 orders")
            path = f"r{current}.dump"
            with c2.parent.carried_database(app[0], second / path, source["archive"], out / path) as db:
                result = c3.scenario(app, db, "cohesive", keys, current, source)
            runs[str(current)] = result | dict(parent=source["archive"], archive=sha(out / path))
    return dict(arm="cohesive", kind="passed", priorSource=baseline["source"],
                source=c2.parent.digest(work), runs=runs)


def main():
    """Run one positive or negative replay, keeping setup and build errors distinct from faults."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path, help="C1 handoff directory")
    parser.add_argument("second", type=Path, help="C2 grade directory")
    parser.add_argument("reference", type=Path, help="Frozen C3 reference source tree")
    parser.add_argument("feed", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--control", choices=[name for name, arm in c3.CONTROLS.items() if arm == "cohesive"])
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True)
    grade = dict(kind="setup")
    try:
        grade = replay(args.first, args.second, args.reference, args.feed, out, args.control)
    except c2.parent.BuildFailure as error:
        grade = dict(kind="build", detail=str(error))
    except c2.i7.prior.WrongObservation as error:
        grade = error.result
    finally:
        dump(out / "result.json", grade)
        print(grade["kind"], grade.get("assertion", ""))
    raise SystemExit(grade["kind"] != "passed")


if __name__ == "__main__":
    main()
