"""Contrast paired primary results and verification windows under the two guides."""
from pathlib import Path

from cohesive_evals.evidence import read_json, sha
from compare import pairs, summarize
from matched import plan

HERE = Path(__file__).resolve().parent


def report(folder, schedule):
    """Check the primary scores against the archive and aggregate all stage 12 sessions."""
    groups = pairs(folder, schedule)
    rows = [pair for (stage, trial), pair in groups.items() if stage == 12]
    for trial, pair in enumerate(rows, 1):
        print(trial, *(r["charged"] for r in pair))
    summarize(rows)
    audit = read_json(folder / "verification.json")
    if audit["results"] != sha(folder / "results/results.json"):
        raise ValueError("Wrong verification cohort")
    records = {r["name"]: r for r in audit["runs"]}
    print("arm through_build after_build xml_commands attempted first_pass runs")
    for arm in range(2):
        checks = []
        for pair in rows:
            row = pair[arm]
            record = records.pop(row["name"])
            if record["throughBuild"] + record["afterBuild"] != row["charged"]:
                raise ValueError("Incorrect usage boundary")
            checks.append(record)
        outcomes = [c["previewOutcomes"] for c in checks if c["previewOutcomes"]]
        print(("Conventional", "Cohesive")[arm],
              *(sum(c[k] for c in checks) for k in ("throughBuild", "afterBuild", "xmlCommands")),
              len(outcomes), sum(o[0] == "ok" for o in outcomes), sum(map(len, outcomes)))
    if records:
        raise ValueError("Unmatched diagnostics")


if __name__ == "__main__":
    original = list(plan())
    print("Original")
    report(HERE.parent, original)
    print("Updated")
    report(HERE, [r for r in original if r["stage"] == 12])
