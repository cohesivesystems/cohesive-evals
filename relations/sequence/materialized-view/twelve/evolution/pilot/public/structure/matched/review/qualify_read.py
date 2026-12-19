"""Exercise the new questions separately from the historical grade in disposable stores."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from functools import partial
import argparse
import shutil

from cohesive_evals.evidence import dump, read_json, sha
from evaluate import evaluate
from inherited import FIELDS, QUERY
from pair_replay import observe
from study import HERE, plan, source


def inject(folder, diagnostic):
    """Insert isolated cases before the normal alias fixture and retain the verified observer exception."""
    program = folder / "Program.cs"
    code = program.read_text()
    marker = '    await facilities.InsertManyAsync([new("X","West"), new("Y","East")]);'
    if code.count(marker) != 1:
        raise ValueError("Alias fixture changed")
    program.write_text(code.replace(marker, marker + "\n" + (HERE/"Fixture.cs.txt").read_text()))
    if diagnostic:
        observe(folder, query=QUERY, fields=FIELDS)


def replay(slot, args):
    """Reuse the existing database lifecycle and verify completion including cold readback."""
    name = slot["name"]
    app = source(args.matched, slot)
    folder = args.output / "sources" / name
    folder.mkdir(parents=True)
    shutil.copyfile(app, folder / "submission.cs")
    dump(folder / "receipt.json", dict(name=name, source=sha(app)))
    diagnostic = name == "gpt-Conventional-review-12-1"
    grade = args.output / "replay" / name
    evaluate(args.locked, args.matrix, folder.parent, slot, grade, observer=partial(inject, diagnostic=diagnostic))
    result = read_json(grade / "grade.json")
    if result["kind"] != "passed" or not result["reopened"]:
        raise ValueError(f"Inspect replay for {name}")
    return dict(name=name, source=sha(app), observer=sha(HERE/"Fixture.cs.txt"),
                diagnostic=diagnostic, passed=len(result["verdicts"]["passed"]), reopened=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("locked", "matrix", "matched", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    with ThreadPoolExecutor(max_workers=2) as workers:
        runs = list(workers.map(partial(replay, args=args), plan()))
    dump(args.output/"replay.json", runs)
