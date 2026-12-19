"""Compare instrumented reader costs with the original delegate, keeping size and round paired."""
from statistics import mean, median

from fanout_profile_summary import HERE, read_json


def adjusted(sample, name):
    """Subtract the sample's mean empty-clock cost for each bracket without truncating noise."""
    detail = sample["detail"]
    item = detail[name]
    empty = detail["Empty"]
    return item["ms"] - item["calls"] * empty["ms"] / empty["calls"]


VARIANTS = ("control", "groups", "fields", "repeat")


def report(rows, quiet=False):
    """Compare complete sets of all four timings within each round."""
    for size in (400, 800):
        rounds = {}
        for row in rows:
            sample = row["samples"][-1]
            if sample["page"] != size:
                continue
            if quiet and (row["windows"][-1] < 70 or row["idle"] < 60):
                continue
            key = row["batch"], (row["step"] - 5) // (2 * len(VARIANTS))
            group = rounds.setdefault(key, {})
            if row["variant"] in group:
                raise ValueError(f"Duplicate trial at {size}, {key}")
            group[row["variant"]] = sample
        matched = [group for group in rounds.values() if set(group) == set(VARIANTS)]
        if not quiet and len(matched) != 16:
            raise ValueError(f"Incomplete reader schedule at {size}")
        print(size, "low load" if quiet else "all", len(matched))
        if not matched:
            continue
        # Repeating the same checks adds three passes with no inner stopwatch.
        for key in ("ms", "cpuMs"):
            marginal = [(g["repeat"]["phases"]["projection"][key] -
                         g["control"]["phases"]["projection"][key]) / 3 for g in matched]
            print("extra guard pass", key, "mean, median, positive", round(mean(marginal), 3),
                  round(median(marginal), 3), sum(x > 0 for x in marginal))
        for variant in VARIANTS:
            samples = [g[variant] for g in matched]
            wall = mean(s["phases"]["projection"]["ms"] for s in samples)
            print(variant, "projection ms", round(wall, 3))
            for name in samples[0]["detail"] or {}:
                raw = mean(s["detail"][name]["ms"] for s in samples)
                net = mean(adjusted(s, name) for s in samples)
                print(name, samples[0]["detail"][name]["calls"], round(raw, 3), round(net, 3))


if __name__ == "__main__":
    cycles = [r for r in read_json(HERE / "reader-profile.json")["conditions"]["runs"] if r["step"] >= 5]
    report(cycles)
    report(cycles, quiet=True)
