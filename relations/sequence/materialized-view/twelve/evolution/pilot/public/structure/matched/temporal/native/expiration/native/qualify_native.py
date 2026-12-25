"""Qualify both references, inherited starters, interval mutations and the old dispatch failure."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
from expiry import HERE as BASE, checks, editions, qualify17
from expiry_faults import FAULTS as OLD
import mutations
from study import seal
from repair_study import verdict

HERE = Path(__file__).resolve().parent
# The application no longer implements interval clipping on the SDK arm.
FAULTS = [
    OLD[0],
    (OLD[1][0], "Conventional", *OLD[1][2:]),
    OLD[2],
    ("clip-single", "Conventional", "EV-21-4", OLD[3][3], "until_at=narrow || rows.Length == 1 ? n.ExpiresAt : null"),
    ("omit-end", "Cohesive", "EV-21-1", ", n => n.ExpiresAt);", ");"),
]


def dispatch(args):
    """Exercise the exact archived source with the new feed and original driver."""
    name = "Cohesive-1-1"
    root = args.output / "dispatch"
    source = BASE / "results" / (name + "-final.cs")
    old = read_json(args.previous / "final/grades" / name / "grade.json")
    if old["kind"] != "runtime" or old["source"] != sha(source):
        raise ValueError(name)
    root.mkdir()
    seal(source, root / name, name)
    qualify17.evaluate(args, root, dict(name=name, arm="Cohesive", stage=14))
    grade = read_json(root / "grades" / name / "grade.json")
    if any(grade[k] != old[k] for k in ("source", "images", "scorer")):
        raise ValueError("Dispatch replay drift")
    dump(args.output / "dispatch.json", dict(source=sha(source), outcome=verdict(grade)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    with checks(), patch.object(editions, "adapt", lambda source, arm: (HERE / (arm + ".cs")).read_text()):
        editions.qualify(args, True)
        editions.qualify(args, False)
        dispatch(args)
        (args.output / "faults").mkdir()
        with patch.object(mutations, "evaluate", qualify17.evaluate), ThreadPoolExecutor(max_workers=2) as pool:
            rows = list(pool.map(lambda fault: mutations.check(args, fault), FAULTS))
        dump(args.output / "faults.json", rows)
