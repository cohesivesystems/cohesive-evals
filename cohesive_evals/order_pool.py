"""Replay connection lifetimes and matched, uninstrumented pool-size controls."""

from collections import defaultdict
from statistics import median

from cohesive_evals import order_isolation, order_saturation, order_width
from cohesive_evals.order_details.load import percentile

# Independent of the native array indexing. Each database sees the same four settings.
ROTATIONS = (
    ("plain8", "plain12", "trace12", "trace8"),
    ("plain12", "plain8", "trace8", "trace12"),
    ("trace12", "trace8", "plain8", "plain12"),
)
FIELDS = ("before", "open", "held", "close")


ORDER_ROTATIONS = (
    ("plain12", "trace12"),
    ("trace12", "plain12"),
    ("plain12", "trace12"),
)
STAGES = ("beforeFirst", "first", "later", "completion", "afterCompletion")


def order_costs(row):
    """Split held time by transaction outcome and bound overlap with confirmed same-key locks."""
    winners = defaultdict(list)
    losses = []
    buckets = {"placed": [], "rejected": []}
    orders = row["orders"]
    calls = len(row["placed"]) + len(row["reads"]["durations"])
    for i, (placed, clocks, keys) in enumerate(
        zip(row["placed"], row["commands"], row["keys"], strict=True)
    ):
        count = clocks["commands"]
        if (
            clocks["committed"] is not placed
            or type(count) is not int
            or not 1 <= count <= len(keys) + 1
            or (not placed and count > 2)
            or any(type(clocks[k]) is not int or clocks[k] < 0 for k in STAGES)
            or not clocks["first"]
            or not clocks["completion"]
            or (count > 1) != bool(clocks["later"])
        ):
            raise ValueError("Invalid order command sequence")
        held = orders["held"][i]
        residual = held - sum(clocks[k] for k in STAGES)
        if residual < 0:
            raise ValueError("Commands exceed connection hold time")
        buckets["placed" if placed else "rejected"].append(
            {**clocks, "between": residual, "held": held}
        )
        opened = row["starts"][i] + orders["before"][i] + orders["open"][i]
        start = opened + clocks["beforeFirst"]
        end = start + clocks["first"]
        if placed:
            # The first locked row remains protected until at least the start of COMMIT.
            # Exclude later keys whose individual acquisition times are unknown.
            winners[keys[0]].append(
                (end, opened + held - clocks["completion"] - clocks["afterCompletion"])
            )
        else:
            losses.append((keys[0], start, end))

    overlap = 0
    affected = 0
    for key, start, end in losses:
        duration = sum(
            max(0, min(end, finish) - max(start, begin))
            for begin, finish in winners[key]
        )
        if duration > end - start:
            raise ValueError("Overlapping exclusive locks")
        overlap += duration
        affected += duration > 0

    result = {
        "overlapCalls": affected,
        "overlapUsPerMixedCall": overlap / (1000 * calls),
    }
    for role, samples in buckets.items():
        result[role] = {
            "count": len(samples),
            "firstOnly": sum(sample["commands"] == 1 for sample in samples),
            "meanCommands": sum(sample["commands"] for sample in samples)
            / len(samples),
            "usPerMixedCall": {
                k: sum(sample[k] for sample in samples) / (1000 * calls)
                for k in (*STAGES, "between", "held")
            },
        }
    return result


def checked_intervals(times, durations):
    """Verify each event sequence fits its enclosing call, then yield the residual tail."""
    count = len(durations)
    if (
        not isinstance(times, dict)
        or set(times) != set(FIELDS)
        or any(
            not isinstance(column, list) or len(column) != count
            for column in times.values()
        )
    ):
        raise ValueError("Incomplete connection clocks")
    for duration, *stages in zip(durations, *(times[k] for k in FIELDS), strict=True):
        if any(type(t) is not int or t < 0 for t in stages) or sum(stages) > duration:
            raise ValueError("Connection clocks outside call")
        if not stages[1] or not stages[2]:
            raise ValueError("Missing connection open or hold interval")
        yield (*stages, duration - sum(stages))


def costs(row, pool):
    """Attribute opened-to-closing time by operation and include close and caller overhead separately."""
    buckets = {"read": [], "placed": [], "rejected": []}
    widths = defaultdict(list)
    attempts = len(row["placed"])
    reads = row["reads"]
    for keys, won, stages in zip(
        row["keys"],
        row["placed"],
        checked_intervals(row["orders"], row["ticks"]),
        strict=True,
    ):
        outcome = "placed" if won else "rejected"
        buckets[outcome].append(stages)
        widths[len(keys), outcome].append(stages[2])
    buckets["read"].extend(checked_intervals(row["stocks"], reads["durations"]))
    calls = attempts + len(buckets["read"])
    held = sum(row["orders"]["held"]) + sum(row["stocks"]["held"])
    if held > pool * row["elapsed"]:
        raise ValueError("Impossible total connection occupancy")
    result = {
        "averageHeldConnections": held / row["elapsed"],
        "heldUsPerCall": held / (1000 * calls),
        "openUsPerCall": (sum(row["orders"]["open"]) + sum(row["stocks"]["open"]))
        / (1000 * calls),
        "orderWidths": {
            f"{width}-{outcome}": {
                "orders": len(values),
                "meanHeldUs": sum(values) / (1000 * len(values)),
                "heldUsPerMixedCall": sum(values) / (1000 * calls),
            }
            for (width, outcome), values in sorted(widths.items())
        },
    }
    for role, samples in buckets.items():
        if not samples:
            raise ValueError("Missing operation class")
        columns = dict(zip((*FIELDS, "after"), zip(*samples, strict=True), strict=True))
        result[role] = {
            "count": len(samples),
            "heldShare": sum(columns["held"]) / held,
            "heldUsPerMixedCall": sum(columns["held"]) / (1000 * calls),
            "meanUs": {
                key: sum(values) / (1000 * len(samples))
                for key, values in columns.items()
            },
            "openP99Us": percentile(columns["open"]) / 1000,
            "heldP99Us": percentile(columns["held"]) / 1000,
        }
    return result


def verify_block(block, expected):
    """Reject mislabeled controls, unequal pools, or out-of-order profiling blocks."""
    traced = block["traced"]
    pool = block["pool"]
    if (
        type(traced) is not bool
        or type(pool) is not int
        or (("trace" if traced else "plain") + str(pool) != expected)
    ):
        raise ValueError("Wrong pool-size control or rotation")
    if not traced and any(
        r["orders"] is not None or r["stocks"] is not None for r in block["samples"]
    ):
        raise ValueError("Unexpected logging in control")


def summary(trials, study):
    """Pair by database and arm, releasing raw arrays as each trial is checked."""
    (case,) = study.two_line.rates
    rotations = ORDER_ROTATIONS if study.order_commands else ROTATIONS
    groups = {key: [] for key in rotations[0]}
    profiles = {key: {} for key in groups}
    clocks = {
        key: {arm: [] for arm in study.strategies}
        for key in groups
        if key.startswith("trace")
    }
    resources = {}
    for index, (name, data) in enumerate(trials):
        if data["trial"] != index or data["strategies"] != study.strategies:
            raise ValueError("Pool profile trial mismatch")
        resources[name] = order_isolation.verified(data["resources"], quiet=True)
        for key, block in zip(rotations[index], data["blocks"], strict=True):
            verify_block(block, key)
            ((observed, batch),) = order_width.checked(
                block, index, study, pool=block["pool"]
            )
            if observed != case:
                raise ValueError("Unexpected offered load")
            groups[key].append(batch)
            samples = block.pop("samples")
            if block["traced"]:
                for row in samples:
                    profile = costs(row, block["pool"])
                    if study.order_commands:
                        profile["orders"] = order_costs(row)
                    clocks[key][row["arm"]].append(profile)
            elif study.order_commands and any(
                row["commands"] is not None for row in samples
            ):
                raise ValueError("Unexpected command clocks in plain run")
            del samples
            profiles[key][name] = block

    results = {}
    for key, batches in groups.items():
        report = order_saturation.summary({case: batches}, study)
        report["wire"] = order_width.profile(profiles[key], study)
        if key in clocks:
            report["connections"] = clocks[key]
        results[key] = report
        report["latencyUs"] = {
            arm: [
                {
                    "meanLag": batch[arm]["meanLagUs"],
                    "meanCall": batch[arm]["meanCallUs"],
                }
                for batch in batches
            ]
            for arm in study.strategies
        }
    return {
        "sdk": study.revision,
        "resources": resources,
        "throughputRatios": {arm: ratios(groups, arm) for arm in study.strategies},
        "blocks": results,
        **{
            k: sum(report[k] for report in results.values())
            for k in ("reads", "attempts", "placed", "rejected")
        },
    }


def ratios(groups, arm):
    """Compare pool size and instrumentation using medians of within-trial ratios."""

    def ratio(candidate, control):
        """Pair middle-window throughput at identical arrivals and arm positions."""
        return median(
            x[arm]["windowCallsPerSecond"] / y[arm]["windowCallsPerSecond"]
            for x, y in zip(groups[candidate], groups[control], strict=True)
        )

    if "plain8" not in groups:
        return {"traceOverPlain12": ratio("trace12", "plain12")}
    return {
        "plain12Over8": ratio("plain12", "plain8"),
        "trace12Over8": ratio("trace12", "trace8"),
        "traceOverPlain8": ratio("trace8", "plain8"),
        "traceOverPlain12": ratio("trace12", "plain12"),
    }
