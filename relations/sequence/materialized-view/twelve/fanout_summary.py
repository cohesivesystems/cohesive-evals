"""Report cycle and rename costs by page size, retaining the original paired load filter."""
from collections import defaultdict
from statistics import mean

from skew_summary import ARMS, HERE, percentiles, quiet, read_json, totals


def metrics(result):
    """Separate elapsed time for moves, smaller renames and the high-fanout rename."""
    samples = result["samples"]
    busy = samples[-1]
    moves = [s["ms"] for s in samples if s["mode"] == "move"]
    smaller = sum(s["ms"] for s in samples[:-1] if s["mode"] != "move")
    return dict(cycle=totals(result)["cycle"], busy=busy["ms"], moves=mean(moves), smaller=smaller,
                calls=busy["calls"], mib=busy["allocated"] / 2**20,
                cpu=busy["userMs"] + busy["kernelMs"], sql=busy["sqlMs"],
                writes=busy["writeMs"], pause=busy["pauseMs"])


def report(rows):
    """Print pooled means and nearest-rank latency percentiles, including within-round wins."""
    groups = defaultdict(list)
    rounds = defaultdict(dict)
    for row in rows:
        for arm, result in row["results"].items():
            size = result["samples"][-1]["page"]
            data = metrics(result)
            groups[size, arm].append(data)
            rounds[arm, row["batch"], (row["step"] - 5) // 5][size] = data
    print("size arm n | cycle busy moves smaller calls MiB CPU SQL writes GC | busy p50 p95 | cycle p95 | wins vs 50")
    for (size, arm), values in sorted(groups.items()):
        paired = [v for (a, _, _), v in rounds.items() if a == arm and 50 in v and size in v]
        wins = sum(v[size]["busy"] < v[50]["busy"] for v in paired)
        means = [mean(v[k] for v in values) for k in values[0]]
        busy = percentiles([v["busy"] for v in values])
        cycle = percentiles([v["cycle"] for v in values])
        print(size, arm, len(values), *(round(x, 2) for x in (*means, *busy[:2], cycle[1])),
              f"{wins}/{len(paired)}" if size != 50 else "-")

    for arm in ARMS:
        for start, end in ((50, 400), (400, 800)):
            matched = [v for (a, _, _), v in rounds.items() if a == arm and start in v and end in v]
            for key in ("busy", "cycle"):
                differences = [v[end][key] - v[start][key] for v in matched]
                if differences:
                    print(arm, start, end, key, "mean delta", round(mean(differences), 2),
                          "wins", sum(d < 0 for d in differences), "of", len(differences))


if __name__ == "__main__":
    cycles = [r for r in read_json(HERE / "fanout-pages.json")["conditions"]["runs"] if r["step"] >= 5]
    for label, subset in (("all", cycles), ("low load", [r for r in cycles if quiet(r)]),
                          ("first", [r for r in cycles if r["batch"] == 0]),
                          ("reverse", [r for r in cycles if r["batch"] == 1])):
        print(label)
        report(subset)
