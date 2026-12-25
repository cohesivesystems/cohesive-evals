"""Run matched SDK and hand-written Npgsql operations in an isolated Linux fixture."""

import gzip
import json
import re
from contextlib import nullcontext
from statistics import median

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details.build import export_sdk
from cohesive_evals.order_details.load import (
    build,
    build_output,
    checked_traffic,
    percentile,
    read_trials,
)
from cohesive_evals.order_details.placement import IMAGE, address, runner
from cohesive_evals.paired import TRIALS, compare
from cohesive_evals.postgres import IMAGE as POSTGRES
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run

CASES = (
    "basket",
    "siblings",
    "optional",
    "nested",
    "page",
    "insert",
    "update",
    "transaction",
    "optimistic",
)
READERS = ("csharp", "sdk")
COUNT = 128
ROUNDS = 12
PROFILE_CALLS = 16384
EXECUTION_TIMEOUT = 420


class WrongResult(ValueError):
    """Distinguish failed result or rollback assertions from setup failures."""

    def __init__(self, assertion):
        """Keep the failed assertion for the shared PostgreSQL failure recorder."""
        self.assertion = assertion
        super().__init__(assertion)


def sources(folder, patches=()):
    """Pin the probe separately from each candidate SDK export."""
    files = {
        file.name: sha(file) for file in sorted(folder.glob("*.cs*")) if file.is_file()
    }
    for patch in patches:
        # Keep historical manifest keys. A follow-up overlay can share a basename
        # with a pinned predecessor, but must never silently replace its digest.
        key = (
            patch.name
            if patch.name not in files
            else f"{patch.parent.name}/{patch.name}"
        )
        if key in files:
            raise ValueError(f"Ambiguous matrix source {key}")
        files[key] = sha(patch)
    return files


def execute(linux, database, client, *arguments, env=(), timeout=EXECUTION_TIMEOUT):
    """Run one matrix client inside the fixture network and classify failed assertions."""
    capture("docker", "network", "connect", linux.name, database.container)
    host = address(database.container, linux.name)
    folder = linux.install(client, "matrix")
    options = [arg for setting in env for arg in ("-e", setting)]
    raw = capture(
        "docker",
        "exec",
        *options,
        linux.name,
        "dotnet",
        f"{folder}/{client.name}",
        host,
        *arguments,
        timeout=timeout,
    )
    data = json.loads(raw)
    if "failure" in data:
        raise WrongResult(data["failure"])
    return data


def collect(source, sdk, work, *, revision="HEAD", patches=()):
    """Build committed sources and launch a fresh process and database per trial."""
    result = collect_trials(source, sdk, work, revision, patches, TRIALS)
    dump(result / "summary.json", summarize(result, source, patches=patches))
    return result


def collect_trials(
    source,
    sdk,
    work,
    revision,
    patches,
    names,
    *arguments,
    sdk_patches=(),
    server_args=(),
):
    """Archive the native client, fixture provenance and raw samples for one fixed trial schedule."""
    revision = capture(
        "git",
        "rev-parse",
        "--verify",
        "--end-of-options",
        f"{revision}^{{commit}}",
        cwd=sdk,
    )
    export_sdk(sdk, revision, work / "sdk")
    for sdk_patch in sdk_patches:
        run("git", "apply", sdk_patch, cwd=work / "sdk")
    client = build(source, work, patch=patches)
    inputs = (*patches, *sdk_patches)
    return capture_trials(
        source,
        client,
        work,
        revision,
        inputs,
        names,
        *arguments,
        server_args=server_args,
    )


def binaries(client):
    """Identify every managed assembly shipped alongside this exact executable."""
    return {file.name: sha(file) for file in sorted(client.parent.glob("*.dll"))}


def capture_trial(
    client, work, dump_path, index, *arguments, server_args=(), env=(), isolation=None
):
    """Run one indexed native client against a fresh database and archive checked samples."""
    if isolation:
        isolation.wait_for_idle()
    with (
        runner(
            "direct", [], container_args=isolation.client if isolation else ()
        ) as linux,
        verification_run(
            work,
            "order-matrix",
            WrongResult,
            server_args=server_args,
            container_args=isolation.server if isolation else (),
        ) as database,
    ):
        with isolation.monitor() if isolation else nullcontext() as telemetry:
            if isolation:
                before = isolation.snapshot(linux.name, database.container)
            data = execute(
                linux,
                database,
                client,
                str(index),
                str(COUNT),
                str(ROUNDS),
                *arguments,
                env=env,
                timeout=isolation.timeout if isolation else EXECUTION_TIMEOUT,
            )
            if isolation:
                data["resources"] = isolation.finish(
                    before, linux.name, database.container
                )
                data["resources"].update(telemetry)
        data["postgresImage"] = database.image_id
        data["runtimes"] = capture(
            "docker", "exec", linux.name, "dotnet", "--list-runtimes"
        ).splitlines()
        data["client"] = sha(client)
        dump_path.write_bytes(
            gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0)
        )


def trial_manifest(source, client, revision, patches):
    """Pin the exact executable assemblies, source inputs and host images used for collection."""
    return {
        "sdk": revision,
        "sources": sources(source, patches),
        "postgres": POSTGRES,
        "linux": IMAGE,
        "binaries": binaries(client),
    }


def capture_trials(
    source,
    client,
    work,
    revision,
    patches,
    names,
    *arguments,
    server_args=(),
    env=(),
    isolation=None,
):
    """Run one already built matrix binary in fresh processes and databases."""
    result = work / "results"
    result.mkdir()
    manifest = trial_manifest(source, client, revision, patches)
    if env:
        manifest["environment"] = list(env)
    for index, name in enumerate(names):
        print("Native operations", name, flush=True)
        capture_trial(
            client,
            work / name,
            result / f"{name}.json.gz",
            index,
            *arguments,
            server_args=server_args,
            env=env,
            isolation=isolation,
        )
    manifest["trials"] = {
        file.name: sha(file) for file in sorted(result.glob("*.json.gz"))
    }
    dump(result / "inputs.json", manifest)
    return result


def reuse_patches(source):
    """Identify the conventional command-reuse control for collection and replay."""
    return (source.parent / "writes/commands/reuse.patch",)


SINGLE_WRITE_CONTROLS = {
    "write-reuse": (),
    "write-result": ("result.patch",),
    "write-typed": ("typed.patch",),
    "write-typed-result": ("result.patch", "typed.patch"),
}


PAIR_PATCHES = (*SINGLE_WRITE_CONTROLS["write-typed-result"], "pair.patch")
WRITER_CONTROLS = {
    **SINGLE_WRITE_CONTROLS,
    "write-pair": PAIR_PATCHES,
    "write-pair-unfenced": (*PAIR_PATCHES, "unfenced.patch"),
}


def writer_patches(source, study):
    """Resolve a conventional writer variant from its ordered source changes."""
    folder = source.parent / "writes/result"
    return (
        *reuse_patches(source),
        *(folder / name for name in WRITER_CONTROLS[study]),
    )


def repeat_matrix(source, original, work, baseline):
    """Rerun all nine operations only if the supplied client matches the saved build."""
    inputs = read_json(baseline / "inputs.json")
    patches = repeat_patches(source, inputs)
    replay(baseline, source, patches=patches)
    # Each writer control runs beside the original SDK DLLs copied into shared.
    client = (
        original / "shared/matrix.dll"
        if patches[:1] == reuse_patches(source)
        else build_output(original / source.name)
    )
    if binaries(client) != inputs["binaries"]:
        raise ValueError("Changed matrix binaries")
    return capture_trials(source, client, work, inputs["sdk"], patches, TRIALS)


def repeat_patches(source, inputs):
    """Resolve the query or writer variant from its exact source digests."""
    writers = (writer_patches(source, study) for study in WRITER_CONTROLS)
    for patches in ((), authoring_patches(source, "authoring"), *writers):
        if inputs["sources"] == sources(source, patches):
            return patches
    raise ValueError("Unexpected matrix variant")


def repeat_summary(folder, source, baseline):
    """Recheck source and assembly identity and require fresh measurements in the same runtime."""
    inputs = read_json(baseline / "inputs.json")
    patches = repeat_patches(source, inputs)
    current = read_json(folder / "inputs.json")
    if any(current[key] != inputs[key] for key in ("sdk", "binaries", "sources")):
        raise ValueError("Matrix repeat changed build")
    if set(inputs["trials"].values()) & set(current["trials"].values()):
        raise ValueError("Reused an existing trial")
    previous = replay(baseline, source, patches=patches)
    result = summarize(folder, source, patches=patches)
    if any(previous[key] != result[key] for key in ("strategies", "runtime")):
        raise ValueError("Changed matrix repeat context")
    return result


def batches(data, index):
    """Require every operation, alternating reader order and positive measured durations."""
    if (
        data["trial"] != index
        or data["count"] != COUNT
        or data["warmups"] != 6
        or data["rounds"] != ROUNDS
        or data["frequency"] != 1_000_000_000
        or data["version"] != "17.10"
        or data["checks"] != ["missing", "empty", "stale-rollback"]
    ):
        raise ValueError("Unexpected native operation settings")
    expected = (
        (name, r, reader)
        for r in range(ROUNDS)
        for name in (
            CASES[(index * 3 + r) % len(CASES) :]
            + CASES[: (index * 3 + r) % len(CASES)]
        )
        for reader in (READERS if (index + r) % 2 else READERS[::-1])
    )
    for key, row in zip(expected, data["observations"], strict=True):
        ticks = row["ticks"]
        if (
            (row["name"], row["round"], row["reader"]) != key
            or len(ticks) != COUNT
            or any(type(t) is not int or t <= 0 for t in ticks)
            or row["allocated"] <= 0
        ):
            raise ValueError(f"Invalid native operation {key}")
        yield (
            key,
            {
                "p50Us": median(ticks) / 1000,
                "p99Us": percentile(ticks) / 1000,
                "bytes": row["allocated"] / COUNT,
            },
        )


def summarize(folder, source, *, patches=()):
    """Check the pinned inputs and report within-round ratios independently for each case."""
    trials = verified_trials(folder, source, patches, TRIALS)
    first = trials[TRIALS[0]]
    groups = {name: {reader: [] for reader in READERS} for name in CASES}
    for index, data in enumerate(trials.values()):
        for (name, _, reader), values in batches(data, index):
            groups[name][reader].append(values)
    return matrix_summary(groups, first)


def verified_trials(folder, source, patches, names, *, strategy_key="strategies"):
    """Collect the checked trials for reducers that need all samples together."""
    return dict(
        iter_verified_trials(folder, source, patches, names, strategy_key=strategy_key)
    )


def iter_verified_trials(folder, source, patches, names, *, strategy_key="strategies"):
    """Verify source and file hashes, then yield one runtime-checked native trial at a time."""
    manifest = read_json(folder / "inputs.json")
    if (
        manifest["sources"] != sources(source, patches)
        or manifest["linux"] != IMAGE
        or manifest["postgres"] != POSTGRES
        or not re.fullmatch("[0-9a-f]{40}", manifest["sdk"])
        or manifest["trials"]
        != {f"{name}.json.gz": sha(folder / f"{name}.json.gz") for name in names}
    ):
        raise ValueError("Changed native operation inputs")
    first = None
    for name in names:
        data = read_trials(folder, (name,))[name]
        settings = (data["postgresImage"], data["runtimes"], data[strategy_key])
        if first is None:
            first = settings
        if data["client"] != manifest["binaries"]["matrix.dll"] or settings != first:
            raise ValueError("Changed runtime or projection strategy")
        yield name, data
        del data


def matrix_summary(groups, first):
    """Compute per-case paired ratios and retain the original runtime and projection choices."""
    summary = {}
    for name, rows in groups.items():
        summary[name] = {}
        for metric in ("p50Us", "p99Us", "bytes"):
            control, candidate = ([row[metric] for row in rows[k]] for k in READERS)
            summary[name][metric] = {
                "csharp": median(control),
                "sdk": median(candidate),
                **compare(candidate, control),
                "trials": [
                    compare(candidate[i : i + ROUNDS], control[i : i + ROUNDS])[
                        "pairedRatio"
                    ]
                    for i in range(0, len(control), ROUNDS)
                ],
            }
    return {
        "runtime": {"postgres": first["postgresImage"], "dotnet": first["runtimes"]},
        "strategies": first["strategies"],
        "cases": summary,
    }


def replay(folder, source, *, patches=()):
    """Fail offline if the archived inputs, client patches or raw trials diverge from the report."""
    result = summarize(folder, source, patches=patches)
    if result != read_json(folder / "summary.json"):
        raise ValueError("Stale native operation report")
    return result


AUTHORING_PATCHES = {
    "authoring-direct": ("queries.patch",),
    "authoring": ("queries.patch", "exact.patch"),
}


def authoring_patches(source, study):
    """Keep the direct page variant separate from the matching projection and column mapping."""
    return tuple(
        source.parent / "authoring" / name for name in AUTHORING_PATCHES[study]
    )


def collect_authoring(source, sdk, work, baseline, *, study):
    """Use the verified control's SDK and change only the read declarations."""
    replay(baseline, source)
    return collect(
        source,
        sdk,
        work,
        revision=read_json(baseline / "inputs.json")["sdk"],
        patches=authoring_patches(source, study),
    )


def authoring_summary(folder, source, baseline, *, study):
    """Require the same SDK, compiled strategies and regression budgets for both APIs."""
    control = replay(baseline, source)
    original = read_json(baseline / "inputs.json")
    candidate = read_json(folder / "inputs.json")
    if candidate["sdk"] != original["sdk"]:
        raise ValueError("Authoring comparison changed SDK")
    result = summarize(folder, source, patches=authoring_patches(source, study))
    expected = dict.fromkeys(("basket", "detail", "bins", "page"), True)
    if control["strategies"] != expected or result["strategies"] != expected:
        raise ValueError("Authoring comparison lost compiled projections")
    regression_checks(control, result)
    return result


def profile(source, sdk, work, baseline):
    """Measure managed allocation sites between two markers on a separate build."""
    allocation_profiles(source, sdk, work, baseline, "siblings", ("profile",))


def allocation_profiles(source, sdk, work, baseline, study, labels):
    """Build one diagnostic copy and capture one independent process per reader."""
    trace = work / "profile"
    trace.mkdir()
    replay(baseline, source)
    manifest = read_json(baseline / "inputs.json")
    export_sdk(sdk, manifest["sdk"], trace / "sdk")
    patch = source.parent / study / "profile.patch"
    layers = (
        (source.parent / "page-session/profile.patch", patch)
        if study == "retained"
        else (patch,)
    )
    client = build(source, trace, patch=layers)
    analyzer = build(source.parent / "cpu/Stacks", trace)
    for label in labels:
        record = capture_allocations(trace, client, analyzer, label)
        dump(
            work / f"{label}.json",
            {
                **record,
                "sdk": manifest["sdk"],
                "patch": sha(patch),
                **({"sessionPatch": sha(layers[0])} if study == "retained" else {}),
                "client": sha(client),
                "adapter": sha(client.parent / "Cohesive.Adapters.Postgres.dll"),
            },
        )


def capture_allocations(trace, client, analyzer, label, *, settings=()):
    """Run a marked batch and reduce its EventPipe ticks to aggregate allocation sites."""
    with (
        runner("direct", []) as linux,
        verification_run(
            trace / f"db-{label}", "allocation-profile", WrongResult
        ) as database,
    ):
        observed = execute(
            linux,
            database,
            client,
            "0",
            str(PROFILE_CALLS),
            "0",
            label,
            env=(
                *settings,
                "DOTNET_EnableEventPipe=1",
                "DOTNET_EventPipeOutputPath=/tmp/alloc.nettrace",
                "DOTNET_EventPipeConfig=Microsoft-Windows-DotNETRuntime:0x11:5,ReaderProbe:0xffffffffffffffff:5",
            ),
        )
        capture(
            "docker",
            "cp",
            f"{linux.name}:/tmp/alloc.nettrace",
            trace / f"{label}.nettrace",
        )
    sites = json.loads(
        capture("dotnet", analyzer, trace / f"{label}.nettrace", "--allocations")
    )
    return {**observed, "sites": sites}


def validate_capture(record, source, reference, revision, study):
    """Check the diagnostic build and sampled traffic against independent evidence."""
    if (
        record["count"] != PROFILE_CALLS
        or record["allocated"] <= 0
        or record["version"] != "17.10"
        or record["strategies"] != reference["strategies"]
        or record["sdk"] != revision
        or record["patch"] != sha(source.parent / study / "profile.patch")
        or any(
            not re.fullmatch("[0-9a-f]{64}", record[key])
            for key in ("adapter", "client")
        )
    ):
        raise ValueError(f"Unexpected {study} profile inputs")
    return checked_traffic(record["sites"], record["allocated"])


def collect_materialization(source, sdk, work, baseline):
    """Profile the same mixed page workload with each reader in its own process."""
    allocation_profiles(source, sdk, work, baseline, "materialization", READERS)
    return work


def materialization_summary(folder, source, baseline):
    """Validate both traces against one matrix and compare byte costs per page."""
    reference = replay(baseline, source)
    revision = read_json(baseline / "inputs.json")["sdk"]
    captures = {label: read_json(folder / f"{label}.json") for label in READERS}
    return page_traffic(captures, source, reference, revision)


def checked_pages(captures, source, reference, revision, study):
    """Yield a matched pair after checking reader identity, cursor mix and build pins."""
    if len({(v["client"], v["adapter"]) for v in captures.values()}) != 1:
        raise ValueError("Different page profiling builds")
    for label in READERS:
        record = captures[label]
        if record["reader"] != label or record["cursors"] != [512, 1021, 1024, 0]:
            raise ValueError("Unexpected page profile workload")
        if study == "retained" and record.get("sessionPatch") != sha(
            source.parent / "page-session/profile.patch"
        ):
            raise ValueError("Changed session driver")
        total = validate_capture(record, source, reference, revision, study)
        yield label, record, total


def page_traffic(captures, source, reference, revision):
    """Estimate marked traffic by nearest frame and reconcile to the process counters."""
    result = {}
    for label, record, total in checked_pages(
        captures, source, reference, revision, "materialization"
    ):
        costs = {}
        for site in record["sites"]:
            method = site["site"]
            if method.startswith(
                (
                    "Cohesive.Model.ObservationValue",
                    "Cohesive.Adapters.Postgres.PostgresQueryRowsReader.Observe",
                    "Cohesive.Adapters.Postgres.PostgresQueryRowsReader+<Fields>",
                )
            ):
                group = "observations"
            elif method.startswith(
                (
                    "Cohesive.Adapters.Postgres.PostgresRelationQueryScalarCatalog+<ReadAsync>",
                    "Cohesive.Adapters.Postgres.PostgresRelationQueryScalarCatalog+<ReadPositionedAsync>",
                    "Cohesive.Adapters.Postgres.PostgresRelationQueryScalarCatalog.ReadPositionedAsync(",
                    "Cohesive.Adapters.Postgres.PostgresRelationQueryScalarCatalog+<ReadScalarAsync>",
                    "Cohesive.Adapters.Postgres.PostgresNpgsqlBoundedResult+<ReadTextAsync>",
                    "Npgsql.Internal.PgReader+<GetTextReader>",
                )
            ):
                group = "scalarReads"
            else:
                group = "other"
            costs[group] = costs.get(group, 0) + site["weight"]
        result[label] = {
            "bytesPerPage": record["allocated"] / PROFILE_CALLS,
            "coverage": total / record["allocated"],
            "sampledBytesPerPage": {
                group: costs.get(group, 0) / PROFILE_CALLS
                for group in ("observations", "scalarReads", "other")
            },
        }
    result["extraBytesPerPage"] = (
        result["sdk"]["bytesPerPage"] - result["csharp"]["bytesPerPage"]
    )
    return result


def collect_retained(source, sdk, work, baseline):
    """Profile each reader with its command and connection retained across pages."""
    allocation_profiles(source, sdk, work, baseline, "retained", READERS)
    return work


UNTIERED = ("DOTNET_TieredCompilation=0",)
CAPTURE_PINS = ("sdk", "patch", "sessionPatch", "client", "adapter")


def collect_untiered(source, original, work, baseline):
    """Repeat a retained capture on the same binaries with tiered compilation off."""
    retained_summary(original, source, baseline)
    if work != original / "untiered":
        raise ValueError(
            "Use the untiered subdirectory of the retained profile as --work"
        )
    return repeat_profiles(source, original, work, settings=UNTIERED)


def repeat_profiles(source, original, work, *, settings=()):
    """Repeat a verified allocation probe only with its original client and adapter."""
    client = build_output(original / "profile" / source.name)
    analyzer = build_output(original / "profile/Stacks")
    for label in READERS:
        prior = read_json(original / f"{label}.json")
        if (
            sha(client) != prior["client"]
            or sha(client.parent / "Cohesive.Adapters.Postgres.dll") != prior["adapter"]
        ):
            raise ValueError("Changed allocation probe binaries")
        capture = capture_allocations(work, client, analyzer, label, settings=settings)
        dump(
            work / f"{label}.json",
            {
                **capture,
                **{key: prior[key] for key in CAPTURE_PINS if key in prior},
                **({"settings": list(settings)} if settings else {}),
            },
        )
    return work


def untiered_summary(folder, source, baseline):
    """Require matching default captures, both build identities and the runtime switch."""
    retained_summary(folder.parent, source, baseline)
    for label in READERS:
        prior = read_json(folder.parent / f"{label}.json")
        current = read_json(folder / f"{label}.json")
        if any(prior[key] != current[key] for key in CAPTURE_PINS):
            raise ValueError("Changed retained binaries")
    return retained_summary(folder, source, baseline, settings=UNTIERED)


def retained_group(type_name):
    """Identify suspended operations by allocated type, even with inlined frames."""
    if type_name.startswith("AsyncStateMachineBox"):
        for method in (
            "ReadTypedAsync",
            "ReadRawAsync",
            "ExecuteCommandAsync",
            "ExecuteCommandRowsAsync",
        ):
            if (
                "Cohesive.Adapters.Postgres." in type_name
                and f"+<{method}>" in type_name
            ):
                return method
        if ",Npgsql." in type_name:
            return "providerAsync"
        return "outerAsync"
    return {
        "System.Object[]": "objectArrays",
        "System.Collections.Immutable.ImmutableArray`1[System.Object][]": "rowBuffers",
        "Builder[System.Collections.Immutable.ImmutableArray`1[System.Object]]": "rowBuffers",
        "System.String": "strings",
        "System.Threading.Tasks.Task`1[System.Int32]": "integerTasks",
        "System.Int32": "boxedIntegers",
        "System.Char": "boxedCharacters",
    }.get(type_name, "other")


def retained_summary(folder, source, baseline, *, settings=()):
    """Report sampled byte weights separately from exact marked allocation counters."""
    reference = replay(baseline, source)
    revision = read_json(baseline / "inputs.json")["sdk"]
    captures = {label: read_json(folder / f"{label}.json") for label in READERS}
    result = {}
    for label, record, total in checked_pages(
        captures, source, reference, revision, "retained"
    ):
        if record.get("settings", []) != list(settings):
            raise ValueError("Unexpected retained runtime settings")
        costs = {}
        for site in record["sites"]:
            group = retained_group(site["type"])
            costs[group] = costs.get(group, 0) + site["weight"]
        result[label] = {
            "bytesPerPage": record["allocated"] / PROFILE_CALLS,
            "coverage": total / record["allocated"],
            "sampledBytesPerPage": {
                key: value / PROFILE_CALLS for key, value in sorted(costs.items())
            },
        }
    result["extraBytesPerPage"] = (
        result["sdk"]["bytesPerPage"] - result["csharp"]["bytesPerPage"]
    )
    return result


def profile_summary(record, source, baseline):
    """Match diagnostic pins and reader selection to a verified uninstrumented run."""
    reference = replay(baseline, source)
    traffic = validate_capture(
        record,
        source,
        reference,
        read_json(baseline / "inputs.json")["sdk"],
        "siblings",
    )
    sites = record["sites"]
    assembly = sum(
        site["weight"]
        for site in sites
        if site["site"].startswith(
            (
                "Cohesive.Model.ObservationValue",
                "Cohesive.Relations.Execution.NestedQueryResultAssembler",
            )
        )
    )
    text = sum(
        site["weight"]
        for site in sites
        if site["site"].startswith(
            "Cohesive.Adapters.Postgres.PostgresNpgsqlBoundedResult+<ReadTextAsync>"
        )
    )
    return {
        "textShare": text / traffic,
        "bytesPerCall": record["allocated"] / PROFILE_CALLS,
        "coverage": traffic / record["allocated"],
        "assemblyShare": assembly / traffic,
    }


def regression_checks(reference, current, *, http=False):
    """Flag persistent relative changes only when all trial ratios exceed a budget."""
    if http:
        measurements = {
            label: (reference["32"][label], current["32"][label])
            for label in ("pooledVsConventional", "leasedVsConventional")
        }
        budgets = {"requestsPerSecond": 0.90, "p50Us": 1.15, "p99Us": 1.25}
    else:
        if reference["runtime"] != current["runtime"]:
            raise ValueError("Changed PostgreSQL image or .NET runtime")
        measurements = {
            name: (reference["cases"][name], current["cases"][name]) for name in CASES
        }
        budgets = {"p50Us": 1.15, "p99Us": 1.25, "bytes": 1.10}
    alerts = []
    for name, (old, new) in measurements.items():
        for metric, factor in budgets.items():
            baseline = old[metric]["ratio" if http else "pairedRatio"]
            values = new[metric]["trials"]
            if len(values) != len(TRIALS) or min(*values, baseline) <= 0:
                raise ValueError("Incomplete regression comparison")
            limit = baseline * factor
            crossed = max(values) < limit if factor < 1 else min(values) > limit
            if crossed:
                alerts.append(
                    f"{name} {metric}: baseline {baseline:.3f}, limit {limit:.3f}, trials {values}"
                )
    if alerts:
        raise SystemExit(
            "Performance regression against C# ratios\n" + "\n".join(alerts)
        )
