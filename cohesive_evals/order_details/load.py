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

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details.experiments import BUILD, REGISTRY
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
    sessions: tuple[str, ...] = ()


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


def build_profile(work, sdk, source_dir, study, baseline, labels, *, pool_patch=None):
    """Add measurement points in clean exports and clone one SDK host for a matched control."""
    import prepare

    tail = prepare.HERE / "tail"

    source = prepare.build_inputs(work, sdk, study)
    prepare.stage_files(work, REGISTRY[study].build)
    adapter = source / "src/adapters/Cohesive.Adapters.Postgres"
    run("git", "apply", tail / "sdk.patch", cwd=adapter)
    shutil.copy2(source_dir / "TailTiming.cs.in", adapter / "TailTiming.cs")
    hosts = expected_hosts(baseline, study)
    control, original, variant = labels
    for label in (control, original):
        prepare.build_service(work, study, label, source)
        service = work / "conditions" / label
        project = service / prepare.PROJECT
        run("git", "apply", source_dir / "program.patch", cwd=project.parent)
        if pool_patch:
            run("git", "apply", pool_patch, cwd=project.parent)
        if label == control:
            run("git", "apply", tail / "control.patch", cwd=project.parent)
            shutil.copy2(
                source_dir / "TailTiming.cs.in", project.parent / "TailTiming.cs"
            )
        run(
            "dotnet",
            "build",
            project,
            "--no-restore",
            *prepare.BUILD,
            cwd=service,
            timeout=300,
        )
        hosts[label]["binaries"] = {
            f.name: sha(f) for f in sorted((service / prepare.BIN).glob("*.dll"))
        }
    conditions = work / "conditions"
    shutil.copytree(conditions / original, conditions / variant)
    return {
        **{label: hosts[label] for label in (control, original)},
        variant: hosts[original],
    }


def percentile(values):
    """Nearest-rank p99 used for both full trials and the per-batch selection."""
    return sorted(values)[ceil(len(values) * 0.99) - 1]


def bursts(folder, labels):
    """Count waits over 10 ms per 32-client batch without discarding any requests."""
    result = {}
    for trial in TRIALS:
        with gzip.open(folder / f"{trial}.json.gz", "rt") as stream:
            data = json.load(stream)
        result[trial] = {
            label: [
                sum(ticks * 100 > data["frequency"] for ticks in batch["ticks"])
                for batch in data["observations"]
                if batch["label"] == label and batch["concurrency"] == 32
            ]
            for label in labels
        }
    return result


def sensitivity(folder, labels):
    """Compare matched batch p99s to nearest-rank tails of all requests, by trial."""
    result = {}
    pooled = {label: [] for label in labels}
    for trial in TRIALS:
        with gzip.open(folder / f"{trial}.json.gz", "rt") as stream:
            data = json.load(stream)
        trial_data = {}
        for label in labels:
            batches = [
                b["ticks"]
                for b in data["observations"]
                if b["label"] == label and b["concurrency"] == 32
            ]
            pooled[label].extend(
                v * 1e6 / data["frequency"] for b in batches for v in b
            )
            trial_data[label] = {
                "batchP99Us": [
                    percentile(b) * 1e6 / data["frequency"] for b in batches
                ],
                "combinedP99Us": percentile([v for b in batches for v in b])
                * 1e6
                / data["frequency"],
            }
        result[trial] = trial_data
    result["allP99Us"] = {label: percentile(values) for label, values in pooled.items()}
    return result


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


def concurrent(
    root, work, hosts, client_source, load=DEFAULT_LOAD, *, patch=None, native=None
):
    """Run a closed-loop client against matched pools per fresh trial."""
    target = work / "concurrent"
    target.mkdir()
    client = build(client_source, work, patch=patch)
    reference = {}
    for trial in TRIALS:
        concurrent_trial(
            root, target, trial, hosts, client, load, reference, native=native
        )


def concurrent_trial(
    root, target, trial, hosts, client, load, reference, *, native=None, placement=None
):
    """Collect one validated trial, allowing measurements to alternate between machines."""
    labels = tuple(hosts)
    path = target / trial
    path.mkdir()
    with ExitStack() as stack:
        urls = {}
        observed = {}
        for label in labels:
            conn, host = opened(
                stack,
                root,
                path,
                label,
                "native",
                True,
                reference,
                pool_size=POOL,
                native=native,
                placement=placement,
            )
            observed[label] = identity(host)
            if observed[label] != identity(hosts[label]):
                raise ValueError("Changed concurrency fixture")
            urls[label] = (
                placement.url(label) if placement else f"http://127.0.0.1:{conn.port}/"
            )
        config = path / "input.json"
        dump(
            config,
            {
                "Urls": urls,
                "Sessions": load.sessions,
                "Pool": POOL,
                "Warm": WARM,
                "Count": load.count,
                "Sql": {
                    label: h["before"]["statementSha256"] for label, h in hosts.items()
                },
                "Body": base64.b64encode(reference["small"][1]).decode(),
                "Schedule": [
                    {"Label": label, "Concurrency": level}
                    for label, level in schedule(labels, load.levels, load.rounds)
                ],
            },
        )
        raw = path / "samples.json"
        if placement:
            placement.measure(client, config, raw)
        else:
            run("dotnet", client, config, raw, timeout=420)
        data = read_json(raw)
        data["clientSha256"] = sha(client)
        if placement:
            data["placement"] = placement.evidence()
        data["hosts"] = observed
        data["bodySha256"] = sha256(reference["small"][1]).hexdigest()
        validate(data, hosts, load)
        # Flag broken process counters during collection, while the raw file is available.
        for batch_data in data["observations"]:
            metrics(batch_data, data["frequency"], load)
        (target / f"{trial}.json.gz").write_bytes(
            gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0)
        )
        print(trial, "concurrency verified", flush=True)


def validate(data, hosts, load=DEFAULT_LOAD):
    """Account for every measured lookup across all pooled PostgreSQL sessions."""
    labels = tuple(hosts)
    calls = load.count * load.rounds * len(load.levels)
    if not set(load.sessions).issubset(labels) or data.get("sessionCalls", {}) != {
        label: calls for label in load.sessions
    }:
        raise ValueError("Session read count mismatch")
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
            or sum(after[k][0] - v[0] for k, v in before.items()) != calls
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
    if allocated <= 0:
        raise ValueError(f"Non-increasing allocation counter for {batch['label']}")
    if (
        len(ticks) != load.count
        or min(ticks) <= 0
        or ticks[-1] > elapsed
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


def concurrent_summary(folder, hosts, load=DEFAULT_LOAD, *, candidate=None):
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
    if candidate is None:
        candidate = labels[-1]
    for level, group in rows.items():
        summary = {}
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
