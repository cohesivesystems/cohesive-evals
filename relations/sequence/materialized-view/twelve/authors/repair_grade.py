"""Calibrate old-owner loss and execute regression cases in the isolated Load Search grader."""
import argparse
import json
from pathlib import Path

from campaign import HERE
from cohesive_evals.evidence import read_json, sha
from evaluate import evaluate
from reader import assignment, folder_for, original
from repair.scoring import validate_steps
from typescript_compare import substitute

REPAIR = HERE / "repair"
PROBE = [["2", "B", "1", "2", ""], ["2", "C", "1", "", "2"]]


def mutate(source):
    """Discard the old image on updates while retaining inserts and deletes."""
    text = source.read_text()
    if "view.ApplyAsync(before, after)" in text:
        old, new = "view.ApplyAsync(before, after)", "view.ApplyAsync(after is null ? before : null, after)"
    elif "[before, after]" in text:
        old, new = "[before, after]", "[after ?? before]"
    else:
        old, new = "{ before, after }", "{ after ?? before }"
    if old not in text:
        raise ValueError(f"Missing mutation site in {source}")
    return text.replace(old, new, 1)


def test_program(steps):
    """Validate the closed test vocabulary before generating any C# literals."""
    validate_steps(steps)
    rows = []
    for item, target, *want in steps:
        rows.append(f'("{item}", "{target}", [{", ".join(map(json.dumps, want))}])')
    return (REPAIR / "Test.cs.txt").read_text().replace("STEPS", ",\n".join(rows))


def run_case(arm, source, output, runtime, calibration, steps=None):
    """Grade the implementation independently or add an executable test before the shared updates."""
    def insert(program):
        """Reset after the participant assertions so the remaining checks see their original fixture."""
        marker = '    Next("shared");'
        substitute(program, (marker, test_program(steps) + marker))

    if (output / "grade.json").exists():
        cached = read_json(output / "grade.json")
        if cached["source"] != sha(source) or cached["arm"] != arm:
            raise ValueError(f"Changed source in {output}")
        return cached
    return evaluate(arm, source, output, runtime, calibration / ("new-" + arm),
                    holdout=True, scorer=insert if steps else None)


def fixture(root, cell):
    """Return the common mutant path for this matched pair."""
    path = original(cell)
    return root / "fixtures" / str(cell["trial"]) / (cell["arm"] + path.suffix)


def calibrate(root, runtime, calibration, trial):
    """Require the exact published stale state and a passing clean replay in every pair."""
    for block in assignment():
        for cell in block:
            if cell["trial"] != trial or cell["provider"] != "gpt":
                continue
            arm = cell["arm"]
            source = original(cell)
            broken = fixture(root, cell)
            broken.parent.mkdir(parents=True, exist_ok=True)
            broken.write_text(mutate(source))
            for variant, path in (("broken", broken), ("clean", source)):
                output = broken.parent / f"{arm}-{variant}"
                record = run_case(arm, path, output, runtime, calibration, PROBE)
                print(trial, arm, variant, record["kind"], flush=True)
                if variant == "clean":
                    if record["kind"] != "passed":
                        raise ValueError(record)
                elif (record["kind"] != "behavior" or record["verdicts"]["failed"] != "collections"
                      or record["verdicts"]["reason"] != "regression step 1: 12|2|/12|2|2"):
                    raise ValueError(record)


EXTRA = ("owner-rollback", "owner-return")


def recovery(program):
    """Add independent rollback, retry, replay and return moves on other child types."""
    marker = "    passed.Add(check);\n    Console.WriteLine"
    substitute(program, (marker, (REPAIR / "Recovery.cs.txt").read_text() + marker))


def verify(arm, source, output, runtime, calibration):
    """Run the extended checks independently of the participant's test or diagnosis."""
    return evaluate(arm, source, output, runtime, calibration / ("new-" + arm),
                    holdout=True, scorer=recovery, extra_checks=EXTRA)


def baseline(root, runtime, calibration, trial):
    """Validate the extended schedule against each unmodified matched source."""
    for block in assignment():
        for cell in block:
            if cell["trial"] != trial or cell["provider"] != "gpt":
                continue
            source = original(cell)
            arm = cell["arm"]
            output = fixture(root, cell).parent / (arm + "-recovery")
            record = verify(arm, source, output, runtime, calibration)
            print(trial, arm, record["kind"], flush=True)
            if record["kind"] != "passed":
                raise ValueError(record)


def partial_controls(root, runtime, calibration):
    """Check that losing the earlier owner only on events or notes fails the extra checks."""
    cell, = [item for block in assignment() for item in block if item["trial"] == 1
             and item["arm"] == "csharp" and item["provider"] == "gpt"]
    for child, expected in zip(("TrackingEvent", "DispatchNote"), EXTRA, strict=True):
        path = root / (child + ".cs")
        path.write_bytes(original(cell).read_bytes())
        selector = f"present.OfType<{child}>()"
        substitute(path, (selector, selector + ".TakeLast(1)"))
        grade = verify("csharp", path, root / child, runtime, calibration)
        if grade["kind"] != "behavior" or grade["verdicts"]["failed"] != expected:
            raise ValueError(grade)
        print(child, expected, flush=True)


def participant_test(folder):
    """Return safe, compilable test data or None. Score test quality separately from syntax."""
    try:
        steps = read_json(folder / "answer.json")["test"]
        test_program(steps)
        return steps
    except (FileNotFoundError, KeyError, ValueError, TypeError, RecursionError):
        return None


def submissions(root, runtime, calibration, lane, lanes):
    """Partition grading by slot and independently replay each test on all three code versions."""
    cells = [cell for block in assignment() for cell in block]
    for cell in cells[lane::lanes]:
        folder = folder_for(root, cell)
        source = original(cell)
        repaired = folder / ("submission" + source.suffix)
        if not repaired.exists() or (folder / "graded").exists():
            continue
        output = folder / "grade"
        if not (output / "grade.json").exists():
            verify(cell["arm"], repaired, output, runtime, calibration)
        steps = participant_test(folder)
        if steps:
            for variant, path in (("clean", source), ("broken", fixture(root, cell)), ("repair", repaired)):
                run_case(cell["arm"], path, folder / ("test-" + variant), runtime, calibration, steps)
        (folder / "graded").touch()
        print(folder.relative_to(root), read_json(output / "grade.json")["kind"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("root", "runtime", "calibration"):
        parser.add_argument(arg, type=lambda path: Path(path).resolve())
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--calibrate", type=int, choices=(1, 2, 3))
    mode.add_argument("--partial", action="store_true")
    mode.add_argument("--baseline", type=int, choices=(1, 2, 3))
    mode.add_argument("--lane", nargs=2, type=int, metavar=("INDEX", "COUNT"))
    args = parser.parse_args()
    paths = args.root, args.runtime, args.calibration
    if args.calibrate:
        calibrate(*paths, args.calibrate)
    elif args.partial:
        partial_controls(*paths)
    elif args.baseline:
        baseline(*paths, args.baseline)
    else:
        submissions(*paths, *args.lane)
