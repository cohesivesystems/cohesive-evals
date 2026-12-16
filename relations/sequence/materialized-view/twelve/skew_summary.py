"""Summarize paired skewed latency without dropping an observation from only one arm."""
from statistics import mean

from batch_percentiles import percentiles
from client_costs import ARMS
from retirement import HERE, read_json


def quiet(row):
    """Require CPU headroom before a cycle pair and throughout both worker turns on average."""
    return row["windows"][-1] >= 70 and min(r["idle"] for r in row["results"].values()) >= 60


def totals(result):
    """Return cycle totals, separating the largest rename and the other six operations."""
    samples = result["samples"]
    elapsed = sum(s["ms"] for s in samples)
    busy = samples[-1]["ms"]
    return dict(cycle=elapsed, busy=busy, rest=elapsed - busy,
                cpu=sum(s["userMs"] + s["kernelMs"] for s in samples),
                sql=sum(s["sqlMs"] for s in samples), pause=sum(s["pauseMs"] for s in samples),
                jit=sum(s["jitMs"] for s in samples))


def summarize(rows):
    """Print paired wins, latency percentiles and mean counters for the slowest decile."""
    if not rows:
        return
    control, sdk = [[totals(r["results"][arm]) for r in rows] for arm in ARMS]
    print(len(rows), "pairs,", sum(b["cycle"] < a["cycle"] for a, b in zip(control, sdk, strict=True)),
          "SDK wins")
    for arm, values in zip(ARMS, (control, sdk), strict=True):
        print(arm)
        for key in ("cycle", "busy", "rest"):
            times = [v[key] for v in values]
            print(key, "mean p50 p95 p99 max", *(round(x, 2) for x in (mean(times), *percentiles(times), max(times))))
        ordered = sorted(values, key=lambda v: v["cycle"])
        split = len(ordered) * 9 // 10
        for group in (ordered[:split], ordered[split:]):
            if group:
                print(len(group), {k: round(mean(v[k] for v in group), 2) for k in group[0]})


if __name__ == "__main__":
    cycles = [r for r in read_json(HERE / "skew-tail.json")["conditions"]["runs"] if r["step"] >= 5]
    for label, subset in (("all", cycles), ("low load", [r for r in cycles if quiet(r)]),
                          ("other", [r for r in cycles if not quiet(r)])):
        print(label)
        summarize(subset)
    for label in (0, 1, *ARMS):
        selected = [r for r in cycles if quiet(r) and
                    (r["batch"] == label or next(iter(r["results"])) == label)]
        print("Low load by batch or leading arm", label)
        summarize(selected)
    for row in cycles:
        if not quiet(row):
            print("Outside gate", row["batch"], row["step"],
                  [(a, r["idle"], totals(r)["cycle"]) for a, r in row["results"].items()],
                  [round(100 * row[k] / row["elapsedUs"], 2) for k in ("cpuUs", "ioUs", "memoryUs")])
