"""Check two-line inventory lock schedules and PostgreSQL victim retries offline."""

from enum import Enum, auto
from statistics import median

from cohesive_evals import order_placement
from cohesive_evals.order_details import matrix

SCENARIOS = (("disjoint", 8, 8), ("ordered", 8, 4), ("opposed", 8, 4))
DEADLOCK = "40P01"


class Schedule(Enum):
    """Distinguish uninstrumented runs from the two pinned Npgsql dispatch profiles."""

    ORIGINAL = auto()
    CONTROL = auto()
    BEFORE = auto()
    AFTER = auto()

    @property
    def profiled(self):
        """Only instrument the ordered case and keep timings separate from the headline."""
        return self in (Schedule.BEFORE, Schedule.AFTER)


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


def check_batch(row, scenario, trial, round_index, frequency, *, bounded=False):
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
    errors = row["retryErrors"] if bounded else [None] * matrix.COUNT
    if len(errors) != matrix.COUNT or (not bounded and "retryErrors" in row):
        raise ValueError("Unexpected retry schedule")
    for i, first, second, state, retries in requests:
        pair = i % clients if name == "disjoint" else i % clients // 2
        keys = [f"sku{2 * pair}", f"sku{2 * pair + 1}"]
        if name == "opposed" and (i + trial + round_index) % 2:
            keys.reverse()
        if [first, second] != keys:
            raise ValueError("Wrong inventory lock sequence")
        if state is not None and (state != DEADLOCK or name != "opposed"):
            raise ValueError("Unexpected SQLSTATE or canonical deadlock")
        if errors[i] is not None and (
            not state or errors[i] not in ([DEADLOCK], [DEADLOCK, DEADLOCK])
        ):
            raise ValueError("Invalid retry SQLSTATE or retry cap")
        if retries != int(state == DEADLOCK) + len(errors[i] or []):
            raise ValueError("Unmatched deadlock retry")
        if i % 2 and retries and row["retries"][i - 1] and not bounded:
            raise ValueError("Multiple victims under single-retry schedule")
    if bounded:
        metrics["repeatVictims"] = sum(len(item or []) for item in errors)
    return metrics


PHASES = ("firstStockUs", "secondStockUs", "writesUs", "outsideUs", "requestUs")


def phases(row, commands, statements, schedule):
    """Check every Npgsql activity against pinned SQL and split each request into disjoint intervals."""
    layout = {
        "ef": ("efLock", "efLock", "efSave"),
        "csharp": ("rawUpdate", "rawUpdate", "rawCreate"),
        "sdk": ("lock", "update", "lock", "combined")
        if schedule == Schedule.AFTER
        else ("lock", "update", "lock", "update", "submit", "hold", "hold", "enqueue"),
    }[row["arm"]]
    second = 2 if row["arm"] == "sdk" else 1
    totals = dict.fromkeys(PHASES, 0)
    for calls, elapsed in zip(row["calls"], row["ticks"], strict=True):
        durations = []
        for call, key in zip(calls, layout, strict=True):
            n = call["command"]
            if (
                type(n) is not int
                or not 0 <= n < len(commands)
                or commands[n] != statements[key]
                or type(call["ns"]) is not int
                or call["ns"] <= 0
            ):
                raise ValueError("Unexpected Npgsql command or duration")
            durations.append(call["ns"])
        outside = elapsed - sum(durations)
        if outside < 0:
            raise ValueError("Overlapping PostgreSQL activity")
        totals["firstStockUs"] += durations[0]
        totals["secondStockUs"] += durations[second]
        totals["writesUs"] += sum(durations) - durations[0] - durations[second]
        totals["outsideUs"] += outside
        totals["requestUs"] += elapsed
    return {key: value / (1000 * matrix.COUNT) for key, value in totals.items()}


def profile_summary(batches, strategies):
    """Pair SDK and EF within rounds, including queue time in the first lock call."""
    return {
        "meanUsPerOrder": {
            arm: {key: median(batch[arm][key] for batch in batches) for key in PHASES}
            for arm in strategies
        },
        "sdkMinusEfUs": {
            key: median(batch["sdk"][key] - batch["ef"][key] for batch in batches)
            for key in PHASES
        },
    }


def checked(data, index, strategies, schedule, statements=None):
    """Yield paired rounds only after checking all controls and their rotated launch order."""
    arms = tuple(strategies)
    cases = 1 if schedule.profiled else len(SCENARIOS)
    if (
        data["trial"] != index
        or data["strategies"] != strategies
        or data["count"] != matrix.COUNT
        or data["rounds"] != matrix.ROUNDS
        or data["warmups"] != 2
        or data["frequency"] != 1_000_000_000
        or data["timeout"] != "10ms"
        or data["checks"].keys() != strategies.keys()
        or len(data["samples"]) != matrix.ROUNDS * cases * len(arms)
    ):
        raise ValueError("Unexpected multi-item trial settings")
    for check in data["checks"].values():
        preflight(check)
    samples = iter(data["samples"])
    for r in range(matrix.ROUNDS):
        for step in range(len(SCENARIOS)):
            pos = (r + index + step) % len(SCENARIOS)
            scenario = SCENARIOS[pos]
            if schedule.profiled and scenario[0] != "ordered":
                continue
            batch = {}
            for j in range(len(arms)):
                arm = arms[(r + index + pos + j) % len(arms)]
                row = next(samples)
                if (row["round"], row["scenario"], row["arm"]) != (r, scenario[0], arm):
                    raise ValueError("Unpaired multi-item schedule")
                batch[arm] = check_batch(
                    row,
                    scenario,
                    index,
                    r,
                    data["frequency"],
                    bounded=schedule == Schedule.CONTROL,
                )
                if schedule.profiled:
                    batch[arm].update(
                        phases(row, data["commands"], statements, schedule)
                    )
                elif "calls" in row:
                    raise ValueError("Instrumented placement in ordinary trial")
            yield scenario[0], batch
