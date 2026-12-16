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
                values[key][row["arm"]] = group
    pairs = defaultdict(list)
    for (shape, name, _, _, _), group in values.items():
        if set(group) != set(ARMS):
            raise ValueError("Incomplete worker set")
        pairs[shape, name].append(group)
    return pairs


def totals(samples):
    """Return wall time, client CPU and managed MiB across the group of commits."""
    return (sum(s["ms"] for s in samples),
            sum(s["userMs"] + s["kernelMs"] for s in samples),
            sum(s["allocated"] for s in samples) / 2**20)


def packing(samples):
    """Keep exact synchronous allocation separate from approximate process phase counters."""
    phases = [s["phases"] for s in samples]

    def phase(names, key="bytes"):
        """Sum disjoint regions measured outside concurrent provider calls."""
        return sum(p[name][key] for p in phases for name in names if name in p)

    rows = sum(s["packing"]["Rows"] for s in samples)
    size = sum(s["packing"]["Bytes"] for s in samples)
    payload = sum(s["packing"]["Payload"] for s in samples)
    mib = 2**20
    binding = ("roots", "requests", "admit", "attach", "validate")
    return dict(total=totals(samples)[2], pack=size / mib, perRoot=size / rows,
                payload=payload / mib, outside=totals(samples)[2] - size / mib,
                source=phase(["source"]) / mib, binding=phase(binding) / mib,
                projection=phase(["projection"]) / mib, identities=phase(["identities"]) / mib,
                write=phase(["write"]) / mib, control=phase(["control"]) / mib,
                jsonCpu=phase(["json"], "cpuMs"), writeCpu=phase(["write"], "cpuMs"),
                packWriteMs=phase(["json", "write"], "ms"))


def allocation_summary(pairs):
    """Compare observed end-to-end savings to the packing delta and the C# allocation gap."""
    for (shape, label), groups in pairs.items():
        print(shape, label, len(groups))
        values = {}
        for arm in ARMS:
            rows = [packing(group[arm]) for group in groups]
            values[arm] = {k: mean(row[k] for row in rows) for k in rows[0]}
            if arm == ARMS[0]:
                print("means", *values[arm])
            print(arm, *(round(x, 4) for x in values[arm].values()))
        control, current, trial = (values[a] for a in ARMS)
        gap = current["total"] - control["total"]
        saved = current["total"] - trial["total"]
        print("gap, extra packing vs C#, saved, residual MiB",
              *(round(x, 4) for x in (gap, current["pack"] - control["pack"], saved, gap - saved)))


def summarize(reports, include_packing=False):
    """Print means, nearest-rank latencies and candidate wins against both controls."""
    print("mean ms / CPU ms / MiB / p50 / p95 per arm", *ARMS, "then percent change and wins")
    pairs = observations(reports)
    for (shape, label), groups in pairs.items():
        print(shape, label, len(groups), end=" | ")
        times = {}
        for arm in ARMS:
            ms, cpu, mib = zip(*(totals(g[arm]) for g in groups), strict=True)
            times[arm] = ms
            stats = (mean(ms), mean(cpu), mean(mib), *percentiles(ms)[:2])
            print(*(f"{x:.3f}" for x in stats), end=" | ")
        new = times["compiled"]
        for control in ARMS[:2]:
            old = times[control]
            print(f"{100 * (mean(new) / mean(old) - 1):+.2f}%",
                  sum(a < b for a, b in zip(new, old, strict=True)), end=" ")
        print()
    if include_packing:
        allocation_summary(pairs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", nargs="*", type=Path)
    parser.add_argument("--packing", action="store_true", help="Use the document allocation diagnostic archives")
    args = parser.parse_args()
    paths = args.reports
    if not paths:
        stem = "document-allocations" if args.packing else "store-refresh"
        paths = [HERE / f"{stem}{suffix}.json" for suffix in ("", "-reverse")]
    summarize([read_json(path) for path in paths], args.packing)
