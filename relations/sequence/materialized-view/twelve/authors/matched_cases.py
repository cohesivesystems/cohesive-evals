"""Mirror the six archived Cohesive cases on two layouts of one pinned SDK."""
import argparse
from pathlib import Path
import random

from blind.design import LABELS, expected, locations
from blind_grade import BLIND, inject, observe, replace
from blind_replay import corrected
from cohesive_evals.evidence import read_json, sha
from evaluate import HOLDOUT, evaluate
from participant import files
from reader import original
from repair_grade import EXTRA
from repair_report import checked_grade

SEED = 244
LAYOUTS = ("v3", "v4")
GROUP = ".GroupDependenciesByRoot()"


def schedule(calibration):
    """Shuffle source order and balance which layout runs first, including on clean controls."""
    prior = read_json(BLIND / "results.json")
    if files(calibration / "new-candidate/lib") != read_json(BLIND.parent / "readers/results.json")["libraries"]["candidate"]:
        raise ValueError("Different replay feed")
    rows = [r for r in prior["runs"] if r["provider"] == "gpt" and r["arm"] in ("parent", "candidate")]
    rng = random.Random(SEED)
    rng.shuffle(rows)
    first = {False: list(LAYOUTS), True: list(LAYOUTS) * 2}
    for orders in first.values():
        rng.shuffle(orders)
    cases = []
    for n, row in enumerate(rows, 1):
        case = prior["cases"][row["clean"]]
        labels = case["labels"]
        path = BLIND / case["filename"]
        if sha(path) != row["initial"] or inject(original(row), labels) != path.read_text():
            raise ValueError("Changed archived case")
        start = first[bool(labels)].pop()
        order = list(LAYOUTS if start == "v3" else reversed(LAYOUTS))
        cases.append(dict(pair=n, trial=row["trial"], arm=row["arm"], writer=row["writer"],
                          labels=labels, clean=row["clean"], initial=row["initial"], order=order,
                          images=row["gradeImages"]))
    if len(cases) != 6:
        raise ValueError("Expected six paired sources")
    return cases


def source(case, layout, labels):
    """Normalize chaining on one line so only the opt-in call differs within a pair."""
    text = inject(original(case), labels)
    if case["arm"] == "candidate":
        text = replace(text, GROUP, "").replace("\n            \n            .Open(", "\n            .Open(")
    if layout == "v4":
        text = replace(text, ".Open(", GROUP + ".Open(")
    if layout not in LAYOUTS or text.count(GROUP) != int(layout == "v4"):
        raise ValueError("Unexpected layout")
    return text


def grade(layout, path, output, runtime, calibration):
    """Use the same corrected database scorer and grouped-capable SDK on both sides."""
    return evaluate(layout, path, output, runtime, calibration / "new-candidate", holdout=True,
                    scorer=corrected, extra_checks=EXTRA)


def controls(root, case, layout, runtime, calibration, *, isolated=False, execute=False):
    """Require observed symptoms for every archived input before admitting either layout."""
    folder = root / "controls" / str(case["pair"]) / layout
    variants = {"clean": [], "input": case["labels"]}
    if isolated:
        variants = {key: [key] for key in LABELS}
    results = {}
    for name, labels in variants.items():
        path = folder / (name + ".cs")
        target = folder / ("clean" if not labels else name)
        text = source(case, layout, labels)
        if execute:
            folder.mkdir(parents=True, exist_ok=True)
            if not path.exists():
                path.write_text(text)
            if not target.exists():
                grade(layout, path, target, runtime, calibration)
        record = checked_grade(target, layout, path, case["images"], HOLDOUT + EXTRA)
        if (path.read_text() != text or record["kind"] != ("behavior" if labels else "passed")
                or observe(record) != expected(labels)):
            raise ValueError(f"Unexpected control at {path}")
        results[name] = record
    if not isolated:
        results["sites"] = locations((folder / "input.cs").read_text(), case["labels"])
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("root", "runtime", "calibration"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--lane", nargs=2, type=int, default=(0, 1))
    parser.add_argument("--isolated", action="store_true")
    args = parser.parse_args()
    index, count = args.lane
    for case in schedule(args.calibration)[index::count]:
        for layout in case["order"]:
            controls(args.root, case, layout, args.runtime, args.calibration,
                     isolated=args.isolated, execute=True)
            print(case["pair"], layout, case["labels"], flush=True)
