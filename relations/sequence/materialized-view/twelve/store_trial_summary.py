"""Compare read schedules and upsert payloads within matched rounds of large renames."""
import argparse
from pathlib import Path
from statistics import mean, median

from batch_percentiles import percentiles
from skew_summary import HERE, read_json
from store_trials import BUILDS, ROUNDS, TRIALS


def metrics(row):
    """Keep the busy rename's wall clocks separate from concurrent spans and server counters."""
    samples = row["samples"]
    busy = samples[-1]
    spans = busy["stores"]
    phases = busy["phases"]
    sql = busy["upsert"]
    persistence = [phases[k] for k in ("setup", "json", "write")]
    return dict(ms=busy["ms"], cycle=sum(s["ms"] for s in samples),
                cpu=busy["userMs"] + busy["kernelMs"], mib=busy["allocated"] / 2**20,
                source=phases["source"]["ms"], sqlOnly=spans["sqlOnly"],
                mongoOnly=spans["mongoOnly"], overlap=spans["overlap"],
                json=phases["json"]["ms"], write=phases["write"]["ms"],
                persist=sum(p["ms"] for p in persistence),
                persistMiB=sum(p["bytes"] for p in persistence) / 2**20,
                plan=sql["planMs"], execute=sql["execMs"], server=sql["planMs"] + sql["execMs"])


def report(rows, size):
    """Require complete rotations, then compare variants within batch and round at one size."""
    groups = {}
    for row in rows:
        if row["samples"][-1]["page"] != size:
            continue
        position = (row["step"] - BUILDS) // (2 * len(TRIALS))
        group = groups.setdefault((row["batch"], position), {})
        if row["variant"] in group:
            raise ValueError("Duplicate observation")
        group[row["variant"]] = row
    if len(groups) != 2 * ROUNDS or any(set(g) != set(TRIALS) for g in groups.values()):
        raise ValueError("Incomplete rotations")
    print(size, len(groups), "rounds")
    for variant in TRIALS:
        values = [metrics(g[variant]) for g in groups.values()]
        if variant == TRIALS[0]:
            print("means", *values[0], "medianMs p95Ms")
        elapsed = [v["ms"] for v in values]
        print(variant, *(round(mean(v[k] for v in values), 3) for k in values[0]),
              round(median(elapsed), 3), round(percentiles(elapsed)[1], 3))
    print("candidate - baseline, n, mean, median, faster, batch means, quiet n and mean")
    for candidate, baseline in (("early", "control"), ("flat", "control"), ("strings", "control"),
                                ("early-flat", "early"), ("early-strings", "early"),
                                ("early-flat", "flat"), ("early-strings", "strings"),
                                ("early-flat", "control"), ("early-strings", "control")):
        deltas = []
        quiet = []
        batches = [[], []]
        for (batch, _), group in groups.items():
            a, b = group[candidate], group[baseline]
            delta = a["samples"][-1]["ms"] - b["samples"][-1]["ms"]
            deltas.append(delta)
            batches[batch].append(delta)
            if all(r["windows"][-1] >= 70 and r["idle"] >= 60 for r in (a, b)):
                quiet.append(delta)
        print(candidate, baseline, len(deltas), round(mean(deltas), 3), round(median(deltas), 3),
              sum(d < 0 for d in deltas), *(round(mean(b), 3) for b in batches),
              len(quiet), round(mean(quiet), 3) if quiet else "n/a")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", nargs="?", type=Path, default=HERE / "store-trials.json")
    args = parser.parse_args()
    archive = read_json(args.archive)
    if not archive["passed"]:
        raise ValueError("Unverified trial")
    runs = archive["conditions"]["runs"]
    for page in (400, 800):
        report(runs, page)
