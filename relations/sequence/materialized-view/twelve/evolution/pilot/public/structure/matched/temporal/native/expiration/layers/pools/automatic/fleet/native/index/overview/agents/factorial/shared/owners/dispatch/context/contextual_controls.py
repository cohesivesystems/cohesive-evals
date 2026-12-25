"""Qualify the new reference with the original dispatch scorer and fault boundaries."""
import argparse
from pathlib import Path
from unittest.mock import patch

from cohesive_evals.evidence import dump
import dispatch26
from dispatch26 import checks, fleet, reference as original, replace
import mutations

HERE = Path(__file__).resolve().parent
FAULTS = [
    dispatch26.FAULTS[0],
    ("named-sharing", "Cohesive", "EV-26-3", "unit.TypeName is null ? unit.EquipmentId : null",
     "unit.EquipmentId"),
    dispatch26.FAULTS[2],
    dispatch26.FAULTS[3],
    ("ignore-context", "Cohesive", "EV-26-2", "(carrier, unit) => (carrier, unit.Pool)",
     "(carrier, unit) => (null, unit.Pool)"),
    ("reverse-pool", "Cohesive", "EV-26-2", ".ThenBy(k => k.Pool)",
     ".ThenBy(k => k.Pool, nulls: Cohesive.Relations.IR.QueryNullPlacement.First)"),
]


def reference(text, arm):
    """Replace just the old key adapter and measure declarations on the Cohesive reference."""
    source = original(text, arm)
    if arm == "Cohesive":
        for name in ("Cohesive.cs.txt", "Measures.cs.txt"):
            source = replace(source, (dispatch26.HERE / name).read_text(), (HERE / name).read_text())
    return source


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("references", "controls", "faults"))
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    with checks(), patch.object(dispatch26, "reference", reference):
        if args.action == "faults":
            (args.output / "faults").mkdir()
            with patch.object(mutations, "evaluate", fleet.qualify17.evaluate):
                dump(args.output / "faults.json", [mutations.check(args, f) for f in FAULTS])
        else:
            dispatch26.qualify(args)
