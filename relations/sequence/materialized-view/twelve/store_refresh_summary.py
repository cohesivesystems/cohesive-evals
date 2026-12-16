"""Report matched publications and committed changes for the three full-refresh workers."""
import argparse
from collections import defaultdict
from pathlib import Path
from statistics import mean

from batch_percentiles import percentiles
from retirement import ARMS, BUILDS, HERE, read_json


def observations(reports):
    """Index each operation by schedule, step and position so reversed worker order cannot mispair it."""
    values = defaultdict(dict)
    for report in reports:
        if not report["passed"]:
            raise ValueError("Failed qualification or verification")
        data = report["conditions"]
        for row in data["runs"]:
            step = row["step"]
            samples = row["samples"]
            label = "cycle"
            if step < BUILDS:
                label = "initial" if step == 0 else "replacement"
            groups = [(label, -1, samples)]
            if step >= BUILDS:
                for index, sample in enumerate(samples):
                    mode = sample["mode"]
                    groups.append((mode if mode in ("move", "busy") else "other rename", index, [sample]))
                    if mode == "move" and (step, index) != (BUILDS, 0):
                        groups.append(("later move", index, [sample]))
            for name, index, group in groups:
                key = (row["shape"], name, data["reverse"], step, index)
                if row["arm"] in values[key]:
                    raise ValueError(f"Repeated worker at {key}")
                values[key][row["arm"]] = (
                    sum(s["ms"] for s in group),
                    sum(s["userMs"] + s["kernelMs"] for s in group),
                    sum(s["allocated"] for s in group) / 2**20)
    pairs = defaultdict(list)
    for (shape, name, _, _, _), group in values.items():
        if set(group) != set(ARMS):
            raise ValueError("Incomplete worker set")
        pairs[shape, name].append(group)
    return pairs


def summarize(reports):
    """Print means, nearest-rank latencies and candidate wins against both controls."""
    print("mean ms / CPU ms / MiB / p50 / p95 per arm", *ARMS, "then percent change and wins")
    for (shape, label), groups in observations(reports).items():
        print(shape, label, len(groups), end=" | ")
        times = {}
        for arm in ARMS:
            ms, cpu, mib = zip(*(g[arm] for g in groups), strict=True)
            times[arm] = ms
            stats = (mean(ms), mean(cpu), mean(mib), *percentiles(ms)[:2])
            print(*(f"{x:.3f}" for x in stats), end=" | ")
        new = times["compiled"]
        for control in ARMS[:2]:
            old = times[control]
            print(f"{100 * (mean(new) / mean(old) - 1):+.2f}%",
                  sum(a < b for a, b in zip(new, old, strict=True)), end=" ")
        print()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", nargs="*", type=Path,
                        default=[HERE / f"store-refresh{suffix}.json" for suffix in ("", "-reverse")])
    summarize([read_json(path) for path in parser.parse_args().reports])
