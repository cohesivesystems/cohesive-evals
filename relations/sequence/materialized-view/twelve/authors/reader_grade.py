"""Grade the reader edit by changing only expected facility values in the 14-check schedule."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from campaign import ARMS
from reader import READERS, assignment, original
from cohesive_evals.evidence import read_json
from evaluate import evaluate
from repeat import reference
from typescript_compare import substitute


def facility_ids(program):
    """Keep source names distinct from identifiers, including later renames and missing targets."""
    substitute(program, ('new(id, 3, "Dock")', 'new(id, 3, "x")'),
               ('new("b", 1, "Dock")', 'new("b", 1, "x")'),
               ('new("A", 3, "Dock")', 'new("A", 3, "x")'),
               ('FacilityName = "Yard"', 'FacilityName = "x"'),
               ('new("a", 1, "Pier")', 'new("a", 1, "late")'))


def grade(arm, source, output, runtime, calibration):
    """Use the exact same per-arm SDK library sets as the prior qualified replay."""
    return evaluate(arm, source, output, runtime, calibration / ("new-" + arm),
                    holdout=True, scorer=facility_ids)


def missing_target_control(root, runtime, calibration):
    """Reject a direct foreign-key copy when the referenced facility is still missing."""
    with TemporaryDirectory() as tmp:
        source = reference("csharp", Path(tmp))
        substitute(source, ("facilities.GetValueOrDefault(s.FacilityId)", "s.FacilityId"))
        result = grade("csharp", source, root / "csharp-unchecked", runtime, calibration)
        if result["kind"] != "behavior" or result["verdicts"]["failed"] != "collections":
            raise ValueError(result)


def calibrate(root, runtime, calibration):
    """Exercise correct edits and omissions before any submitted edits are evaluated."""
    missing_target_control(root, runtime, calibration)
    for arm in ARMS:
        with TemporaryDirectory() as tmp:
            source = reference(arm, Path(tmp))
            if arm == "csharp":
                target = "facilities.GetValueOrDefault(s.FacilityId)"
                change = "facilities.ContainsKey(s.FacilityId) ? s.FacilityId : null"
            elif arm in ("parent", "candidate"):
                target = "i.FacilityName, facilities, f => f.Name"
                change = "i.FacilityName, facilities, f => f.Id"
            else:
                target = "facilities.get(s.facility_id) ?? null"
                change = "facilities.has(s.facility_id) ? s.facility_id : null"
            for mode in ("unchanged", "correct"):
                if mode == "correct":
                    substitute(source, (target, change))
                output = root / (arm + "-" + mode)
                record = grade(arm, source, output, runtime, calibration)
                print(arm, mode, record["kind"], flush=True)
                if mode == "unchanged":
                    if record["kind"] != "behavior" or record["verdicts"]["failed"] != "collections":
                        raise ValueError(record)
                elif record["kind"] != "passed":
                    raise ValueError(record)


def scenario(program):
    """Append the exact prediction scenario to the original pre-edit checks."""
    marker = "    passed.Add(check);\n    Console.WriteLine"
    substitute(program, (marker, (READERS / "Scenario.cs.txt").read_text() + marker))


def replay(root, runtime, calibration, trial):
    """Verify expected outputs and affected sets on each original before interpreting reader scores."""
    for block in assignment():
        for cell in block:
            if cell["trial"] != trial or cell["provider"] != "gpt":
                continue
            arm = cell["arm"]
            output = root / str(trial) / ("original-" + arm)
            record = evaluate(arm, original(cell), output, runtime, calibration / ("new-" + arm),
                              scorer=scenario, extra_checks=("prediction",))
            print(trial, arm, record["kind"], flush=True)
            if record["kind"] != "passed":
                raise ValueError(record)


def grade_available(root, runtime, calibration):
    """Grade each frozen code file once, leaving missing submissions unclassified."""
    for dispatch in sorted(root.glob("[123]/*/dispatch.json")):
        arm = read_json(dispatch)["arm"]
        folder = dispatch.parent
        source = folder / ("submission.cs" if arm in ARMS[:3] else "submission.ts")
        output = folder / "grade"
        if source.is_file() and not (output / "grade.json").exists():
            result = grade(arm, source, output, runtime, calibration)
            print(folder.name, result["kind"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("runtime", type=Path)
    parser.add_argument("calibration", type=Path)
    parser.add_argument("--calibrate", action="store_true")
    parser.add_argument("--replay", type=int, choices=(1, 2, 3))
    args = parser.parse_args()
    action = calibrate if args.calibrate else grade_available
    paths = args.root.resolve(), args.runtime.resolve(), args.calibration.resolve()
    if args.replay:
        replay(*paths, args.replay)
    else:
        action(*paths)
