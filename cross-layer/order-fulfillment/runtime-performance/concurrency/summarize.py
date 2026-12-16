"""Replay the independent audit and print paired throughput and completion latency."""
import argparse
import gzip
import hashlib
import json
from math import ceil
from pathlib import Path
from statistics import median

from audit import check, require
from run import POLICIES, SCENARIOS, schedule


def metrics(data):
    """Measure completed commands per second, nearest-rank latency and retries."""
    rows = data["rows"]
    latencies = sorted(row["latency_ns"] / 1e6 for row in rows)
    result = dict(per_second=len(rows) * 1e9 / data["elapsed_ns"],
                  retries=sum(row["attempts"] - 1 for row in rows),
                  retried=sum(row["attempts"] > 1 for row in rows),
                  max_attempts=max(row["attempts"] for row in rows))
    for percentile in (50, 95, 99):
        result[f"p{percentile}_ms"] = latencies[ceil(len(rows) * percentile / 100) - 1]
    return result


def read_arms(directory, manifest):
    """Check a complete capture and reject any changed manifest."""
    require(json.loads((directory / "manifest.json").read_text()) == manifest, "unmatched runs")
    trials = manifest["trials"]
    require(trials == list(schedule()), "unexpected schedule")
    arms = {}
    with gzip.open(directory / "observations.jsonl.gz", "rt") as stream:
        for index, trial in enumerate(trials):
            line = stream.readline()
            require(line, f"missing trial {index}")
            data = json.loads(line)
            check(trial, data)
            arms[trial["scenario"], trial["policy"], trial["round"]] = metrics(data)
        require(not stream.readline(), "unexpected extra observations")

    return arms


def summarize(*directories):
    """Aggregate matched runs while preserving round pairs and retry counts."""
    manifest = json.loads((directories[0] / "manifest.json").read_text())
    for name in ("reserve.rs", "Reserve.lean", "prepare.sh", "run.py", "audit.py"):
        digest = hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
        require(digest == manifest["sha256"][name], f"source drift in {name}")
    seen = set()
    runs = []
    for directory in directories:
        digest = hashlib.sha256((directory / "observations.jsonl.gz").read_bytes()).hexdigest()
        require(digest not in seen, "duplicate capture")
        seen.add(digest)
        runs.append(read_arms(directory, manifest))
    report = {}
    rounds = sorted({t["round"] for t in manifest["trials"]})
    for name, _, _ in SCENARIOS:
        item = {}
        for policy in POLICIES:
            group = [arms[name, policy, i] for arms in runs for i in rounds]
            aggregated = {key: round(median(a[key] for a in group), 3)
                          for key in ("per_second", "p50_ms", "p95_ms", "p99_ms")}
            aggregated["retried"] = sum(a["retried"] for a in group)
            aggregated["retries"] = sum(a["retries"] for a in group)
            aggregated["max_attempts"] = max(a["max_attempts"] for a in group)
            item[policy] = aggregated
        ratios = [arms[name, "serialized", i]["per_second"] /
                  arms[name, "optimistic", i]["per_second"] for arms in runs for i in rounds]
        item["serialized_over_optimistic"] = [round(r, 4) for r in ratios]
        item["median_ratio"] = round(median(ratios), 4)
        report[name] = item
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="+")
    print(json.dumps(summarize(*parser.parse_args().directory), indent=2))
