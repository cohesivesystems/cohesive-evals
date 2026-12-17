"""Check two-line inventory lock schedules and PostgreSQL victim retries offline."""

from cohesive_evals import order_placement
from cohesive_evals.order_details import matrix

SCENARIOS = (("disjoint", 8, 8), ("ordered", 8, 4), ("opposed", 8, 4))
DEADLOCK = "40P01"


def preflight(check):
    """Require one victim, a winner-only snapshot and a canonical retry of the victim."""
    keys = ["sku0", "sku1"]
    victim = check["victim"]
    if (
        type(victim) is not int
        or victim not in (0, 1)
        or check["canonical"] != keys
        or sorted(check["held"]) != keys
        or check["states"] != [DEADLOCK if i == victim else None for i in range(2)]
        or check["beforeRetry"] != 1 - victim
        or check["retryLocks"] != keys
        or check["afterRetry"] != [0, 1]
        or check["insufficientRolledBack"] is not True
    ):
        raise ValueError("Incorrect lock order, rollback or deadlock recovery")


def check_batch(row, scenario, trial, round_index, frequency):
    """Reconstruct both keys per request and admit at most one victim per contending pair."""
    name, clients, pairs = scenario
    if (
        row["pairs"] != pairs
        or row["verified"] != matrix.COUNT
        or type(row["cpuNs"]) is not int
        or row["cpuNs"] <= 0
    ):
        raise ValueError("Incomplete two-line placement batch")
    metrics = order_placement.batch_metrics(row, clients, pairs, frequency)
    metrics["cpuUs"] = row["cpuNs"] / (1000 * matrix.COUNT)
    requests = zip(
        range(matrix.COUNT),
        row["first"],
        row["second"],
        row["states"],
        row["retries"],
        strict=True,
    )
    for i, first, second, state, retries in requests:
        pair = i % clients if name == "disjoint" else i % clients // 2
        keys = [f"sku{2 * pair}", f"sku{2 * pair + 1}"]
        if name == "opposed" and (i + trial + round_index) % 2:
            keys.reverse()
        if [first, second] != keys:
            raise ValueError("Wrong inventory lock sequence")
        if state is not None and (state != DEADLOCK or name != "opposed"):
            raise ValueError("Unexpected SQLSTATE or canonical deadlock")
        if retries != int(state == DEADLOCK) or (
            i % 2 and retries and row["retries"][i - 1]
        ):
            raise ValueError("Unmatched or repeated deadlock retry")
    return metrics


def checked(data, index, strategies):
    """Yield paired rounds only after checking all controls and their rotated launch order."""
    arms = tuple(strategies)
    if (
        data["trial"] != index
        or data["strategies"] != strategies
        or data["count"] != matrix.COUNT
        or data["rounds"] != matrix.ROUNDS
        or data["warmups"] != 2
        or data["frequency"] != 1_000_000_000
        or data["timeout"] != "10ms"
        or data["checks"].keys() != strategies.keys()
        or len(data["samples"]) != matrix.ROUNDS * len(SCENARIOS) * len(arms)
    ):
        raise ValueError("Unexpected multi-item trial settings")
    for check in data["checks"].values():
        preflight(check)
    samples = iter(data["samples"])
    for r in range(matrix.ROUNDS):
        for step in range(len(SCENARIOS)):
            pos = (r + index + step) % len(SCENARIOS)
            scenario = SCENARIOS[pos]
            batch = {}
            for j in range(len(arms)):
                arm = arms[(r + index + pos + j) % len(arms)]
                row = next(samples)
                if (row["round"], row["scenario"], row["arm"]) != (r, scenario[0], arm):
                    raise ValueError("Unpaired multi-item schedule")
                batch[arm] = check_batch(row, scenario, index, r, data["frequency"])
            yield scenario[0], batch
