"""Check two-line inventory lock schedules and PostgreSQL victim retries offline."""

from enum import Enum, auto
from statistics import median

from cohesive_evals import order_placement
from cohesive_evals.order_details import matrix
from cohesive_evals.order_details.load import percentile

SCENARIOS = (("disjoint", 8, 8), ("ordered", 8, 4), ("opposed", 8, 4))
OVERLAP = (("ordered", 8, 4), ("hot-first", 8, 8), ("hot-last", 8, 8))
DEADLOCK = "40P01"


class Schedule(Enum):
    """Distinguish uninstrumented runs from the pinned Npgsql dispatch profiles."""

    ORIGINAL = auto()
    CONTROL = auto()
    BEFORE = auto()
    AFTER = auto()
    PIPELINED = auto()
    REVERSED = auto()
    PIPELINE_PROFILE = auto()
    OCCUPANCY = auto()
    FINISH = auto()
    OVERLAP = auto()
    OVERLAP_REVERSED = auto()
    POPULAR_INITIAL = auto()
    POPULAR = auto()

    @property
    def popular(self):
        """Select the hot-last clock profiles, with or without the overlap marker."""
        return self in (Schedule.POPULAR_INITIAL, Schedule.POPULAR)

    @property
    def overlapping(self):
        """Identify baskets with a single common SKU and one lane-specific SKU."""
        return self.popular or self in (Schedule.OVERLAP, Schedule.OVERLAP_REVERSED)

    @property
    def scenarios(self):
        """Choose the pinned case rotation and number of distinct baskets per wave."""
        return OVERLAP if self.overlapping else SCENARIOS

    @property
    def comparator(self):
        """Return the earlier SDK policy in matched runs with bounded deadlock retries."""
        return {
            Schedule.CONTROL: "serial",
            Schedule.PIPELINED: "batched",
            Schedule.REVERSED: "batched",
            Schedule.OCCUPANCY: "batched",
            Schedule.FINISH: "batched",
            Schedule.OVERLAP: "batched",
            Schedule.OVERLAP_REVERSED: "batched",
            Schedule.POPULAR_INITIAL: "batched",
            Schedule.POPULAR: "batched",
        }.get(self)

    @property
    def profiled(self):
        """Only instrument a single case and keep timings separate from the headline."""
        return self.popular or self in (
            Schedule.BEFORE,
            Schedule.AFTER,
            Schedule.PIPELINE_PROFILE,
            Schedule.OCCUPANCY,
            Schedule.FINISH,
        )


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
        if name in ("hot-first", "hot-last"):
            # Every lane buys a different private SKU alongside the same sku0.
            keys = ["sku0", f"sku{i % clients + 1}"]
            if name == "hot-last":
                keys.reverse()
        else:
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


PIPELINE_PHASES = ("firstStockUs", "middleUs", "finalUs", "outsideUs", "requestUs")
PHASES = ("firstStockUs", "secondStockUs", "writesUs", "outsideUs", "requestUs")


def phases(row, commands, statements, schedule):
    """Check every Npgsql activity against pinned SQL and split each request into disjoint intervals."""
    batched = ("lock", "update", "lock", "combined")
    sdk = {
        Schedule.BEFORE: (
            "lock",
            "update",
            "lock",
            "update",
            "submit",
            "hold",
            "hold",
            "enqueue",
        ),
        Schedule.AFTER: batched,
        Schedule.PIPELINE_PROFILE: ("lock", "updateThenLock", "combined"),
    }[schedule]
    layout = {
        "ef": ("efLock", "efLock", "efSave"),
        "csharp": ("rawUpdate", "rawUpdate", "rawCreate"),
        "sdk": sdk,
        "batched": batched,
    }[row["arm"]]
    # The provider reports both batch statements in one activity. Never
    # attribute that whole interval to either the update or the lock alone.
    paired = schedule == Schedule.PIPELINE_PROFILE
    if paired:
        statements = statements | {
            "updateThenLock": statements["update"] + ";\n" + statements["lock"]
        }
    second = 2 if layout[1] == "update" else 1
    totals = dict.fromkeys(PIPELINE_PHASES if paired else PHASES, 0)
    if paired and row["arm"] == "batched":
        totals.update(firstUpdateUs=0, secondLockUs=0)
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
        if paired:
            totals["middleUs"] += sum(durations[1:-1])
            totals["finalUs"] += durations[-1]
            if row["arm"] == "batched":
                totals["firstUpdateUs"] += durations[1]
                totals["secondLockUs"] += durations[2]
        else:
            totals["secondStockUs"] += durations[second]
            totals["writesUs"] += sum(durations) - durations[0] - durations[second]
        totals["outsideUs"] += outside
        totals["requestUs"] += elapsed
    return {key: value / (1000 * matrix.COUNT) for key, value in totals.items()}


SERVER = ("secondLockUs", "toWriteUs", "toCommitUs")
CLIENT = ("betweenLocks", "prepare", "write", "finish", "commit")


def lock_metrics(row, *, selective):
    """Validate clocks and write totals, returning independent per-order means in µs."""
    count = matrix.COUNT
    if len(row["server"]) != count or len(row["client"]) != count:
        raise ValueError("Incomplete lock clocks")
    for i, (server, client) in enumerate(
        zip(row["server"], row["client"], strict=True)
    ):
        if (
            server["id"] != f"o{i}"
            or any(type(server[k]) is not int or server[k] <= 0 for k in SERVER)
            or any(
                type(client[k]) is not int or client[k] < int(k != "finish")
                for k in CLIENT
            )
            or sum(client.values()) > row["ticks"][i]
        ):
            raise ValueError("Invalid lock interval or order identity")

    # The clocks have different origins. Only sum intervals on the same clock.
    result = {k: sum(x[k] for x in row["server"]) / count for k in SERVER}
    result["heldUs"] = sum(result.values())
    result.update(
        {k + "Us": sum(x[k] for x in row["client"]) / (1000 * count) for k in CLIENT}
    )
    result["throughAckUs"] = sum(result[k + "Us"] for k in CLIENT)
    statements = row["statements"]
    if not statements:
        raise ValueError("Missing PostgreSQL write statistics")
    if row["arm"] == "ef":
        expected = (
            ("INSERT INTO orders ", 1),
            ("INSERT INTO outbox ", 1),
            ("INSERT INTO reservations ", 2),
            ("UPDATE stock ", 2),
        )
    else:
        expected = (
            ('UPDATE "public"."stock"', 1),
            ('WITH w0 AS (UPDATE "public"."stock"', 1),
        )
        sql = statements[-1]["sql"]
        if (
            sql.count("ON CONFLICT") != (1 if selective else 4)
            or sql.count("count(*)") != (0 if selective else 5)
            or ("COALESCE" in sql) != selective
        ):
            raise ValueError("Wrong projected insert policy")
    for item, (prefix, multiple) in zip(statements, expected, strict=True):
        if (
            not item["sql"].startswith(prefix)
            or item["calls"] != multiple * count
            or item["rows"] != item["calls"]
            or not item["executionMs"] > 0
            or not item["planningMs"] >= 0
        ):
            raise ValueError("Unexpected PostgreSQL write statistics")
    # EF sends all changes during SaveChanges. Cohesive has already sent
    # its first UPDATE in the second lock call, outside the final write.
    save = statements if row["arm"] == "ef" else statements[-1:]
    result["saveUs"] = (
        sum(s["executionMs"] + s["planningMs"] for s in save) * 1000 / count
    )
    for metric in ("execution", "planning"):
        result[metric + "Us"] = sum(s[metric + "Ms"] for s in statements) * 1000 / count
    return result


def popular_metrics(row, *, matched):
    """Check the chain of eight grants per wave and four creations per SDK order."""
    result = lock_metrics(row, selective=True)
    result["popularUs"] = result["toWriteUs"] + result["toCommitUs"]
    handoffs = []
    for wave in range(0, matrix.COUNT, 8):
        # The first grant in a wave has no preceding commit in that wave.
        gaps = [
            x["handoffUs"]
            for x in row["server"][wave : wave + 8]
            if x["handoffUs"] is not None
        ]
        if len(gaps) != 7 or any(type(g) is not int or g <= 0 for g in gaps):
            raise ValueError("Invalid popular SKU handoff")
        handoffs.extend(gaps)
    result["handoffUs"] = sum(handoffs) / len(handoffs)

    sdk = row["arm"] != "ef"
    stages = ("decide", "project", "prepareBatch")
    fields = {*stages, "count"}
    if matched:
        fields.add("preview")
    previews = 0
    for item, client in zip(row["creation"], row["client"], strict=True):
        if (
            item.keys() != fields
            or any(type(v) is not int for v in item.values())
            or item["count"] != (4 if sdk else 0)
            or any(item[k] < 1 if sdk else item[k] != 0 for k in stages)
        ):
            raise ValueError("Incomplete creation profile")
        early = item.get("preview", 0)
        # A synchronous read can finish before the SDK has an opportunity to overlap.
        if early not in (0, 1) or (early and row["arm"] != "sdk"):
            raise ValueError("Unexpected early creation")
        limit = client["betweenLocks"] if early else item["prepareBatch"]
        if (
            item["prepareBatch"] > client["prepare"]
            or item["decide"] + item["project"] > limit
        ):
            raise ValueError("Creation outside the measured interval")
        previews += early
    for key in stages:
        result[key + "Us"] = sum(item[key] for item in row["creation"]) / (
            1000 * matrix.COUNT
        )
    result["evaluationUs"] = result["decideUs"] + result["projectUs"]
    result["previews"] = previews
    return result


def popular_summary(batches, strategies):
    """Pair hot-last clocks across arms, counting actual overlaps separately from timings."""
    fields = (
        *SERVER,
        "popularUs",
        "handoffUs",
        "saveUs",
        *(key + "Us" for key in CLIENT),
        "prepareBatchUs",
        "decideUs",
        "projectUs",
        "evaluationUs",
    )
    result = paired_phases(batches, strategies, fields)
    result["previewedSdkOrders"] = sum(batch["sdk"]["previews"] for batch in batches)
    return result


def lock_summary(batches, strategies):
    """Pair batch means within rounds, keeping server and client timings distinct."""
    fields = (
        *SERVER,
        "heldUs",
        *(k + "Us" for k in CLIENT),
        "executionUs",
        "planningUs",
        "saveUs",
        "throughAckUs",
    )

    result = paired_phases(batches, strategies, fields)
    result["sdkFasterRounds"] = {
        arm: {
            key: sum(batch["sdk"][key] < batch[arm][key] for batch in batches)
            for key in fields
        }
        for arm in strategies
        if arm != "sdk"
    }
    return result


def paired_phases(batches, strategies, fields):
    """Compare phase means within a rotation before aggregating across trials."""

    def medians(arm, reference=None):
        """Take the median after optional subtraction of the same round's control."""
        return {
            key: median(
                batch[arm][key] - (batch[reference][key] if reference else 0)
                for batch in batches
            )
            for key in fields
        }

    result = {
        "meanUsPerOrder": {arm: medians(arm) for arm in strategies},
        "sdkMinusEfUs": medians("sdk", "ef"),
    }
    if "batched" in strategies:
        result["sdkMinusBatchedUs"] = medians("sdk", "batched")
        result["batchedMinusEfUs"] = medians("batched", "ef")
    return result


def profile_summary(batches, strategies):
    """Pair SDK and EF within rounds, including queue time in the first lock call."""
    paired = "batched" in strategies
    result = paired_phases(batches, strategies, PIPELINE_PHASES if paired else PHASES)
    if paired:
        result["batchedMiddleUs"] = {
            key: median(batch["batched"][key] for batch in batches)
            for key in ("firstUpdateUs", "secondLockUs")
        }
    return result


FINISH_PHASES = (
    "return",
    "observe",
    "validate",
    "trace",
    "advance",
    "dispatch",
    "subject",
    "input",
    "pending",
    "terminalValue",
    "terminalState",
    "decision",
    "snapshot",
)
CLOCKS = (*FINISH_PHASES, "write", "commit")
FINISH_FIELDS = (*CLOCKS, "finish", "arguments", "outside", "request")


def finish_metrics(row):
    """Attribute elapsed time to measured stages for a batch and its p99 request."""
    ticks = row["ticks"]
    tail = ticks.index(percentile(ticks))
    points = []
    for elapsed, item in zip(ticks, row["stages"], strict=True):
        ns = item["ns"]
        if (
            item["operations"] != 4
            or ns.keys() != set(CLOCKS)
            or any(type(x) is not int or x <= 0 for x in ns.values())
            or sum(ns.values()) > elapsed
        ):
            raise ValueError("Invalid post-write reducer timings")
        # Outside includes work before the last write AND after commit acknowledgement.
        points.append(
            ns
            | {
                "request": elapsed,
                "finish": sum(ns[k] for k in FINISH_PHASES),
                "arguments": ns["subject"] + ns["input"],
                "outside": elapsed - sum(ns.values()),
            }
        )
    return {
        "meanUs": {
            k: sum(p[k] for p in points) / (1000 * len(points)) for k in FINISH_FIELDS
        },
        "p99RequestUs": {k: points[tail][k] / 1000 for k in FINISH_FIELDS},
    }


def checked(data, index, strategies, schedule, statements=None):
    """Yield paired rounds only after checking all controls and their rotated launch order."""
    arms = (
        tuple(reversed(strategies))
        if schedule in (Schedule.REVERSED, Schedule.OVERLAP_REVERSED)
        else tuple(strategies)
    )
    scenarios = schedule.scenarios
    focus = "hot-last" if schedule.popular else "ordered"
    cases = 1 if schedule.profiled else len(scenarios)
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
        if schedule.overlapping:
            winners = check.get("winners", [])
            if (
                check.get("sharedLocks") != [["sku0", "sku8"], ["sku8", "sku0"]]
                or sorted(check.get("privateLocks", []))
                != [f"sku{i}" for i in range(1, 9)]
                or len(winners) != 4
                or any(type(lane) is not int or not 0 <= lane < 8 for lane in winners)
                or winners != sorted(set(winners))
            ):
                raise ValueError("Incorrect shared SKU lock preflight")
    samples = iter(data["samples"])
    for r in range(matrix.ROUNDS):
        for step in range(len(scenarios)):
            pos = (r + index + step) % len(scenarios)
            scenario = scenarios[pos]
            if schedule.profiled and scenario[0] != focus:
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
                    bounded=schedule.comparator is not None,
                )
                if schedule.popular:
                    batch[arm].update(
                        popular_metrics(row, matched=schedule == Schedule.POPULAR)
                    )
                elif schedule == Schedule.FINISH:
                    batch[arm].update(finish_metrics(row))
                elif schedule == Schedule.OCCUPANCY:
                    batch[arm].update(
                        lock_metrics(row, selective=strategies[arm] == "Selective")
                    )
                elif schedule.profiled:
                    batch[arm].update(
                        phases(row, data["commands"], statements, schedule)
                    )
                elif any(
                    key in row
                    for key in (
                        "calls",
                        "server",
                        "client",
                        "statements",
                        "stages",
                        "creation",
                    )
                ):
                    raise ValueError("Instrumented placement in ordinary trial")
            yield scenario[0], batch
