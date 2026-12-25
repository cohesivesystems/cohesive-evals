"""Check history precedence, composite owner intervals and missed deletes with seeded defects."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from cohesive_evals.evidence import dump
import mutations
import qualify17
from expiry import checks

FAULTS = [
    ("inclusive", "Conventional", "EV-21-1", "p.assigned_at<winner.expires_at",
     "p.assigned_at<=winner.expires_at"),
    ("ignore-end", "Cohesive", "EV-21-2", "until_at=narrow ? n.ExpiresAt : null", "until_at=(long?)null"),
    ("after-only", "Conventional", "EV-21-3", "until_at=narrow ? n.ExpiresAt : null",
     "until_at=narrow ? rows[1].ExpiresAt : null"),
    ("clip-deletes", "Cohesive", "EV-21-4", "until_at=narrow ? n.ExpiresAt : null",
     "until_at=narrow || after is null ? n.ExpiresAt : null"),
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
