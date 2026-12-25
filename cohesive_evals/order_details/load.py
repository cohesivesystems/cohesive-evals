"""Collect matched native allocation profiles and concurrent Order Details timings."""

import base64
import gzip
import json
import shutil
from collections.abc import Mapping
from contextlib import ExitStack
from hashlib import sha256
from math import ceil
from statistics import median

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details.experiments import BUILD, LEVELS, Comparison, Load
from cohesive_evals.order_details.fixture import COUNTS, fixture
from cohesive_evals.order_details.placement import HOST
from cohesive_evals.order_details.prepared import report
from cohesive_evals.order_details.sampling import (
    batch,
    opened,
    prepared_snapshot,
    schedule,
)
from cohesive_evals.paired import TRIALS, compare
from cohesive_evals.runtime import capture, run

POOL = max(LEVELS)
WARM = 8192
TRACED = 24000
METRICS = ("requestsPerSecond", "p50Us", "p95Us", "p99Us", "bytesPerRequest")


DEFAULT_LOAD = Load()


def build(source, work, *, patch=None, overlay=None, pacing=None):
    """Build the diagnostic executable outside the checkout, ignoring prior outputs."""
    target = work / source.name
    shutil.copytree(source, target, ignore=shutil.ignore_patterns("obj", "bin"))
    if patch:
        for diff in patch if isinstance(patch, tuple) else (patch,):
            run("git", "apply", diff, cwd=target)
    if overlay:
        run("git", "apply", overlay / "client.patch", cwd=target)
        shutil.copy2(overlay / "Heartbeat.cs.in", target / "Heartbeat.cs")
    if pacing:
        run("git", "apply", pacing, cwd=target)
    run("dotnet", "build", target, *BUILD, cwd=target)
    return build_output(target)


def build_output(project):
    """Locate a previously built diagnostic in its isolated project directory."""
    return project / "bin/Release/net10.0" / (project.name + ".dll")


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


def percentile(values):
    """Nearest-rank p99 used for both full trials and the per-batch selection."""
    return sorted(values)[ceil(len(values) * 0.99) - 1]


def read_trials(source, names=TRIALS):
    """Read each gzip once per comparison and share its samples across all reducers."""
    if isinstance(source, Mapping):
        return source
    trials = {}
    for trial in names:
        with gzip.open(source / f"{trial}.json.gz", "rt") as stream:
            trials[trial] = json.load(stream)
    return trials


def bursts(folder, labels):
    """Count waits over 10 ms per 32-client batch without discarding any requests."""
    result = {}
    for trial, data in read_trials(folder).items():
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
    for trial, data in read_trials(folder).items():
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


def checked_traffic(sites, allocated):
    """Require well-formed sampled stacks covering the process counter within 5%."""
    if not sites or any(
        min(s["samples"], s["weight"]) <= 0 or not s["site"] or not s["type"]
        for s in sites
    ):
        raise ValueError("Invalid allocation tick")
    traffic = sum(s["weight"] for s in sites)
    if abs(traffic / allocated - 1) > 0.05:
        raise ValueError("Allocation samples do not cover measured traffic")
    return traffic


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
        traffic = checked_traffic(sites, record["allocated"])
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


# EventPipe reports runtime type names, including the backing store of
# each collection. Match whole names so execution state machines mentioning
# NpgsqlCommand and the SDK's own parameter arrays are never charged here.
PROVIDER_PARAMETERS = frozenset(
    {
        "Npgsql.NpgsqlParameter",
        "Npgsql.NpgsqlParameterCollection",
        "Npgsql.NpgsqlParameter[]",
        "System.Collections.Generic.List`1[Npgsql.NpgsqlParameter]",
    }
)
PROVIDER_COMMANDS = frozenset(
    {
        "Npgsql.NpgsqlCommand",
        "Npgsql.NpgsqlDataSourceCommand",
        "Npgsql.NpgsqlBatchCommand",
        "Npgsql.NpgsqlBatchCommand[]",
        "System.Collections.Generic.List`1[Npgsql.NpgsqlBatchCommand]",
    }
)


def sampled_types(rows, count):
    """Attribute bytes per read by type across both hosts, independent of inlining."""
    weights = {"commands": 0, "parameters": 0, "System.Byte[]": 0, "System.String": 0}
    for row in rows:
        kind = row["type"]
        if kind in PROVIDER_PARAMETERS:
            weights["parameters"] += row["weight"]
        elif kind in PROVIDER_COMMANDS:
            weights["commands"] += row["weight"]
        elif kind in ("System.Byte[]", "System.String"):
            weights[kind] += row["weight"]
    weights["commandTotal"] = weights["commands"] + weights["parameters"]
    return {key: weight / count for key, weight in weights.items()}


HTTP_CONTEXT_TYPES = frozenset(
    {
        "Microsoft.AspNetCore.Http.DefaultHttpContext",
        "Microsoft.AspNetCore.Http.DefaultHttpRequest",
        "Microsoft.AspNetCore.Http.DefaultHttpResponse",
    }
)


def operation_types(rows, count):
    """Count principal and token types even when the allocating frame is inlined."""
    weights = dict.fromkeys(
        ("claims", "snapshot", "token", "middlewareFrame", "asyncState"), 0
    )
    for row in rows:
        kind = row["type"]
        if "System.Security.Claims." in kind:
            key = "claims"
        elif kind in ("AnonymousFeature", "AnonymousPrincipal"):
            key = "snapshot"
        elif kind == "OperationContextScope":
            key = "token"
        elif "RequestOperationContextMiddleware+<InvokeAsync>" in kind:
            key = "middlewareFrame"
        elif (
            kind == "System.Threading.ExecutionContext"
            or kind.endswith("AsyncLocalValueMap")
        ) and row["site"].startswith(
            (
                "Cohesive.Prelude.AmbientOperationContextAccessor.",
                "Cohesive.Adapters.AspNet.OperationContextApplicationBuilderExtensions+RequestOperationContextMiddleware+",
            )
        ):
            # The struct entry point can inline into the middleware. Ignore
            # unrelated execution contexts from hosting, tracing and disposal.
            key = "asyncState"
        else:
            continue
        weights[key] += row["weight"]
    return {key: total / count for key, total in weights.items()}


def request_allocations(rows, count):
    """Split request setup ticks by exact type or nearest frame, counting each tick once."""
    weights = dict.fromkeys(
        (
            "httpObjects",
            "httpAccessor",
            "operation",
            "scopedBinding",
            "principal",
            "ambientPush",
            "requestServices",
            "middleware",
        ),
        0,
    )
    for row in rows:
        site = row["site"]
        if row["type"] in HTTP_CONTEXT_TYPES:
            group = "httpObjects"
        elif row["type"] == "Cohesive.Prelude.OperationContext":
            group = "operation"
        elif site.startswith(
            "Cohesive.Adapters.AspNet.OperationContextApplicationBuilderExtensions"
        ) and row["type"] in (
            "RequestBinding",
            "Entry[Microsoft.Extensions.DependencyInjection.ServiceLookup.ServiceCacheKey,System.Object][]",
        ):
            group = "scopedBinding"
        elif site.startswith(
            "Microsoft.AspNetCore.Http.HttpContextAccessor.set_HttpContext("
        ):
            group = "httpAccessor"
        elif site.startswith("Microsoft.AspNetCore.Http.DefaultHttpContext.get_User("):
            group = "principal"
        elif site.startswith(
            (
                "Cohesive.Prelude.AmbientOperationContextAccessor.Push(",
                "Cohesive.Prelude.AmbientOperationContextAccessor.Enter(",
            )
        ):
            group = "ambientPush"
        elif site.startswith(
            (
                "Microsoft.AspNetCore.Http.Features.RequestServicesFeature.",
                "Microsoft.AspNetCore.Builder.UseMiddlewareExtensions+",
            )
        ):
            group = "requestServices"
        elif site.startswith(
            "Cohesive.Adapters.AspNet.OperationContextApplicationBuilderExtensions"
        ):
            group = "middleware"
        else:
            continue
        weights[group] += row["weight"]
    return {group: total / count for group, total in weights.items()}


def allocation_groups(folder, trials, study):
    """Compare process totals with sampled stacks from one marked batch per service."""
    result = {}
    for trial, data in trials.items():
        sites = read_json(folder / f"{trial}-sites.json")
        if (
            tuple(sites) != study.labels
            or data.get("eventPipe") != "allocations"
            or study.load.rounds != 1
        ):
            raise ValueError("Expected one marked allocation batch per reader")
        result[trial] = {}
        for batch_data in data["observations"]:
            label = batch_data["label"]
            rows = sites[label]
            allocated = (
                batch_data["end"]["allocated"] - batch_data["start"]["allocated"]
            )
            total = checked_traffic(rows, allocated)
            by_group = {}
            for row in rows:
                site = row["site"]
                if site.startswith(
                    (
                        "Cohesive.Adapters.AspNet.OperationContextApplicationBuilderExtensions",
                        "Cohesive.Prelude.AmbientOperationContextAccessor",
                    )
                ):
                    group = "requestContext"
                elif site.startswith("Microsoft.AspNetCore."):
                    group = "aspNetCore"
                elif site.startswith(
                    "Cohesive.Adapters.Postgres.PostgresNpgsqlExecution.BindParameters"
                ):
                    group = "providerBinding"
                elif site.startswith("Cohesive.Adapters.Postgres."):
                    group = "otherPostgresAdapter"
                else:
                    group = "remaining"
                by_group[group] = by_group.get(group, 0) + row["weight"]
            count = study.load.count
            result[trial][label] = {
                "bytesPerRequest": allocated / count,
                "sampledBytesPerRequest": total / count,
                "samples": sum(row["samples"] for row in rows),
                "sampledByType": sampled_types(rows, count),
                "sampledBySite": {k: v / count for k, v in by_group.items()},
            }
            if study.comparison in (Comparison.SCOPE, Comparison.PRINCIPAL):
                result[trial][label]["requestSetup"] = request_allocations(rows, count)
            if study.comparison is Comparison.PRINCIPAL:
                result[trial][label]["operationTypes"] = operation_types(rows, count)
    return result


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
    root,
    target,
    trial,
    hosts,
    client,
    load,
    reference,
    *,
    native=None,
    placement=HOST,
    trace=False,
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
                trace=trace,
                pool_size=POOL,
                native=native,
                placement=placement,
            )
            observed[label] = identity(host)
            if observed[label] != identity(hosts[label]):
                raise ValueError("Changed concurrency fixture")
            urls[label] = placement.url(label, conn)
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
        metadata = placement.measure(client, config, raw)
        data = read_json(raw)
        data.update(metadata)
        if trace:
            data["eventPipe"] = trace
        data["clientSha256"] = sha(client)
        data["hosts"] = observed
        data["bodySha256"] = sha256(reference["small"][1]).hexdigest()
        validate(data, hosts, load)
        # A trace needs a valid byte delta to verify sample coverage. Native
        # timings survive a broken allocation counter and retain full provenance.
        for batch_data in data["observations"]:
            metrics(batch_data, data["frequency"], load, timing_only=not trace)
        (target / f"{trial}.json.gz").write_bytes(
            gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0)
        )
        print(trial, "concurrency verified", flush=True)


def validate(data, hosts, load=DEFAULT_LOAD):
    """Account for every measured lookup across all pooled PostgreSQL sessions."""
    if data["hosts"] != {k: identity(v) for k, v in hosts.items()}:
        raise ValueError("Unexpected service or clock")
    validate_observations(data, hosts, load)


def validate_observations(data, hosts, load):
    """Verify client output before the launcher adds build and route metadata."""
    labels = tuple(hosts)
    calls = load.count * load.rounds * len(load.levels)
    if not set(load.sessions).issubset(labels) or data.get("sessionCalls", {}) != {
        label: calls for label in load.sessions
    }:
        raise ValueError("Session read count mismatch")
    if data["frequency"] <= 0:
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


def metrics(batch, frequency, load=DEFAULT_LOAD, *, timing_only=False):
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
        or end["ticks"] <= start["ticks"]
        or len(gc) != 3
        or min(gc) < 0
    ):
        raise ValueError("Incomplete client or GC observations")
    if not timing_only and allocated <= 0:
        raise ValueError(f"Non-increasing allocation counter for {batch['label']}")
    return {
        "requestsPerSecond": load.count * frequency / elapsed,
        **{
            f"p{n}Us": ticks[ceil(load.count * n / 100) - 1] * 1e6 / frequency
            for n in (50, 95, 99)
        },
        **({} if timing_only else {"bytesPerRequest": allocated / load.count}),
        "gc": gc,
    }


def concurrent_summary(
    folder, hosts, load=DEFAULT_LOAD, *, candidate=None, extra_pairs=()
):
    """Replay the raw timings and compare readers within the same rotated round."""
    labels = tuple(hosts)
    rows = {str(level): {label: [] for label in labels} for level in load.levels}
    expected = json.dumps(
        fixture(COUNTS)[1]["small"][1], separators=(",", ":")
    ).encode()
    expected_hash = sha256(expected).hexdigest()
    invalid = {str(level): [] for level in load.levels}
    for trial, data in read_trials(folder).items():
        validate(data, hosts, load)
        if data["bodySha256"] != expected_hash:
            raise ValueError("Wrong client reference body")
        for position, b in enumerate(data["observations"], 1):
            level = str(b["concurrency"])
            bad = b["end"]["allocated"] <= b["start"]["allocated"]
            if bad:
                invalid[level].append(
                    {"trial": trial, "batch": position, "label": b["label"]}
                )
            rows[level][b["label"]].append(
                metrics(b, data["frequency"], load, timing_only=bad)
            )
    result = {}
    if candidate is None:
        candidate = labels[-1]
    for level, group in rows.items():
        summary = {}
        keys = METRICS
        if invalid[level]:
            # Do not change the population of paired rounds for any metric.
            # Withhold allocation comparisons for the whole affected level.
            keys = tuple(key for key in keys if key != "bytesPerRequest")
            summary["invalidAllocationCounters"] = invalid[level]
        for label, batches in group.items():
            summary[label] = {key: median(b[key] for b in batches) for key in keys}
            summary[label]["gc"] = [sum(b["gc"][i] for b in batches) for i in range(3)]
        pairs = [(candidate, label) for label in labels if label != candidate]
        for treatment, label in [*pairs, *extra_pairs]:
            batches = group[label]
            ratios = {}
            for key in keys:
                new = [b[key] for b in group[treatment]]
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
            summary[f"{treatment}Vs{label.title()}"] = ratios
        result[level] = summary
    return result
