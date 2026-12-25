"""Check history precedence, composite owner intervals and missed deletes with seeded defects."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from cohesive_evals.evidence import dump
import mutations
import qualify17
from equipment import checks

APPLY = "public Task<Document?> GetAsync(string id) => view.GetAsync(id);\n    public Task ApplyAsync<T>(T? before, T? after) where T : class => "
FAULTS = [
    ("live-first", "Cohesive", "EV-20-1", "names.Row.Name ?? assignedType.Row.Name",
     "assignedType.Row.Name ?? names.Row.Name"),
    ("all-markets", "Conventional", "EV-20-2", "a.equipment_id=p.unit and a.market=p.market",
     "a.equipment_id=p.unit"),
    ("after-only", "Conventional", "EV-20-3", "images.OfType<EquipmentName>().ToArray()",
     "new[] { (EquipmentName)change }"),
    ("miss-delete", "Cohesive", "EV-20-4", APPLY,
     APPLY + "before is EquipmentName && after is null ? Task.CompletedTask : "),
]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("locked", "matrix", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    (args.output / "faults").mkdir()
    with checks(), patch.object(mutations, "evaluate", qualify17.evaluate):
        with ThreadPoolExecutor(max_workers=2) as pool:
            rows = list(pool.map(lambda fault: mutations.check(args, fault), FAULTS))
    dump(args.output / "faults.json", rows)
