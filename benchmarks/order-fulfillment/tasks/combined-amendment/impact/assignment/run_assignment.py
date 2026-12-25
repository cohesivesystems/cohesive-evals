"""Qualify a single-execution assignment preview against the frozen C3 scenarios and first SDK replay."""

import argparse
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import qualify_c3 as c3
from check_inherited import recheck
from qualify_c3 import SCHEDULE, c2, dump, prior, read_json, sha, upgrade

MANIFEST = "6acdca410dfcb144f638138ca62278d7cdcc0802b2fd185b50fb6ae6e9245894"


def prepare(previous, work, feed, control):
    """Verify the earlier replay source, relock a copy and apply the selected application change."""
    original = read_json(c3.HERE / "replay/results.json")
    if c2.parent.digest(previous / "reference") != original["source"]:
        raise ValueError("Expected the first qualified SDK replay")
    shutil.copytree(previous / "reference", work)
    upgrade(work, feed, "c8fd7e9e", MANIFEST)
    shutil.copyfile(HERE / "Impact.cs", work / "src/Fulfillment.Application/Impact.cs")
    overlay = prior.i8.intake.history.overlay
    overlay(work, HERE / "assignment.patch")
    if control:
        overlay(work, HERE / f"{control}.patch")


def qualify(args, out):
    """Compare decoded responses, witnesses and parent archives before running live assignments."""
    parent = c3.inputs(args.second, "cohesive")
    keys = read_json(args.first / "handoff.json")["keys"]
    previous = read_json(args.previous / "result.json")
    work = out / "reference"
    prepare(args.previous, work, args.feed, args.control)
    runs = {}
    with c2.compiled(work, "cohesive") as app:
        for current in SCHEDULE:
            path = f"r{current}.dump"
            source = parent["runs"][str(current)]
            if any(row["orderId"] != keys[prior.i8.POST] for row in source["forecasts"].values()):
                raise ValueError("Mismatched C1 and C2 orders")
            with c2.parent.carried_database(app[0], args.second / path, source["archive"], out / path) as db:
                result = c3.scenario(app, db, "cohesive", keys, current, source)
            old = previous["runs"][str(current)]
            # Compare complete responses including the nested amendment preview, before deduplication.
            c3.require(f"replay/r{current}/schedule", list(result["schedule"]), old["schedule"])
            for key in ("profiles", "attempts"):
                c3.require(f"replay/r{current}/{key}", result[key], old[key])
            c3.require(f"replay/r{current}/parent", source["archive"], old["parent"])
            runs[str(current)] = result | dict(parent=source["archive"], archive=sha(out / path))
    return dict(arm="cohesive", kind="passed", priorSource=parent["source"],
                source=c2.parent.digest(work), runs=runs)


def main():
    """Keep setup, compilation and named behavior failures distinct for each disposable grade."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("first", "second", "previous", "feed", "out"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--control", choices=["preference", "probe"])
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True)
    result = dict(kind="setup")
    try:
        grade = qualify(args, out)
        dump(out / "result.json", grade)
        dump(out / "inherited.json", recheck(args.first, args.second, out))
        result = grade
    except c2.parent.BuildFailure as error:
        result = dict(kind="build", detail=str(error))
    except c2.i7.prior.WrongObservation as error:
        result = error.result
    finally:
        dump(out / "result.json", result)
        print(result["kind"], result.get("assertion", ""))
    raise SystemExit(result["kind"] != "passed")


if __name__ == "__main__":
    main()
