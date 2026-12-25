"""Public qualification histories. The scored campaign will require new hidden seeds."""

from random import Random


RESTART = {"op": "Restart"}


def create(load="A", units=10, start=100, end=200):
    """Construct an opening request with a stable ID for retry probes."""
    return dict(op="Create", id="open" + load, load=load, units=units, start=start, end=end)


def assign(load="A", vehicle="V", driver="D"):
    """Request equipment for a previously opened load."""
    return dict(op="Assign", load=load, vehicle=vehicle, driver=driver)


def receipt(units, key="r"):
    """Create a delivery request, with identity independent of its quantity."""
    return dict(op="RecordDelivery", load="A", units=units, id=key)


def number(steps):
    """Give each anonymous request a fresh ID, preserving deliberate reuse."""
    for i, step in enumerate(steps):
        if step["op"] in ("Restart", "Qualify"):
            yield dict(step)
        else:
            yield {"id": f"cmd{i}", **step}


def cases(partial):
    """Yield reset-isolated schedules keyed by obligation, including distinct identity probes."""
    a, b, c = create(), create("B", start=150, end=250), create("C", start=200, end=300)
    assigned = [a, assign()]
    dispatch = dict(op="Dispatch", load="A")
    complete = dict(op="Complete", load="A")
    trip = [*assigned, dispatch]
    retry = dict(dispatch, id="once")
    revoke = dict(op="Qualify", driver="D", enabled=False)
    yield "load.create", [a, dict(a, id="dup"), create("X", 0), create("Y", start=200)]
    yield "booking.assign", [a, assign(driver="U"), assign(), assign(vehicle="W")]
    yield "booking.exclusive", [*assigned, b, c, assign("B"), assign("C"), assign("B", "W")]
    yield "dispatch.start", [a, dispatch, assign(), dispatch, dispatch, b, assign("B")]
    yield "dispatch.recheck", [*assigned, revoke, dispatch, dict(revoke, enabled=True),
                               b, assign("B"), dispatch]
    yield "delivery.complete", [*assigned, complete, dispatch, complete, complete]
    yield "booking.release", [*trip, b, assign("B"), complete, assign("B")]
    yield "command.identity", [*assigned, b, assign("B", "W"), retry, dict(retry, load="B"), retry]
    yield "command.identity", [a, retry, assign(), retry, dispatch]
    yield "command.identity", [retry, *assigned, RESTART, retry, dispatch]
    yield "command.identity", [create(units=0), RESTART, a, create(units=0), dict(a, id="valid")]
    yield "search.current", [b, *trip, dispatch, complete]
    yield "recovery.dispatch", [*assigned, retry, RESTART, retry, b, assign("B")]
    if not partial:
        return
    four, six = receipt(4), receipt(6, "last")
    yield "receipt.partial", [*trip, four]
    yield "receipt.bounds", [*assigned, receipt(1), dispatch, receipt(0, "zero"),
                             receipt(-1, "negative"), receipt(11, "excess")]
    yield "receipt.exact", [*trip, b, assign("B"), receipt(10), receipt(1, "extra"), assign("B")]
    yield "interaction.capacity", [*trip, four, b, c, assign("B"), assign("C")]
    yield "interaction.remainder", [*trip, four, receipt(7, "too-many"), complete]
    yield "interaction.retry", [*trip, four, four, receipt(3), receipt(4, "next"), four]
    yield "interaction.release", [*trip, four, six, b, c, assign("B"), assign("C"), six, assign("C")]
    yield "interaction.recovery", [*trip, four, RESTART, four, six]
    yield "interaction.search", [b, *trip, four, RESTART, six]


def generated(seed):
    """Exercise boundary windows, retry placement, cold restart and quantity partitions."""
    rng = Random(seed)
    units = rng.choice([1, 10, 1_000_000])
    start = rng.choice([99, 100, 199, 200, 201])
    vehicle = rng.choice(["V", "W"])
    yield create(units=units)
    yield assign(vehicle=vehicle)
    yield dict(op="Dispatch", load="A")
    yield create("B", start=start, end=250)
    yield assign("B", vehicle)
    first = receipt(rng.randint(1, units))
    yield first
    yield receipt(units - first["units"] + 1, "over")
    if rng.choice([True, False]):
        yield RESTART
    yield first
    yield receipt(units - first["units"], "rest")
    yield assign("B", vehicle)
    yield first
