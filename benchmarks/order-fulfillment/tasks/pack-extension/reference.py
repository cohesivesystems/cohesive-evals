"""Rehearse positive grader paths with a database control, never visible to participants."""

import json
import subprocess

from rollback import scalar


def apply(db, tables, host, key, roles=("supervisor",)):
    """Apply only evaluator-owned keys through a locked reference transaction and return its observation."""
    if roles != ("supervisor",):
        return 403, {"code": "Forbidden"}
    orders, reservations, stock, oid, _rid = tables
    statement = f"""
    DO $$
    DECLARE o record; r record; i record; code text;
    BEGIN
        CREATE TEMP TABLE result (body json);
        SELECT * INTO o FROM {orders} WHERE {oid}='{key}' FOR UPDATE;
        IF NOT FOUND THEN RETURN; END IF;
        SELECT * INTO r FROM {reservations} WHERE order_id='{key}' FOR UPDATE;
        SELECT * INTO i FROM {stock} WHERE sku=r.sku FOR UPDATE;
        IF o.status!='Packed' OR o.shipping_hold THEN code:='Ineligible';
        ELSIF r.sku IS NULL THEN code:='NoReservation';
        ELSIF (SELECT count(*) FROM {reservations} WHERE order_id='{key}')>1 THEN code:='AmbiguousReservation';
        ELSIF o.remaining<>r.quantity OR r.quantity>5 THEN code:='Ineligible';
        ELSIF r.quantity<5 AND (i.available<5-r.quantity OR i.max_per_order<5) THEN code:='StockUnavailable';
        ELSE
            IF r.quantity<5 THEN
                UPDATE {orders} SET remaining=5 WHERE {oid}='{key}';
                UPDATE {reservations} SET quantity=5 WHERE order_id='{key}';
                UPDATE {stock} SET available=available-(5-r.quantity) WHERE sku=r.sku RETURNING * INTO i;
            END IF;
            INSERT INTO result VALUES(json_build_object('id','{key}','sku',r.sku,'quantity',5,
                'remaining',5,'availableStock',i.available));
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
