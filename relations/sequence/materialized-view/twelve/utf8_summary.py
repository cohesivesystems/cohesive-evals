"""Summarize the monitored adapter pairs and nested synchronous allocation counters."""
from statistics import mean, median

from batch_percentiles import percentiles
from skew_summary import HERE, quiet, read_json
from utf8_flat import VARIANTS


def metrics(samples):
    """Aggregate one operation or a complete cycle, keeping CPU and SQL clocks separate."""
    keys = ("ms", "sqlMs", "writeMs", "jitMs", "pauseMs")
    result = {k: sum(s[k] for s in samples) for k in keys}
    result["cpu"] = sum(s["userMs"] + s["kernelMs"] for s in samples)
    result["mib"] = sum(s["allocated"] for s in samples) / 2**20
    return result


def compare(rows, mode):
    """Pair the same step and move position before counting wins or summarizing tails."""
    pairs = []
    for row in rows:
        samples = [row["results"][a]["samples"] for a in VARIANTS]
        if mode in ("replacement", "cycle"):
            pairs.append([metrics(group) for group in samples])
        else:
            for i, (a, b) in enumerate(zip(*samples, strict=True)):
                if a["mode"] != "move" or (mode == "later" and row["step"] == 5 and i == 0):
                    continue
                pairs.append([metrics([a]), metrics([b])])
    if not pairs:
        return
    delta = [b["ms"] - a["ms"] for a, b in pairs]
    print(mode, len(pairs), "paired mean/median delta and wins",
          round(mean(delta), 3), round(median(delta), 3), sum(d < 0 for d in delta))
    for arm, values in zip(VARIANTS, zip(*pairs, strict=True), strict=True):
        elapsed = [v["ms"] for v in values]
        print(arm, *(round(mean(v[k] for v in values), 3) for k in values[0]),
              *(round(x, 3) for x in (*percentiles(elapsed), max(elapsed))))


def latency(rows):
    """Show full and low-load pairs, opposite orders and the slowest individual moves."""
    print("mean ms, SQL, write SQL, JIT, GC pause, client CPU, MiB, p50, p95, p99, max")
    filtered = [r for r in rows if quiet(r)]
    for name, subset in (("all", rows), ("quiet", filtered),
                         ("quiet first", [r for r in filtered if not r["batch"]]),
                         ("quiet reverse", [r for r in filtered if r["batch"]])):
        print(name)
        compare([r for r in subset if 0 < r["step"] < 5], "replacement")
        cycles = [r for r in subset if r["step"] >= 5]
        for mode in ("cycle", "move", "later"):
            compare(cycles, mode)
    for arm in VARIANTS:
        print("Quiet cycles led by", arm)
        compare([r for r in filtered if r["step"] >= 5 and next(iter(r["results"])) == arm], "cycle")
        moves = [(s["ms"], r["batch"], r["step"], i, quiet(r), metrics([s])) for r in rows
                 for i, s in enumerate(r["results"][arm]["samples"]) if s["mode"] == "move"]
        for move in sorted(moves, reverse=True)[:5]:
            print(arm, *move)


def allocations(runs):
    """Report warm per-operation MiB. Nested counters are included in their parent totals."""
    for run in runs:
        for phase in ("rebuild", "busy", "move"):
            samples = [s for s in run["samples"] if s["phase"] == phase]
            counters = {k: mean(s["regions"][k]["bytes"] for s in samples) / 2**20
                        for k in samples[0]["regions"]}
            binding = sum(counters[k] for k in ("roots", "setup", "ready", "admission", "attach", "validation"))
            output = sum(counters[k] for k in ("arrays", "childRecords", "rootRecords"))
            counters.update(binding=binding, dtoAndList=output, projectionOther=counters["projection"] - output,
                            scheduling=counters["ready"] - counters["prepare"])
            print(run["shape"], phase, {k: round(v, 5) for k, v in counters.items()})


def sorting(baseline, trial):
    """Compare private array sorting across complete warm rebuilds and seven-change cycles."""
    for a, b in zip(baseline, trial, strict=True):
        for label, phases, count in (("rebuild", {"rebuild"}, 2), ("cycle", {"move", "facility", "busy"}, 11)):
            for run in (a, b):
                samples = [s for s in run["samples"] if s["phase"] in phases]
                total = sum(s["allocated"] for s in samples)
                prepare = sum(s["regions"]["prepare"]["bytes"] for s in samples)
                maps = sum(s["regions"]["requests"]["bytes"] for s in samples)
                print(run["shape"], label, "total, prepare, outside maps MiB",
                      *(round(v / count / 2**20, 4) for v in (total, prepare, prepare - maps)))


if __name__ == "__main__":
    batches = [read_json(HERE / f"utf8-flat{suffix}.json")["conditions"]["runs"] for suffix in ("", "-repeat")]
    for i, rows in enumerate(batches):
        print("Run", i + 1)
        latency(rows)
    print("Combined")
    latency(batches[0] + batches[1])
    baseline = read_json(HERE / "binding-bytes.json")["conditions"]["runs"]
    trial = read_json(HERE / "binding-bytes-sorted.json")["conditions"]["runs"]
    allocations(baseline)
    sorting(baseline, trial)
