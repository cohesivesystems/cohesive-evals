"""Isolate shared-stock contention with a duplicated SDK and balanced hot workers."""

import argparse
import gzip
import json
import math
import re
import select
import shutil
import subprocess
from contextlib import ExitStack, contextmanager
from itertools import permutations
from pathlib import Path
from statistics import median

from cohesive_evals import order_placement as placement
from cohesive_evals.errors import AdapterError
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details import basket_variability as crossover
from cohesive_evals.order_details import matrix
from cohesive_evals.order_details.build import export_sdk
from cohesive_evals.order_details.load import (
    build,
    build_output,
    percentile,
    read_trials,
)
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture

REVISIONS = ("storage", "blocks")
ARMS = ("primary", "clone", "other")
LIBRARY = "Cohesive.Processes.dll"
ORDERS = tuple(permutations(ARMS))
WARMUPS = 2


def launches():
    """Exchange duplicated builds and instrumentation across two collection waves."""
    # First wave ended with two profiled pairs. Apply the opposite treatment to
    # every schedule on replication so each permutation starts both ways.
    for repeat in (False, True):
        order = REVISIONS[::-1] if repeat else REVISIONS
        for name, index, duplicate in crossover.launches(order):
            label = "repeat-" + name if repeat else name
            yield label, index, duplicate, (index >= 4) != repeat


def layout(duplicate, revisions=REVISIONS):
    """Keep the duplicate pair in place and exchange binaries across launches."""
    other = next(key for key in revisions if key != duplicate)
    return {"primary": duplicate, "clone": duplicate, "other": other}


def schedule(index):
    """Warm each process and rotate all six execution orders once per launch."""
    for number in range(-WARMUPS, len(ORDERS)):
        for arm in ORDERS[(number + index) % len(ORDERS)]:
            yield number, arm


def inputs(probe, builds):
    """Pin the measured libraries to verified native builds and the worker source."""
    return {
        "sources": matrix.sources(probe / "matrix", (probe / "contention.patch",)),
        "sdk": {key: item["sdk"] for key, item in builds.items()},
        "libraries": {key: item["binaries"][LIBRARY] for key, item in builds.items()},
        "linux": matrix.IMAGE,
        "postgres": matrix.POSTGRES,
    }


def stage(client, originals, work, revisions=REVISIONS, *, library=LIBRARY):
    """Use a common driver and control dependency set, changing just the measured library."""
    clients = {}
    for key, original in zip(revisions, originals, strict=True):
        actual = build_output(original / "matrix")
        target = work / key
        shutil.copytree(build_output(originals[0] / "matrix").parent, target)
        shutil.copy2(client, target / client.name)
        shutil.copy2(actual.parent / library, target / library)
        clients[key] = target / client.name
    return clients


@contextmanager
def worker(linux, folder, host, arm, profile, env=()):
    """Own a bounded interactive worker. Closing stdin stops the warm loop."""
    command = [
        "docker",
        "exec",
        "-i",
        *(arg for setting in env for arg in ("-e", setting)),
        linux.name,
        "dotnet",
        f"{folder}/matrix.dll",
        host,
        arm,
        str(matrix.COUNT),
        str(profile),
    ]
    with subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as proc:
        try:
            yield proc
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def response(proc):
    """Read one ready message or checked batch, separating failed assertions from setup."""
    if not select.select([proc.stdout], [], [], 60)[0]:
        raise AdapterError("infrastructure", "Contention worker timeout")
    line = proc.stdout.readline()
    if not line:
        raise AdapterError("infrastructure", "Contention worker stopped")
    data = json.loads(line)
    if "failure" in data:
        raise matrix.WrongResult(data["failure"])
    return data


def launch(work, clients, index, duplicate, profile, *, environments=None):
    """Use one fresh shared database per layout and isolate statement instrumentation."""
    return run_schedule(
        work,
        clients,
        layout(duplicate, clients),
        schedule(index),
        profile,
        environments,
    )


def run_schedule(work, clients, roles, sequence, profile, environments):
    """Run a fixed permutation of warm clients on a fresh shared database."""
    options = ("-c", "shared_preload_libraries=pg_stat_statements") if profile else ()
    with (
        matrix.runner("direct", []) as linux,
        verification_run(
            work, "order-contention", matrix.WrongResult, server_args=options
        ) as db,
        ExitStack() as stack,
    ):
        capture("docker", "network", "connect", linux.name, db.container)
        host = matrix.address(db.container, linux.name)
        folders = {key: linux.install(dll, key) for key, dll in clients.items()}
        workers = {}
        ready = {}
        for arm, key in roles.items():
            env = environments[key] if environments else ()
            proc = stack.enter_context(
                worker(linux, folders[key], host, arm, profile, env)
            )
            ready[arm] = response(proc)
            workers[arm] = proc
        rows = []
        for number, arm in sequence:
            proc = workers[arm]
            proc.stdin.write(f"{number}\n")
            proc.stdin.flush()
            rows.append(response(proc))
        return {"ready": ready, "samples": rows, "postgres": db.image_id}


def collect(probe, work, sdk):
    """Archive all launch pairs with raw warmups and the loaded SDK identities."""
    # A clean rebuild can have different assembly hashes because the export
    # directory participates in the build. Never substitute those hashes in replay.
    work.mkdir()
    builds = {}
    originals = []
    for key in REVISIONS:
        revision = read_json(probe / key / "inputs.json")["sdk"]
        root = work / ("build-" + key)
        root.mkdir()
        export_sdk(sdk, revision, root / "sdk")
        original = build(probe / "matrix", root)
        builds[key] = {"sdk": revision, "binaries": matrix.binaries(original)}
        originals.append(root)
    driver = work / "driver"
    driver.mkdir()
    export_sdk(sdk, builds[REVISIONS[0]]["sdk"], driver / "sdk")
    client = build(probe / "matrix", driver, patch=probe / "contention.patch")
    clients = stage(client, originals, work)
    manifest = inputs(probe, builds)
    manifest["binaries"] = matrix.binaries(clients[REVISIONS[0]])
    for key, worker_path in clients.items():
        expected = {**manifest["binaries"], LIBRARY: manifest["libraries"][key]}
        if matrix.binaries(worker_path) != expected:
            raise ValueError("Unexpected crossover dependencies")
    result = work / "results"
    result.mkdir()
    capture_launches(work, clients, manifest, result, {}, launches())
    return summarize(result, probe, builds)


def capture_launches(
    work, clients, manifest, result, hashes, specs, *, environments=None
):
    """Checkpoint each complete launch so subsequent waves retain the first trials."""
    for name, index, duplicate, profile in specs:
        print("Contention", name, flush=True)
        data = launch(
            work / name, clients, index, duplicate, profile, environments=environments
        )
        record_launch(result, name, data, hashes, manifest)
    return result


def record_launch(result, name, data, hashes, manifest):
    """Archive one checked worker launch and checkpoint the updated trial hashes."""
    target = result / f"{name}.json.gz"
    target.write_bytes(
        gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0)
    )
    hashes[target.name] = sha(target)
    dump(result / "inputs.json", {**manifest, "trials": hashes})


def checked_batches(
    data,
    index,
    duplicate,
    profile,
    manifest,
    runtime,
    *,
    revisions=REVISIONS,
    coordinated=False,
    digest_field="processes",
):
    """Verify actual loaded DLLs, commands and locks, retaining paired measured rows."""
    return checked_schedule(
        data,
        layout(duplicate, revisions),
        schedule(index),
        profile,
        manifest,
        runtime,
        coordinated,
        digest_field,
    )


def checked_schedule(
    data, roles, sequence, profile, manifest, runtime, coordinated, digest_field
):
    """Verify the assigned libraries, runtime, worker order and every batch outcome."""
    if data["postgres"] != runtime["postgres"] or set(data["ready"]) != set(roles):
        raise ValueError("Unexpected contention runtime")
    for arm, key in roles.items():
        ready = data["ready"][arm]
        if (
            ready["arm"] != arm
            or ready["profile"] is not profile
            or ready["count"] != matrix.COUNT
            or ready["frequency"] != 1_000_000_000
            or ready[digest_field] != manifest["libraries"][key]
            or not any(
                line.startswith(f"Microsoft.NETCore.App {ready['runtime']} ")
                for line in runtime["dotnet"]
            )
        ):
            raise ValueError("Changed contention worker")
    batches = {arm: [] for arm in roles}
    for row, (number, arm) in zip(data["samples"], sequence, strict=True):
        if (
            row["round"] != number
            or row["arm"] != arm
            or row["clients"] != 8
            or row["skus"] != 1
            or bool(row["statements"]) != profile
        ):
            raise ValueError("Changed contention schedule")
        metrics = placement.batch_metrics(row, 8, 1, 1_000_000_000)
        attempts = matrix.COUNT + metrics["retries"]
        if coordinated:
            if metrics["retries"] or row["handoff"] is not True:
                raise ValueError("Unexpected retry or missing handoff")
        elif not metrics["retries"]:
            raise ValueError("Expected stale retries")
        metrics["attempts"] = attempts
        metrics["elapsed"] = row["elapsed"]
        metrics["ticks"] = row["ticks"]
        if profile:
            counts = placement.lock_counts(row["statements"])
            if counts != {"stock": attempts, "orders": attempts} or any(
                not math.isfinite(item["ms"]) or item["ms"] <= 0
                for item in row["statements"]
            ):
                raise ValueError("Inconsistent stock locking statistics")
            # Only the inventory SELECT returns rows in this fixture.
            stock = next(item for item in row["statements"] if item["rows"])
            metrics["stockMs"] = stock["ms"]
        if number >= 0:
            batches[arm].append(metrics)
    return batches


def aggregate(rows):
    """Pool one worker's orders and account for stale attempts in its elapsed time."""
    requests = len(rows) * matrix.COUNT
    elapsed = sum(row["elapsed"] for row in rows)
    attempts = sum(row["attempts"] for row in rows)
    ticks = [tick for row in rows for tick in row["ticks"]]
    result = {
        "pooledP99Ms": percentile(ticks) / 1e6,
        "ordersPerSecond": requests * 1e9 / elapsed,
        "attemptsPerOrder": attempts / requests,
        "attemptsPerSecond": attempts * 1e9 / elapsed,
        "tailAttempts": median(1 + row["p99Retries"] for row in rows),
        "tailMsPerAttempt": median(
            row["p99Us"] / (1 + row["p99Retries"]) / 1000 for row in rows
        ),
        "bytesPerOrder": sum(row["bytes"] for row in rows) / len(rows),
    }
    if "stockMs" in rows[0]:
        stock = sum(row["stockMs"] for row in rows)
        result["stockMsPerAttempt"] = stock / attempts
        result["stockFractionOfRequestTime"] = stock * 1e6 / sum(ticks)
    return result


def compare_launch(
    batches,
    duplicate,
    *,
    baseline=REVISIONS[0],
    batch_metrics=("p99Us", "ordersPerSecond"),
):
    """Compare the singleton to both duplicate workers, always in candidate/control order."""

    def compare(values):
        """Use the established geometric duplicate contrast for one metric."""
        return crossover.contrast(values, duplicate, float, baseline, arms=ARMS)

    metrics = {arm: aggregate(rows) for arm, rows in batches.items()}
    effects = {}
    for key in metrics["primary"]:
        ratio, spread = compare({arm: row[key] for arm, row in metrics.items()})
        effects[key] = {"ratio": ratio, "spread": spread}
    # Retain the original per-batch estimators independently from pooled latency.
    for key in batch_metrics:
        pairs = [
            compare({arm: rows[i][key] for arm, rows in batches.items()})
            for i in range(len(ORDERS))
        ]
        effects["batch" + key[0].upper() + key[1:]] = {
            "ratio": median(ratio for ratio, _ in pairs),
            "spread": median(spread for _, spread in pairs),
        }
    return {"workers": metrics, "effects": effects}


def paired(launches):
    """Cancel placement by combining reversed launches before taking the median."""
    results = {}
    for metric in launches[0][0]["effects"]:
        ratios = []
        spreads = []
        for left, right in launches:
            a, b = left["effects"][metric], right["effects"][metric]
            ratios.append(math.sqrt(a["ratio"] * b["ratio"]))
            spreads.extend((a["spread"], b["spread"]))
        results[metric] = {
            "candidateOverControl": median(ratios),
            "duplicateSpread": median(spreads),
            "byPair": ratios,
        }
    return results


def summarize(folder, probe, builds=None):
    """Check source and binary provenance and keep profiled pairs out of primary timing."""
    manifest = read_json(folder / "inputs.json")
    if builds is None:
        builds = {key: read_json(probe / key / "inputs.json") for key in REVISIONS}
    expected = inputs(probe, builds)
    specs = list(launches())
    hashes = {
        f"{name}.json.gz": sha(folder / f"{name}.json.gz") for name, _, _, _ in specs
    }
    base = builds[REVISIONS[0]]["binaries"]
    binary = manifest["binaries"]
    if (
        manifest != {**expected, "trials": hashes, "binaries": binary}
        or len(set(hashes.values())) != len(specs)
        or len(set(expected["libraries"].values())) != 2
        or binary != {**base, "matrix.dll": binary["matrix.dll"]}
        or not re.fullmatch("[0-9a-f]{64}", binary["matrix.dll"])
        or binary["matrix.dll"] == base["matrix.dll"]
    ):
        raise ValueError("Changed crossover inputs")
    trials = read_trials(folder, [name for name, _, _, _ in specs])
    runtime = read_json(probe / REVISIONS[0] / "summary.json")["runtime"]
    groups = {"native": {}, "profile": {}}
    records = {}
    workers = {mode: {key: [] for key in REVISIONS} for mode in groups}
    for name, index, duplicate, profile in specs:
        batches = checked_batches(
            trials[name], index, duplicate, profile, manifest, runtime
        )
        records[name] = compare_launch(batches, duplicate)
        mode = "profile" if profile else "native"
        groups[mode].setdefault(index, []).append(records[name])
        for arm, key in layout(duplicate).items():
            workers[mode][key].append(records[name]["workers"][arm])
    return {
        "orders": len(specs) * len(ORDERS) * len(ARMS) * matrix.COUNT,
        "launches": records,
        # Descriptive levels retain each worker once. Only paired effects below
        # balance the duplicate and singleton within a common database.
        "workerMedians": {
            mode: {
                key: {metric: median(row[metric] for row in rows) for metric in rows[0]}
                for key, rows in builds_by_mode.items()
            }
            for mode, builds_by_mode in workers.items()
        },
        **{
            key: paired([pairs[i] for i in sorted(pairs)])
            for key, pairs in groups.items()
        },
    }


def replay(probe):
    """Recompute all crossover results and reject stale or incomplete evidence."""
    folder = probe / "contention"
    report = summarize(folder, probe)
    if report != read_json(folder / "summary.json"):
        raise ValueError("Stale contention summary")
    return report


def main():
    """Replay published data by default or rebuild both SDKs in a fresh directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path)
    parser.add_argument("--sdk", type=Path)
    parser.add_argument("--work", type=Path)
    args = parser.parse_args()
    probe = args.probe.resolve()
    if args.work is None and args.sdk is None:
        report = replay(probe)
    elif args.work and args.sdk and not args.work.resolve().is_relative_to(probe):
        report = collect(probe, args.work.resolve(), args.sdk.resolve())
        dump(args.work / "results/summary.json", report)
    else:
        parser.error(
            "Use --sdk and a fresh --work directory outside the probe together"
        )
    print(f"Verified {report['orders']:,} shared-SKU crossover orders")


if __name__ == "__main__":
    main()
