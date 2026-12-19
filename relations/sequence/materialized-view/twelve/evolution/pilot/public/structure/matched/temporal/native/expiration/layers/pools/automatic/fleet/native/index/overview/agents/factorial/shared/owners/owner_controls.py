"""Reuse the stage 25 scorer with a native owner-aware reference on the Cohesive side."""
import argparse
from pathlib import Path
from unittest.mock import patch

from cohesive_evals.evidence import dump
import mutations
import sharing
from sharing import checks, fleet, replace

HERE = Path(__file__).resolve().parent
FAULTS = [
    sharing.FAULTS[0],
    ("threshold-three", "Cohesive", "EV-25-3", "minimumOwners: 2", "minimumOwners: 3"),
    sharing.FAULTS[2],
    ("rows-as-loads", "Cohesive", "EV-25-2", "counts[loads]", "counts.Count"),
]


def reference(text, arm):
    """Extend the same trial-one starters, leaving the conventional control unchanged."""
    if arm == "Conventional":
        return sharing.reference(text, arm)
    measure = "    readonly IncrementalGroups<string, AssignedUnit, string?>.Measure "
    text = replace(text, measure + "unnamed;", measure + "unnamed;\n" + measure + "loads;\n" + measure + "shared;")
    anchor = "        unnamed = groups.CountWhere(a => a.TypeName is null);"
    text = replace(text, anchor, anchor + """
        loads = groups.CountOwners();
        shared = groups.CountDistinctByOwnerThreshold(a => a.EquipmentId, minimumOwners: 2);""")
    anchor = "    public IReadOnlyList<PoolSummary> Snapshot()"
    return replace(text, anchor, """    public IReadOnlyList<(string? Pool, int Loads, int SharedUnits)> Contention()
        => groups.Snapshot((pool, counts) => (pool, counts[loads], counts[shared]));

""" + anchor)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("references", "controls", "faults"))
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    with checks():
        if args.action == "faults":
            (args.output / "faults").mkdir()
            with patch.object(mutations, "evaluate", fleet.qualify17.evaluate):
                dump(args.output / "faults.json", [mutations.check(args, f) for f in FAULTS])
        elif args.action == "references":
            # Save the original conventional adapter before replacing the qualification hook.
            original = sharing.reference
            with patch.object(sharing, "reference", lambda text, arm: original(text, arm)
                              if arm == "Conventional" else reference(text, arm)):
                sharing.qualify(args)
        else:
            sharing.qualify(args)
