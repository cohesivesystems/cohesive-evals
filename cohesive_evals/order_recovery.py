"""Replay isolated shipping workers with transient, ambiguous and interrupted payments."""

import argparse
from pathlib import Path
from statistics import median

from cohesive_evals import order_isolation
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details import matrix
from cohesive_evals.paired import TRIALS, compare

SDK = "302686a1d02d9340771fb7d694a9b245c11fa076"
PROFILES = ("precise", "approximate", "workstation")
COUNT = 4
ROUNDS = 3
ARMS = ("postgres", "memory")
SCENARIOS = ("clean", "retry", "lost")
STORE_CALLS = ("initialize", "load", "acquire", "commit", "input", "renew")

# The provider records both attempts and effects. A duplicate POST with an
# unchanged key is observable even if deduplication protects the balance.
PAYMENTS = {
    "clean": ["authorize", "applied-authorize"],
    "retry": ["authorize", "absent-authorize", "authorize", "applied-authorize"],
    "lost": ["authorize", "applied-authorize", "found-authorize"],
    "restart": ["authorize", "applied-authorize", "found-authorize"],
}


def checked_order(row, order, scenario, history, replay, *, allocations=True):
    """Reject an unexpected effect, attempt history or unaccounted store interval."""
    expected = [
        "reserve",
        "applied-reserve",
        *PAYMENTS[scenario],
        "book",
        "applied-book",
    ]
    if row["order"] != order or history.get(order) != expected:
        raise ValueError(f"Wrong service history for {order}")
    if (
        row["replay"] is not replay
        or row["activations"] != 4
        or row["replies"] != 3
        or row["resumes"] != int(scenario in ("restart", "retry"))
        or row["attempts"] != (2 if scenario == "retry" else 1)
        or row["reconciliations"] != int(scenario != "clean")
    ):
        raise ValueError(f"Incorrect durable outcome for {order}")
    calls = row["calls"]
    if (
        not {"initialize", "load", "acquire", "commit"}
        <= {c["kind"] for c in calls}
        <= set(STORE_CALLS)
    ):
        raise ValueError("Missing or unknown durable store call")
    if any(type(c["elapsed"]) is not int or c["elapsed"] < 0 for c in (row, *calls)):
        raise ValueError("Invalid store duration")
    elapsed = sum(c["elapsed"] for c in calls)
    if (
        type(row["http"]) is not int
        or row["http"] <= 0
        or row["elapsed"] < elapsed + row["http"]
    ):
        raise ValueError("Overlapping intervals")
    metrics = {
        "elapsedMs": row["elapsed"] / 1e6,
        "httpMs": row["http"] / 1e6,
        "storeMs": elapsed / 1e6,
        "outsideStoreAndHttpMs": (row["elapsed"] - elapsed - row["http"]) / 1e6,
        "calls": len(calls),
    }
    if allocations:
        if invalid_counter(row):
            raise ValueError("Invalid duration or allocation")
        metrics.update(
            bytes=row["allocated"], storeBytes=sum(c["allocated"] for c in calls)
        )
    for kind in STORE_CALLS:
        group = [c for c in calls if c["kind"] == kind]
        metrics[kind + "Calls"] = len(group)
        metrics[kind + "Ms"] = sum(c["elapsed"] for c in group) / 1e6
        if allocations:
            metrics[kind + "Bytes"] = sum(c["allocated"] for c in group)
    return metrics


def invalid_counter(row):
    """Flag backwards or flat whole-order counters and inconsistent store totals."""
    calls = row["calls"]
    return (
        any(
            type(c["allocated"]) is not int or c["allocated"] < 0 for c in (row, *calls)
        )
        or not 0 < sum(c["allocated"] for c in calls) <= row["allocated"]
    )


def batches(data, index, *, allocations=True):
    """Require a qualifying host before using an order in performance results."""
    order_isolation.verified(data["resources"], quiet=True)
    return check_orders(data, index, allocations=allocations)


def check_orders(data, index, *, allocations):
    """Validate order evidence independently of host eligibility, including restart and warmups."""
    if (
        data["trial"] != index
        or data["count"] != COUNT
        or data["delayMs"] != 10
        or data["frequency"] != 1_000_000_000
        or data["strategies"] != list(ARMS)
    ):
        raise ValueError("Unexpected shipping trial settings")
    history = data["history"]
    checked_order(
        data["restart"], "restart", "restart", history, True, allocations=allocations
    )
    orders = {"restart"}
    rows = iter(data["batches"])
    result = {case: {arm: [] for arm in ARMS} for case in SCENARIOS}
    for r in range(-1, ROUNDS):
        for step in range(len(SCENARIOS)):
            case = SCENARIOS[(index + r + step) % len(SCENARIOS)]
            arms = ARMS if (index + r + step) % 2 == 0 else ARMS[::-1]
            for arm in arms:
                batch = next(rows, None)
                if not batch or (batch["scenario"], batch["arm"], batch["round"]) != (
                    case,
                    arm,
                    r,
                ):
                    raise ValueError("Missing or switched recovery batch")
                samples = []
                for i, row in zip(
                    range(3 if r == -1 else COUNT), batch["rows"], strict=True
                ):
                    order = f"{case}-{arm}-{r}-{i}"
                    orders.add(order)
                    samples.append(
                        checked_order(
                            row, order, case, history, r == -1, allocations=allocations
                        )
                    )
                if r >= 0:
                    result[case][arm].append(samples)
    if (
        next(rows, None) is not None
        or orders != history.keys()
        or data["effects"] != len(orders) * 3
    ):
        raise ValueError("Extra deliveries or missing effects")
    return result


def patches_for(probe, profile):
    """Keep the original server build and identify the single change in each repeat."""
    if profile not in PROFILES:
        raise ValueError("Unknown recovery profile")
    return () if profile == "precise" else (probe / f"{profile}.patch",)


# A descriptive threshold for investigation. It never filters an order or fails a budget.
STALL_NS = 50_000_000


def excluded_trials(folder, reference):
    """Validate serial recovery outcomes even when the host was too busy for timing."""
    for name, index, trial in excluded_inputs(folder, reference):
        check_orders(trial, index, allocations=False)
        yield name, trial


def excluded_inputs(folder, reference):
    """Check excluded digests, binary identity and host failure before workload replay."""
    index = folder / "excluded.json"
    if not index.exists():
        return
    excluded = read_json(index)
    manifest = read_json(folder / "inputs.json")
    accepted = set(manifest["trials"].values())
    for name, record in excluded.items():
        trial_name, _, attempt = name.partition("-")
        if (
            trial_name not in TRIALS
            or f"{trial_name}.json.gz" not in manifest["trials"]
            or not attempt.isdecimal()
        ):
            raise ValueError("Unexpected attempt name")
        raw = folder / "excluded" / f"{name}.json.gz"
        if sha(raw) != record["sha256"] or record["sha256"] in accepted:
            raise ValueError("Changed or reused excluded trial")
        trial = matrix.read_trials(raw.parent, (name,))[name]
        if trial["resources"] != record["resources"] or any(
            trial[k] != reference[k] for k in ("postgresImage", "client", "runtimes")
        ):
            raise ValueError("Mismatched excluded host or binary")
        order_isolation.verified(trial["resources"])
        try:
            order_isolation.check_host(trial["resources"])
        except ValueError as error:
            if str(error) != "Competing physical host activity":
                raise
        else:
            raise ValueError("Qualifying trial in excluded archive")
        yield name, TRIALS.index(trial_name), trial


def store_intervals(data):
    """Summarize individual calls and retain every slow event, excluding warmup and restart."""
    groups = {arm: {} for arm in ARMS}
    slow = []
    for batch in data["batches"]:
        if batch["round"] < 0:
            continue
        by_kind = groups[batch["arm"]]
        for row in batch["rows"]:
            for index, call in enumerate(row["calls"]):
                kind = call["kind"]
                elapsed = call["elapsed"]
                by_kind.setdefault(kind, []).append(elapsed)
                if elapsed >= STALL_NS:
                    slow.append(
                        {
                            "order": row["order"],
                            "index": index,
                            "kind": kind,
                            "elapsedNs": elapsed,
                        }
                    )
    return {
        "thresholdNs": STALL_NS,
        "slow": slow,
        "calls": {
            arm: {
                kind: {
                    "count": len(times),
                    "medianNs": median(times),
                    "p99Ns": matrix.percentile(times),
                    "maxNs": max(times),
                }
                for kind, times in groups[arm].items()
            }
            for arm in ARMS
        },
    }


def summarize(
    probe, folder, profile, *, sdk=SDK, paired_timings=False, call_timings=False
):
    """Verify inputs and time all orders. Only the workstation control reports allocations."""
    manifest = read_json(folder / "inputs.json")
    if manifest["sdk"] != sdk or "environment" in manifest:
        raise ValueError("Unexpected worker revision or runtime override")
    trials = matrix.iter_verified_trials(
        folder, probe / "matrix", patches_for(probe, profile), TRIALS
    )
    allocations = profile == "workstation"
    metrics = ("elapsedMs", "bytes") if allocations else ("elapsedMs",)
    windows = {}
    intervals = {}
    if (paired_timings or call_timings) and (
        profile != "precise" or "serverArgs" in manifest
    ):
        raise ValueError("Store timings require the unmodified server and worker")
    if paired_timings:
        metrics = (*metrics, "loadMs", "commitMs", "renewMs")
    checked = []
    failures = {}
    for i, (name, data) in enumerate(trials):
        checked.append(batches(data, i, allocations=allocations))
        if call_timings:
            intervals[name] = store_intervals(data)
        if paired_timings:
            windows[name] = {
                "start": data["resources"]["before"]["timeNs"],
                "stop": data["resources"]["after"]["timeNs"],
            }
        rows = [data["restart"], *(r for b in data["batches"] for r in b["rows"])]
        failures[name] = [r["order"] for r in rows if invalid_counter(r)]
    report = {
        "sdk": sdk,
        "profile": profile,
        "counterFailures": failures,
        "restarts": len(checked),
        "cases": {},
    }
    if call_timings:
        report["intervals"] = intervals
        if paired_timings:
            # Each accepted rotation has the same image, client and runtime.
            report["excludedDiagnostics"] = {
                name: store_intervals(trial)
                for name, trial in excluded_trials(folder, data)
            }
    if paired_timings:
        report["windows"] = windows
    for scenario in SCENARIOS:
        cases = {}
        for arm in ARMS:
            groups = [g for trial in checked for g in trial[scenario][arm]]
            samples = [s for g in groups for s in g]
            cases[arm] = {
                "orders": len(samples),
                "medians": {k: median(s[k] for s in samples) for k in samples[0]},
                "batches": {
                    key: [median(s[key] for s in group) for group in groups]
                    for key in metrics
                },
            }
        cases["postgresVsMemory"] = {
            metric: compare(
                cases["postgres"]["batches"][metric], cases["memory"]["batches"][metric]
            )
            for metric in metrics
        }
        report["cases"][scenario] = cases
    return report


def replay(probe, profile):
    """Recompute the pinned archive, failing if any reported comparison changed."""
    folder = probe / profile
    result = summarize(probe, folder, profile)
    if result != read_json(folder / "summary.json"):
        raise ValueError("Stale recovery report")
    return result


def prepare_worker(probe, sdk, work, revision, patches, sdk_patch=None):
    """Build an isolated worker from a pinned export, applying only declared overlays."""
    work.mkdir(parents=True)
    matrix.export_sdk(sdk.resolve(), revision, work / "sdk")
    if sdk_patch:
        matrix.run("git", "apply", sdk_patch, cwd=work / "sdk")
    source = probe / "matrix"
    return matrix.build(source, work, patch=patches)


def collect(
    probe,
    sdk,
    work,
    revision,
    patches,
    *,
    names=TRIALS,
    sdk_patch=None,
    server_args=(),
    count=COUNT,
):
    """Export a clean SDK and run the isolated shipping matrix, pinning any instrumentation."""
    source = probe / "matrix"
    client = prepare_worker(probe, sdk, work, revision, patches, sdk_patch)
    folder = matrix.capture_trials(
        source,
        client,
        work,
        revision,
        patches + ((sdk_patch,) if sdk_patch else ()),
        names,
        str(count),
        isolation=order_isolation.QuietHost,
        server_args=server_args,
    )
    if server_args:
        manifest = read_json(folder / "inputs.json")
        dump(folder / "inputs.json", {**manifest, "serverArgs": list(server_args)})
    return folder


def main():
    """Replay offline, or collect with a pinned SDK export into a fresh scratch directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path)
    parser.add_argument("--sdk", type=Path)
    parser.add_argument("--work", type=Path)
    parser.add_argument("--profile", choices=PROFILES, default="precise")
    args = parser.parse_args()
    probe = args.probe.resolve()
    if args.sdk is None and args.work is None:
        report = replay(probe, args.profile)
    elif args.sdk and args.work and not args.work.resolve().is_relative_to(probe):
        work = args.work.resolve()
        folder = collect(probe, args.sdk, work, SDK, patches_for(probe, args.profile))
        report = summarize(probe, folder, args.profile)
        dump(folder / "summary.json", report)
    else:
        parser.error(
            "Collection needs --sdk and a new --work directory outside the probe"
        )
    orders = sum(
        case[arm]["orders"] for case in report["cases"].values() for arm in ARMS
    )
    print(f"Verified {orders} timed orders and {report['restarts']} worker restarts")


if __name__ == "__main__":
    main()
