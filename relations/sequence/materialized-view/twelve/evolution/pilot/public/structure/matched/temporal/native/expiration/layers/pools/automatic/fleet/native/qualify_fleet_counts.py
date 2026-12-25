"""Rerun the stage 24 scorer with a native reference and faults at both API boundaries."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from cohesive_evals.evidence import dump
import fleet
import mutations
from fleet import editions, qualify17

HERE = Path(__file__).resolve().parent
FAULTS = [
    fleet.FAULTS[0],
    ("drop-empty", "Cohesive", "EV-24-2", "groups.CountDistinct(row => row.TypeName)",
     'groups.CountDistinct(row => row.TypeName == "" ? null : row.TypeName)'),
    fleet.FAULTS[2],
    ("ignore-delete", "Cohesive", "EV-24-3",
     "=> groups.Replace(loadId, current?.AdditionalEquipment);",
     "{ if (current is not null) groups.Replace(loadId, current.AdditionalEquipment); }"),
    (*fleet.FAULTS[3][:1], "Conventional", *fleet.FAULTS[3][2:]),
]


def reference(source, arm):
    """Retain the original conventional extension and use the SDK only on Cohesive."""
    if arm == "Conventional":
        return fleet.reference(source, arm)
    return source + (HERE / "Fleet.cs.txt").read_text()


@contextmanager
def checks():
    """Only substitute the reference author, leaving the hidden scorer intact."""
    with fleet.checks(), patch.object(editions, "adapt", reference):
        yield


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("references", "controls", "faults"))
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    with checks():
        if args.action == "faults":
            (args.output / "faults").mkdir()
            with patch.object(mutations, "evaluate", qualify17.evaluate), ThreadPoolExecutor(max_workers=2) as pool:
                rows = list(pool.map(lambda fault: mutations.check(args, fault), FAULTS))
            dump(args.output / "faults.json", rows)
        else:
            editions.qualify(args, args.action == "references")
