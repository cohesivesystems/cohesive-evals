"""Stage hidden faults and verify each scenario on real databases before dispatch."""
import argparse
import json
from pathlib import Path

from blind.design import LABELS, design, expected
from campaign import ARMS, HERE
from cohesive_evals.evidence import read_json, sha
from evaluate import evaluate
from reader import assignment, folder_for, original
from repair_grade import EXTRA, mutate, recovery
from typescript_compare import substitute

BLIND = HERE / "blind"
CASES = design(ARMS)


def replace(text, old, new):
    """Reject ambiguous mutation sites or incompatible source revisions."""
    if text.count(old) != 1:
        raise ValueError(old)
    return text.replace(old, new)


def inject(path, labels):
    """Change independent ordering and delivery behavior while preserving the original interface."""
    text = mutate(path) if "move" in labels else path.read_text()
    if "order" in labels:
        if ".OrderBy(i => i.Sequence)" in text:
            text = replace(text, ".OrderBy(i => i.Sequence)", "")
        elif ".OrderBy(s => s.Sequence)" in text:
            text = replace(text, ".OrderBy(s => s.Sequence)", ".OrderByDescending(s => s.Sequence)")
        else:
            text = replace(text, "order by sequence,id", "order by sequence desc,id")
    if not {"arrival", "rollback"}.intersection(labels):
        return text
    if path.suffix == ".cs":
        header = "Task ApplyAsync<T>(T? before, T? after) where T : class"
        if "public " + header + " => " in text:
            start, rest = text.split("public " + header + " => ")
            call, end = rest.split(";", 1)
            text = start + "public async " + header + "\n    {\n        await " + call + ";\n    }" + end
        marker = header + "\n    {"
        code = ""
        if "arrival" in labels:
            code += "\n        if (before is null && after is Facility) return;"
        if "rollback" in labels:
            code += """
        if (before is TrackingEvent prior && after is TrackingEvent next && prior.LoadId != next.LoadId)
        {
            await ApplyAsync<T>(before, null);
            await ApplyAsync<T>(null, after);
            return;
        }"""
    else:
        marker = "async apply(change: Change): Promise<void> {"
        if "apply(change: Change) {" in text:
            text = replace(text, "apply(change: Change) {", marker)
        else:
            call = "store.transaction(() => execute(store, refresh(change)))"
            text = replace(text, "apply: (change: Change) => " + call,
                           marker + "\n      return " + call + ";\n    }")
        code = ""
        if "arrival" in labels:
            code += '\n      if (change.kind === "Facility" && !change.before) return;'
        if "rollback" in labels:
            code += """
      if (change.kind === "TrackingEvent" && change.before && change.after
          && change.before.LoadId !== change.after.LoadId) {
        await this.apply({ ...change, after: null });
        return this.apply({ ...change, before: null });
      }"""
    return replace(text, marker, marker + code)


def instrument(program):
    """Observe the four leads without short-circuiting and run the independent recovery checks."""
    recovery(program)
    marker = '    Next("collections");'
    substitute(program, (marker, marker + "\n" + (BLIND / "Observe.cs.txt").read_text()),
               ("new { passed, failed = (string?)null }", "new { passed, failed = (string?)null, observed }"))


def observe(grade):
    """Keep incomplete and operational outcomes distinct from measured symptoms."""
    verdict = grade.get("verdicts", {})
    if "observed" in verdict:
        return verdict["observed"]
    if verdict.get("failed") == "collections":
        try:
            value = json.loads(verdict["reason"])
        except (KeyError, ValueError):
            return None
        return value if isinstance(value, dict) else None
    return None


def run(arm, source, output, runtime, calibration):
    """Grade a frozen source in a disconnected environment with the qualified replay feeds."""
    return evaluate(arm, source, output, runtime, calibration / ("new-" + arm),
                    holdout=True, scorer=instrument, extra_checks=EXTRA)


def fixture(root, cell):
    """Share the same hashed input for both readers in a pair."""
    return root / "fixtures" / str(cell["trial"]) / cell["arm"]


def calibrate(root, runtime, calibration, trial, *, isolated=False):
    """Confirm the clean baseline and exact combined symptoms for every assigned source."""
    for block in assignment():
        for cell in block:
            if cell["trial"] != trial or cell["provider"] != "gpt":
                continue
            arm = cell["arm"]
            source = original(cell)
            directory = fixture(root, cell)
            directory.mkdir(exist_ok=True, parents=True)
            variants = [("clean", ()), ("input", CASES[arm][trial - 1])]
            if isolated:
                # Exercise assertions against single faults, including on originally clean inputs.
                variants = [(label, (label,)) for label in LABELS]
            for variant, labels in variants:
                path = directory / (variant + source.suffix)
                path.write_text(inject(source, labels))
                output = directory / variant
                if (output / "grade.json").exists():
                    grade = read_json(output / "grade.json")
                    if grade["source"] != sha(path):
                        raise ValueError("Changed case")
                else:
                    grade = run(arm, path, output, runtime, calibration)
                valid = observe(grade) == expected(labels) and grade["kind"] == ("behavior" if labels else "passed")
                print(trial, arm, variant, labels, grade["kind"], valid, flush=True)
                if not valid:
                    print(grade.get("verdicts"), flush=True)


def submissions(root, runtime, calibration, lane, count):
    """Grade each finished submission once on a disjoint subset of the frozen schedule."""
    cells = [cell for block in assignment() for cell in block]
    for cell in cells[lane::count]:
        folder = folder_for(root, cell)
        output = folder / "grade"
        source = folder / ("submission" + original(cell).suffix)
        if source.is_file() and not (output / "grade.json").exists():
            grade = run(cell["arm"], source, output, runtime, calibration)
            print(folder.relative_to(root), grade["kind"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "runtime", "calibration"):
        parser.add_argument(name, type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--calibrate", type=int, choices=(1, 2, 3))
    mode.add_argument("--lane", nargs=2, type=int, metavar=("INDEX", "COUNT"))
    parser.add_argument("--isolated", action="store_true")
    args = parser.parse_args()
    paths = args.root.resolve(), args.runtime.resolve(), args.calibration.resolve()
    if args.calibrate:
        calibrate(*paths, args.calibrate, isolated=args.isolated)
    else:
        submissions(*paths, *args.lane)
