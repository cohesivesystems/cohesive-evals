"""Measure sealed cumulative and factorial changes using Roslyn and a zero-context Git diff."""
import json
from pathlib import Path
from statistics import median
import subprocess

from cohesive_evals.evidence import dump, read_json, sha

HERE = Path(__file__).resolve().parent


def transitions(matched):
    """Pair each eligible session with its actual predecessor and reject altered sources."""
    chains = matched / "chains/results"
    for study in ("chains", "paths"):
        results = matched / study / "results"
        for row in read_json(results / "results.json")["runs"]:
            _, arm, variant, number, trial = row["name"].split("-")
            stage = int(number)
            if stage < 10:
                continue
            previous = chains / f"gpt-{arm}-cumulative-{stage-1}-{trial}.cs"
            current = results / (row["name"] + ".cs")
            if sha(previous) != row["initial"] or sha(current) != row["source"]:
                raise ValueError(row["name"])
            yield row, previous, current, arm, variant, stage, int(trial)


def regions(previous, current, *options):
    """Count contiguous zero-context hunks and fail on Git errors."""
    diff = subprocess.run(["git", "diff", "--no-index", "--diff-algorithm=myers",
                           "--no-indent-heuristic", "-U0", *options, previous, current],
                          capture_output=True, text=True)
    if diff.returncode not in (0, 1):
        raise ValueError(diff.stderr)
    return sum(line.startswith("@@ ") for line in diff.stdout.splitlines())


def analyze(matched):
    """Run one local profiler process and reconcile per-member measures for each transition."""
    inputs = list(transitions(matched))
    pairs = HERE / "obj/pairs"
    pairs.write_text("".join(f"{a}\t{b}\n" for _, a, b, *_ in inputs))
    output = subprocess.check_output(["dotnet", "run", "--no-build", "--", pairs], cwd=HERE, text=True)
    records = []
    for data, entry in zip(inputs, output.splitlines(), strict=True):
        row, previous, current, arm, variant, stage, trial = data
        profile = json.loads(entry)
        counts = profile["counts"]
        if sum(m["Lines"] for m in profile["members"]) > counts["sloc"]:
            raise ValueError("Overlapping member lines")
        records.append(dict(arm=arm, variant=variant, stage=stage, trial=trial, name=row["name"],
                            regions=regions(previous, current),
                            whitespaceIgnored=regions(previous, current, "-w", "--ignore-blank-lines"),
                            **profile))
    return records


if __name__ == "__main__":
    records = analyze(HERE.parent)
    dump(HERE / "obj/pilot.json", records)
    for stage in range(10, 15):
        for arm in ("Conventional", "Cohesive"):
            sample = [r for r in records if r["stage"] == stage and r["arm"] == arm
                      and r["variant"] == "cumulative"]
            print(stage, arm, median(r["regions"] for r in sample),
                  {k: median(r["counts"][k] for r in sample) for k in sample[0]["counts"]})
