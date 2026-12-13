"""Profile native eight-child allocations and concurrent HTTP reads on pinned binaries."""

import argparse
import base64
import gzip
import json
import shutil
from contextlib import ExitStack
from hashlib import sha256
from math import ceil
from pathlib import Path
from statistics import median

from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details.experiments import REGISTRY
from cohesive_evals.order_details.fixture import COUNTS, fixture
from cohesive_evals.order_details.prepared import report
from cohesive_evals.order_details.sampling import (
    batch,
    opened,
    prepared_snapshot,
    schedule,
)
from cohesive_evals.paired import TRIALS, compare
from cohesive_evals.runtime import capture, run

HERE = Path(__file__).resolve().parent
STUDY = REGISTRY["allocation"].study
LEVELS = (1, 8, 32, 64)
POOL = max(LEVELS)
WARM = 8192
COUNT = 2048
ROUNDS = 6
TRACED = 24000
METRICS = ("requestsPerSecond", "p50Us", "p95Us", "p99Us", "bytesPerRequest")


def build(source, work):
    """Build the diagnostic executable outside the checkout, ignoring prior outputs."""
    from prepare import BUILD

    target = work / source.name
    shutil.copytree(source, target, ignore=shutil.ignore_patterns("obj", "bin"))
    run("dotnet", "build", target, *BUILD, cwd=target)
    return target / "bin/Release/net10.0" / (source.name + ".dll")


def identity(host):
    """Keep just the service and native fixture identity shared by all measurements."""
    return {key: host[key] for key in ("binaries", "seed", "layout", "version")}


def expected_hosts(results):
    """Require a complete serial comparison on these pinned builds as a prerequisite."""
    if read_json(results / "sdk.json")["experiment"] != "allocation" or report(
        results
    ) != read_json(results / "summary.json"):
        raise ValueError("Expected verified allocation comparison")
    return read_json(results / "first/prepared.json")["hosts"]


def traces(root, work):
    """Mark a serial batch on each host and keep only aggregate allocation sites."""
    target = work / "traces"
    target.mkdir()
    analyzer = build(HERE / "cpu/Stacks", work)
    reference = {}
    for label in STUDY.labels:
        with ExitStack() as stack:
            client, host = opened(
                stack,
                root,
                target,
                label,
                "native",
                True,
                reference,
                trace="allocations",
            )
            host["before"] = prepared_snapshot(client)
            data = batch(client, "small", reference, TRACED)
            host["after"] = prepared_snapshot(client)
        trace = target / label / "sample.nettrace"
        sites = json.loads(capture("dotnet", analyzer, trace, "--allocations"))
        dump(
            target / f"{label}.json",
            {
                "host": host,
                "allocated": data["allocated"],
                "calls": len(data["ns"]),
                "sites": sites,
            },
        )
        print(label, "allocation trace complete", flush=True)


def trace_summary(folder, hosts):
    """Validate preparation and sampled traffic against independent process totals."""
    summary = {}
    for label in hosts:
        record = read_json(folder / f"{label}.json")
        host = record["host"]
        first, last = host["before"], host["after"]
        if (
            identity(host) != identity(hosts[label])
            or first != hosts[label]["before"]
            or last != {**first, "generic": first["generic"] + TRACED}
            or record["calls"] != TRACED
            or record["allocated"] <= 0
        ):
            raise ValueError("Wrong traced service or prepared count")
        sites = record["sites"]
        if not sites or any(
            min(s["samples"], s["weight"]) <= 0 or not s["site"] or not s["type"]
            for s in sites
        ):
            raise ValueError("Invalid allocation tick")
        traffic = sum(s["weight"] for s in sites)
        if abs(traffic / record["allocated"] - 1) > 0.05:
            raise ValueError("Allocation samples do not cover measured traffic")
        summary[label] = {
            "bytesPerRequest": record["allocated"] / TRACED,
            "samples": sum(s["samples"] for s in sites),
            "sampledBytesPerRequest": traffic / TRACED,
            "byteArraysPerRequest": sum(
                s["weight"] for s in sites if s["type"] == "System.Byte[]"
            )
            / TRACED,
        }
    return summary


def concurrent(root, work, hosts):
    """Run a closed-loop client against three matched pools per fresh trial."""
    target = work / "concurrent"
    target.mkdir()
    client = build(HERE / "allocation/Client", work)
    reference = {}
    for trial in TRIALS:
        path = target / trial
        path.mkdir()
        with ExitStack() as stack:
            urls = {}
            observed = {}
            for label in STUDY.labels:
                conn, host = opened(
                    stack, root, path, label, "native", True, reference, pool_size=POOL
                )
                observed[label] = identity(host)
                if observed[label] != identity(hosts[label]):
                    raise ValueError("Changed concurrency fixture")
                urls[label] = f"http://127.0.0.1:{conn.port}/"
            config = path / "input.json"
            dump(
                config,
                {
                    "Urls": urls,
                    "Pool": POOL,
                    "Warm": WARM,
                    "Count": COUNT,
                    "Sql": {
                        label: h["before"]["statementSha256"]
                        for label, h in hosts.items()
                    },
                    "Body": base64.b64encode(reference["small"][1]).decode(),
                    "Schedule": [
                        {"Label": label, "Concurrency": level}
                        for label, level in schedule(STUDY.labels, LEVELS, ROUNDS)
                    ],
                },
            )
            raw = path / "samples.json"
            run("dotnet", client, config, raw, timeout=420)
            data = read_json(raw)
            data["hosts"] = observed
            data["bodySha256"] = sha256(reference["small"][1]).hexdigest()
            validate(data, hosts)
            (target / f"{trial}.json.gz").write_bytes(
                gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0)
            )
            print(trial, "concurrency verified", flush=True)


def validate(data, hosts):
    """Account for every measured lookup across all pooled PostgreSQL sessions."""
    if data["frequency"] <= 0 or data["hosts"] != {
        k: identity(v) for k, v in hosts.items()
    }:
        raise ValueError("Unexpected service or clock")
    for label in STUDY.labels:
        digest = hosts[label]["before"]["statementSha256"]
        if data["warmups"][label] not in range(WARM, WARM * 6, WARM):
            raise ValueError("Unexpected client warmup")
        snapshots = []
        for phase in ("before", "after"):
            pool = data[phase][label]
            counts = {b["pid"]: b["plans"].get(digest) for b in pool}
            if (
                len(pool) != POOL
                or len(counts) != POOL
                or any(not c or c[0] <= 0 for c in counts.values())
            ):
                raise ValueError("Incomplete prepared pool")
            snapshots.append(counts)
        before, after = snapshots
        if (
            before.keys() != after.keys()
            or any(after[k][0] < v[0] or after[k][1] != v[1] for k, v in before.items())
            or sum(after[k][0] - v[0] for k, v in before.items())
            != COUNT * ROUNDS * len(LEVELS)
        ):
            raise ValueError("Pool execution mismatch")
    batches = data["observations"]
    if [(b["label"], b["concurrency"]) for b in batches] != list(
        schedule(STUDY.labels, LEVELS, ROUNDS)
    ):
        raise ValueError("Invalid concurrency schedule")
    for label in STUDY.labels:
        if (
            len(
                {
                    b[k]["pid"]
                    for b in batches
                    if b["label"] == label
                    for k in ("start", "end")
                }
            )
            != 1
        ):
            raise ValueError("Service restarted")


def metrics(batch, frequency):
    """Compute nearest-rank latencies and application process deltas for one batch."""
    ticks = sorted(batch["ticks"])
    start, end = batch["start"], batch["end"]
    elapsed = batch["elapsed"]
    allocated = end["allocated"] - start["allocated"]
    gc = [b - a for a, b in zip(start["collections"], end["collections"], strict=True)]
    if (
        len(ticks) != COUNT
        or min(ticks) <= 0
        or ticks[-1] > elapsed
        or allocated <= 0
        or end["ticks"] <= start["ticks"]
        or len(gc) != 3
        or min(gc) < 0
    ):
        raise ValueError("Incomplete client or GC observations")
    return {
        "requestsPerSecond": COUNT * frequency / elapsed,
        **{
            f"p{n}Us": ticks[ceil(COUNT * n / 100) - 1] * 1e6 / frequency
            for n in (50, 95, 99)
        },
        "bytesPerRequest": allocated / COUNT,
        "gc": gc,
    }


def concurrent_summary(folder, hosts):
    """Replay the raw timings and compare readers within the same rotated round."""
    rows = {str(level): {label: [] for label in STUDY.labels} for level in LEVELS}
    expected = json.dumps(
        fixture(COUNTS)[1]["small"][1], separators=(",", ":")
    ).encode()
    expected_hash = sha256(expected).hexdigest()
    for trial in TRIALS:
        with gzip.open(folder / f"{trial}.json.gz", "rt") as f:
            data = json.load(f)
        validate(data, hosts)
        if data["bodySha256"] != expected_hash:
            raise ValueError("Wrong client reference body")
        for b in data["observations"]:
            rows[str(b["concurrency"])][b["label"]].append(
                metrics(b, data["frequency"])
            )
    result = {}
    for level, group in rows.items():
        summary = {}
        candidate = STUDY.labels[-1]
        for label, batches in group.items():
            summary[label] = {key: median(b[key] for b in batches) for key in METRICS}
            summary[label]["gc"] = [sum(b["gc"][i] for b in batches) for i in range(3)]
            if label == candidate:
                continue
            ratios = {}
            for key in METRICS:
                new = [b[key] for b in group[candidate]]
                old = [b[key] for b in batches]
                paired = compare(new, old)
                ratios[key] = {
                    "ratio": paired["pairedRatio"],
                    "wins": sum(a > b for a, b in zip(new, old, strict=True))
                    if key == "requestsPerSecond"
                    else paired["faster"],
                    "trials": [
                        compare(
                            new[start : start + ROUNDS], old[start : start + ROUNDS]
                        )["pairedRatio"]
                        for start in range(0, len(new), ROUNDS)
                    ],
                }
            summary[f"{candidate}Vs{label.title()}"] = ratios
        result[level] = summary
    return result


def main():
    """Collect either diagnostic separately or verify both against the serial evidence."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "root",
        type=Path,
        help="Serial archive or completed --allocation scratch directory",
    )
    parser.add_argument(
        "--work", type=Path, help="Fresh diagnostic directory outside the checkout"
    )
    parser.add_argument("--study", choices=("traces", "concurrent"))
    args = parser.parse_args()
    root = args.root.resolve()
    if bool(args.work) != bool(args.study):
        parser.error("Use --work with --study for fresh collections")
    if args.work:
        work = args.work.resolve()
        if work.is_relative_to(HERE.parents[3]):
            parser.error("Choose an external directory")
        hosts = expected_hosts(root / "results")
        work.mkdir()
        if args.study == "traces":
            traces(root, work)
        else:
            concurrent(root, work, hosts)
    else:
        hosts = expected_hosts(root)
        work = root
    for name, summary in (
        ("traces", trace_summary),
        ("concurrent", concurrent_summary),
    ):
        if args.study and args.study != name:
            continue
        folder = work / name
        values = summary(folder, hosts)
        if args.work:
            dump(folder / "summary.json", values)
        elif read_json(folder / "summary.json") != values:
            raise ValueError(f"Stale {name} summary")
        print(name, "verified")


if __name__ == "__main__":
    main()
