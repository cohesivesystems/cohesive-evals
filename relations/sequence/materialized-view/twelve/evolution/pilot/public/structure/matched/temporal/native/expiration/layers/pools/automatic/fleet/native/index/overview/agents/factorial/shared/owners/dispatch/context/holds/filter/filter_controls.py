"""Repeat the equipment hold controls with native selection before group membership."""
import argparse
from pathlib import Path
from unittest.mock import patch

from cohesive_evals.evidence import dump
import holds27
from reference27 import reference as original
from holds27 import FAULTS, checks, fleet, mutations, replace

HERE = Path(__file__).resolve().parent


def reference(text, arm):
    """Keep the original lookup and measures while moving eligibility to the group declaration."""
    source = original(text, arm)
    if arm == "Cohesive":
        source = replace(source, "new((carrier, assignment) => (carrier, assignment.Pool));",
                         "new((carrier, assignment) => (carrier, assignment.Pool), where: a => a.HoldReason is null);")
        source = replace(source, "current.Stops.Count >= 2\n                ? current.AdditionalEquipment.Where(a => a.HoldReason is null).ToArray() : null",
                         "current.Stops.Count >= 2 ? current.AdditionalEquipment : null")
    return source


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("references", "controls", "faults"))
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    with checks(), patch.object(holds27, "reference", reference):
        if args.action == "faults":
            (args.output / "faults").mkdir()
            with patch.object(mutations, "evaluate", fleet.qualify17.evaluate):
                dump(args.output / "faults.json", [mutations.check(args, f) for f in FAULTS])
        else:
            holds27.qualify(args)
