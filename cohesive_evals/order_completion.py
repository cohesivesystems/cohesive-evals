"""Measure insert socket submission and response scheduling in gated native orders."""

import argparse
import re
import shutil
from itertools import chain, pairwise
from pathlib import Path
from statistics import median

from cohesive_evals import order_contention as workers
from cohesive_evals import order_handoff as gate
from cohesive_evals import order_insert_dispatch as dispatch
from cohesive_evals import order_inserts as inserts
from cohesive_evals import order_reduction as reduction
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details import matrix
from cohesive_evals.order_details.build import export_sdk
from cohesive_evals.order_details.load import build, read_trials
from cohesive_evals.paired import TRIALS

ADAPTER = dispatch.ADAPTER._replace(
    baseline=dispatch.ADAPTER.candidate,
    candidate="e076acd362b0ebe46c33297692c36cf6985573af",
)
SWITCH = "DOTNET_SYSTEM_NET_SOCKETS_INLINE_COMPLETIONS"
SETTINGS = {"baseline": "0", "candidate": "1"}
# Each named interval ends at the indicated probe. Submitted is independent.
ENDS = {
    "Between": "Setup",
    "Setup": "Start",
    "EncodeAndBind": "FlushSetup",
    "Send": "Socket",
    "BeforeRead": "Receive",
    "Post": "Posted",
    "Wait": "Received",
    "Result": "Result",
    "Dispose": "Disposed",
    "Resume": "Resumed",
}


class Timing(dispatch.Profile):
    """Layer response clocks onto the stock two-arm dispatch fixture."""

    def inputs(self, probe):
        """Resolve the shared dispatch patches before applying response-specific changes."""
        driver, sdk, provider = super().inputs(probe)
        root = probe / "completion"
        driver += (root / "receive.patch",)
        sdk += (root / "receive-sdk.patch",)
        if self == SPACING:
            driver += (root / "spacing.patch",)
            sdk += (root / "spacing-sdk.patch",)
        if self == AFTER:
            driver += (root / "setting.patch",)
        return driver, sdk, (*provider, root / "receive-provider.patch")


BEFORE = Timing(
    ADAPTER.baseline,
    ("sdk", "csharp"),
    dispatch.PROFILES["final"].layers,
    dispatch.PROFILES["wire"].provider,
)
AFTER = BEFORE._replace(revision=ADAPTER.candidate)
SPACING = BEFORE._replace(modes=("sdk", "csharp", "short", "paced"))
# Reverse launch order on the new revision. Only the worker crossover below
# alternates socket settings on a common database and measures uninstrumented tails.
PROFILES = {
    "receive": (BEFORE, None),
    "inline": (BEFORE, "1"),
    "spacing": (SPACING, None),
    "after-inline": (AFTER, "1"),
    "after": (AFTER, "0"),
}


def durations(point):
    """Partition the first stream read and reject fragmented or out-of-order replies."""
    times = [point["Prior"], *(point[k] for k in ENDS.values())]
    if (
        any(
            type(value) is not int or value <= 0
            for value in (
                *times,
                point["Submitted"],
                point["Sender"],
                point["Receiver"],
                point["Caller"],
            )
        )
        or type(point["Calls"]) is not int
        or point["Calls"] != 1
        or type(point["Ready"]) is not bool
        or not point["Start"] <= point["Submitted"] <= point["Resumed"]
        or any(end < start for start, end in pairwise(times))
    ):
        raise ValueError("Incomplete socket interval")
    # Submission can race the read continuation. It is not a phase boundary.
    return dict(zip(ENDS, (end - start for start, end in pairwise(times)), strict=True))


def measure(span, tick, spec, mode):
    """Require three chained inserts and preserve the distinction between SDK and C# controls."""
    points = span["Samples"]
    native = mode == "sdk"
    if (
        span["Variant"] != mode
        or span["Parameters"] != (14 if native else 9)
        or span["Cancellable"] != (3 if native else 0)
        or span["Submissions"] != 3
        or span["WriteCalls"] != 4
        or len(points) != 3
        or any(
            first["Resumed"] != second["Prior"] for first, second in pairwise(points)
        )
        or points[-1]["Resumed"] != span["Last"]
        or not 0
        < span["Last"] - points[0]["Prior"]
        <= span["Attempt"]
        <= tick - span["Wait"]
    ):
        raise ValueError("Unexpected insert chain")
    rows = [durations(p) for p in points]
    values = {k: sum(row[k] for row in rows) for k in ENDS}
    values["Insert"] = sum(p["Resumed"] - p["Start"] for p in points)
    values["Dispatch"] = sum(p["Submitted"] - p["Start"] for p in points)
    if (
        span["Insert"] != values["Insert"]
        or span["Writes"] < span["Insert"]
        or span["Dispatch"] != values["Dispatch"]
        or not 0 < span["Setup"] <= values["Setup"]
        or any(
            p["Resumed"] - p["Start"] != span[table]
            for p, table in zip(points, inserts.TABLES, strict=True)
        )
    ):
        raise ValueError("Changed command duration")
    if spec == SPACING:
        target = {"short": 20000, "paced": 50000}.get(mode, 0)
        if any(row["Between"] < target for row in rows):
            raise ValueError("Missing pacing")
        values.update(
            Enter=span["Entered"],
            Decide=span["Decided"] - span["Entered"],
            Project=span["Projected"],
            Authorize=span["Authorized"],
            Release=span["Released"],
        )
        pre_insert = [values[k] for k in ("Enter", "Decide", "Project", "Authorize")]
        if sum(pre_insert) > values["Between"] or any(
            (v <= 0 if native else v != 0) for v in (*pre_insert, values["Release"])
        ):
            raise ValueError("Changed pre-insert profile")
    return {k: v / 1000 for k, v in values.items()}


def environment(setting):
    """Use the host default when replaying the initial control."""
    return () if setting is None else (f"{SWITCH}={setting}",)


def profile(probe, folder, spec, setting):
    """Verify the launch mode and count completion races independently of median timings."""
    counts = {
        key: {
            "reads": 0,
            "ready": 0,
            "raced": 0,
            "changedReceiver": 0,
            "changedCaller": 0,
        }
        for key in spec.modes
    }

    def check(inputs, trials):
        """Verify requested settings and, on the final revision, in-process confirmation."""
        if tuple(inputs.get("environment", ())) != environment(setting):
            raise ValueError("Unexpected launch environment")
        for data in trials.values():
            if spec == AFTER and data["inline"] != setting:
                raise ValueError("Incorrect inline setting")
            for row in data["samples"]:
                for span in row["spans"]:
                    total = counts[span["Variant"]]
                    for point in span["Samples"]:
                        total["reads"] += 1
                        total["ready"] += point["Ready"]
                        total["raced"] += point["Received"] < point["Submitted"]
                        total["changedReceiver"] += point["Sender"] != point["Receiver"]
                        total["changedCaller"] += point["Receiver"] != point["Caller"]

    comparisons = (
        (("short", "csharp"), ("paced", "csharp"), ("sdk", "paced"))
        if spec == SPACING
        else ()
    )
    report = dispatch.profile(
        probe, folder, spec, measure=measure, comparisons=comparisons, check=check
    )
    return {**report, "inline": setting, "completion": counts}


def collect_profiles(probe, sdk, work, *, names=PROFILES, provider=None):
    """Reuse the identical instrumented provider and driver within each scheduler contrast."""
    clients = {}
    for name in names:
        spec, setting = PROFILES[name]
        root = work / name
        if spec not in clients:
            clients[spec] = dispatch.build_profile(
                probe, sdk, work, name, spec, provider_dll=provider
            )
            provider = clients[spec].parent / dispatch.PROVIDER
        else:
            root.mkdir()
        folder = matrix.capture_trials(
            probe / "matrix",
            clients[spec],
            root,
            spec.revision,
            tuple(chain.from_iterable(spec.inputs(probe))),
            TRIALS,
            "1",
            "False",
            env=environment(setting),
        )
        dump(folder / "summary.json", profile(probe, folder, spec, setting))


def worker_inputs(probe, binaries):
    """Hold all libraries fixed, varying only the worker's socket environment."""
    return {
        "sdk": ADAPTER.candidate,
        "sources": matrix.sources(
            probe / "matrix",
            (
                *reduction.driver_patches(probe, ADAPTER),
                probe / "completion/worker.patch",
            ),
        ),
        "libraries": dict.fromkeys(SETTINGS, binaries[ADAPTER.library]),
        "environments": SETTINGS,
        "linux": matrix.IMAGE,
        "postgres": matrix.POSTGRES,
    }


def scheduler(probe, folder, binaries):
    """Check the common driver and all worker settings before comparing paired launches."""
    inputs = read_json(folder / "inputs.json")
    hashes = {
        f"{name}.json.gz": sha(folder / f"{name}.json.gz")
        for name, *_ in reduction.layouts(ADAPTER)
    }
    driver = inputs["binaries"]["matrix.dll"]
    if (
        inputs
        != {
            **worker_inputs(probe, binaries),
            "binaries": {**binaries, "matrix.dll": driver},
            "trials": hashes,
        }
        or not re.fullmatch("[0-9a-f]{64}", driver)
        or driver == binaries["matrix.dll"]
        or len(set(hashes.values())) != len(hashes)
    ):
        raise ValueError("Changed socket worker inputs")
    return reduction.paired_report(
        probe, folder, inputs, ADAPTER, expected={"inline": SETTINGS}
    )


def collect_scheduler(probe, sdk, work):
    """Cross over runtime settings on the same published adapter and stock Npgsql."""
    root = work / "scheduler"
    root.mkdir()
    export_sdk(sdk, ADAPTER.candidate, root / "sdk")
    patches = (
        *reduction.driver_patches(probe, ADAPTER),
        probe / "completion/worker.patch",
    )
    driver = build(probe / "matrix", root, patch=patches)
    ordinary = work / "ordinary"
    clients = workers.stage(
        driver, [ordinary, ordinary], root, SETTINGS, library=ADAPTER.library
    )
    binaries = matrix.binaries(matrix.build_output(ordinary / "matrix"))
    manifest = {
        **worker_inputs(probe, binaries),
        "binaries": matrix.binaries(clients["baseline"]),
    }
    if matrix.binaries(clients["candidate"]) != manifest["binaries"]:
        raise ValueError("Different scheduler binaries")
    folder = root / "results"
    folder.mkdir()
    workers.capture_launches(
        root,
        clients,
        manifest,
        folder,
        {},
        reduction.layouts(ADAPTER),
        environments={role: environment(value) for role, value in SETTINGS.items()},
    )
    dump(folder / "summary.json", scheduler(probe, folder, binaries))


# A follow-up to the short pooled p99 comparisons. Hold each worker warm
# through 32 measured batches and cross the adapter and runtime independently.
WARM = {
    "old": ("baseline", "0"),
    "new": ("candidate", "0"),
    "oldInline": ("baseline", "1"),
    "newInline": ("candidate", "1"),
}
LAUNCHES = (*TRIALS, "fourth")
ROUNDS = 32


def warm_layout(index, design=WARM):
    """Rotate startup positions and balance predecessor and batch position in blocks of four."""
    arms = (*workers.ARMS, "fourth")
    treatments = tuple(design)
    roles = {arm: treatments[(i + index) % 4] for i, arm in enumerate(arms)}
    sequence = [
        (n, arms[(n + offset) % 4])
        for n in range(-8, ROUNDS)
        for offset in (0, 1, 3, 2)
    ]
    return roles, sequence


def warm_inputs(scheduler_inputs, libraries, study=ADAPTER, design=WARM):
    """Pin the exact scheduler executable and both previously verified library builds."""
    return {
        **scheduler_inputs,
        "sdk": study.revisions,
        "environments": {k: setting for k, (_, setting) in design.items()},
        "libraries": {k: libraries[version] for k, (version, _) in design.items()},
    }


def warm_report(probe, folder, scheduler_inputs, libraries, study=ADAPTER, design=WARM):
    """Compare both factors within each shared database using all 4,096 orders per worker."""
    samples = warm_samples(probe, folder, scheduler_inputs, libraries, study, design)
    return {**samples, "ratios": warm_ratios(samples["launches"])}


def warm_samples(probe, folder, scheduler_inputs, libraries, study, design):
    """Validate the four assigned roles, then aggregate each worker independently."""
    inputs = read_json(folder / "inputs.json")
    hashes = {f"{n}.json.gz": sha(folder / f"{n}.json.gz") for n in LAUNCHES}
    if inputs != {
        **warm_inputs(scheduler_inputs, libraries, study, design),
        "trials": hashes,
    } or len(set(hashes.values())) != len(LAUNCHES):
        raise ValueError("Changed warm comparison inputs")
    runtime = read_json(probe / "admitted/summary.json")["runtime"]
    trials = read_trials(folder, LAUNCHES)
    launches = {}
    for index, name in enumerate(LAUNCHES):
        data = trials[name]
        roles, sequence = warm_layout(index, design)
        batches = workers.checked_schedule(
            data, roles, sequence, False, inputs, runtime, True, study.digest_field
        )
        if not all(gate.handoffs(row, 1)[0] for row in data["samples"]):
            raise ValueError("Missing warm handoff")
        launches[name] = {}
        for arm, key in roles.items():
            if data["ready"][arm]["inline"] != design[key][1]:
                raise ValueError("Changed warm worker setting")
            rows = batches[arm]
            launches[name][key] = {
                **workers.aggregate(rows),
                "batchP50Us": median(row["p50Us"] for row in rows),
                "batchP99Us": median(row["p99Us"] for row in rows),
            }
    return {
        "orders": len(LAUNCHES) * ROUNDS * len(design) * matrix.COUNT,
        "launches": launches,
    }


def warm_ratios(launches):
    """Give each independent launch equal weight across one or more waves."""
    effects = {}
    for left, right in (
        ("new", "old"),
        ("newInline", "oldInline"),
        ("newInline", "new"),
        ("oldInline", "old"),
        ("newInline", "old"),
    ):
        effects[f"{left}Over{right[0].upper() + right[1:]}"] = {
            metric: median(
                row[left][metric] / row[right][metric] for row in launches.values()
            )
            for metric in next(iter(launches.values()))[left]
        }
    return effects


def collect_warm(probe, work):
    """Reuse the scheduler driver and swap just the baseline adapter for the old treatments."""
    root = work / "warm"
    root.mkdir()
    scheduler_inputs = read_json(work / "scheduler/results/inputs.json")
    libraries = read_json(work / "paired/results/inputs.json")["libraries"]
    clients = {}
    for version in ADAPTER.revisions:
        target = root / version
        shutil.copytree(work / "scheduler/baseline", target)
        shutil.copy2(
            work / "paired" / version / ADAPTER.library, target / ADAPTER.library
        )
        driver = target / "matrix.dll"
        clients[version] = driver
        if matrix.binaries(driver) != {
            **scheduler_inputs["binaries"],
            ADAPTER.library: libraries[version],
        }:
            raise ValueError("Changed warm driver dependencies")
    capture_warm(probe, root, clients, scheduler_inputs, libraries)


def capture_warm(
    probe, root, clients, scheduler_inputs, libraries, study=ADAPTER, design=WARM
):
    """Cross both pinned libraries with each scheduler, rotating all four worker roles."""
    folder = capture_workers(root, clients, scheduler_inputs, libraries, study, design)
    dump(
        folder / "summary.json",
        warm_report(probe, folder, scheduler_inputs, libraries, study, design),
    )


def capture_workers(root, clients, scheduler_inputs, libraries, study, design):
    """Rotate four persistent processes through the common balanced schedule."""
    folder = root / "results"
    folder.mkdir(exist_ok=True)
    manifest = warm_inputs(scheduler_inputs, libraries, study, design)
    programs = {k: clients[v] for k, (v, _) in design.items()}
    settings = {k: environment(value) for k, (_, value) in design.items()}
    hashes = {}
    for index, name in enumerate(LAUNCHES):
        print("Warm crossover", name, flush=True)
        data = workers.run_schedule(
            root / name, programs, *warm_layout(index, design), False, settings
        )
        workers.record_launch(folder, name, data, hashes, manifest)
    return folder


def inline_runs():
    """Repeat both ordinary outcome schedules with the same option in both clients."""
    for run in gate.RUNS:
        if not run.trace and run.groups == 1:
            yield "inline-" + run.name, run


def collect_inline(probe, work, revision=ADAPTER.candidate):
    """Re-run the unmodified outcome executable with the process-wide switch enabled."""
    client = matrix.build_output(work / "ordinary/matrix")
    for name, run in inline_runs():
        root = work / name
        root.mkdir()
        folder = matrix.capture_trials(
            probe / "matrix",
            client,
            root,
            revision,
            gate.patches(probe, run),
            TRIALS,
            str(run.groups),
            str(run.reverse),
            env=environment("1"),
        )
        dump(
            folder / "summary.json",
            gate.summarize(probe, folder, run, revision=revision),
        )


def collect(probe, sdk, work):
    """Collect diagnostics, independent native runs and the two controlled comparisons."""
    work.mkdir()
    collect_profiles(probe, sdk, work)
    baseline = work / "baseline"
    baseline.mkdir()
    export_sdk(sdk, ADAPTER.baseline, baseline / "sdk")
    build(probe / "matrix", baseline, patch=gate.patches(probe, gate.RUNS[0]))
    gate.collect_timing(probe, sdk, work, ADAPTER.candidate)
    reduction.collect_pairs(
        probe, sdk, work / "paired", [baseline, work / "ordinary"], study=ADAPTER
    )
    collect_scheduler(probe, sdk, work)
    collect_inline(probe, work)
    collect_warm(probe, work)


def replay(probe):
    """Recompute each report with provider, scheduling and baseline identity checks."""
    root = probe / "completion"
    control = probe / "dispatch/handoff"
    reports = reduction.replay_comparison(probe, root, ADAPTER, control)
    stock = read_json(control / "inputs.json")["binaries"][dispatch.PROVIDER]
    for name in (*reports, "force-conflict"):
        manifest = read_json(root / name / "inputs.json")
        if manifest["binaries"][dispatch.PROVIDER] != stock or manifest.get(
            "environment"
        ):
            raise ValueError("Unexpected timing configuration")
    reports["scheduler"] = scheduler(
        probe, root / "scheduler", read_json(root / "handoff/inputs.json")["binaries"]
    )
    for name, run in inline_runs():
        manifest = read_json(root / name / "inputs.json")
        if manifest["binaries"] != read_json(root / run.name / "inputs.json")[
            "binaries"
        ] or manifest.get("environment") != list(environment("1")):
            raise ValueError("Incorrect inline outcome build or setting")
        reports[name] = gate.summarize(
            probe, root / name, run, revision=ADAPTER.candidate
        )
    reports["warm"] = warm_report(
        probe,
        root / "warm",
        read_json(root / "scheduler/inputs.json"),
        read_json(root / "paired/inputs.json")["libraries"],
    )
    drivers = {}
    for name, (spec, setting) in PROFILES.items():
        reports[name] = profile(probe, root / name, spec, setting)
        binaries = read_json(root / name / "inputs.json")["binaries"]
        if (
            drivers.setdefault(spec, binaries) != binaries
            or reports[name]["providerDigest"] != reports["receive"]["providerDigest"]
        ):
            raise ValueError("Changed instrumented binaries")
    reduction.verify_reports(root, reports)
    return reports


def main():
    """Replay saved evidence by default or collect both SDKs in a new scratch directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path)
    parser.add_argument("--sdk", type=Path)
    parser.add_argument("--work", type=Path)
    args = parser.parse_args()
    probe = args.probe.resolve()
    if args.sdk is None and args.work is None:
        reports = replay(probe)
        print(
            f"Verified {sum(run['orders'] for run in reports.values()):,} completion study orders"
        )
    elif args.sdk and args.work and not args.work.resolve().is_relative_to(probe):
        collect(probe, args.sdk.resolve(), args.work.resolve())
    else:
        parser.error(
            "Use --sdk and a fresh --work directory outside the probe together"
        )


if __name__ == "__main__":
    main()
