"""Collect matched native allocation profiles and concurrent Order Details timings."""

import base64
import gzip
import json
import shutil
from contextlib import ExitStack
from dataclasses import dataclass
from hashlib import sha256
from math import ceil
from statistics import median

from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details.experiments import BUILD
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

LEVELS = (1, 8, 32, 64)
POOL = max(LEVELS)
WARM = 8192
COUNT = 2048
ROUNDS = 6
TRACED = 24000
METRICS = ("requestsPerSecond", "p50Us", "p95Us", "p99Us", "bytesPerRequest")


@dataclass(frozen=True)
class Load:
    """Describe the client counts and fixed number of requests in a balanced trial."""

    levels: tuple[int, ...] = LEVELS
    count: int = COUNT
    rounds: int = ROUNDS


DEFAULT_LOAD = Load()


def build(source, work, *, patch=None):
    """Build the diagnostic executable outside the checkout, ignoring prior outputs."""
    target = work / source.name
    shutil.copytree(source, target, ignore=shutil.ignore_patterns("obj", "bin"))
    if patch:
        run("git", "apply", patch, cwd=target)
    run("dotnet", "build", target, *BUILD, cwd=target)
    return target / "bin/Release/net10.0" / (source.name + ".dll")


def identity(host):
    """Keep just the service and native fixture identity shared by all measurements."""
    return {key: host[key] for key in ("binaries", "seed", "layout", "version")}


def expected_hosts(results, experiment="allocation"):
    """Require a complete serial comparison on these pinned builds as a prerequisite."""
    if read_json(results / "sdk.json")["experiment"] != experiment or report(
        results
    ) != read_json(results / "summary.json"):
        raise ValueError("Expected verified serial comparison")
    return read_json(results / "first/prepared.json")["hosts"]


def traces(root, work, hosts, analyzer_source):
    """Mark a serial batch on each host and keep only aggregate allocation sites."""
    target = work / "traces"
    target.mkdir()
    analyzer = build(analyzer_source, work)
    reference = {}
    for label in hosts:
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


def concurrent(root, work, hosts, client_source, load=DEFAULT_LOAD, *, patch=None):
    """Run a closed-loop client against three matched pools per fresh trial."""
    labels = tuple(hosts)
    target = work / "concurrent"
    target.mkdir()
    client = build(client_source, work, patch=patch)
    reference = {}
    for trial in TRIALS:
        path = target / trial
        path.mkdir()
        with ExitStack() as stack:
            urls = {}
            observed = {}
            for label in labels:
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
                    "Count": load.count,
                    "Sql": {
                        label: h["before"]["statementSha256"]
                        for label, h in hosts.items()
                    },
                    "Body": base64.b64encode(reference["small"][1]).decode(),
                    "Schedule": [
                        {"Label": label, "Concurrency": level}
                        for label, level in schedule(labels, load.levels, load.rounds)
                    ],
                },
            )
            raw = path / "samples.json"
            run("dotnet", client, config, raw, timeout=420)
            data = read_json(raw)
            data["hosts"] = observed
            data["bodySha256"] = sha256(reference["small"][1]).hexdigest()
            validate(data, hosts, load)
            (target / f"{trial}.json.gz").write_bytes(
                gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0)
            )
            print(trial, "concurrency verified", flush=True)


def validate(data, hosts, load=DEFAULT_LOAD):
    """Account for every measured lookup across all pooled PostgreSQL sessions."""
    labels = tuple(hosts)
    if data["frequency"] <= 0 or data["hosts"] != {
        k: identity(v) for k, v in hosts.items()
    }:
        raise ValueError("Unexpected service or clock")
    for label in labels:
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
            != load.count * load.rounds * len(load.levels)
        ):
            raise ValueError("Pool execution mismatch")
    batches = data["observations"]
    if [(b["label"], b["concurrency"]) for b in batches] != list(
        schedule(labels, load.levels, load.rounds)
    ):
        raise ValueError("Invalid concurrency schedule")
    for label in labels:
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


def metrics(batch, frequency, load=DEFAULT_LOAD):
    """Compute nearest-rank latencies and application process deltas for one batch."""
    ticks = sorted(batch["ticks"])
    start, end = batch["start"], batch["end"]
    elapsed = batch["elapsed"]
    allocated = end["allocated"] - start["allocated"]
    gc = [b - a for a, b in zip(start["collections"], end["collections"], strict=True)]
    if (
        len(ticks) != load.count
        or min(ticks) <= 0
        or ticks[-1] > elapsed
        or allocated <= 0
        or end["ticks"] <= start["ticks"]
        or len(gc) != 3
        or min(gc) < 0
    ):
        raise ValueError("Incomplete client or GC observations")
    return {
        "requestsPerSecond": load.count * frequency / elapsed,
        **{
            f"p{n}Us": ticks[ceil(load.count * n / 100) - 1] * 1e6 / frequency
            for n in (50, 95, 99)
        },
        "bytesPerRequest": allocated / load.count,
        "gc": gc,
    }


def concurrent_summary(folder, hosts, load=DEFAULT_LOAD):
    """Replay the raw timings and compare readers within the same rotated round."""
    labels = tuple(hosts)
    rows = {str(level): {label: [] for label in labels} for level in load.levels}
    expected = json.dumps(
        fixture(COUNTS)[1]["small"][1], separators=(",", ":")
    ).encode()
    expected_hash = sha256(expected).hexdigest()
    for trial in TRIALS:
        with gzip.open(folder / f"{trial}.json.gz", "rt") as f:
            data = json.load(f)
        validate(data, hosts, load)
        if data["bodySha256"] != expected_hash:
            raise ValueError("Wrong client reference body")
        for b in data["observations"]:
            rows[str(b["concurrency"])][b["label"]].append(
                metrics(b, data["frequency"], load)
            )
    result = {}
    for level, group in rows.items():
        summary = {}
        candidate = labels[-1]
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
                            new[start : start + load.rounds],
                            old[start : start + load.rounds],
                        )["pairedRatio"]
                        for start in range(0, len(new), load.rounds)
                    ],
                }
            summary[f"{candidate}Vs{label.title()}"] = ratios
        result[level] = summary
    return result
