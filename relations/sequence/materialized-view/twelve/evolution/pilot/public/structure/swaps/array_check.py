"""Check two SQL parameter failures in disposable copies without replacing the grades."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from cohesive_evals.evidence import dump, read_json, sha
from evaluate import evaluate
from report import result

CALLS = {
    "gpt-Conventional-publication-10-1": (
        "aliasPairs.Select(pair => pair.FacilityId).ToArray()",
        "resolved.Select(pair => pair.CustomerId).ToArray()",
    ),
    "gpt-Conventional-owners_publication-10-2": ('""", pairs.Select(pair => pair.FacilityId).ToArray()',),
}


def check(base, matrix):
    """Box exactly the affected params arguments in each copy and retain the same scoring environment."""
    entries = read_json(base / "manifest.json")["schedule"]
    records = []
    for name, calls in CALLS.items():
        entry = next(r for r in entries if r["name"] == name)
        grade = read_json(base / "grades" / name / "grade.json")
        source = base / "live" / name / "submission.cs"
        text = source.read_text()
        if grade["kind"] != "runtime" or sha(source) != grade["source"]:
            raise ValueError(f"Unexpected submission {name}")
        with TemporaryDirectory() as temp:
            folder = Path(temp) / name
            folder.mkdir()
            changed = folder / "submission.cs"
            for call in calls:
                if text.count(call) != 1:
                    raise ValueError(f"Ambiguous array argument in {name}")
                prefix = call.index("pairs") if call.startswith('"""') else 0
                text = text.replace(call, call[:prefix] + "(object)" + call[prefix:])
            changed.write_text(text)
            dump(folder / "receipt.json", dict(name=name, source=sha(changed)))
            output = Path(temp) / "grade"
            evaluate(base / "locked", matrix, folder.parent, entry, output)
            diagnostic = read_json(output / "grade.json")
            if any(diagnostic[k] != grade[k] for k in ("scorer", "images", "name", "calibration")):
                raise ValueError("Scoring environment changed")
            records.append(dict(name=name, boxed=len(calls), source=grade["source"], edited=sha(changed),
                                **result(diagnostic, entry["stage"], name)))
    dump(base / "array_check.json", records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("matrix", type=Path)
    args = parser.parse_args()
    check(args.base.resolve(), args.matrix.resolve())
