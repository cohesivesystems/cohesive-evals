"""Summarize matched high-fanout variants and isolated projection stopwatch readings."""
from collections import defaultdict
from statistics import mean, median

from fanout_profile_summary import BINDING, HERE, costs, read_json


def metrics(sample):
    """Return elapsed, CPU and allocation measures for one verified facility rename."""
    result = dict(ms=sample["ms"], cpu=sample["userMs"] + sample["kernelMs"],
                  mib=sample["allocated"] / 2**20)
    for label, group in (("requests", ("requests",)), ("admission", ("roots", "admit")),
                         ("binding", BINDING), ("projection", ("projection",))):
        cpu, _, mib = costs([sample], group)
        result[label] = cpu
        result[label + "MiB"] = mib
    result["writeMs"] = sample["phases"]["write"]["ms"]
    return result


def report(rows):
    """Use control and candidate from the same round and size, retaining both load readings."""
    groups = defaultdict(dict)
    details = defaultdict(list)
    for row in rows:
        sample = row["samples"][-1]
        key = sample["page"], row["batch"], (row["step"] - 5) // 10
        groups[key][row["variant"]] = metrics(sample)
        if sample["detail"]:
            details[sample["page"]].append(sample["detail"])
    for size in (400, 800):
        for name in ("control", "reuse", "larger", "both"):
            pairs = [g for k, g in groups.items() if k[0] == size and name in g and "control" in g]
            if not pairs:
                continue
            print(size, name, len(pairs),
                  {k: round(mean(p[name][k] for p in pairs), 3) for k in pairs[0][name]})
            worst = max((p[name] for p in pairs), key=lambda m: m["ms"])
            print("median, maximum, write at maximum", round(median(p[name]["ms"] for p in pairs), 2),
                  round(worst["ms"], 2), round(worst["writeMs"], 2))
            if name != "control":
                print("delta and wins", {k: (round(mean(p[name][k] - p["control"][k] for p in pairs), 3),
                                            sum(p[name][k] < p["control"][k] for p in pairs))
                                         for k in ("binding", "cpu", "ms", "mib")})
        samples = details[size]
        if samples:
            for part in samples[0]:
                def adjusted(sample):
                    """Estimate elapsed time after subtracting the per-call empty bracket."""
                    empty = sample["Empty"]
                    return sample[part]["ms"] - empty["ms"] * sample[part]["calls"] / empty["calls"]

                print(size, part, "raw ms, adjusted ms, KiB",
                      round(mean(s[part]["ms"] for s in samples), 3),
                      round(mean(adjusted(s) for s in samples), 3),
                      round(mean(s[part]["bytes"] for s in samples) / 1024, 2))


if __name__ == "__main__":
    cycles = [r for r in read_json(HERE / "fanout-trials.json")["conditions"]["runs"] if r["step"] >= 5]
    report(cycles)
    print("Low load")
    report([r for r in cycles if r["windows"][-1] >= 70 and r["idle"] >= 60])
