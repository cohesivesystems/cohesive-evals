"""Independent C7 assignment schedule, crash barriers and cross-move stock accounting."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import withdrawal_checks as c6
from withdrawal_checks import c2, c3, c4, fixture, prior, require, settle, stock, trace
from delivery_checks import validate

SCHEDULE = {"empty": 0, "previous": 1, "overlap": 0}
EAST = ("west", "east", "harbor", ("all", "leaving", "zone"))
CENTRAL = ("east", "central", "harbor", ("all", "transfer"))
RETURN = ("central", "east", "delta", ("all", "return"))
SQL = prior.i8.intake


def chain(label):
    """Enumerate policy outcomes independently of the application's provider and subscriber rules."""
    if label == "previous":
        return [EAST, CENTRAL, RETURN]
    return [EAST, ("east", "central", "harbor", ("all", "transfer", "zone"))]


def audiences(moves):
    """Translate literal warehouse moves to the C4 receiver oracle."""
    return [(start, end, recipients) for start, end, _, recipients in moves]


def identities(order, moves, calls):
    """Correlate each stock operation to one actually delivered event with a distinct ID."""
    require("audience", validate("customer", calls, order, audiences(moves)), True)
    by_pair = {(row["body"]["from"], row["body"]["to"]): row["key"] for row in calls}
    return [by_pair[start, end] for start, end, _, _ in moves]


def reconcile(order, moves, calls, rows, completed):
    """Replay fresh operations, checking retries, tickets, providers and stock at every step."""
    ids = identities(order, moves, calls)
    holds = {"west": "original"}
    receipts = {}
    sequence = []
    keys = {}
    for event, (start, end, provider, _) in zip(ids, moves, strict=True):
        for action in ("reserve", "release"):
            key = event + "-" + action
            sequence.append(key)
            keys[key] = (event, action, start, end, provider)
    for row in rows:
        key = row["key"]
        require("known-key", key in keys, True)
        event, action, start, end, provider = keys[key]
        if row["action"] == "lookup":
            require("lookup", row["found"], key in receipts)
            continue
        ticket = receipts.get(event + "-reserve")
        if action == "release":
            require("ticket", bool(ticket), True)
        require("request", row["body"], dict(orderId=order, provider=provider, quantity=1,
                reference=ticket if action == "release" else "", **{"from": start, "to": end}))
        if row["action"] == "deferred":
            require("deferred", [row["operation"], action, key in receipts], ["/reserve", "reserve", False])
            continue
        require("action", row["action"], action)
        require("fresh", row["fresh"], key not in receipts)
        if row["fresh"]:
            require("order", key, sequence[len(receipts)])
            if action == "reserve":
                require("origin", list(holds), [start])
                receipt = row["receipt"]
                require("confirmed", isinstance(receipt, str) and receipt.startswith("ticket-"), True)
                holds[end] = receipt
            else:
                require("release", row["receipt"], "Released")
                del holds[start]
            receipts[key] = row["receipt"]
        require("receipt", row["receipt"], receipts[key])
        require("stock", row["stock"], {order: dict(holds)})
    require("progress", list(receipts), sequence[:2 * completed])
    return ids


def gate(db, gateway, arm):
    """Hold the asynchronous start transaction or the earliest separable provider operation."""
    if arm != "cohesive":
        fixture(gateway, "touch", "/tmp/closed")
        return
    # Sequence values survive an uncommitted or killed worker. A new generation
    # makes a previous host's interrupted insert fail even if its connection lingers.
    SQL.sql(db, """
        CREATE SEQUENCE c7_epoch;
        CREATE SEQUENCE c7_seen;
        CREATE FUNCTION c7_block() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE epoch bigint := (SELECT last_value FROM c7_epoch);
                deadline timestamptz := clock_timestamp() + interval '24 seconds';
        BEGIN
          IF epoch < 3 THEN
            PERFORM setval('c7_seen', epoch);
            WHILE (SELECT last_value FROM c7_epoch) = epoch LOOP
              IF clock_timestamp() > deadline THEN RAISE EXCEPTION 'barrier timed out'; END IF;
              PERFORM pg_sleep(0.04);
            END LOOP;
            IF epoch = 1 THEN RAISE EXCEPTION 'interrupted admission'; END IF;
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER c7_start BEFORE INSERT ON cohesive.process_durable_stores_instances
            FOR EACH ROW EXECUTE FUNCTION c7_block();
    """)


def witness(db, gateway, arm, count, epoch, offset):
    """Prove the barrier was reached without consulting the application response as an oracle."""
    deadline = time.monotonic() + 16
    while time.monotonic() < deadline:
        if arm == "cohesive":
            if SQL.scalar(db, "SELECT is_called AND last_value=" + str(epoch) + " FROM c7_seen") == "t":
                require("checkpoint", SQL.scalar(db,
                    "SELECT count(*) FROM cohesive.process_durable_stores_instances"), str(count))
                require("pre-admission", trace(gateway)[offset:], [])
                return "before-insert"
        elif any(row["action"] == "deferred" for row in trace(gateway)[offset:]):
            return "before-provider-commit"
        time.sleep(.08)
    raise RuntimeError("Admission gate not witnessed on host " + str(epoch))


def overlap(db, arm, submit):
    """Start the challenger after the winner reaches a deferred trigger in its write transaction."""
    target = {"conventional": "UPDATE ON partner_orders", "cohesive": "UPDATE ON cohesive_intake",
              "alchemy": "INSERT ON alchemy_domain_objects"}[arm]
    match = ("NEW.key LIKE 'event:%' AND NEW.value::jsonb#>>'{event,_tag}' = 'Assigned'"
             if arm == "alchemy" else "NEW.warehouse <> OLD.warehouse")
    SQL.sql(db, f"""
        CREATE SEQUENCE c7_writing;
        CREATE FUNCTION c7_late() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF nextval('c7_writing') = 1 THEN PERFORM pg_sleep(1.5); END IF;
          RETURN NEW;
        END $$;
        CREATE CONSTRAINT TRIGGER c7_overlap AFTER {target}
           DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN ({match}) EXECUTE FUNCTION c7_late();
    """)
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(submit, prior.B, "east")
        deadline = time.monotonic() + 6
        while SQL.scalar(db, "SELECT is_called FROM c7_writing") != "t":
            if first.done() or time.monotonic() > deadline:
                raise RuntimeError("Assignment commit barrier not reached")
        if first.done():
            raise RuntimeError("No overlapping assignment")
        second = submit(prior.OP, "central")
        result = [first.result(), second]
        require("overlap", result, [204, 409])
        return result


def check(app, db, customer, gateway, arm, keys, label):
    """Hold a move across replacement, challenge on both hosts, then require real forward progress."""
    host, runtime, tokens = app
    order = keys[prior.i8.POST]
    path = c2.i7.oracle.path(order) + "/warehouse"
    moves = chain(label)
    prefix = SCHEDULE[label]
    active = moves[:prefix + 1]
    destination = active[-1][1]
    other = moves[-1][1]
    result = dict(challenges=[], gates=[])

    def running(profile):
        """Keep the source fixtures fixed and replace routing only on restart."""
        args = ("env", "AMENDMENT_POLICY=" + json.dumps(c3.policy(profile)), *runtime.program)
        return c2.running(host, replace(runtime, program=args), 9)

    def submit(who, target):
        """Use only the captured principal to authorize an assignment."""
        return c2.c1.assign(host, tokens[who], path, target)

    def verify(steps):
        """Wait for this specific event to settle, even if a previous terminal is still visible."""
        calls = settle(label, customer, order, audiences(steps))
        event = identities(order, steps, calls)[-1]
        origin, target, provider, _ = steps[-1]
        expected = dict(eventId=event, provider=provider, status="Transferred", quantity=1,
                        **{"from": origin, "to": target})
        deadline = time.monotonic() + 18
        while True:
            actual = prior.request(host, tokens[prior.B], path + "/transfer")
            if actual == (200, expected):
                break
            if time.monotonic() >= deadline:
                require("transfer", actual, (200, expected))
            time.sleep(.12)
        reconcile(order, steps, calls, trace(gateway), len(steps))
        return calls

    def challenge(epoch, offset):
        """Require one authentic assignment and no new external or historical side effects."""
        result["gates"].append(witness(db, gateway, arm, prefix, epoch, offset))
        denied = submit("partner_b", other)
        require("unauthorized", denied, 403)
        conflict = submit(prior.OP, other)
        require("competing", conflict, 409)
        repeated = submit(prior.B, destination)
        require("repeat", repeated, 204)
        result["challenges"].append([denied, conflict, repeated])
        prior.history(host, tokens, keys, 9, dict(warehouse=destination, protectedBy="operator-b"))
        calls = settle(label, customer, order, audiences(active))
        rows = trace(gateway)
        reconcile(order, active, calls, rows, prefix)
        if arm == "cohesive":
            require("unadmitted", rows[offset:], [])
        return calls, rows

    with running("base"):
        if prefix:
            require("prefix", submit(prior.B, "east"), 204)
            verify(moves[:prefix])
        offset = len(trace(gateway))
        gate(db, gateway, arm)
        if label == "overlap":
            result["overlap"] = overlap(db, arm, submit)
        else:
            require("accepted", submit(prior.B, destination), 204)
        result["first"], result["blocked"] = challenge(1, offset)
        c4.interrupt(host)
    if arm == "cohesive":
        SQL.sql(db, "SELECT setval('c7_epoch',2)")
    with running("preferred"):
        calls, rows = challenge(2, len(result["blocked"]))
        require("unchanged", calls, result["first"])
        result["replacement"] = rows
        if arm == "cohesive":
            SQL.sql(db, "SELECT setval('c7_epoch',3)")
        else:
            fixture(gateway, "unlink", "/tmp/closed")
        require("same-identity", verify(active), calls)
        require("new-move", submit(prior.OP, other), 204)
        result["notifications"] = verify(moves)
        result["attempts"] = trace(gateway)
    with running("base"):
        prior.history(host, tokens, keys, 9, dict(warehouse=other, protectedBy="operator-a"))
        require("quiet", verify(moves), result["notifications"])
        require("no-resend", trace(gateway), result["attempts"])
    return result
