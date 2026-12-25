"""Replay matched buyer routes and measure who obtains scarce inventory."""

from hashlib import sha256
from statistics import mean, median

from cohesive_evals import order_multi, order_placement
from cohesive_evals.order_details import matrix


def draw(trial, cohort, lane, stream, step, bound):
    """Reproduce a driver draw independently of the runtime's random number generator."""
    key = f"buyer-v1/{trial}/{cohort}/{lane}/{stream}/{step}".encode("ascii")
    return int.from_bytes(sha256(key).digest()[:4], "little") % bound


def tempo_rank(cohort, lane, clients):
    """Rotate persistent delay across launch positions, once per rank within each cohort."""
    return (3 * lane + 2 * cohort) % clients


def schedule(trial, cohort, lane, scenario):
    """Return basket indices and pre-request delays for one buyer, including its first start."""
    name, clients, _ = scenario
    route = list(range(matrix.COUNT // clients))
    pauses = [0] * len(route)
    extra = 0
    if name == "random-tempo-paced":
        extra = 750 * tempo_rank(cohort, lane, clients)
    for step in reversed(range(1, len(route))):
        if name.startswith("random-"):
            other = draw(trial, cohort, lane, "route", step, step + 1)
            route[step], route[other] = route[other], route[step]
        if name.endswith("-paced"):
            pauses[step] = extra + 500 + draw(trial, cohort, lane, "pause", step, 1501)
    return route, pauses


def timelines(row, trial, scenario):
    """Reject overlapping calls or skipped think time. Return actual gaps and planned arrivals."""
    _, clients, _ = scenario
    starts = row["starts"]
    buyers = clients * matrix.ROUNDS
    if (
        len(starts) != matrix.COUNT * matrix.ROUNDS
        or any(type(value) is not int or value < 0 for value in starts)
        or len(row["routes"]) != buyers
        or len(row["pausesMs"]) != buyers
    ):
        raise ValueError("Incomplete buyer timelines")
    launches = []
    gaps = []
    planned = [0] * len(starts)
    for buyer in range(buyers):
        cohort, lane = divmod(buyer, clients)
        route, pauses = schedule(trial, cohort, lane, scenario)
        if (
            row["routes"][buyer] != route
            or row["pausesMs"][buyer] != pauses
            or any(
                type(n) is not int
                for n in row["routes"][buyer] + row["pausesMs"][buyer]
            )
        ):
            raise ValueError("Changed buyer route or think time")
        launches.append(starts[cohort * matrix.COUNT + route[0] * clients + lane])
        previous = 0
        target = 0
        for step, basket in enumerate(route):
            i = cohort * matrix.COUNT + basket * clients + lane
            gap = starts[i] - previous
            previous = starts[i] + row["ticks"][i]
            # Task.Delay uses a millisecond timer. Allow two ticks of timer rounding,
            # but never allow two outstanding calls from the same buyer.
            if (
                gap < 0
                or gap < (pauses[step] - 2) * 1_000_000
                or previous > row["elapsed"]
            ):
                raise ValueError("Invalid buyer pacing or overlapping requests")
            if step:
                gaps.append(gap / 1_000_000)
            target += pauses[step]
            planned[i] = target
    for cohort in range(matrix.ROUNDS):
        first = launches[cohort * clients : (cohort + 1) * clients]
        order = [first[(trial + cohort + i) % clients] for i in range(clients)]
        if order != sorted(order) or order[0] < (200 * cohort - 2) * 1_000_000:
            raise ValueError("Incorrect cohort stagger or buyer launch order")
    return gaps, planned


def outcomes(row, trial, scenario, frequency):
    """Validate each basket and separate buyer outcomes from the order of submission."""
    _, clients, capacity = scenario
    count = matrix.COUNT * matrix.ROUNDS
    stock = [capacity] * (count // clients)
    if (
        row["verified"] != count
        or row["capacity"] != capacity
        or row["stock"] != stock
        or any(type(n) is not int for n in row["stock"])
        or type(row["cpuNs"]) is not int
        or row["cpuNs"] <= 0
    ):
        raise ValueError("Unexpected buyer count or starting stock")
    order_placement.attempt_metrics(row, clients * matrix.ROUNDS, frequency, count)
    order_multi.basket_outcomes(row, scenario, stock)
    gaps, planned = timelines(row, trial, scenario)
    winners = {i for i, placed in enumerate(row["placed"]) if placed}
    wins = [
        sum(row["placed"][base + lane : base + matrix.COUNT : clients])
        for base in range(0, count, matrix.COUNT)
        for lane in range(clients)
    ]
    # Exclude tied cutoffs (including synchronous first baskets) when asking
    # how well pauses alone predict who gets inventory, before any service cost.
    predicted = order_multi.first_starters(planned, clients, capacity, omit_ties=True)
    return {
        "wins": wins,
        "winners": winners,
        "gaps": gaps,
        "early": len(
            winners & order_multi.first_starters(row["starts"], clients, capacity)
        ),
        "predictable": len(predicted),
        "predicted": len(winners & predicted),
    }


def checked(data, trial, study):
    """Yield matched buyer results only after checking preflights and rotated arm order."""
    arms = tuple(study.strategies)
    cases = study.scenarios
    order_multi.validate_trial(
        data, trial, study.strategies, study.two_line, len(cases) * len(arms)
    )
    samples = iter(data["samples"])
    for step in range(len(cases)):
        index = (trial + step) % len(cases)
        scenario = cases[index]
        batch = {}
        for j in range(len(arms)):
            arm = arms[(trial + index + j) % len(arms)]
            row = next(samples)
            if (row["scenario"], row["arm"]) != (scenario[0], arm):
                raise ValueError("Unpaired buyer schedule")
            batch[arm] = outcomes(row, trial, scenario, data["frequency"])
        yield scenario[0], batch


def distribution(rows, clients):
    """Count buyer wins and deviation from equal stock shares across all cohorts."""
    wins = [n for row in rows for n in row["wins"]]
    gaps = [gap for row in rows for gap in row["gaps"]]
    share = mean(wins)
    return {
        "buyers": len(wins),
        "winsHistogram": [wins.count(n) for n in range(matrix.COUNT // clients + 1)],
        "meanAbsoluteDeviation": mean(abs(n - share) for n in wins),
        "zeroByTrial": [row["wins"].count(0) for row in rows],
        "placed": sum(wins),
        "earlyWins": sum(row["early"] for row in rows),
        "untiedSlots": sum(row["predictable"] for row in rows),
        "winsPredictedByPauses": sum(row["predicted"] for row in rows),
        "medianGapMs": median(gaps),
    }


def summary(trials, study):
    """Aggregate independent trials, matching winners by exact basket and buyer across arms."""
    groups = {name: [] for name, _, _ in study.scenarios}
    for index, trial in enumerate(study.trials):
        for name, batch in checked(trials[trial], index, study):
            groups[name].append(batch)
    cases = {}
    placed = attempts = 0
    for name, clients, _ in study.scenarios:
        batches = groups[name]
        arms = {
            arm: distribution([batch[arm] for batch in batches], clients)
            for arm in study.strategies
        }
        cases[name] = {
            "arms": arms,
            "sameWinnerAllArms": sum(
                len(set.intersection(*(row["winners"] for row in batch.values())))
                for batch in batches
            ),
        }
        if study.two_line == order_multi.Schedule.TEMPO:
            for arm, result in arms.items():
                by_rank = [[] for _ in range(clients)]
                for batch in batches:
                    for buyer, wins in enumerate(batch[arm]["wins"]):
                        cohort, lane = divmod(buyer, clients)
                        by_rank[tempo_rank(cohort, lane, clients)].append(wins)
                result["meanWinsByTempo"] = [mean(group) for group in by_rank]
        placed += sum(result["placed"] for result in arms.values())
        attempts += len(batches) * len(arms) * matrix.COUNT * matrix.ROUNDS
    return {
        "cases": cases,
        "attempts": attempts,
        "placed": placed,
        "rejected": attempts - placed,
    }
