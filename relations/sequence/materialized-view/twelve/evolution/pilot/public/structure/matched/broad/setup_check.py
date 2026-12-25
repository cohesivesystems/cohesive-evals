"""Regrade the sealed submission after a MongoDB fixture timeout without changing the observer."""
import argparse
from pathlib import Path

from cohesive_evals.evidence import dump, read_json, sha
from evaluate import evaluate
from report import result


def replay(base, matrix, entry):
    """Require a pre-application setup failure and compare scorer, images and source hashes."""
    name = entry["name"]
    original = base / "grades" / name
    grade = read_json(original / "grade.json")
    log = (original / "runtime.log").read_text()
    case = matrix / f"{entry['arm'].lower()}{entry['stage']}" / "scorer/Program.cs"
    if (grade["kind"] != "runtime" or "selecting a server" not in log or "Program.cs:line 43" not in log
            or sha(case) != grade["scorer"] or "await facilities.InsertOneAsync" not in case.read_text().splitlines()[42]):
        raise ValueError(f"Expected fixture timeout for {name}")
    target = base / "setup-check" / name
    if not (target / "grade.json").exists():
        evaluate(base / "locked", matrix, base / "live", entry, target)
    current = read_json(target / "grade.json")
    if "diagnosticProbe" in current or any(
        current[key] != grade[key] for key in ("name", "source", "scorer", "images", "calibration")
    ):
        raise ValueError(f"Changed grading inputs for {name}")
    return dict(name=name, source=current["source"], scorer=current["scorer"],
                **result(current, entry["stage"], name))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("matrix", type=Path)
    args = parser.parse_args()
    schedule = read_json(args.base / "manifest.json")["schedule"]
    names = {"gpt-Cohesive-matched-12-1"}
    records = [replay(args.base, args.matrix, entry) for entry in schedule if entry["name"] in names]
    if len(records) != len(names):
        raise ValueError("Missing scheduled case")
    dump(args.base / "setup_check.json", records)
