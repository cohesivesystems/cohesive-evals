"""Independent HTTP and PostgreSQL observations for the pack-extension task."""

import json
from concurrent.futures import ThreadPoolExecutor

from continue_typescript import WrongObservation, get
from grade_release import command, http, serve
from rollback import scalar, sql


def extend(host, key, roles=("supervisor",), *, route="extend-pack"):
    """Submit a bodyless command and retain malformed or empty responses for classification."""
    headers = [arg for role in roles for arg in ("-H", "X-Warehouse-Role: " + role)]
    raw = command(
        host,
        "curl",
        "-sS",
        "--max-time",
        "12",
        "-X",
        "POST",
        *headers,
        "-w",
        "\n%{http_code}",
        f"http://127.0.0.1:5088/orders/{key}/{route}",
    ).stdout
    body, code = raw.rsplit("\n", 1)
    try:
        return int(code), json.loads(body)
    except json.JSONDecodeError:
        return int(code), body[:300]


def balance(key, available, sku=None):
    """Build the exact five-unit response independently of any candidate read model."""
    return 200, {
        "id": key,
        "sku": sku or key + "-sku",
        "quantity": 5,
        "remaining": 5,
        "availableStock": available,
    }


def snapshot(db, tables):
    """Read business columns, including rows without reservations, ignoring internal metadata."""
    orders, reservations, stock, oid, rid = tables
    return scalar(
        db,
        f"""SELECT json_build_array(
        (SELECT json_agg(json_build_array({oid},status,shipping_hold,remaining) ORDER BY {oid}) FROM {orders}),
        (SELECT json_agg(json_build_array({rid},order_id,sku,quantity) ORDER BY {rid}) FROM {reservations}),
        (SELECT json_agg(json_build_array(sku,available,max_per_order) ORDER BY sku) FROM {stock}))""",
    )


def exercise(host, db, runtime, tables, checks, send=extend):
    """Check independent denials, replay, competing reservations, commit failure and recovery."""

    def equal(label, actual, expected):
        """Record a named result or stop at the first behavioral divergence."""
        if actual != expected:
            raise WrongObservation(label, expected, actual)
        checks.append(label)

    def state(key, qty, available, remaining=None, sku=None):
        """Compare stored balances and identities without trusting application projections."""
        orders, reservations, stock, oid, rid = tables
        observed = scalar(
            db,
            f"""SELECT json_agg(json_build_array(o.remaining,r.quantity,i.available,r.{rid},r.sku,
            o.status,o.shipping_hold)) FROM {orders} o JOIN {reservations} r ON r.order_id=o.{oid}
            JOIN {stock} i ON i.sku=r.sku WHERE o.{oid}='{key}'""",
        )
        equal(
            "stored-" + key,
            json.loads(observed),
            [
                [
                    qty if remaining is None else remaining,
                    qty,
                    available,
                    "r-" + key + "-0",
                    sku or key + "-sku",
                    "Packed",
                    False,
                ]
            ],
        )

    inventory = tables[2]
    with serve(host, runtime=runtime):
        baseline = snapshot(db, tables)
        for key, roles in [
            ("ready", ()),
            ("ready", ("picker",)),
            ("unknown", ("Supervisor",)),
            ("ready", ("supervisor", "picker")),
            ("ready", ("supervisor", "supervisor")),
        ]:
            equal("grant-" + key + "-" + str(roles), send(host, key, roles), (403, {"code": "Forbidden"}))
        equal("unknown", send(host, "unknown")[0], 404)
        for key, code in {
            "empty": "NoReservation",
            "many": "AmbiguousReservation",
            "held": "Ineligible",
            "draft": "Ineligible",
            "large": "Ineligible",
            "partial": "Ineligible",
            "short": "StockUnavailable",
            "limit": "StockUnavailable",
        }.items():
            equal(key, send(host, key), (409, {"code": code}))
        equal("denial-state", snapshot(db, tables) == baseline, True)
        equal("apply", send(host, "ready"), balance("ready", 7))
        state("ready", 5, 7)
        with ThreadPoolExecutor(2) as pool:
            duplicate = list(pool.map(lambda key: send(host, key), ["retry", "retry"]))
            race = list(pool.map(lambda key: send(host, key), ["race-a", "race-b"]))
        equal("concurrent-retry", duplicate, [balance("retry", 0)] * 2)
        state("retry", 5, 0)
        equal("shared-decision", sorted(status for status, _ in race), [200, 409])
        for key, response in zip(("race-a", "race-b"), race):
            won = response[0] == 200
            equal(
                "shared-" + key,
                response,
                balance(key, 0, "race-sku") if won else (409, {"code": "StockUnavailable"}),
            )
            state(key, 5 if won else 2, 0, sku="race-sku")
        sql(
            db,
            f"""CREATE SEQUENCE pack_attempt;
            CREATE FUNCTION reject_pack() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN PERFORM nextval('pack_attempt'); RAISE EXCEPTION 'forced failure'; END; $$;
            CREATE CONSTRAINT TRIGGER reject_pack AFTER UPDATE ON {inventory}
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.sku='fault-sku' AND NEW.available=4)
            EXECUTE FUNCTION reject_pack()""",
        )
        before = snapshot(db, tables)
        failure = send(host, "fault")[0]
        equal("commit-reached", scalar(db, "select is_called from pack_attempt"), "t")
        equal("commit-refused", failure == 409 or 500 <= failure <= 599, True)
        equal("atomicity", snapshot(db, tables) == before, True)
    sql(
        db,
        f"""DROP TRIGGER reject_pack ON {inventory};
          UPDATE {inventory} SET available=4 WHERE sku='ready-sku'""",
    )
    with serve(host, runtime=runtime):
        state("fault", 3, 6)
        equal("retry-after-fault", send(host, "fault"), balance("fault", 4))
        state("fault", 5, 4)
        before = snapshot(db, tables)
        equal("fresh-replay", send(host, "ready"), balance("ready", 4))
        equal("replay-no-change", snapshot(db, tables) == before, True)
        equal(
            "stock-read",
            get(host, "/inventory/ready-sku"),
            (200, {"sku": "ready-sku", "available": 4, "maxPerOrder": 5}),
        )
        equal(
            "details",
            get(host, "/orders/ready/details"),
            (
                200,
                {
                    "id": "ready",
                    "status": "Packed",
                    "reservations": [
                        {"id": "r-ready-0", "sku": "ready-sku", "quantity": 5, "availableStock": 4}
                    ],
                },
            ),
        )
        equal(
            "shipping",
            http(host, key="ready"),
            (200, {"id": "ready", "status": "Packed", "held": False, "remaining": 5}),
        )
        equal("ship", http(host, "ship", 1, "ready")[0], 200)
        equal("after-ship", send(host, "ready"), (409, {"code": "Ineligible"}))
        state("ready", 5, 4, remaining=4)
