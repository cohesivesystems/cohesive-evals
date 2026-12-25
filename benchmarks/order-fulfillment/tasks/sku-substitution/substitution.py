"""Independent observations and a PostgreSQL positive control for reservation substitution."""

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

from checks import WrongObservation, extend, get, http, scalar, serve, snapshot, sql

HERE = Path(__file__).resolve().parent
FIXTURE = "tests/Fulfillment.Tests/Program.cs"
send_post = partial(extend, route="substitute")


def instructions(style):
    """Append the same Cohesive implementation constraints as the pack task."""
    return (HERE / "task.md").read_text() + "\n" + style + "\n"


def fixture(original):
    """Insert the runnable async snapshot into the existing host scope or fail on drift."""
    anchor = b"    using var missing ="
    if original.count(anchor) != 1:
        raise ValueError("Expected the shipping fixture")
    return original.replace(anchor, (HERE / "snapshot.cs").read_bytes() + anchor)


def apply(db, tables, host, key, roles=("supervisor",)):
    """Simulate the missing POST on trusted fixture keys to exercise the grader before dispatch."""
    if roles != ("supervisor",):
        return 403, {"code": "Forbidden"}
    orders, reservations, stock, oid, _ = tables
    statement = f"""
    DO $$
    DECLARE o record; r record; i record; code text;
    BEGIN
        CREATE TEMP TABLE result (body json);
        SELECT * INTO o FROM {orders} WHERE {oid}='{key}' FOR UPDATE;
        IF NOT FOUND THEN RETURN; END IF;
        SELECT * INTO r FROM {reservations} WHERE order_id='{key}' FOR UPDATE;
        SELECT * INTO i FROM {stock} WHERE sku='pack-demo-sku' FOR UPDATE;
        IF o.status!='Packed' OR o.shipping_hold THEN code:='Ineligible';
        ELSIF r.sku IS NULL THEN code:='NoReservation';
        ELSIF (SELECT count(*) FROM {reservations} WHERE order_id='{key}')>1 THEN code:='AmbiguousReservation';
        ELSIF o.remaining<>r.quantity OR r.quantity<=0 THEN code:='Ineligible';
        ELSIF r.sku<>i.sku AND (i.available<r.quantity OR i.max_per_order<r.quantity) THEN code:='StockUnavailable';
        ELSE
            IF r.sku<>i.sku THEN
                UPDATE {stock} SET available=available+r.quantity WHERE sku=r.sku;
                UPDATE {stock} SET available=available-r.quantity WHERE sku='pack-demo-sku' RETURNING * INTO i;
                UPDATE {reservations} SET sku=i.sku WHERE order_id='{key}';
            END IF;
            INSERT INTO result VALUES(json_build_object('id','{key}','sku',i.sku,'quantity',r.quantity,
                'availableStock',i.available));
            RETURN;
        END IF;
        INSERT INTO result VALUES(json_build_object('code',code));
    END $$;
    SELECT body FROM result;"""
    try:
        result = scalar(db, statement).splitlines()
    except subprocess.CalledProcessError:
        if key != "fault":
            raise
        return 500, None
    if result[-1] == "DO":
        return 404, None
    body = json.loads(result[-1])
    return (409 if "code" in body else 200), body


def balance(key, qty, available):
    """Build an expected replacement response without consulting the application."""
    return 200, {
        "id": key,
        "sku": "pack-demo-sku",
        "quantity": qty,
        "availableStock": available,
    }


def exercise(host, db, runtime, tables, checks, send=send_post):
    """Observe denials, both sides of stock transfer, contention, commit failure and recovery."""
    orders, reservations, stock, oid, rid = tables

    def equal(label, actual, expected):
        """Stop on the first divergence and retain the completed prefix."""
        if actual != expected:
            raise WrongObservation(label, expected, actual)
        checks.append(label)

    def state(key, qty, source, credit, available, moved=True, shipped=0):
        """Read the reservation, order and both inventory balances in a single database snapshot."""
        observed = scalar(
            db,
            f"""
            SELECT json_agg(json_build_array(o.status,o.shipping_hold,o.remaining,r.{rid},r.sku,
                r.quantity,s.available,t.available))
            FROM {orders} o JOIN {reservations} r ON r.order_id=o.{oid}
            JOIN {stock} s ON s.sku='{source}' JOIN {stock} t ON t.sku='pack-demo-sku'
            WHERE o.{oid}='{key}'""",
        )
        sku = "pack-demo-sku" if moved else source
        equal(
            f"stored-{key}-{available}-{shipped}",
            json.loads(observed),
            [
                [
                    "Packed",
                    False,
                    qty - shipped,
                    f"r-{key}-0",
                    sku,
                    qty,
                    credit,
                    available,
                ]
            ],
        )

    # The shared seed has 10 replacement units and a per-order limit of 9.
    sql(
        db,
        f"""UPDATE {orders} SET remaining=10 WHERE {oid}='large';
                UPDATE {reservations} SET quantity=10 WHERE order_id='large'""",
    )
    with serve(host, runtime=runtime):
        if send is not send_post and send_post(host, "ready")[0] != 404:
            raise ValueError("Expected the unmodified host to lack the substitution endpoint")
        baseline = snapshot(db, tables)
        for key, roles in [
            ("ready", ()),
            ("ready", ("picker",)),
            ("unknown", ("Supervisor",)),
            ("ready", ("supervisor", "picker")),
            ("ready", ("supervisor", "supervisor")),
        ]:
            equal(
                f"grant-{key}-{roles}",
                send(host, key, roles),
                (403, {"code": "Forbidden"}),
            )
        equal("unknown", send(host, "unknown")[0], 404)
        unavailable = 409, {"code": "StockUnavailable"}
        for key, code in {
            "empty": "NoReservation",
            "many": "AmbiguousReservation",
            "held": "Ineligible",
            "draft": "Ineligible",
            "partial": "Ineligible",
            "large": "StockUnavailable",
        }.items():
            equal(key, send(host, key), (409, {"code": code}))
        equal("denial-state", snapshot(db, tables) == baseline, True)
        equal("apply", send(host, "ready"), balance("ready", 2, 8))
        state("ready", 2, "ready-sku", 12, 8)
        with ThreadPoolExecutor(2) as pool:
            duplicate = list(pool.map(lambda key: send(host, key), ["retry", "retry"]))
        equal("concurrent-retry", duplicate, [balance("retry", 4, 4)] * 2)
        state("retry", 4, "retry-sku", 5, 4)
        sql(
            db,
            f"""CREATE SEQUENCE swap_attempt;
            CREATE FUNCTION reject_swap() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN PERFORM nextval('swap_attempt'); RAISE EXCEPTION 'forced failure'; END; $$;
            CREATE CONSTRAINT TRIGGER reject_swap AFTER UPDATE ON {stock}
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.sku='fault-sku' AND NEW.available=9)
            EXECUTE FUNCTION reject_swap()""",
        )
        before = snapshot(db, tables)
        failure = send(host, "fault")[0]
        equal("commit-reached", scalar(db, "select is_called from swap_attempt"), "t")
        equal("commit-refused", failure == 409 or 500 <= failure <= 599, True)
        equal("atomicity", snapshot(db, tables) == before, True)
    sql(db, f"DROP TRIGGER reject_swap ON {stock}")
    with serve(host, runtime=runtime):
        state("fault", 3, "fault-sku", 6, 4, moved=False)
        equal("retry-after-fault", send(host, "fault"), balance("fault", 3, 1))
        state("fault", 3, "fault-sku", 9, 1)
        before = snapshot(db, tables)
        equal("fresh-replay", send(host, "ready"), balance("ready", 2, 1))
        equal("short", send(host, "short"), unavailable)
        equal("no-change", snapshot(db, tables) == before, True)
        equal(
            "original-stock",
            get(host, "/inventory/ready-sku"),
            (200, {"sku": "ready-sku", "available": 12, "maxPerOrder": 5}),
        )
        equal(
            "replacement-stock",
            get(host, "/inventory/pack-demo-sku"),
            (200, {"sku": "pack-demo-sku", "available": 1, "maxPerOrder": 9}),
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
                        {
                            "id": "r-ready-0",
                            "sku": "pack-demo-sku",
                            "quantity": 2,
                            "availableStock": 1,
                        }
                    ],
                },
            ),
        )
        equal(
            "shipping",
            http(host, key="ready"),
            (200, {"id": "ready", "status": "Packed", "held": False, "remaining": 2}),
        )
        equal("ship", http(host, "ship", 1, "ready")[0], 200)
        equal("after-ship", send(host, "ready"), (409, {"code": "Ineligible"}))
        state("ready", 2, "ready-sku", 12, 1, shipped=1)
    # Replenish only enough for one of two contenders before a cold restart.
    sql(db, f"UPDATE {stock} SET available=3 WHERE sku='pack-demo-sku'")
    with serve(host, runtime=runtime), ThreadPoolExecutor(2) as pool:
        keys = ["race-a", "race-b"]
        race = list(pool.map(lambda key: send(host, key), keys))
        equal("shared-decision", sorted(status for status, _ in race), [200, 409])
        for key, response in zip(keys, race):
            won = response[0] == 200
            equal("shared-" + key, response, balance(key, 2, 1) if won else unavailable)
            state(key, 2, "race-sku", 5, 1, moved=won)
