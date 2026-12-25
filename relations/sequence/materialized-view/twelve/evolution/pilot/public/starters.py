"""Compare starter effects on common Load Search follow-ups using archived scores only."""
import argparse
from pathlib import Path

from cohesive_evals.evidence import read_json

HERE = Path(__file__).resolve().parent
MODES = ("independent", "cumulative")
ARMS = ("Conventional", "Cohesive")


def read_runs(path):
    """Index graded runs by session and reject broken cumulative source chains."""
    rows = read_json(path)["runs"]
    runs = {row["name"]: row for row in rows}
    if len(runs) != len(rows):
        raise ValueError(f"Duplicate session in {path}")
    for name, row in runs.items():
        model, arm, mode, stage = name.split("-")
        if mode == "cumulative":
            prior = "shared" if stage == "9" else mode
            parent = runs[f"{model}-{arm}-{prior}-{int(stage) - 1}"]
            if row["initial"] != parent["source"]:
                raise ValueError(f"Wrong starter for {name}")
        if row["charged"] != row["output"] + row["uncached"]:
            raise ValueError(f"Invalid usage for {name}")
    return runs


def groups(runs):
    """Keep model-stage combinations with both arms under both starter modes."""
    for model in ("gpt", "claude"):
        for stage in range(9, 15):
            names = [f"{model}-{arm}-{mode}-{stage}" for mode in MODES for arm in ARMS]
            if all(name in runs for name in names):
                yield (model, stage), [runs[name] for name in names]


def totals(label, cells, metric="charged"):
    """Print the four column sums and the decline in the conventional minus Cohesive gap."""
    a, b, c, d = [sum(row[metric] for row in column) for column in zip(*cells, strict=True)]
    print(f"{label:20} {len(cells):2} {a:8} {b:8} {c:8} {d:8} {a-b-c+d:8}")


def main():
    """Compare cohorts on the public cohort's support and isolate pass-only subsets."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", type=Path, help="Optional local session directory for GPT build splits")
    args = parser.parse_args()
    current = dict(groups(read_runs(HERE / "results/results.json")))
    print("Group                 N   Rev C#  Rev SDK   Own C#  Own SDK Gap loss")
    for cohort in ("inline", "names", "public"):
        cells = dict(groups(read_runs(HERE.parent / cohort / "results/results.json")))
        for model in ("gpt", "claude"):
            subset = [cells[key] for key in current if key[0] == model]
            totals(f"{cohort} {model}", subset)
    totals("All matched", current.values())
    replay = read_replay()
    for label, extra in (("Primary passes", set()), ("After replay", replay)):
        passed = [
            rows for rows in current.values()
            if all(r["kind"] == "passed" or r["name"] in extra for r in rows)
        ]
        totals(label, passed)
    gpt = []
    for (model, stage), rows in current.items():
        totals(f"{model} {stage}", [rows])
        if model == "gpt":
            gpt.append(rows)
    if args.live:
        # The private controller environment is unnecessary for the archived analysis.
        from stage10 import phases

        for rows in gpt:
            for row in rows:
                if row["name"] == "gpt-Cohesive-independent-13":
                    continue  # No explicit edited build before the scratch run.
                print(row["name"], phases(args.live / row["name"], row))
    for metric in ("uncached", "output", "commands", "shellBytes", "initialLOC", "added", "removed"):
        totals(f"gpt {metric}", gpt, metric)


def read_replay():
    """Return only passing diagnostic regrades without modifying primary classifications."""
    replay = read_json(HERE / "sensitivity.json")
    return {row["name"] for row in replay["runs"] if row["kind"] == "passed"}


if __name__ == "__main__":
    main()
