"""Compare the compiled scalar guards with the original validator within size and round."""
from statistics import mean, median

from batch_percentiles import percentiles
from fanout_profile_summary import HERE, read_json


def metrics(row):
    """Return CPU, elapsed time and managed MiB for the busy rename, plus total cycle time."""
    samples = row["samples"]
    busy = samples[-1]
    projection = busy["phases"]["projection"]
    return dict(projectionCpu=projection["cpuMs"], projectionMs=projection["ms"],
                cpu=busy["userMs"] + busy["kernelMs"], ms=busy["ms"],
                mib=busy["allocated"] / 2**20, cycle=sum(s["ms"] for s in samples))


def report(rows, quiet=False):
    """Report means, medians and paired differences, excluding incomplete low-load pairs."""
    for size in (400, 800):
        rounds = {}
        for row in rows:
            if row["samples"][-1]["page"] != size:
                continue
            if quiet and (row["windows"][-1] < 70 or row["idle"] < 60):
                continue
            group = rounds.setdefault((row["batch"], (row["step"] - 5) // 4), {})
            if row["variant"] in group:
                raise ValueError("Duplicate trial")
            group[row["variant"]] = metrics(row)
        pairs = [r for r in rounds.values() if set(r) == {"control", "compiled"}]
        if not quiet and len(pairs) != 32:
            raise ValueError("Incomplete schedule")
        print(size, "low load" if quiet else "all", len(pairs))
        if not pairs:
            continue
        for variant in ("control", "compiled"):
            print(variant, "rename p95", round(percentiles([p[variant]["ms"] for p in pairs])[1], 3))
            for batch in range(2):
                values = [g[variant] for (b, _), g in rounds.items() if b == batch and len(g) == 2]
                if values:
                    print("batch", batch, "projection CPU, rename ms",
                          *(round(mean(v[k] for v in values), 3) for k in ("projectionCpu", "ms")))
        for key in pairs[0]["control"]:
            original = [p["control"][key] for p in pairs]
            trial = [p["compiled"][key] for p in pairs]
            delta = [b - a for a, b in zip(original, trial, strict=True)]
            print(key, "means, medians, paired mean and median change, wins",
                  *(round(v, 3) for v in (mean(original), mean(trial), median(original), median(trial),
                                           mean(delta), median(delta))), sum(d < 0 for d in delta))


if __name__ == "__main__":
    runs = read_json(HERE / "guard-trials.json")["conditions"]["runs"]
    print("Preflight per worker", runs[0]["samples"][0]["detail"])
    cycles = [r for r in runs if r["step"] >= 5]
    report(cycles)
    report(cycles, quiet=True)
