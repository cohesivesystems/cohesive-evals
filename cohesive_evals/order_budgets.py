"""Enforce order placement budgets on verified, evidence-matched native reports."""

from math import isfinite

from cohesive_evals.order_details import matrix
from cohesive_evals.order_placement import SCENARIOS
from cohesive_evals.paired import TRIALS

# Fixed limits for the pinned fixture. An EF slowdown must not hide extra SDK bytes.
BYTES_PER_ORDER = {"ordinary": 28_000, "expanded": 29_000}
MAX_ALLOCATION_RATIO = 0.40
MAX_CPU_RATIO = 1.05
MIN_THROUGHPUT_RATIO = 0.95
MAX_P99_RATIO = 1.25


def positive(value):
    """Reject empty clocks and nonfinite costs before comparing them with limits."""
    if type(value) not in (float, int) or not isfinite(value) or value <= 0:
        raise ValueError("Invalid placement measurement")
    return value


def check(reports):
    """Reject incomplete comparisons and list all breached budgets across both schedules."""
    if reports.keys() != BYTES_PER_ORDER.keys():
        raise ValueError("Expected both placement schedules")
    violations = []
    for schedule, limit in BYTES_PER_ORDER.items():
        cases = reports[schedule]["cases"]
        if cases.keys() != {name for name, _, _ in SCENARIOS}:
            raise ValueError("Incomplete placement workloads")
        for name, case in cases.items():
            label = f"{schedule}/{name}"
            allocated = positive(case["medians"]["sdk"]["bytes"])
            if allocated > limit:
                violations.append(
                    f"{label} allocated {allocated:.1f} bytes/order > {limit}"
                )
            paired = case["sdkOver"]["evidence"]
            for metric, limit_ratio in (
                ("bytes", MAX_ALLOCATION_RATIO),
                ("cpuUs", MAX_CPU_RATIO),
                ("ordersPerSecond", MIN_THROUGHPUT_RATIO),
                ("p99Us", MAX_P99_RATIO),
            ):
                sample = paired[metric]
                trials = [positive(ratio) for ratio in sample["trialRatios"]]
                if len(trials) != len(TRIALS) or sample["pairs"] != matrix.ROUNDS * len(
                    TRIALS
                ):
                    raise ValueError(f"Incomplete pairs for {label} {metric}")
                # Allocation is stable. For timings require all independent
                # process medians to breach the limit in the same direction.
                ratio = positive(sample["ratio"])
                if metric == "bytes":
                    breach = ratio > limit_ratio
                elif metric == "ordersPerSecond":
                    breach = max(trials) < limit_ratio
                else:
                    breach = min(trials) > limit_ratio
                if breach:
                    violations.append(
                        f"{label} {metric} SDK/EF {ratio:.3f}, limit {limit_ratio}, trials {trials}"
                    )
    if violations:
        raise SystemExit(
            "Placement performance budget exceeded\n" + "\n".join(violations)
        )
