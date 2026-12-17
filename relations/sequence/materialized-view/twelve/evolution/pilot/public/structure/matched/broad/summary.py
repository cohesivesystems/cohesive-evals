"""Report authoring costs and offline checks from the broad reviewed-start archive."""
from pathlib import Path

from broad import STAGES, plan
from compare import pairs, report
from cohesive_evals.evidence import read_json, sha

HERE = Path(__file__).resolve().parent


def verification(rows, folder=HERE):
    """Show offline command attempts, first successes and duplicate key errors by arm."""
    audit = read_json(folder / "diagnostics.json")
    if audit["results"] != sha(folder / "results/results.json"):
        raise ValueError("Changed results")
    checks = {r["name"]: r for r in audit["runs"]}
    print("arm sessions attempted first_ok duplicate")
    for arm in range(2):
        records = [checks.pop(pair[arm]["name"]) for pair in rows]
        runs = [r["exits"] for r in records if r["exits"]]
        print(arm, len(records), len(runs), sum(e[0] == 0 for e in runs), sum(r["duplicate"] for r in records))
    if checks:
        raise ValueError("Unmatched diagnostic rows")


if __name__ == "__main__":
    groups = pairs(HERE, list(plan()))
    report(groups, STAGES)
    verification(groups.values())
    print("trial conventional cohesive")
    for i in range(1, 5):
        block = [rows for (stage, trial), rows in groups.items() if trial == i]
        print(i, *(sum(r["charged"] for r in arm) for arm in zip(*block, strict=True)))
