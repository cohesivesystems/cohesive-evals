"""Exchange independent fulfillment predictions over the stateless v1 JSON transport."""

from dataclasses import asdict

from . import analytics, decisions, effects, predictive, dispatch, explanations, optimization, planning, ranked, split
from .protocol import VERSION, OracleError, _envelope, _external, backend


def snapshot(orders, assignments, lines, stock):
    """Encode writer facts, preserving line multiplicity and composite stock identities."""
    return dict(orders={key: asdict(order) for key, order in orders.items()},
                assignments={key: list(pair) for key, pair in assignments.items()},
                lines={key: [list(item) for item in items] for key, items in lines.items()},
                stock=[[site, sku, units] for (site, sku), units in sorted(stock.items())])


def split_snapshot(world):
    """Include line identities and nullable overrides after each writer mutation."""
    facts = snapshot(world.orders, world.assignments, {}, world.stock)
    facts["lines"] = {key: list(line) for key, line in world.lines.items()}
    return facts


def page(location, orders, assignments, lines, stock):
    """Return the whole ranked page for a committed location."""
    return query("ranked", "page", dict(site=location, **snapshot(orders, assignments, lines, stock)))


def assess(key, order, facts):
    """Predict reason and historical evidence for one assessment."""
    return query("explanations", "assess", dict(key=key, order=order, **snapshot(*facts)))


def report(site, day, zones, orders, deliveries):
    """Predict a local-day report, including duplicate receipts and late arrivals."""
    return query("analytics", "report", dict(site=site, day=day, zones=zones,
                 orders=list(map(list, orders)), deliveries=list(map(list, deliveries))))


def offer(order_id, status, held, remaining, released):
    """Return enabled commands with inclusive quantity bounds."""
    return query("action-discovery", "offer", dict(orderId=order_id, status=status, held=held,
                                                  remaining=remaining, released=released))


def expected(order, requested, shippable):
    """Predict the maximal immediate shipment for a valid request."""
    if not order or not order.strip() or requested <= 0 or shippable < 0:
        raise ValueError("Invalid shipment request")
    return query("shipment-planner", "plan", dict(order=order, requested=requested, shippable=shippable))


def optimum(rows, capacity=40):
    """Recover all tied sets without disclosing a participant proposal to the oracle."""
    result = query("optimization", "optimum", dict(rows=rows, capacity=capacity))
    return result["value"], {frozenset(keys) for keys in result["winners"]}


# Object literals describe exact fields, {str: ...} describes an ID map.
# Lists repeat one shape. Tuples describe fixed-position JSON arrays.
ORDER = dict(status=str, remaining=int, held=bool, released=int)
FACTS = dict(orders={str: ORDER}, assignments={str: (str, int)}, lines={str: [(str, int)]},
             stock=[(str, str, int)])
SPLIT = dict(FACTS, lines={str: (str, str, int, str | None)})
PAGE = [dict(orderId=str, priority=int)]
REPORT = dict(warehouse=str, date=str, dueOrders=int, onTimeOrders=int,
              onTimeBasisPoints=int | None, heldUnits=int)
RESERVATION = dict(id=str, orderId=str, sku=str, quantity=int)
SHIP = dict(Status=str, Hold=bool)
CONTRACTS = {
    ("dispatch-view", "quantity"): (ORDER, int),
    ("acknowledged-shipment", "ship"): (dict(order=ORDER, quantity=int), dict(order=ORDER, outcome=str)),
    ("predictive", "features"): (
        dict(order=str, row=(int, str, str, int, bool, int, int)),
        dict(orderId=str, revision=int, modelVersion=str, remainingUnits=int,
             blockedUnits=int, priority=int, minutesToCutoff=int)),
    ("predictive", "view"): (
        dict(current=int, scored=int | None, risk=int | None, asof=str, observed=str | None),
        dict(currentRevision=int, scoreRevision=int | None, modelVersion=str | None,
             riskBasisPoints=int | None, ageSeconds=int | None)),
    ("case-discovery", "ship"): (SHIP, dict(SHIP, Accepted=bool, Id=str)),
    ("partial-shipping", "ship"): (dict(SHIP, Remaining=int, Quantity=int),
                                   dict(SHIP, Accepted=bool, Id=str, Remaining=int)),
    ("lifecycle-sequences", "step"): (
        dict(state=(str, bool, int), command=str), dict(accepted=bool, state=(str, bool, int))),
    ("materialized-availability", "rows"): (
        dict(orders=[str], reservations=[RESERVATION], inventory={str: int}),
        [(str, str | None, str | None, int | None, int | None)]),
    ("pick-list", "page"): (
        dict(location=str, orders=[dict(id=str, priority=int, packed=bool, held=bool, lines=[(str, int)])],
             stock={str: int}), PAGE),
    ("baseline", "fulfill"): (
        dict(status=str | None, sku=str, quantity=int, available=int | None, limit=int | None,
             quarantined=bool, reservedSku=str | None, reservedQuantity=int | None), str),
    ("packed", "decision"): (dict(state=str, command=str), str),
    ("ranked", "page"): (dict(FACTS, site=str), PAGE),
    ("explanations", "assess"): (
        dict(FACTS, key=str, order=str),
        dict(ORDER, assessmentId=str, orderId=str, warehouse=str, reason=str, priority=int,
             items=[dict(sku=str, required=int, available=int)])),
    ("split", "page"): (dict(SPLIT, site=str), PAGE),
    ("split", "allocations"): (dict(SPLIT, order=str), [dict(warehouse=str, units=int)]),
    ("analytics", "report"): (
        dict(site=str, day=str, zones={str: str}, orders=[(str, str, int, str, str)],
             deliveries=[(str, str, str, int, str)]), REPORT),
    ("action-discovery", "offer"): (dict(ORDER, orderId=str), dict(orderId=str, actions=list)),
    ("shipment-planner", "plan"): (
        dict(order=str, requested=int, shippable=int),
        dict(orderId=str, requested=int, shipNow=int, supervisorReview=int)),
    ("optimization", "optimum"): (
        dict(rows={str: dict(minutes=int, value=int, scoreRevision=int)}, capacity=int),
        dict(value=int, winners=[[str]])),
}


def _check(value, shape):
    """Reject extra fields, ragged tuples and scalar coercions, including bool as int."""
    if isinstance(shape, dict):
        if isinstance(value, dict) and (str in shape or value.keys() == shape.keys()):
            for key, item in value.items():
                _check(item, shape[str] if str in shape else shape[key])
            return
    elif isinstance(shape, list):
        if isinstance(value, list):
            for item in value:
                _check(item, shape[0])
            return
    elif isinstance(shape, tuple):
        if isinstance(value, list) and len(value) == len(shape):
            for item, field in zip(value, shape):
                _check(item, field)
            return
    elif isinstance(value, shape) and (type(value) is not bool or shape is bool):
        return
    raise OracleError("Invalid oracle field type or shape")


STATUSES = {"Draft", "Submitted", "Packed", "Cancelled", "Shipped"}
FULFILLMENT = {
    "OrderMissing", "ReservedAndSubmitted", "ReservationConflict", "InventoryMissing",
    "InvalidQuantity", "InventoryQuarantined", "QuantityLimitExceeded", "InsufficientStock",
    "OrderCancelled", "OrderRejected",
}
REASONS = {"NotPacked", "Held", "IncompleteTicket", "StockShortage", "BelowCutoff", "Offered"}
ACTIONS = {"cancel", "submit", "pack", "unpack", "hold", "release", "ship", "release-quantity"}


def _require(condition, field):
    """Treat an invalid contract value as a setup failure."""
    if not condition:
        raise OracleError(f"Invalid oracle {field}")


def _validate(request):
    """Check a known query and its complete input before either backend runs."""
    _envelope(request, {"version", "task", "operation", "input"})
    key = request["task"], request["operation"]
    if not all(isinstance(part, str) for part in key) or key not in CONTRACTS:
        raise OracleError("Unknown oracle operation")
    data = request["input"]
    _check(data, CONTRACTS[key][0])
    if isinstance(data.get("stock"), list) and len({(s, k) for s, k, _ in data["stock"]}) != len(data["stock"]):
        raise OracleError("Duplicate stock key")
    if key[0] == "shipment-planner" and (
            not data["order"].strip() or data["requested"] <= 0 or data["shippable"] < 0):
        raise OracleError("Invalid shipment request")
    task, operation = key
    if task == "packed":
        _require(data["command"] in decisions.TABLE.get(data["state"], {}), "lifecycle command")
    if task == "lifecycle-sequences":
        _require(data["command"] in {"Hold", "Release", "Pack", "Unpack",
                                     *(f"Ship:{i}" for i in range(-1, 5))}, "sequence command")
    if task in {"dispatch-view", "action-discovery"}:
        _require(data["status"] in STATUSES, "order status")
    if task == "explanations":
        _require(data["order"] in data["orders"] and data["order"] in data["assignments"], "assessment key")
    if task == "predictive" and operation == "view":
        _require((data["scored"] is None) == (data["observed"] is None), "score observation")
    return key


def _predict(task, operation, data):
    """Dispatch only the validated operations to independent Python models."""
    if task == "dispatch-view":
        return decisions.quantity(**data)
    if task == "acknowledged-shipment":
        order, outcome = effects.Order(**data["order"]).ship(data["quantity"])
        return dict(order=asdict(order), outcome=outcome)
    if task == "predictive":
        return predictive.features(**data) if operation == "features" else predictive.view(**data)
    if task == "case-discovery":
        return decisions.observation(data)
    if task == "partial-shipping":
        return decisions.expected(data)
    if task == "lifecycle-sequences":
        accepted, state = decisions.step(**data)
        return dict(accepted=accepted, state=list(state))
    if task == "materialized-availability":
        return decisions.expected_rows(**data)
    if task == "pick-list":
        return decisions.pick_page(**data)
    if task == "baseline":
        return decisions.fulfill(**data)
    if task == "packed":
        return decisions.TABLE[data["state"]][data["command"]]
    if task == "analytics":
        return analytics.report(**data)
    if task == "action-discovery":
        return dispatch.offer(data["orderId"], data["status"], data["held"], data["remaining"], data["released"])
    if task == "shipment-planner":
        return planning.expected(**data)
    if task == "optimization":
        value, winners = optimization.optimum(**data)
        return dict(value=value, winners=sorted(sorted(keys) for keys in winners))

    orders = {key: ranked.Order(**order) for key, order in data["orders"].items()}
    stock = {(site, sku): units for site, sku, units in data["stock"]}
    facts = orders, data["assignments"], data["lines"], stock
    if task == "ranked":
        return ranked.page(data["site"], *facts)
    if task == "explanations":
        return explanations.assess(data["key"], data["order"], facts)
    world = split.Warehouse(*facts)
    if operation == "page":
        return world.page(data["site"])
    return world.allocations(data["order"])


def evaluate(request):
    """Answer one CLI request locally, even when the caller configured an executable."""
    task, operation = _validate(request)
    try:
        result = _predict(task, operation, request["input"])
    except (KeyError, TypeError, ValueError, OverflowError) as error:
        raise OracleError(f"Invalid {task} facts: {error}") from error
    return dict(version=VERSION, result=result)


def query(task, operation, inputs, *, executable=None, timeout=10):
    """Return a checked prediction or raise an evaluator setup error before comparison."""
    request = dict(version=VERSION, task=task, operation=operation, input=inputs)
    argv = backend(executable)
    if argv is None:
        reply = evaluate(request)
    else:
        _validate(request)
        reply = _external(argv, request, timeout)
    _envelope(reply, {"version", "result"})
    result = reply["result"]
    if task == "analytics" and inputs["site"] not in inputs["zones"]:
        if result is not None:
            raise OracleError("Unknown warehouse must have a null report")
        return None
    _check(result, CONTRACTS[task, operation][1])
    if task == "baseline":
        _require(result in FULFILLMENT, "reservation outcome")
    if task == "packed":
        _require(any(result in row.values() for row in decisions.TABLE.values()), "lifecycle decision")
    if task == "acknowledged-shipment":
        _require(result["outcome"] in {"Shipped", "Rejected"} and result["order"]["status"] in STATUSES,
                 "shipment outcome")
    if task == "explanations":
        _require(result["reason"] in REASONS, "assessment reason")
    if operation == "page":
        _require(len(result) <= 50 and len({row["orderId"] for row in result}) == len(result), "page")
    if task == "materialized-availability":
        for _, *cells in result:
            _require(all(x is None for x in cells) or all(x is not None for x in cells), "availability row")
    if task == "action-discovery":
        for action in result["actions"]:
            _check(action, dict(name=str, minQuantity=int, maxQuantity=int)
                   if isinstance(action, dict) and action.get("name") in ("ship", "release-quantity")
                   else dict(name=str))
            _require(action["name"] in ACTIONS, "action name")
    if task == "optimization":
        if not result["winners"]:
            raise OracleError("Missing optimal selection")
        for winner in result["winners"]:
            if len(set(winner)) != len(winner) or not set(winner) <= inputs["rows"].keys():
                raise OracleError("Invalid optimum membership")
    return result


def fulfillment(status, sku, quantity, available, existing, *, limit=None, quarantined=False):
    """Predict a reservation decision using only the relevant evaluator ledger entries."""
    return query("baseline", "fulfill", dict(
        status=status, sku=sku, quantity=quantity, available=available, limit=limit,
        quarantined=quarantined, reservedSku=existing["sku"] if existing else None,
        reservedQuantity=existing["quantity"] if existing else None))


def decision(order, state, command):
    """Translate the lifecycle destination or conflict code to the wire response and state."""
    if state is None:
        return (404, None), None
    outcome = query("packed", "decision", dict(state=state, command=command))
    if outcome.startswith("Order"):
        return (409, {"code": outcome}), state
    return (200, {"id": order, "status": outcome}), outcome
