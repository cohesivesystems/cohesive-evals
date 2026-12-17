"""Validate and compare all matched conventional and Cohesive GPT submissions."""
from pathlib import Path

from cohesive_evals.evidence import read_json, sha
from matched import ARMS, STAGES, plan

HERE = Path(__file__).resolve().parent


def pairs(folder, schedule=None):
    """Require the full schedule, genuine source hashes and reconciled token totals."""
    if schedule is None:
        schedule = list(plan())
    path = folder / "manifest.json"
    results = read_json(folder / "results/results.json")
    manifest = read_json(path)
    if sha(path) != results["manifest"] or manifest["schedule"] != schedule:
        raise ValueError("Changed experiment schedule")
    blocks = {}
    sealed = {}
    for entry, row in zip(schedule, results["runs"], strict=True):
        stage, trial, arm = entry["stage"], entry["trial"], entry["arm"]
        if entry["previous"]:
            expected = sealed[entry["previous"]]
        elif entry["style"] == "cumulative":
            expected = manifest["starts"][arm]
        else:
            expected = manifest["controls"][f"{arm}{stage}-matched"]["source"]
        if (entry["name"] != row["name"] or expected != row["initial"]
                or sha(folder / "results" / (row["name"] + ".cs")) != row["source"]
                or row["charged"] != row["uncached"] + row["output"]):
            raise ValueError(f"Unmatched result {entry['name']}")
        sealed[row["name"]] = row["source"]
        blocks.setdefault((stage, trial), {})[arm] = dict(
            row, later=row["charged"] - row["openingUncached"], edits=row["added"] + row["removed"])
    return {key: tuple(block[arm] for arm in ARMS) for key, block in sorted(blocks.items())}


def summarize(group):
    """Show totals and paired directions, retaining every failure in the selected group."""
    print("arm passes charged uncached output edits commands later")
    for arm, rows in zip(ARMS, zip(*group, strict=True), strict=True):
        print(arm, sum(r["kind"] == "passed" for r in rows),
              *(sum(r[k] for r in rows) for k in ("charged", "uncached", "output", "edits", "commands", "later")))
    for key in ("charged", "later"):
        baseline = sum(a[key] for a, b in group)
        delta = sum(b[key] - a[key] for a, b in group)
        print(key, "difference", delta, f"{delta/baseline:+.1%}", "Cohesive cheaper",
              sum(b[key] < a[key] for a, b in group), "of", len(group))


def report(groups, stages):
    """Show trial costs, task totals and the sensitivity to retaining only passing pairs."""
    for key, rows in groups.items():
        print(*key, *(r["charged"] for r in rows))
    for stage in stages:
        print("Stage", stage)
        summarize([rows for (task, trial), rows in groups.items() if task == stage])
    print("All")
    summarize(list(groups.values()))
    passed = [rows for rows in groups.values() if all(r["kind"] == "passed" for r in rows)]
    if passed and len(passed) < len(groups):
        print("Both passed")
        summarize(passed)



if __name__ == "__main__":
    report(pairs(HERE), STAGES)
