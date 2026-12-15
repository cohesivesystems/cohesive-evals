"""Render paired throughput and latency tables from a completed batch-size archive."""
import argparse
from collections import defaultdict
import json
from math import ceil
from pathlib import Path


def percentiles(values):
    """Return nearest-rank p50, p95 and p99 in milliseconds for a nonempty distribution."""
    ordered = sorted(values)
    return [ordered[ceil(len(ordered) * p / 100) - 1] for p in (50, 95, 99)]


def metrics(samples, size, rate):
    """Pool transactions and charge each notification through the end of its own commit."""
    duration = []
    latency = []
    for sample in samples:
        for group, (start, finish) in enumerate(zip(sample["starts"], sample["finishes"], strict=True)):
            duration.append(finish - start)
            for index in range(group * size, (group + 1) * size):
                arrival = index * 1000 / rate if rate else 0
                latency.append(finish - arrival)
    elapsed = sum(sample["finishes"][-1] for sample in samples)
    allocated = sum(sample["allocated"] for sample in samples)
    return (len(latency) * 1000 / elapsed, allocated / len(latency),
            *percentiles(duration), *percentiles(latency))


def render(*reports):
    """Produce Markdown for combined and per-shape samples, refusing failed runs."""
    if not reports or not all(report["passed"] for report in reports):
        raise ValueError("Incomplete benchmark")
    for report in reports[1:]:
        if report["conditions"].get("revision") != reports[0]["conditions"].get("revision"):
            raise ValueError("Cannot pool different SDK revisions")
        for key in ("length", "inputs"):
            if report["conditions"][key] != reports[0]["conditions"][key]:
                raise ValueError(f"Changed comparison input: {key}")
    runs = [run for report in reports for run in report["conditions"]["runs"]]
    for shape in ("combined", "flat", "skew"):
        groups = defaultdict(list)
        for run in runs:
            if shape not in ("combined", run["shape"]):
                continue
            for stream in run["streams"]:
                for arm, sample in stream["samples"].items():
                    groups[stream["rate"], stream["perRoot"], stream["size"], arm].append(sample)
        section = None
        for rate, per_root, size, arm in sorted(groups, key=lambda key: (*key[:3], key[3] == "compiled")):
            samples = groups[rate, per_root, size, arm]
            if section != (rate, per_root):
                section = (rate, per_root)
                profile = f"{rate:,}/s" if rate else "backlog"
                owners = "distinct" if per_root == 1 else "repeated"
                yield f"\n## {shape.title()} · {profile} · {owners} owners\n"
                yield "| Size | Arm | Changes/s | B/change | Tx p50 | Tx p95 | Tx p99 | End p50 | End p95 | End p99 |"
                yield "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|"
            throughput, allocation, *times = metrics(samples, size, rate)
            label = "C#" if arm == "conventional" else "Cohesive"
            values = " | ".join(f"{value:.2f}" for value in times)
            yield f"| {size} | {label} | {throughput:,.0f} | {allocation:,.0f} | {values} |"

    yield "\n## Paced p99 by individual stream\n"
    yield ("Each entry is the p99 arrival-to-commit time in milliseconds in one 4,096-change stream. "
           "The columns follow execution order within each run. The tables above pool raw latencies.")
    for index, report in enumerate(reports, 1):
        yield f"\n### Run {index}\n"
        yield "| Owners | Size | Arm | Flat | Flat reverse | Skew | Skew reverse |"
        yield "|---|---:|---|---:|---:|---:|---:|"
        paced = defaultdict(list)
        for run in report["conditions"]["runs"]:
            for stream in run["streams"]:
                if stream["rate"]:
                    for arm, sample in stream["samples"].items():
                        key = stream["perRoot"], stream["size"], arm == "compiled"
                        paced[key].append(metrics([sample], stream["size"], stream["rate"])[-1])
        for (per_root, size, compiled), values in sorted(paced.items()):
            owners = "Distinct" if per_root == 1 else "Repeated"
            label = "Cohesive" if compiled else "C#"
            times = " | ".join(f"{value:.2f}" for value in values)
            yield f"| {owners} | {size} | {label} | {times} |"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", nargs="+", type=Path)
    args = parser.parse_args()
    reports = [json.loads(path.read_text()) for path in args.archives]
    revision = reports[0]["conditions"].get("revision")
    section = "optimized-batches-against-conventional-c" if revision else "batch-sizes-against-conventional-c"
    title = f"Load Search batch sizes on {revision[:8]}" if revision else "Load Search batch sizes"
    print(f"# {title}\n\nTx measures transaction time in ms. End measures scheduled arrival through commit in ms. "
          "B/change measures process-wide managed allocation in bytes per notification. "
          f"See the [method and interpretation](README.md#{section}).")
    print("\n".join(render(*reports)))
