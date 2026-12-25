"""Run the original build, database and cold-read observer on the prepared defect controls."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from functools import partial
import argparse

from cohesive_evals.evidence import dump, read_json, sha
from evaluate import evaluate
from seeds import ARMS, PROBES, original, mutate, schedule


def inputs():
    """Include one-sided prevention diagnostics separately from the matched review cases."""
    yield from schedule()
    for kind in PROBES:
        for trial in (2, 3):
            for arm in ARMS:
                if kind == "reverse" and arm == "Cohesive":
                    continue
                yield dict(name=f"{kind}-{arm}-{trial}", arm=arm, trial=trial, stage=12, kind=kind)


def exercise(slot, args, mutation=mutate):
    """Grade one sealed input without revealing the failure or expected result to a reviewer."""
    name = slot["name"]
    clean = original(args.matched, slot)
    content, line = mutation(clean.read_text(), slot)
    folder = args.output / "inputs" / name
    folder.mkdir(parents=True)
    app = folder / "submission.cs"
    app.write_text(content)
    dump(folder / "receipt.json", dict(name=name, source=sha(app)))
    target = args.output / "grades" / name
    evaluate(args.locked, args.matrix, folder.parent, slot, target)
    grade = read_json(target / "grade.json")
    return dict(**slot, clean=sha(clean), supplied=sha(app), line=line, result=grade["kind"],
                failed=grade.get("verdicts", {}).get("failed"), reopened=grade.get("reopened"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("matched", "locked", "matrix", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(partial(exercise, args=args), inputs()))
    dump(args.output / "controls.json", results)
