"""Require working references, inherited negative controls and targeted fallback mutations."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from cohesive_evals.evidence import dump
import mutations
from layers import checks, editions, qualify17

FAULTS = [
    ("priority", "Cohesive", "EV-22-1", "unitName.Row.Name ?? marketName.Row.Name",
     "marketName.Row.Name ?? unitName.Row.Name"),
    ("missing-unit", "Conventional", "EV-22-2", "is DispatchLabel or LabelEdition or DispatchName",
     "is DispatchLabel or LabelEdition or DispatchName or UnitName"),
    ("after-only", "Conventional", "EV-22-4", "stable ? n.End : null", "stable ? rows[1].End : null"),
    ("clip-delete", "Conventional", "EV-22-5", "stable ? n.End : null", "stable || rows.Length == 1 ? n.End : null"),
    ("market-end", "Cohesive", "EV-22-7", ", n => n.ExpiresAt);\n        var preferences",
     ");\n        var preferences"),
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
