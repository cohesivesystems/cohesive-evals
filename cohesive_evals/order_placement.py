"""Collect or replay native placement batches from stock read through committed order read."""

import argparse
import gzip
import json
import math
import re
import shutil
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from statistics import median

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details import matrix
from cohesive_evals.order_details.build import export_sdk
from cohesive_evals.order_details.fixture import database
from cohesive_evals.order_details.load import (
    build,
    checked_traffic,
    percentile,
    read_trials,
)
from cohesive_evals.paired import TRIALS, compare
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run

SCENARIOS = (("single", 1, 1), ("parallel", 8, 8), ("contended", 8, 1))
CHECKS = (
    "missing",
    "invalid",
    "insufficient",
    "stale",
    "replay",
    "conflict",
    "rollback",
    "last-unit",
    "duplicate",
)


def check_setup(data, trial, batches_per_round):
    """Check the common native fixture, runtime clock and expected schedule length."""
    if (
        data["trial"] != trial
        or data["count"] != matrix.COUNT
        or data["rounds"] != matrix.ROUNDS
        or data["warmups"] != 2
        or data["frequency"] != 1_000_000_000
        or data["strategies"] != {"sdk": "BindAtomic", "csharp": "Npgsql"}
        or tuple(data["checks"]) != CHECKS
        or len(data["samples"]) != matrix.ROUNDS * batches_per_round
    ):
        raise ValueError("Unexpected placement setup or incomplete checks")


def batches(data, trial):
    """Verify the entire balanced schedule and yield one set of measurements per arm."""
    check_setup(data, trial, len(SCENARIOS) * len(matrix.READERS))
    rows = iter(data["samples"])
    for number in range(matrix.ROUNDS):
        arms = ("sdk", "csharp") if (number + trial) % 2 == 0 else ("csharp", "sdk")
        for step in range(len(SCENARIOS)):
            name, clients, skus = SCENARIOS[(step + trial + number) % len(SCENARIOS)]
            for arm in arms:
                row = next(rows)
                if (
                    row["name"] != name
                    or row["arm"] != arm
                    or row["round"] != number
                    or row["clients"] != clients
                    or row["skus"] != skus
                ):
                    raise ValueError("Changed placement order or contention")
                yield name, arm, batch_metrics(row, clients, skus, data["frequency"])


def attempt_metrics(row, clients, frequency, count):
    """Measure request cost across all outcomes, rejecting invalid clocks and allocations."""
    ticks = row["ticks"]
    elapsed = row["elapsed"]
    allocated = row["allocated"]
    if (
        len(ticks) != count
        or any(type(t) is not int or t <= 0 for t in ticks)
        or type(elapsed) is not int
        or max(ticks) > elapsed
        or sum(ticks) > clients * elapsed
        or type(allocated) is not int
        or allocated <= 0
    ):
        raise ValueError("Invalid placement timing or allocation")
    return {
        "p50Us": median(ticks) / 1000,
        "p99Us": percentile(ticks) / 1000,
        "bytes": allocated / count,
        "attemptsPerSecond": count * frequency / elapsed,
    }


def batch_metrics(row, clients, skus, frequency, *, count=matrix.COUNT):
    """Validate one order batch and measure latency, retries, allocation and throughput."""
    metrics = attempt_metrics(row, clients, frequency, count)
    retries = row["retries"]
    if (
        len(retries) != count
        or any(type(r) is not int or not 0 <= r < count for r in retries)
        or (clients == skus and any(retries))
    ):
        raise ValueError("Invalid placement timing, allocation or retry count")
    # Retain the retry count of the latency-ranked request, not the p99 retry count.
    ticks = row["ticks"]
    metrics["ordersPerSecond"] = metrics.pop("attemptsPerSecond")
    metrics["p99Retries"] = retries[ticks.index(percentile(ticks))]
    metrics["retries"] = sum(retries)
    return metrics


ATTEMPT_PHASES = ("staleRead", "staleCommit", "finalRead", "finalCommit")


def attempt_shares(row):
    """Validate attempt intervals and attribute client time and the p99 request separately."""
    ticks = row["ticks"]
    if any(len(row[key]) != len(ticks) for key in ATTEMPT_PHASES):
        raise ValueError("Incomplete attempt profile")
    for i, duration in enumerate(ticks):
        phases = [row[key][i] for key in ATTEMPT_PHASES]
        if (
            any(type(value) is not int or value < 0 for value in phases)
            or sum(phases) > duration
            or any(
                bool(row[key][i]) != bool(row["retries"][i])
                for key in ("staleRead", "staleCommit")
            )
            or not row["finalRead"][i]
            or not row["finalCommit"][i]
        ):
            raise ValueError("Invalid attempt profile")
    tail = ticks.index(percentile(ticks))
    return {
        key: {"all": sum(row[key]) / sum(ticks), "p99": row[key][tail] / ticks[tail]}
        for key in ATTEMPT_PHASES
    }


def summarize(folder, source, patches=(), *, admission=None):
    """Recompute paired costs and throughput from independent, hash-verified trials."""
    trials = matrix.verified_trials(folder, source, patches, TRIALS)
    manifest = read_json(folder / "inputs.json")
    if len(set(manifest["trials"].values())) != len(TRIALS):
        raise ValueError("Repeated placement trial")
    groups = {name: {arm: [] for arm in matrix.READERS} for name, _, _ in SCENARIOS}
    profile = any(patch.name == "stale.patch" for patch in patches)
    for index, trial in enumerate(TRIALS):
        data = trials[trial]
        if data.get("groups") != admission:
            raise ValueError("Changed admission group count")
        for row, (name, arm, metrics) in zip(
            data["samples"], batches(data, index), strict=True
        ):
            if profile:
                metrics["shares"] = attempt_shares(row)
            groups[name][arm].append(metrics)
    report = matrix.matrix_summary(groups, trials[TRIALS[0]])
    report["sdk"] = manifest["sdk"]
    report["placements"] = (
        len(TRIALS) * len(trials[TRIALS[0]]["samples"]) * matrix.COUNT
    )
    if admission is not None:
        report["admissionGroups"] = admission
    for name, arms in groups.items():
        rates = {
            key: [row["ordersPerSecond"] for row in rows] for key, rows in arms.items()
        }
        case = report["cases"][name]
        case["ordersPerSecond"] = {
            **{key: median(values) for key, values in rates.items()},
            "pairedRatio": compare(rates["sdk"], rates["csharp"])["pairedRatio"],
        }
        case["medianRetriesAtP99"] = {
            key: median(row["p99Retries"] for row in rows) for key, rows in arms.items()
        }
        case["retries"] = {
            key: sum(row["retries"] for row in rows) for key, rows in arms.items()
        }
        if profile:
            case["medianAttemptShares"] = {
                arm: {
                    phase: {
                        scope: median(row["shares"][phase][scope] for row in rows)
                        for scope in ("all", "p99")
                    }
                    for phase in ATTEMPT_PHASES
                }
                for arm, rows in arms.items()
            }
    return report


def replay(folder, source, patches=(), *, admission=None):
    """Reject stale summaries even when their compressed observations are intact."""
    report = summarize(folder, source, patches, admission=admission)
    if report != read_json(folder / "summary.json"):
        raise ValueError("Stale placement summary")
    return report


def save_profile(folder, arm, record):
    """Store only aggregate allocation sites in the shared compressed trial format."""
    raw = json.dumps(record, separators=(",", ":")).encode()
    (folder / f"{arm}.json.gz").write_bytes(gzip.compress(raw, mtime=0))


def collect_profiles(probe, sdk, work, revision, *, patches=()):
    """Collect separate, marked eight-client processes for the SDK and C# control."""
    source = probe / "matrix"
    patch = patches or probe / "profile.patch"
    analyzer_source = probe.parent / "order-details-http/cpu/Stacks"
    export_sdk(sdk, revision, work / "sdk")
    client = build(source, work, patch=patch)
    analyzer = build(analyzer_source, work)
    folder = work / "results"
    folder.mkdir()
    for arm in matrix.READERS:
        record = matrix.capture_allocations(work, client, analyzer, arm)
        record.update(
            sdk=revision,
            client=sha(client),
            analyzer=sha(analyzer),
            sources=matrix.sources(source, patches),
        )
        if patches:
            record["binaries"] = matrix.binaries(client)
        else:
            record["patch"] = sha(patch)
        save_profile(folder, arm, record)
    return folder


INTERPRETER = "Cohesive.Processes.Execution.ProcessReferenceInterpreter+"
SCHEDULER_SITES = (
    "Engine+<RunAsync>",
    "Engine.Run(",
    "Engine.AdmitForkBranches(",
    "Engine.ResolveJoins(",
    "Engine.ResolvePartitions(",
    "Engine.CutForDeferredForkAdmission(",
    "Engine.ReplaceToken(",
)


def allocation_group(site):
    """Assign one nearest recognized stack frame to a disjoint traffic group."""
    if site.startswith("Cohesive.Execution.ExecutionSourceMap."):
        return "sourceMap"
    if site.startswith(INTERPRETER):
        # MoveNext includes the compiler's state-machine number, which changes across builds.
        if site.removeprefix(INTERPRETER).startswith(SCHEDULER_SITES):
            return "scheduler"
        return "interpreter"
    if site.startswith("Cohesive.Transitions."):
        return "transitions"
    if site.startswith("Npgsql."):
        return "npgsql"
    return "other"


STATE_STAGES = {
    "NormalizeStateValues": "stateNormalization",
    "ValidateStateValues": "stateValidation",
    "BuildSnapshot": "stateSnapshot",
}


def setup_stage(frame):
    """Group nearest entity construction and interpreter frames by the work they perform."""
    if frame.startswith(
        "Cohesive.Transitions.Execution.TransitionReferenceInterpreter+Engine..ctor("
    ):
        return "transitionEngine"
    entity = "Cohesive.Transitions.Model.EntityDefinition."
    if frame.startswith(entity):
        return STATE_STAGES.get(frame.removeprefix(entity).partition("(")[0])
    if frame.startswith(
        "Cohesive.Processes.Execution.ProcessExpressionReferenceEvaluation."
    ):
        return "processExpressions"
    if not frame.startswith(INTERPRETER):
        return None
    method = frame.removeprefix(INTERPRETER).partition("(")[0].partition("[")[0]
    if method == "Engine.ExecuteTransition":
        return "invocation"
    if method in (
        "Engine.CompleteDecision",
        "Engine.OrderedSnapshot",
        "Engine.FindSafePoint",
    ):
        return "finalization"
    return None


REPOSITORY = "Cohesive.Adapters.Postgres.PostgresEntityRepository"
PROVIDER_OBJECTS = {
    "Npgsql.NpgsqlParameter": "parameters",
    "Npgsql.NpgsqlParameter`1": "parameters",
    "Npgsql.NpgsqlParameterCollection": "commands",
    "Npgsql.NpgsqlCommand": "commands",
    "Npgsql.NpgsqlDataSourceCommand": "commands",
    "Npgsql.NpgsqlBatchCommand": "commands",
}


def repository_stage(frame, type_name):
    """Count provider objects in either arm before attributing remaining repository work."""
    if type_name in PROVIDER_OBJECTS:
        return PROVIDER_OBJECTS[type_name]
    if not frame.startswith(REPOSITORY):
        return None
    method = frame.removeprefix(REPOSITORY)
    # Ignore compiler-generated state-machine numbers, preserving the operation.
    if method.startswith("+<LockLocalRow>"):
        return "rowLock"
    if method.startswith("+<CreateLocalAsync>"):
        return "localCreation"
    if method.startswith("+<ApplyLocalAsync>"):
        return "localApply"
    if method.startswith(
        (".ReadSnapshot(", ".ReadPostgresValue(", ".CreateValidatedReadSnapshot(")
    ):
        return "snapshot"
    return None


def is_trace_allocation(frame, type_name):
    """Separate trace records from arrays and include both inlined and direct block allocation."""
    namespace = "Cohesive.Processes.Execution."
    if type_name in (
        namespace + "ProcessTraceEvent",
        namespace + "ProcessTraceEvent[]",
        namespace + "EphemeralProcessTrace",
    ):
        return True
    if type_name == "Block" and frame.startswith(
        (
            INTERPRETER + "Engine.AddTrace(",
            namespace + "EphemeralProcessTrace.Append(",
        )
    ):
        return True
    # EventPipe may report a nested record by its short name. Only attribute
    # those names inside the event constructor or its inlined interpreter path.
    transition = "Cohesive.Transitions.Execution."
    if type_name in ("Write", "Routing"):
        return frame.startswith(
            (
                transition + "TransitionTraceEvent..ctor(",
                transition + "TransitionReferenceInterpreter+Engine.",
            )
        )
    return type_name == transition + "TransitionTraceEvent"


def profile_summary(folder, probe, revision):
    """Validate marked profiles and report exclusive sampled bytes per placement."""
    records = read_trials(folder, matrix.READERS)
    if any(
        len({r[key] for r in records.values()}) != 1 for key in ("client", "analyzer")
    ):
        raise ValueError("Unmatched placement profile binaries")
    result = {}
    for arm, record in records.items():
        if (
            record["reader"] != arm
            or record["count"] != matrix.PROFILE_CALLS
            or record["clients"] != 8
            or record["skus"] != 8
            or record["sdk"] != revision
            or record["patch"] != sha(probe / "profile.patch")
            or record["sources"] != matrix.sources(probe / "matrix")
            or record["allocated"] <= 0
            or any(
                not re.fullmatch("[0-9a-f]{64}", record[key])
                for key in ("client", "analyzer")
            )
        ):
            raise ValueError("Changed placement profile inputs")
        sites = record["sites"]
        traffic = checked_traffic(sites, record["allocated"])
        # The analyzer keeps one nearest recognized frame per tick, so these groups
        # are disjoint. Weight approximates allocation traffic, not object size.
        groups = Counter()
        methods = Counter()
        stages = defaultdict(Counter)
        trace = Counter()
        for site in sites:
            frame = site["site"]
            # This second view counts each tick once. Include provider objects
            # regardless of inlining into application or SDK methods.
            type_name = site["type"].partition("[")[0]
            if site["type"].endswith("[]"):
                type_name += "[]"
            if is_trace_allocation(frame, type_name):
                trace[type_name] += site["weight"]
            stage = repository_stage(frame, type_name) or setup_stage(frame)
            if stage:
                stages[stage][type_name] += site["weight"]
            group = allocation_group(frame)
            groups[group] += site["weight"]
            if group == "interpreter":
                # The report combines overloads of the same method, omitting signatures.
                name = frame.removeprefix(INTERPRETER).partition("(")[0]
                methods[name] += site["weight"]
        result[arm] = {
            "bytes": record["allocated"] / record["count"],
            "samples": sum(site["samples"] for site in sites),
            "coverage": traffic / record["allocated"],
            "sampledBytesPerOrder": {
                k: v / record["count"] for k, v in sorted(groups.items())
            },
        }
        if trace:
            result[arm]["traceBytesByType"] = {
                key: weight / record["count"] for key, weight in trace.most_common()
            }
        if stages:
            result[arm]["setupBytesByType"] = {
                stage: {
                    key: weight / record["count"]
                    for key, weight in counts.most_common()
                }
                for stage, counts in sorted(stages.items())
            }
        if methods:
            result[arm]["interpreterBytesByMethod"] = {
                name: weight / record["count"] for name, weight in methods.most_common()
            }
    return {
        "sdk": revision,
        "profiles": result,
        "hashes": {arm: sha(folder / f"{arm}.json.gz") for arm in matrix.READERS},
    }


STAGES = (
    "decide",
    "project",
    "construct",
    "typed",
    "validate",
    "fullFrame",
    "emptyFrame",
)


@dataclass(frozen=True)
class CounterProbe:
    """Identify the diagnostic program, measured SDK library and optional store patch."""

    name: str
    template: str
    assembly: str
    patch: str | None = None
    count: int = matrix.PROFILE_CALLS
    server_args: tuple[str, ...] | None = None
    sdk_patch: str | None = None

    @property
    def binary_key(self):
        """Keep the existing short metadata keys for satellite assemblies."""
        return self.assembly.removeprefix("Cohesive.").lower()

    def sources(self, probe):
        """Pin all diagnostic sources separately from the timed application."""
        files = [probe / self.template]
        files.extend(probe / patch for patch in (self.patch, self.sdk_patch) if patch)
        return matrix.sources(probe / "matrix", files)


VALIDATION_ARRAYS = CounterProbe(
    "arrays",
    "Costs.cs.in",
    "Cohesive.Transitions",
    patch="validation-buffers/arrays.patch",
    sdk_patch="validation-buffers/arrays-sdk.patch",
)
PROJECTION = CounterProbe("projection", "state-fields/Projection.cs.in", "Cohesive")
PROJECTION_TRAFFIC = CounterProbe(
    "traffic",
    PROJECTION.template,
    PROJECTION.assembly,
    patch="clr-properties/traffic.patch",
    sdk_patch="clr-properties/traffic-sdk.patch",
)
TRANSITION = CounterProbe("transition", "Costs.cs.in", "Cohesive.Transitions")
RUNTIME = CounterProbe(
    "runtime", "binary-capabilities/Runtime.cs.in", "Cohesive.Processes"
)
ACTIVATION = CounterProbe(
    "meter",
    RUNTIME.template,
    RUNTIME.assembly,
    patch="activation/meter-driver.patch",
    sdk_patch="activation/meter.patch",
    count=16,
)
FIRST_PREFIX = CounterProbe(
    "process-prefix-first",
    RUNTIME.template,
    RUNTIME.assembly,
    patch="process-prefix/prefix-driver.patch",
    sdk_patch="process-prefix/prefix-sdk.patch",
    count=16,
)
PROCESS_PREFIX = replace(
    FIRST_PREFIX,
    name="process-prefix",
    patch="process-prefix/missing-driver.patch",
)
TRACE_METERS = {
    label: CounterProbe(
        f"trace-{label}",
        RUNTIME.template,
        "Cohesive.Transitions",
        patch="transition-trace/trace-driver.patch",
        sdk_patch=f"transition-trace/{label}-sdk.patch",
        count=16,
    )
    for label in ("before", "after")
}
SUBJECTS = CounterProbe(
    "subjects",
    RUNTIME.template,
    RUNTIME.assembly,
    patch="subjects/subjects.patch",
    count=8,
)
JSON_CONVERSION = CounterProbe(
    "json",
    "json-conversion/Conversions.cs.in",
    "Cohesive",
    count=128,
    server_args=(),
    sdk_patch="json-conversion/conversion.patch",
)
BINARY_OPERATORS = CounterProbe(
    "operators",
    "binary-capabilities/Operators.cs.in",
    "Cohesive",
    count=8,
    server_args=(),
    sdk_patch="binary-capabilities/operators.patch",
)
UPDATE_TRAFFIC = CounterProbe(
    "updates",
    TRANSITION.template,
    TRANSITION.assembly,
    patch="transition-updates/updates.patch",
    sdk_patch="transition-updates/updates-sdk.patch",
)
LOCKS = CounterProbe(
    "locks",
    "LockReads.cs.in",
    "Cohesive.Adapters.Postgres",
    count=1,
    server_args=("-c", "shared_preload_libraries=pg_stat_statements"),
)
TRACE_READS = CounterProbe(
    "trace-reads",
    "TraceReads.cs.in",
    "Cohesive.Processes",
    "trace.patch",
    count=128,
    server_args=(),
)
TRACE = CounterProbe(
    "trace", "TraceCosts.cs.in", "Cohesive.Processes", "trace.patch", server_args=()
)
BLOCKS = CounterProbe(
    "blocks",
    "Blocks.cs.in",
    "Cohesive.Processes",
    "trace.patch",
    server_args=(),
    sdk_patch="blocks.patch",
)
STORAGE = CounterProbe(
    "storage",
    "Storage.cs.in",
    "Cohesive.Transitions",
    count=8,
    server_args=(),
    sdk_patch="storage.patch",
)
VALUES = CounterProbe(
    "values",
    "Values.cs.in",
    "Cohesive",
    count=8,
    server_args=(),
    sdk_patch="values.patch",
)


def collect_costs(probe, sdk, work, revision, kind):
    """Run isolated diagnostics, enabling server statistics only for the lock check."""
    export_sdk(sdk, revision, work / "sdk")
    # Instrument only this disposable diagnostic export. Native timing and allocation
    # profiles always build the unmodified published revision.
    if kind.sdk_patch:
        run("git", "apply", probe / kind.sdk_patch, cwd=work / "sdk")
    source = probe / "matrix"
    staged = work / "source" / source.name
    shutil.copytree(source, staged, ignore=shutil.ignore_patterns("obj", "bin"))
    shutil.copyfile(probe / kind.template, staged / "Program.cs")
    patch = probe / kind.patch if kind.patch else None
    client = build(staged, work, patch=patch)
    if kind.server_args is not None:
        native = partial(verification_run, server_args=kind.server_args)
        with database(work, "native", work, pool_size=8, native=native) as (
            db,
            _,
            image,
            _,
        ):
            record = json.loads(capture("dotnet", client, db.dsn()))
            record["postgres"] = image
    else:
        record = json.loads(capture("dotnet", client))
    if "failure" in record:
        raise matrix.WrongResult(record["failure"])
    record.update(sdk=revision, sources=kind.sources(probe), client=sha(client))
    record[kind.binary_key] = sha(client.parent / f"{kind.assembly}.dll")
    if kind == STORAGE:
        # This diagnostic instruments both the token and the event assembly.
        record["processes"] = sha(client.parent / "Cohesive.Processes.dll")
    folder = work / "results"
    folder.mkdir()
    dump(folder / "counters.json", record)
    return folder


def lock_counts(statements):
    """Count the two fixture lookups and check stock hits versus order misses."""
    counts = {}
    for statement in statements:
        sql = " ".join(statement["sql"].lower().replace('"', "").split())
        calls = statement["calls"]
        table = sql.partition(" from ")[2].partition(" ")[0].removeprefix("public.")
        if (
            not sql.startswith("select ")
            or not sql.endswith("for update")
            or table not in ("stock", "orders")
            or table in counts
            or type(calls) is not int
            or calls < 1
            or type(statement["rows"]) is not int
            or statement["rows"] != (calls if table == "stock" else 0)
        ):
            raise ValueError("Unexpected locking read")
        counts[table] = calls
    if set(counts) != {"stock", "orders"}:
        raise ValueError("Missing locking read")
    return counts


def value_counts(rows):
    """Require reproducible constructor stacks across the checked placements."""
    if not isinstance(rows, dict) or set(rows) != {"samples", "bytes"}:
        raise ValueError("Malformed portable value diagnostic")
    samples = rows.get("samples")
    size = rows.get("bytes")
    if (
        not isinstance(samples, list)
        or len(samples) != VALUES.count
        or not isinstance(samples[0], dict)
        or not samples[0]
        or type(size) not in (int, float)
        or not math.isfinite(size)
        or size <= 0
        or any(
            not isinstance(sites, dict)
            or sites != samples[0]
            or any(not key or type(n) is not int or n <= 0 for key, n in sites.items())
            for sites in samples
        )
    ):
        raise ValueError("Invalid or inconsistent portable value counter")
    counts = {"parameters": 0, "frameReads": 0, "other": 0}
    for site, n in samples[0].items():
        frames = site.split(" / ")
        if "Engine.ResolveParameter" in frames:
            counts["parameters"] += n
        elif "Engine.TryResolveFrame" in frames:
            counts["frameReads"] += n
        else:
            counts["other"] += n
    return {"counts": counts, "total": sum(counts.values()), "bytesPerValue": size}


# The fixture checks one debit and three creations. Count every occurrence
# including repeated reads, independently of the SDK's derived read set.
TRANSITION_EVENTS = {
    "ObservationRead": 6,
    "AdmissionEvaluated": 2,
    "PatchExecuted": 2,
    "OutcomeReturned": 4,
    "SubjectInitialized": 3,
}


def transition_trace_costs(rows, count):
    """Check complete transition occurrences and account for the disjoint trace stages."""
    if not isinstance(rows, list) or len(rows) != count:
        raise ValueError("Incomplete transition trace samples")
    digest = rows[0]["digest"]
    stages = []
    for row in rows:
        by_kind = row["byKind"]
        if (
            not isinstance(digest, str)
            or not re.fullmatch("[0-9a-f]{64}", digest)
            or row["digest"] != digest
            or set(by_kind) != set(TRANSITION_EVENTS)
            or any(
                type(by_kind[k]["count"]) is not int
                or by_kind[k]["count"] != n
                or type(by_kind[k]["bytes"]) is not int
                or by_kind[k]["bytes"] < 0
                for k, n in TRANSITION_EVENTS.items()
            )
            or any(
                type(row[key]) is not int or row[key] <= 0
                for key in ("BufferBytes", "PublishBytes", "total")
            )
        ):
            raise ValueError("Invalid transition trace counters or evidence")
        events = sum(item["bytes"] for item in by_kind.values())
        trace = events + row["BufferBytes"] + row["PublishBytes"]
        if trace > row["total"]:
            raise ValueError("Overlapping trace costs")
        stages.append(
            {
                "events": events,
                "buffer": row["BufferBytes"],
                "publication": row["PublishBytes"],
                "trace": trace,
                "placement": row["total"],
            }
        )
    return {
        "evidence": digest,
        "events": TRANSITION_EVENTS,
        "eventBytes": {
            k: median(row["byKind"][k]["bytes"] for row in rows)
            for k in TRANSITION_EVENTS
        },
        "medianBytes": {k: median(stage[k] for stage in stages) for k in stages[0]},
    }


def storage_counts(rows):
    """Verify every token and transition sample before reporting object bytes per order."""
    if not isinstance(rows, dict) or set(rows) != {"samples", "tokenSize"}:
        raise ValueError("Malformed storage counters")
    size = rows["tokenSize"]
    samples = rows["samples"]
    if (
        type(size) is not int
        or size <= 0
        or not isinstance(samples, list)
        or len(samples) != STORAGE.count
    ):
        raise ValueError("Invalid token size or sample count")
    for sample in samples:
        if (
            not isinstance(sample, dict)
            or set(sample)
            != {"originals", "copies", "events", "eventBytes", "evidence"}
            or sample["events"] != TRANSITION_EVENTS
            or sample["originals"] != 1
            or any(
                type(n) is not int or n <= 0
                for n in (
                    sample["originals"],
                    sample["copies"],
                    sample["eventBytes"],
                    *sample["events"].values(),
                )
            )
            or not isinstance(sample["evidence"], str)
            or not re.fullmatch("[0-9a-f]{64}", sample["evidence"])
            or sample != samples[0]
        ):
            raise ValueError("Invalid or inconsistent storage counters")
    row = samples[0]
    return {
        **row,
        "tokenSize": size,
        "tokenBytes": (row["originals"] + row["copies"]) * size,
    }


def validation_arrays(rows, count):
    """Check actual projection calls and report array bytes per four-transition order."""
    if set(rows) != {"debit", "submit", "hold", "enqueue"}:
        raise ValueError("Incomplete validation array measurements")
    sizes = ("Original", "Dirty", "Flags")
    for name, row in rows.items():
        # Only the three creates call full state validation after projection.
        if (
            set(row) != {"Calls", "Writes", *sizes}
            or any(type(value) is not int or value < 0 for value in row.values())
            or row["Calls"] != (0 if name == "debit" else count)
            or (not row["Calls"] and any(row.values()))
            or (
                row["Calls"] and any(row[key] == 0 or row[key] % count for key in sizes)
            )
            or row["Original"] != row["Dirty"]
        ):
            raise ValueError(f"Invalid validation array counters for {name}")
    totals = {key: sum(row[key] for row in rows.values()) // count for key in sizes}
    return {
        "calls": sum(row["Calls"] for row in rows.values()),
        "writes": sum(row["Writes"] for row in rows.values()),
        "bytesPerOrder": totals,
        "total": sum(totals.values()),
    }


def projection_traffic(rows, count):
    """Separate traversal, getter and retained field costs without double counting nested projections."""
    # The hit contains both a read-result wrapper and its entity. The miss
    # and request contain one CLR object each, regardless of property count.
    calls = {"request": 1, "stock": 2, "missing": 1}
    if not isinstance(rows, dict) or set(rows) != set(calls):
        raise ValueError("Incomplete CLR projection traffic")
    parts = ("Paths", "Vectors", "Wrappers", "Getters")
    totals = dict.fromkeys(parts, 0)
    measured = 0
    for name, row in rows.items():
        if (
            not isinstance(row, dict)
            or set(row) != {"Calls", "bytes", *parts}
            or any(type(n) is not int or n < 0 for n in row.values())
            or row["Calls"] != calls[name] * count
            or any(not row[key] for key in ("Paths", "Vectors", "Wrappers"))
            or sum(row[key] for key in parts) > row["bytes"]
        ):
            raise ValueError(f"Invalid CLR projection counters for {name}")
        for part in parts:
            totals[part] += row[part]
        measured += row["bytes"]
    return {
        "bytesPerSet": {key: value / count for key, value in totals.items()},
        "unattributed": (measured - sum(totals.values())) / count,
        "total": measured / count,
    }


def subject_counts(samples):
    """Verify host subject identities and count distinct wrappers in each activation."""
    if not isinstance(samples, list) or len(samples) != SUBJECTS.count:
        raise ValueError("Missing subject samples")
    expected = ("sku0", "o0", "o0", "o0")
    wrappers = []
    for rows in samples:
        if not isinstance(rows, list) or len(rows) != len(expected):
            raise ValueError("Incomplete transition subjects")
        first = []
        for index, (row, text) in enumerate(zip(rows, expected, strict=True)):
            if (
                not isinstance(row, dict)
                or row.get("text") != text
                or row.get("sameReadText") is not True
                or row.get("sameReadContract") is not False
                or type(row.get("firstText")) is not int
                or row["firstText"] != expected.index(text)
            ):
                raise ValueError("Unexpected subject or point-read contract")
            # A reused wrapper must point directly to the first occurrence of
            # that wrapper, with the identical string object as its payload.
            origin = row.get("firstWrapper")
            if (
                type(origin) is not int
                or not 0 <= origin <= index
                or rows[origin]["firstText"] != row["firstText"]
                or (origin < index and first[origin] != origin)
            ):
                raise ValueError("Invalid subject wrapper identity")
            first.append(origin)
        wrappers.append(first)
    if any(row != wrappers[0] for row in wrappers):
        raise ValueError("Inconsistent subject reuse across placements")
    return {"firstWrapper": wrappers[0], "wrappersPerOrder": len(set(wrappers[0]))}


def runtime_costs(rows):
    """Check complete inline placements and report median per-order batch costs."""
    if (
        not isinstance(rows, dict)
        or set(rows) != {"operations", "batch", "bytes", "ticks", "frequency"}
        or rows["operations"] != 6
        or rows["batch"] != 1024
        or type(rows["frequency"]) is not int
        or rows["frequency"] <= 0
        or any(
            not isinstance(items, list)
            or len(items) * rows["batch"] != RUNTIME.count
            or any(type(n) is not int or n <= 0 for n in items)
            for items in (rows["bytes"], rows["ticks"])
        )
    ):
        raise ValueError("Incomplete in-process runtime counters")
    return {
        "bytesPerOrder": median(rows["bytes"]) / rows["batch"],
        "microsecondsPerOrder": median(rows["ticks"])
        * 1e6
        / rows["frequency"]
        / rows["batch"],
    }


def conversion_costs(samples):
    """Validate each placement's conversions and separate the fresh-writer control."""
    types = ("String", "Stock", "String", "Outcome")
    stages = ("Buffer", "Writer", "Encode", "Read")
    if not isinstance(samples, list) or len(samples) != JSON_CONVERSION.count:
        raise ValueError("Incomplete conversion samples")
    for sample in samples:
        if not isinstance(sample, list) or len(sample) != len(types):
            raise ValueError("Incomplete conversion path")
        for row, expected in zip(sample, types, strict=True):
            if (
                not isinstance(row, dict)
                or set(row) != {"Type", "Actual", *stages}
                or row["Type"] != expected
                or any(
                    type(row[k]) is not int or row[k] < 0 for k in ("Actual", *stages)
                )
                or not row["Buffer"]
                or not row["Writer"]
            ):
                raise ValueError(f"Invalid conversion counters for {expected}")

    # Control intervals repeat the same input after the actual decode. Neither
    # add them to the application cost nor discard cold thread observations.
    totals = [sum(row["Actual"] for row in sample) for sample in samples]
    return {
        "bytesPerOrder": median(totals),
        "meanBytesPerOrder": sum(totals) / len(totals),
        "byResultType": {
            name: median(
                sum(row["Actual"] for row in sample if row["Type"] == name)
                for sample in samples
            )
            for name in dict.fromkeys(types)
        },
        "freshWriterControl": {
            key: median(sum(row[key] for row in sample) for sample in samples)
            for key in stages
        },
    }


def binary_costs(rows):
    """Weight per-operator allocation by the verified successful placement path."""
    if not isinstance(rows, dict) or set(rows) != {"samples", "costs"}:
        raise ValueError("Malformed binary capability measurements")
    samples, costs = rows["samples"], rows["costs"]
    # Process branches and the inventory debit both perform capability checks.
    calls = {"Eq": 4, "Ne": 1, "And": 1, "Gt": 1, "Ge": 1, "Sub": 1, "Add": 1}
    if (
        not isinstance(samples, list)
        or len(samples) != BINARY_OPERATORS.count
        or any(
            sample != calls or any(type(n) is not int for n in sample.values())
            for sample in samples
        )
    ):
        raise ValueError("Unexpected binary capability calls")
    known = {
        "Eq",
        "Ne",
        "Gt",
        "Ge",
        "Lt",
        "Le",
        "And",
        "Or",
        "Add",
        "Sub",
        "Mul",
        "Div",
    }
    if not isinstance(costs, dict) or set(costs) != known:
        raise ValueError("Incomplete binary operator coverage")
    for op, row in costs.items():
        if (
            not isinstance(row, dict)
            or set(row) != {"id", "lookup", "wrap"}
            or row["id"] != f"expr.operator.binary.{op.lower()}"
            or any(
                type(n) not in (int, float) or not math.isfinite(n) or n < 0
                for n in (row["lookup"], row["wrap"])
            )
        ):
            raise ValueError(f"Invalid binary capability measurement for {op}")
    # Wrapping a prebuilt name is an overlapping control, never add it to lookup.
    return {
        "calls": sum(calls.values()),
        "bytesPerOrder": sum(n * costs[op]["lookup"] for op, n in calls.items()),
        "prebuiltBytesPerOrder": sum(n * costs[op]["wrap"] for op, n in calls.items()),
    }


def update_traffic(rows, count):
    """Validate the two inventory sets and partition nested counters into disjoint costs."""
    if not isinstance(rows, dict) or set(rows) != {
        "debit",
        "submit",
        "hold",
        "enqueue",
    }:
        raise ValueError("Incomplete transition update measurements")
    intervals = ("Read", "Evaluate", "Prior", "Patch", "Candidate", "Changes", "Trace")
    keys = {"Calls", "Sets", "Original", "Operands", "Typed", "Total", *intervals}
    for name, row in rows.items():
        # The three creations initialize the subject without executing any update.
        expected = 2 * count if name == "debit" else 0
        if (
            not isinstance(row, dict)
            or set(row) != keys
            or any(type(n) is not int or n < 0 for n in row.values())
            or row["Calls"] != expected
            or row["Sets"] != expected
            or (not expected and any(row.values()))
            or (expected and not all(row[key] for key in intervals))
            or row["Original"] > row["Read"]
            or row["Operands"] + row["Typed"] > row["Evaluate"]
            or sum(row[key] for key in intervals) > row["Total"]
        ):
            raise ValueError(f"Invalid update counters for {name}")

    debit = rows["debit"]
    parts = {key: debit[key] for key in intervals}
    # ReadOriginal executes both when fetching the prior value and while
    # evaluating the expression. Each counter belongs to its enclosing interval.
    parts["Original"] = debit["Original"]
    parts["Read"] -= debit["Original"]
    for key in ("Operands", "Typed"):
        parts[key] = debit[key]
        parts["Evaluate"] -= debit[key]
    return {
        "updates": debit["Calls"],
        "bytesPerOrder": {key: value / count for key, value in parts.items()},
        "total": debit["Total"] / count,
        "unattributed": (debit["Total"] - sum(parts.values())) / count,
    }


def activation_costs(rows):
    """Check setup and observation costs for the original placement study."""
    stages = (
        "DeadlineBytes",
        "StateBytes",
        "ActivationBytes",
        "HostBytes",
        "ObserveBytes",
        "SnapshotBytes",
    )
    return placement_counters(rows, ACTIVATION, stages)


def prefix_costs(rows, probe=PROCESS_PREFIX):
    """Check every append against the published events and the fixture's 11 nodes."""
    # Ten entered nodes each report a decision and advance, then entry and return.
    for row in rows:
        if any(
            type(row[key]) is not int or row[key] != 32
            for key in ("Appended", "Events")
        ):
            raise ValueError("Incomplete process trace")
    return placement_counters(rows, probe, ("Bytes",), minimum=0)


def placement_counters(rows, probe, stages, *, minimum=1):
    """Validate disjoint byte counts and stable evidence from one synchronous build."""
    if len(rows) != probe.count:
        raise ValueError("Incomplete activation sample")
    digest = rows[0]["digest"]
    for row in rows:
        if (
            row["digest"] != digest
            or not isinstance(digest, str)
            or not re.fullmatch("[0-9a-f]{64}", digest)
            or type(row["total"]) is not int
            or row["total"] <= 0
            or any(type(row[k]) is not int or row[k] < minimum for k in stages)
            or sum(row[k] for k in stages) > row["total"]
        ):
            raise ValueError("Changed evidence or invalid activation counters")
    return {
        "evidence": digest,
        "medianBytes": {
            key: median(row[key] for row in rows) for key in (*stages, "total")
        },
        "rangeBytes": [
            min(row["total"] for row in rows),
            max(row["total"] for row in rows),
        ],
    }


def cost_summary(folder, probe, revision, kind=TRANSITION):
    """Check source pins and counter integrity before reporting independent controls."""
    record = read_json(folder / "counters.json")
    rows = record["results"]
    binary = kind.binary_key
    if (
        record["sdk"] != revision
        or record["sources"] != kind.sources(probe)
        or any(
            not re.fullmatch("[0-9a-f]{64}", record[key]) for key in ("client", binary)
        )
        or record["count"] != kind.count
        or not record["runtime"]
        or not record["version"]
    ):
        raise ValueError(f"Invalid {kind.name} costs or inputs")
    identity = {
        "sdk": revision,
        "runtime": record["runtime"],
        "version": record["version"],
        "sha256": sha(folder / "counters.json"),
    }
    if kind in (FIRST_PREFIX, PROCESS_PREFIX):
        return {**identity, **prefix_costs(rows, kind)}
    if kind in TRACE_METERS.values():
        return {**identity, **transition_trace_costs(rows, kind.count)}
    if kind == ACTIVATION:
        return {**identity, **activation_costs(rows)}
    if kind == SUBJECTS:
        return {**identity, **subject_counts(rows)}
    if kind == RUNTIME:
        return {**identity, **runtime_costs(rows)}
    if kind == JSON_CONVERSION:
        return {**identity, "postgres": record["postgres"], **conversion_costs(rows)}
    if kind == BINARY_OPERATORS:
        return {**identity, "postgres": record["postgres"], **binary_costs(rows)}
    if kind == UPDATE_TRAFFIC:
        return {**identity, **update_traffic(rows, kind.count)}
    if kind == PROJECTION_TRAFFIC:
        return {**identity, **projection_traffic(rows, kind.count)}
    if kind == VALIDATION_ARRAYS:
        return {**identity, **validation_arrays(rows, kind.count)}
    if kind == PROJECTION:
        if set(rows) != {"request", "stock", "missing"} or any(
            type(n) not in (int, float) or not math.isfinite(n) or n <= 0
            for n in rows.values()
        ):
            raise ValueError("Invalid observation projection counters")
        return {**identity, **rows, "total": sum(rows.values())}
    if kind == BLOCKS:
        sizes = ("empty", "placement", "fragmented", "retained")
        if (
            set(rows) != {"events", "evidence", *sizes}
            or type(rows["events"]) is not int
            or rows["events"] != 32
            or not isinstance(rows["evidence"], str)
            or not re.fullmatch("[0-9a-f]{64}", rows["evidence"])
            or any(
                type(rows[key]) not in (int, float)
                or not math.isfinite(rows[key])
                or rows[key] <= 0
                for key in sizes
            )
            or any(rows[key] <= rows["empty"] for key in sizes[1:])
        ):
            raise ValueError("Invalid trace buffer counters")
        return {**identity, "postgres": record["postgres"], **rows}
    if kind == STORAGE:
        if not re.fullmatch("[0-9a-f]{64}", record.get("processes", "")):
            raise ValueError("Missing token assembly identity")
        return {**identity, "postgres": record["postgres"], **storage_counts(rows)}
    if kind == VALUES:
        return {**identity, "postgres": record["postgres"], **value_counts(rows)}
    if kind == LOCKS:
        if set(rows) != set(matrix.READERS):
            raise ValueError("Incomplete lock diagnostic")
        counts = {arm: lock_counts(statements) for arm, statements in rows.items()}
        return {**identity, "postgres": record["postgres"], "reads": counts}
    if kind == TRACE_READS:
        if (
            set(rows) != {"first", "again", "evidence"}
            or not re.fullmatch("[0-9a-f]{64}", rows["evidence"])
            or any(
                len(rows[key]) != kind.count
                or any(type(n) is not int or n < 0 for n in rows[key])
                for key in ("first", "again")
            )
            or any(rows["again"])
        ):
            raise ValueError("Invalid trace read counters")
        return {
            **identity,
            "postgres": record["postgres"],
            "evidence": rows["evidence"],
            "first": median(rows["first"]),
            "again": median(rows["again"]),
        }
    if kind == TRACE:
        events = rows["events"]
        if (
            set(rows) != {"events", "order", "local", "interaction"}
            or events.get("OperationCompleted") != 6
            or events.get("TerminalReached") != 1
            or not events.get("NodeEntered")
            or any(type(n) is not int or n <= 0 for n in events.values())
            or any(
                type(n) not in (int, float) or not math.isfinite(n) or n <= 0
                for n in (rows["local"], rows["interaction"], rows["order"])
            )
            or rows["order"] < rows["local"] * sum(events.values())
        ):
            raise ValueError("Invalid trace costs or events")
        return {**identity, "postgres": record["postgres"], **rows}
    if (
        set(rows) != {"debit", "submit", "hold", "enqueue"}
        or any(set(row) != set(STAGES) for row in rows.values())
        or any(
            type(n) not in (int, float) or not math.isfinite(n) or n < 0
            for row in rows.values()
            for n in row.values()
        )
        or any(row["decide"] <= 0 or row["project"] <= 0 for row in rows.values())
    ):
        raise ValueError("Invalid transition costs or inputs")
    # Validation only runs separately on creation. The other controls overlap
    # decision or projection and must not be added to the end-to-end counter.
    return {
        **identity,
        "decision": sum(row["decide"] for row in rows.values()),
        "projection": sum(row["project"] for row in rows.values()),
        "construction": sum(row["construct"] for row in rows.values()),
        "typedSnapshot": sum(row["typed"] for row in rows.values()),
        "creationValidation": sum(
            row["validate"] for name, row in rows.items() if name != "debit"
        ),
        "frames": sum(row["fullFrame"] for row in rows.values())
        + sum(row["emptyFrame"] for name, row in rows.items() if name != "debit"),
    }


# Each row identifies a timing archive, the reference run of the same SDK, and
# any separately collected diagnostic processes. Repeats keep their own raw hashes.
RUNS = (
    ("native", "native", ("profile",)),
    ("repeat", "native", ()),
    ("resumed", "resumed", ("profile", "profile-repeat")),
    ("resumed-repeat", "resumed", ()),
    ("prepared", "prepared", ("profile",)),
    ("prepared-repeat", "prepared", ()),
    ("decision", "decision", ("profile",)),
    ("decision-repeat", "decision", ()),
    ("interpreter", "interpreter", ("profile",)),
    ("interpreter-repeat", "interpreter", ()),
    ("bindings", "bindings", ("profile",)),
    ("finalization", "finalization", ("profile",)),
    ("finalization-repeat", "finalization", ()),
    ("commands", "commands", ("profile",)),
    ("repository", "repository", ("profile",)),
    ("repository-repeat", "repository", ()),
    ("commands-repeat", "commands", ()),
    ("repository-control", "repository", ()),
    ("locked", "locked", ()),
    ("locked-repeat", "locked", ()),
    ("repository-control-repeat", "repository", ()),
    ("trace-control", "locked", ("profile",)),
    ("deferred", "deferred", ("profile",)),
    ("state-control", "deferred", ()),
    ("normalized", "normalized", ("profile",)),
    ("state-control-repeat", "deferred", ()),
    ("engine-control", "normalized", ()),
    ("resolver", "resolver", ()),
    ("engine", "engine", ("profile",)),
    ("engine-repeat", "engine", ()),
    ("engine-control-repeat", "normalized", ()),
    ("value-control", "engine", ()),
    ("validation", "validation", ()),
    ("values", "values", ("profile",)),
    ("values-repeat", "values", ()),
    ("value-control-repeat", "engine", ()),
    ("storage-control", "values", ()),
    ("storage", "storage", ("profile",)),
    ("storage-repeat", "storage", ()),
    ("storage-control-repeat", "values", ()),
    ("blocks-control", "storage", ()),
    ("blocks", "blocks", ("profile",)),
    ("blocks-repeat", "blocks", ()),
    ("blocks-control-repeat", "storage", ()),
    ("sku-control", "storage", ()),
    ("sku-current", "blocks", ()),
    ("sku-current-repeat", "blocks", ()),
    ("sku-control-repeat", "storage", ()),
)

# Keep this separate from the ordinary outcome-only allocation comparisons.
EVIDENCE_RUNS = (
    ("read-control", "locked"),
    ("read-deferred", "deferred"),
    ("read-state-control", "deferred"),
    ("read-normalized", "normalized"),
    ("read-engine-control", "normalized"),
    ("read-engine", "engine"),
    ("read-engine-repeat", "engine"),
    ("read-engine-control-repeat", "normalized"),
    ("read-value-control", "engine"),
    ("read-values", "values"),
    ("read-values-repeat", "values"),
    ("read-value-control-repeat", "engine"),
    ("read-storage-control", "values"),
    ("read-storage", "storage"),
    ("read-storage-repeat", "storage"),
    ("read-storage-control-repeat", "values"),
    ("read-blocks-control", "storage"),
    ("read-blocks", "blocks"),
    ("read-blocks-repeat", "blocks"),
    ("read-blocks-control-repeat", "storage"),
    ("read-sku-control", "storage"),
    ("read-sku-current", "blocks"),
    ("read-sku-current-repeat", "blocks"),
    ("read-sku-control-repeat", "storage"),
)


def evidence_patches(probe):
    """Force evidence access on every attempt, including a stale or failed one."""
    return (probe / "read-evidence.patch",)


# Each driver is built once. Switch only the number of independent coordination
# groups at launch, including zero for the ungated control on that same driver.
ADMISSION_REVISION = "dd7353f6ff3de08b3944c1f066021fb846f9e6ea"
ADMISSION_RUNS = (
    ("optimistic", 0, False),
    ("admitted", 1, False),
    ("split", 2, False),
    ("read-optimistic", 0, True),
    ("read-admitted", 1, True),
    ("split-repeat", 2, False),
    ("admitted-repeat", 1, False),
    ("optimistic-repeat", 0, False),
)


def admission_patches(probe, read_evidence):
    """Keep the same admission driver for both evidence consumption policies."""
    return (probe / "admission.patch",) + (
        evidence_patches(probe) if read_evidence else ()
    )


def collect_admission(probe, sdk, work, revision):
    """Compile both clients once, then change scheduling only via the launch argument."""
    source = probe / "matrix"
    clients = {}
    for read, label in ((False, "ordinary"), (True, "trace")):
        root = work / label
        root.mkdir()
        export_sdk(sdk, revision, root / "sdk")
        clients[read] = build(source, root, patch=admission_patches(probe, read))
    for name, groups, read in ADMISSION_RUNS:
        directory = work / name
        directory.mkdir()
        patches = admission_patches(probe, read)
        folder = matrix.capture_trials(
            source, clients[read], directory, revision, patches, TRIALS, str(groups)
        )
        result = summarize(folder, source, patches, admission=groups)
        dump(folder / "summary.json", result)
        print(f"Verified {name} with {result['placements']:,} placements on {revision}")


def replay_admission(probe, baseline):
    """Match the stale profile to the baseline and compare each policy on identical builds."""
    profile = replay(probe / "stale", probe / "matrix", (probe / "stale.patch",))
    if profile["sdk"] != baseline["sdk"] or profile["runtime"] != baseline["runtime"]:
        raise ValueError("Unmatched attempt profile")
    reports = {"stale": profile}
    binaries = {}
    for name, groups, read in ADMISSION_RUNS:
        folder = probe / name
        patches = admission_patches(probe, read)
        report = replay(folder, probe / "matrix", patches, admission=groups)
        build = read_json(folder / "inputs.json")["binaries"]
        if (
            build != binaries.setdefault(read, build)
            or report["runtime"] != baseline["runtime"]
            or report["sdk"] != ADMISSION_REVISION
        ):
            raise ValueError("Unmatched admission benchmark")
        reports[name] = report
    return reports


def replay_study(probe):
    """Require common runtimes, independent trials and matching profiles for every SDK."""
    runs = {name: replay(probe / name, probe / "matrix") for name, _, _ in RUNS}
    references = {name: reference for name, reference, _ in RUNS}
    revisions = {reference: runs[reference]["sdk"] for reference in references.values()}
    if len(set(revisions.values())) != len(revisions) or any(
        runs[name]["sdk"] != revisions[reference]
        or runs[name]["runtime"] != runs["native"]["runtime"]
        for name, reference, _ in RUNS
    ):
        raise ValueError("Unmatched order placement revisions or runtimes")
    for name, reference in EVIDENCE_RUNS:
        report = replay(probe / name, probe / "matrix", evidence_patches(probe))
        if (
            report["sdk"] != revisions[reference]
            or report["runtime"] != runs[reference]["runtime"]
        ):
            raise ValueError("Unmatched evidence reader")
        runs[name] = report
    runs.update(replay_admission(probe, runs["blocks"]))
    files = [
        digest
        for name in runs
        for digest in read_json(probe / name / "inputs.json")["trials"].values()
    ]
    if len(set(files)) != len(files):
        raise ValueError("Reused placement trials")
    for name, _, diagnostics in RUNS:
        for diagnostic in diagnostics:
            folder = probe / name / diagnostic
            if profile_summary(folder, probe, runs[name]["sdk"]) != read_json(
                folder / "summary.json"
            ):
                raise ValueError("Stale placement allocation profile")
    for kind, directory, names in (
        (TRANSITION, "costs", ("prepared", "decision")),
        (
            TRANSITION,
            "costs",
            (
                "state-control",
                "normalized",
                "resolver",
                "engine",
                "validation",
                "values",
                "storage",
            ),
        ),
        (BLOCKS, "buffer", ("blocks-control", "blocks")),
        (STORAGE, "objects", ("storage-control", "storage", "blocks")),
        (VALUES, "constructors", ("value-control", "validation", "values")),
        (TRACE, "trace-costs", ("decision", "interpreter")),
        (TRACE, "trace-costs", ("trace-control", "deferred")),
        (
            TRACE_READS,
            "trace-reads",
            (
                "trace-control",
                "deferred",
                "normalized",
                "engine",
                "values",
                "storage",
                "blocks",
            ),
        ),
        (LOCKS, "lock-reads", ("repository-control", "locked")),
    ):
        controls = []
        for name in names:
            folder = probe / name / directory
            costs = cost_summary(folder, probe, runs[name]["sdk"], kind)
            if costs != read_json(folder / "summary.json"):
                raise ValueError(f"Stale {kind.name} costs")
            if (
                kind.server_args is not None
                and costs["postgres"] != runs[name]["runtime"]["postgres"]
            ):
                raise ValueError(f"Unmatched {kind.name} database")
            if kind == BLOCKS:
                # A replayed trace must match the independent, uninstrumented
                # process decisions on the same SDK, including source references.
                reads = probe / references[name] / "trace-reads"
                if costs["evidence"] != read_json(reads / "summary.json")["evidence"]:
                    raise ValueError("Buffer replay changed process evidence")
            if kind == LOCKS:
                expected = {"stock": 1, "orders": 1}
                if costs["reads"] != {
                    "csharp": expected,
                    "sdk": {**expected, "stock": 2}
                    if name == "repository-control"
                    else expected,
                }:
                    raise ValueError("Unexpected placement lock counts")
            controls.append(
                (
                    costs["runtime"],
                    costs["version"],
                    costs.get("events"),
                    costs.get("evidence"),
                    costs.get("bytesPerValue"),
                    costs.get("tokenSize"),
                )
            )
        if any(control != controls[0] for control in controls[1:]):
            raise ValueError(f"Unmatched {kind.name} counter controls")
    return runs


def main():
    """Replay the checked-in study or collect in a fresh directory with a pinned SDK."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path, help="Order placement probe directory")
    parser.add_argument(
        "--sdk", type=Path, help="SDK Git checkout for fresh collection"
    )
    parser.add_argument("--revision", help="SDK commit to export")
    parser.add_argument("--work", type=Path, help="New disposable collection directory")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--admission",
        action="store_true",
        help="Run the shared-SKU scheduling study with both evidence policies",
    )
    mode.add_argument(
        "--stale",
        action="store_true",
        help="Measure stale and successful attempt phases",
    )
    mode.add_argument(
        "--costs",
        action="store_const",
        const=TRANSITION,
        help="Measure synchronous decision and projection costs",
    )
    mode.add_argument(
        "--blocks",
        dest="costs",
        action="store_const",
        const=BLOCKS,
        help="Measure deferred trace storage separately from evidence expansion",
    )
    mode.add_argument(
        "--runtime",
        dest="costs",
        action="store_const",
        const=RUNTIME,
        help="Measure the placement process and transition decisions without a database",
    )
    mode.add_argument(
        "--storage",
        dest="costs",
        action="store_const",
        const=STORAGE,
        help="Count token copies and measure transition events in a diagnostic export",
    )
    mode.add_argument(
        "--values",
        dest="costs",
        action="store_const",
        const=VALUES,
        help="Count PortableValue constructions outside timing on a disposable SDK export",
    )
    mode.add_argument(
        "--trace-costs",
        dest="costs",
        action="store_const",
        const=TRACE,
        help="Measure event construction for a committed placement and an interaction",
    )
    mode.add_argument(
        "--read-evidence",
        action="store_true",
        help="Run native trials with the public trace materialized after every decision",
    )
    mode.add_argument(
        "--trace-reads",
        dest="costs",
        action="store_const",
        const=TRACE_READS,
        help="Measure first and repeated execution evidence reads after a verified commit",
    )
    mode.add_argument(
        "--lock-reads",
        dest="costs",
        action="store_const",
        const=LOCKS,
        help="Count locking reads for a committed order on a disposable PostgreSQL server",
    )
    mode.add_argument(
        "--profile",
        action="store_true",
        help="Collect marked allocation stacks separately from timing",
    )
    args = parser.parse_args()
    probe = args.probe.resolve()
    source = probe / "matrix"
    if (
        not args.profile
        and not args.stale
        and not args.admission
        and not args.read_evidence
        and not args.costs
        and args.work is None
        and args.sdk is None
        and args.revision is None
    ):
        for name, result in replay_study(probe).items():
            print(
                f"Verified {name} with {result['placements']:,} placements on {result['sdk']}"
            )
        return
    if not args.work or not args.sdk or not args.revision:
        parser.error("Fresh runs require --work, --sdk and --revision together")
    work = args.work.resolve()
    if work.is_relative_to(probe):
        parser.error("Use a disposable directory outside the probe")
    work.mkdir()
    if args.profile or args.costs or args.admission:
        revision = capture(
            "git",
            "rev-parse",
            "--verify",
            "--end-of-options",
            f"{args.revision}^{{commit}}",
            cwd=args.sdk.resolve(),
        )
        if args.admission:
            collect_admission(probe, args.sdk.resolve(), work, revision)
            return
        if args.costs:
            folder = collect_costs(
                probe, args.sdk.resolve(), work, revision, args.costs
            )
            dump(
                folder / "summary.json",
                cost_summary(folder, probe, revision, args.costs),
            )
            print(f"Verified {args.costs.name} counters on {revision}")
            return
        folder = collect_profiles(probe, args.sdk.resolve(), work, revision)
        result = profile_summary(folder, probe, revision)
        print(
            f"Verified {matrix.PROFILE_CALLS:,} profiled placements per arm on {revision}"
        )
    else:
        patches = evidence_patches(probe) if args.read_evidence else ()
        if args.stale:
            patches = (probe / "stale.patch",)
        folder = matrix.collect_trials(
            source, args.sdk.resolve(), work, args.revision, patches, TRIALS
        )
        result = summarize(folder, source, patches)
        print(f"Verified {result['placements']:,} placements on {result['sdk']}")
    dump(folder / "summary.json", result)


if __name__ == "__main__":
    main()
