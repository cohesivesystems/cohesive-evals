"""Require working references, inherited negative controls and targeted pool mutations."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from cohesive_evals.evidence import dump
import mutations
from pools import checks, editions, qualify17

FAULTS = [
    ("repeat-units", "Cohesive", "EV-23-1",
     "g.Select(a => a.EquipmentId).Distinct(StringComparer.Ordinal).Count()", "g.Count()"),
    ("empty-type", "Conventional", "EV-23-1", "g.Select(a => a.TypeName).OfType<string>()",
     "g.Select(a => a.TypeName).OfType<string>().Where(t => t.Length > 0)"),
    ("case-fold", "Conventional", "EV-23-1", "GroupBy(a => a.Pool, StringComparer.Ordinal)",
     "GroupBy(a => a.Pool, StringComparer.OrdinalIgnoreCase)"),
    ("ignore-end", "Cohesive", "EV-23-1",
     "p => p.EffectiveFrom, p => p.ExpiresAt", "p => p.EffectiveFrom"),
    ("skip-refresh", "Conventional", "EV-23-2",
     "is DispatchLabel or LabelEdition or DispatchName", "is DispatchLabel or LabelEdition or DispatchName or EquipmentPool"),
    ("after-only", "Conventional", "EV-23-6",
     "images.OfType<EquipmentPool>().Select", "images.OfType<EquipmentPool>().TakeLast(1).Select"),
]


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
