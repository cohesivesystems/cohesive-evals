"""Check temporal selection, ordering, invalidation precision and transactional fan-out."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from cohesive_evals.evidence import dump
import mutations
import qualify17
from temporal import checks

FAULTS = [
    ("exclusive-start", "Conventional", "EV-19-1", "n.effective_from<=s.dispatch_at\n                    order",
     "n.effective_from<s.dispatch_at\n                    order"),
    ("unbounded-end", "Cohesive", "EV-19-2", "and n.effective_from>v.since and n.effective_from<=s.dispatch_at)",
     "and false)"),
    ("after-only", "Conventional", "EV-19-3", "images.OfType<DispatchName>()",
     "new[] { (DispatchName)change }"),
    ("ignore-delete", "Cohesive", "EV-19-4", "var images = new object?[] { before, after }",
     "if (after is null) return;\n        var images = new object?[] { before, after }"),
]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("locked","matrix","output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    (args.output/"faults").mkdir()
    with checks(), patch.object(mutations, "evaluate", qualify17.evaluate):
        with ThreadPoolExecutor(max_workers=2) as pool:
            rows = list(pool.map(lambda fault: mutations.check(args, fault), FAULTS))
    dump(args.output/"faults.json", rows)
