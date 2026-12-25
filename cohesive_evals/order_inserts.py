"""Measure PostgreSQL insert execution and compare atomic creation with and without xmin."""

import argparse
import math
from pathlib import Path
from statistics import median

from cohesive_evals import order_handoff as gate
from cohesive_evals import order_placement as placement
from cohesive_evals import order_reduction as reduction
from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details import matrix
from cohesive_evals.order_details.build import export_sdk
from cohesive_evals.order_details.load import build
from cohesive_evals.paired import TRIALS

ADAPTER = reduction.Comparison(
    reduction.REVISION,
    "780eed89715141b27506ff90932d5bf34db175d0",
    "Cohesive.Adapters.Postgres.dll",
    "adapter",
    ("adapter.patch",),
)
MODES = ("scalar", "count", "drain", "csharp")
TABLES = ("Orders", "Reservations", "Outbox")
RETURNING = ' RETURNING "xmin" AS "concurrency_token"'


def schedule(index):
    """Balance positions and preceding treatments over each four-round block."""
    for offset in (0, 1, 3, 2):
        yield MODES[(index + offset) % len(MODES)]


def statements(rows, mode):
    """Require one successful insert per order in each table and check the result shape."""
    if len(rows) != len(TABLES):
        raise ValueError("Unexpected insert statement count")
    result = {}
    for table, row in zip(sorted(TABLES), rows, strict=True):
        sql = row["sql"]
        name = table.lower()
        target = name if mode == "csharp" else f'"public"."{name}"'
        if (
            not sql.startswith(f"INSERT INTO {target} ")
            or sql.endswith(RETURNING) != (mode in ("scalar", "drain"))
            or "RETURNING" in sql.removesuffix(RETURNING)
            or row["calls"] != matrix.COUNT
            or row["rows"] != matrix.COUNT
            or not math.isfinite(row["ms"])
            or row["ms"] <= 0
        ):
            raise ValueError("Unexpected insert shape or execution count")
        result["server" + table] = row["ms"] * 1000 / matrix.COUNT
    result["serverInsert"] = sum(result.values())
    return result


def intervals(span, tick, mode, adjacent):
    """Check the three measured inserts, separating dispatch from time after task return."""
    if adjacent:
        # Variant is the only nonnumeric diagnostic label.
        span = span.copy()
        if span.pop("Variant") != mode or span["Submissions"] != 3:
            raise ValueError("Wrong transaction or submission count")
    parts = reduction.components(span, tick, mode != "csharp", False)
    if sum(span[key] for key in TABLES) != parts["Insert"]:
        raise ValueError("Incomplete insert timing")
    values = {key: span[key] for key in (*TABLES, "Insert", "Attempt")}
    if adjacent:
        values["Dispatch"] = span["Dispatch"]
        values["AfterDispatch"] = span["Insert"] - span["Dispatch"]
    if min(values.values()) <= 0:
        raise ValueError("Invalid insert duration")
    return {key: value / 1000 for key, value in values.items()}


def checked_batch(row, number, mode):
    """Verify the shared-SKU workload, one admission group and successful handoff."""
    if (
        row["name"] != "contended"
        or row["arm"] != ("csharp" if mode == "csharp" else "sdk")
        or row["round"] != number
        or (row["clients"], row["skus"]) != (8, 1)
        or row["handoff"] is not True
        or not gate.handoffs(row, 1)[0]
    ):
        raise ValueError("Changed insert profile workload")
    return placement.batch_metrics(row, 8, 1, 1_000_000_000)


def observations(row, number, index, adjacent):
    """Yield one transaction group per variant, retaining every checked order."""
    mode = None if adjacent else row["mode"]
    metrics = checked_batch(row, number, mode)
    records = list(zip(row["spans"], row["ticks"], strict=True))
    if adjacent:
        # Commit revision, not request index, identifies serial transaction order.
        records.sort(key=lambda item: item[0]["Revision"])
        for start in range(0, len(records), len(MODES)):
            for pos, label in enumerate(schedule(index + number + start // len(MODES))):
                span, tick = records[start + pos]
                if span["Revision"] != start + pos:
                    raise ValueError("Missing or duplicate stock revision")
                yield label, intervals(span, tick, label, True)
    else:
        values = [intervals(span, tick, mode, False) for span, tick in records]
        result = {key: median(v[key] for v in values) for key in values[0]}
        result.update(statements(row["inserts"], mode))
        result["bytes"] = metrics["bytes"]
        yield mode, result


def rounds(data, index, adjacent):
    """Check each rotation and verify that only RETURNING changes in the SDK SQL."""
    width = 1 if adjacent else len(MODES)
    placement.check_setup(data, index, width)
    if data["groups"] != 1 or data["reversed"] is not False:
        raise ValueError("Changed admission schedule")
    for number in range(matrix.ROUNDS):
        rows = data["samples"][number * width : (number + 1) * width]
        if not adjacent:
            if [r["mode"] for r in rows] != list(schedule(number + index)):
                raise ValueError("Changed mode order")
            sql = {
                tuple(s["sql"].removesuffix(RETURNING) for s in row["inserts"])
                for row in rows
                if row["mode"] != "csharp"
            }
            if len(sql) != 1:
                raise ValueError("SDK inserts differ beyond the result clause")
        groups = {mode: [] for mode in MODES}
        for row in rows:
            for mode, metrics in observations(row, number, index, adjacent):
                groups[mode].append(metrics)
        yield {
            mode: {key: median(item[key] for item in items) for key in items[0]}
            for mode, items in groups.items()
        }


def patches(probe, adjacent):
    """Return the pinned client and SDK instrumentation layers in application order."""
    layers = ("spans", "insert", "adjacent") if adjacent else ("spans", "insert")
    driver = (
        *gate.patches(probe, gate.RUNS[0]),
        *(probe / f"{k}.patch" for k in layers),
    )
    return driver, tuple(probe / f"{k}-sdk.patch" for k in layers)


def profile(probe, folder, adjacent):
    """Compute paired differences of round medians, with server means per batch."""
    client, sdk = patches(probe, adjacent)
    trials = matrix.verified_trials(folder, probe / "matrix", (*client, *sdk), TRIALS)
    runtime = read_json(probe / "admitted/summary.json")["runtime"]
    first = trials[TRIALS[0]]
    if (
        read_json(folder / "inputs.json")["sdk"] != ADAPTER.baseline
        or first["postgresImage"] != runtime["postgres"]
        or first["runtimes"] != runtime["dotnet"]
    ):
        raise ValueError("Changed insert profile revision or runtime")
    samples = [
        row
        for i, name in enumerate(TRIALS)
        for row in rounds(trials[name], i, adjacent)
    ]
    keys = samples[0]["scalar"]
    effects = {}
    for x, y in (
        ("scalar", "csharp"),
        ("scalar", "drain"),
        ("drain", "count"),
        ("scalar", "count"),
        ("count", "csharp"),
    ):
        report = {}
        for key in keys:
            diff = [r[x][key] - r[y][key] for r in samples]
            report[key] = {"median": median(diff), "positive": sum(d > 0 for d in diff)}
        effects[f"{x}Minus{y.title()}"] = report
    return {
        "sdk": ADAPTER.baseline,
        "orders": sum(len(data["samples"]) * matrix.COUNT for data in trials.values()),
        "rounds": len(samples),
        "medians": {
            mode: {key: median(r[mode][key] for r in samples) for key in keys}
            for mode in MODES
        },
        "differences": effects,
    }


def collect(probe, sdk, work):
    """Run both diagnostics, the policy matrix and two adapter-only comparisons."""
    work.mkdir()
    baseline = work / "baseline"
    baseline.mkdir()
    export_sdk(sdk, ADAPTER.baseline, baseline / "sdk")
    build(probe / "matrix", baseline, patch=gate.patches(probe, gate.RUNS[0]))
    for name in ("profile", "adjacent"):
        root = work / name
        root.mkdir()
        adjacent = name == "adjacent"
        driver, instrumentation = patches(probe, adjacent)
        folder = matrix.collect_trials(
            probe / "matrix",
            sdk,
            root,
            ADAPTER.baseline,
            driver,
            TRIALS,
            "1",
            "False",
            sdk_patches=instrumentation,
            server_args=()
            if adjacent
            else ("-c", "shared_preload_libraries=pg_stat_statements"),
        )
        dump(folder / "summary.json", profile(probe, folder, adjacent))
    gate.collect_timing(probe, sdk, work, ADAPTER.candidate)
    reduction.collect_pairs(
        probe, sdk, work / "paired", [baseline, work / "ordinary"], study=ADAPTER
    )


def replay(probe):
    """Verify pinned native evidence and recompute every published result."""
    root = probe / "inserts"
    reports = reduction.replay_comparison(
        probe, root, ADAPTER, probe / "reducer/handoff"
    )
    for name in ("profile", "adjacent"):
        reports[name] = profile(probe, root / name, name == "adjacent")
    reduction.verify_reports(root, reports)
    return reports


def main():
    """Replay archived trials by default or collect on a fresh pinned SDK export."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path)
    parser.add_argument("--sdk", type=Path)
    parser.add_argument("--work", type=Path)
    args = parser.parse_args()
    probe = args.probe.resolve()
    if args.sdk is None and args.work is None:
        reports = replay(probe)
        print(
            f"Verified {sum(run['orders'] for run in reports.values()):,} insert study orders"
        )
    elif args.sdk and args.work and not args.work.resolve().is_relative_to(probe):
        collect(probe, args.sdk.resolve(), args.work.resolve())
    else:
        parser.error(
            "Use --sdk and a fresh --work directory outside the probe together"
        )


if __name__ == "__main__":
    main()
