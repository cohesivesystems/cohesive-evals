"""Validate the fixed-starter comparison and report each condition and paired contrast."""
from pathlib import Path
from statistics import median

from cohesive_evals.evidence import read_json, sha
from variants import VARIANTS, plan, starter

HERE = Path(__file__).resolve().parent


def validate(study, chains):
    """Bind every result to its scheduled treatment, actual prior source, and command summary."""
    manifest = read_json(study / "manifest.json")
    archive = study / "results/results.json"
    results = read_json(archive)
    activity = read_json(study / "activity.json")
    parent = read_json(chains / "manifest.json")
    if (manifest["schedule"] != list(plan()) or manifest["cumulative"] != sha(chains / "results/results.json")
            or results["manifest"] != sha(study / "manifest.json") or activity["results"] != sha(archive)
            or any(manifest[k] != parent[k] for k in ("parent", "qualification"))
            or manifest["treatments"]["baseline"] != {"SDK.md": parent["guide"]}):
        raise ValueError("Changed comparison inputs")
    rows = {}
    for entry, row, actions in zip(plan(), results["runs"], activity["runs"], strict=True):
        name = entry["name"]
        digest = sha(starter(chains, entry))
        if (name != row["name"] or name != actions["name"] or manifest["starts"][name] != digest
                or row["initial"] != digest or row["source"] != sha(study / "results" / (name + ".cs"))
                or row["uncached"] + row["output"] != row["charged"]):
            raise ValueError(name)
        rows[entry["stage"], entry["trial"], entry["style"]] = {**row, **actions}
    if len(rows) != 32:
        raise ValueError("Incomplete factorial")
    return rows


def report(rows):
    """Print four condition totals and marginal effects, retaining within-starter pairing."""
    for stages in ((10,), (11,), (10, 11)):
        keys = [(s, t) for s in stages for t in range(1, 5)]
        print("Stages", stages)
        for style in VARIANTS:
            group = [rows[s,t,style] for s,t in keys]
            totals = {m: sum(r[m] for r in group) for m in
                      ("charged", "openingUncached", "uncached", "output", "commands", "docs", "builds")}
            print(style, totals, "median", median(r["charged"] for r in group),
                  "passes", sum(r["kind"] == "passed" for r in group),
                  "runner", sum(any(a["runner"] for a in r["attempts"]) for r in group),
                  "successful shell check", sum(any(a["exit"] == 0 for a in r["attempts"]) for r in group))
        # Average over the opposite factor, giving each starter equal weight.
        baseline, notes, runner, both = [[rows[s,t,v]["charged"] for s,t in keys] for v in VARIANTS]
        for label, values in (
            ("notes", [(n+b-c-r)/2 for c,n,r,b in zip(baseline, notes, runner, both)]),
            ("runner", [(r+b-c-n)/2 for c,n,r,b in zip(baseline, notes, runner, both)]),
            ("interaction", [b-n-r+c for c,n,r,b in zip(baseline, notes, runner, both)]),
            ("both vs baseline", [b-c for c,b in zip(baseline, both)])):
            print(label, "mean", sum(values)/len(keys), "median", median(values),
                  "lower", sum(v < 0 for v in values), "range", min(values), max(values))


if __name__ == "__main__":
    report(validate(HERE, HERE.parent / "chains"))
