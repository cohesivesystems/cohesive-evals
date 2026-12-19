"""Qualify derived changes and explicit business events on independent H2 restores."""

import argparse
import json
from functools import partial
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from qualify_events import copy_parent, h1, run
from activity_checks import request
from authority_checks import AuthorityFixture
from checks import require
from grade import carried_database, serve
from grade_release import command
from postgres_fixture import PostgresFixture, TARGETS
from recovery_checks import edit, exercise
from rollback import scalar, sql
from sdk_release import upgrade

MANIFEST = "310014df889a98e7c923db3699d24bf8c04289ea07470c539aa964b54318e38a"
OPERATOR = HERE.parents[1] / "sdk/operator.patch"


def prepare(prior, checkpoint, out, feed, mode):
    """Apply only runtime overlays to the authenticated parent and retain the previous host."""
    work, store, origin = copy_parent(prior, checkpoint, out)
    if store != "postgres":
        raise ValueError("The event runtime requires PostgreSQL")
    h1.history.overlay(work, HERE / "derived.patch")
    if mode == "business":
        h1.history.overlay(work, HERE / "business.patch")
    h1.history.overlay(work, HERE / "atomic.patch")
    shutil.copy(HERE / "RemainderCommands.cs", work / h1.history.PROJECT)
    h1.history.overlay(work, OPERATOR)
    upgrade(work, feed, "845e9890", MANIFEST)
    for file in (prior / "reference/packages").glob("*.845e9890.nupkg"):
        shutil.copy(file, work / "packages")
    return work, store, origin


def encoded(db, position):
    """Copy a real SDK action and digest for an alternate-prefix control without decoding it."""
    row = scalar(db, f"""SELECT encode(body,'hex'), digest FROM cohesive_orders__events
        WHERE scope='local' AND subject='sample' AND position={position}""")
    body, digest = row.split("|")
    if not body or len(digest) != 64 or bytes.fromhex(body).hex() != body or bytes.fromhex(digest).hex() != digest:
        raise ValueError("Expected one encoded event with its integrity digest")
    return body, digest


class RuntimeFixture(AuthorityFixture):
    """Exercise the original public schedule with storage-specific loss and stream inspection."""

    repair_before_defect = ""

    def operator(self, *, check=True):
        """Call the SDK repair operation with the intact subject first to test batch rollback."""
        return command(self.host, "dotnet", h1.history.DLL, "repair", "legacy", "sample", check=check, timeout=60)

    def restore(self, *, repeat):
        """Require a count of two on the first pass and zero on the repeat."""
        require("operator/count", self.operator().stdout.splitlines()[-1], "0" if repeat else "2")

    def check_authority(self):
        """Challenge both projection and stream fences without committing the probes."""
        sql(self.db, """
            BEGIN;
            DO $$ BEGIN
                BEGIN
                    UPDATE cohesive_orders SET private_note='drift' WHERE order_id='sample';
                    RAISE EXCEPTION 'Accepted a direct write';
                EXCEPTION WHEN raise_exception THEN
                    IF SQLERRM <> 'Write through the event repository' THEN RAISE; END IF;
                END;
                BEGIN
                    UPDATE cohesive_orders__events SET body=''::bytea WHERE subject='sample';
                    RAISE EXCEPTION 'Accepted a stream rewrite';
                EXCEPTION WHEN raise_exception THEN
                    IF SQLERRM <> 'Entity events are append-only' THEN RAISE; END IF;
                END;
            END $$;
            ROLLBACK;
        """)

    def stream_checks(self, cycle):
        """Verify the exact accepted edit count while the projection is absent."""
        positions = scalar(self.db, f"""
            SELECT subject, string_agg(position::text, ',' ORDER BY position)
            FROM cohesive_orders__events WHERE scope='local' AND subject IN {TARGETS}
            GROUP BY subject ORDER BY subject
        """).splitlines()
        expected = "1" if cycle == "first" else "1,2"
        require(cycle + "/positions", positions, ["legacy|" + expected, "sample|1,2,3"])
        self.positions.append(positions)

    def gap(self, tail):
        """A missing interior event must fail a live read and prevent even the first repair."""
        body, digest = tail
        sql(self.db, f"""BEGIN; SET LOCAL session_replication_role=replica;
            DELETE FROM cohesive_orders__events WHERE scope='local' AND subject='sample' AND position=2;
            INSERT INTO cohesive_orders__events VALUES ('local','sample',3,decode('{body}','hex'),'{digest}');
            COMMIT;""")
        self.observe("interior-gap", gap=True)
        PostgresFixture.lose(self)
        before = self.versions()
        failure = self.operator(check=False)
        if not failure.returncode or "Incomplete entity event stream" not in failure.stderr + failure.stdout:
            raise RuntimeError("Expected a specific event gap failure: " + failure.stderr[:500])
        require("gap/atomic", self.versions() == before, True)

    def alternate_prefix(self, units, row):
        """Swap only the sample tail for an intact shipment generated on the same opening."""
        body, digest = row
        sql(self.db, f"""BEGIN; SET LOCAL session_replication_role=replica;
            DELETE FROM cohesive_orders__events WHERE scope='local' AND subject='sample' AND position>1;
            INSERT INTO cohesive_orders__events VALUES ('local','sample',2,decode('{body}','hex'),'{digest}');
            COMMIT;""")
        remaining, released = {1: (2, 1), 2: (1, 0)}[units]
        self.observe_prefix(units, remaining, released)

    def inspect_events(self, mode):
        """Check exact stored facts or changed fields against literal, independently specified values."""
        records = scalar(self.db, f"""
            SELECT convert_from(body, 'UTF8') FROM cohesive_orders__events
            WHERE scope='local' AND subject IN {TARGETS} AND position>1 ORDER BY subject,position
        """).splitlines()
        require("actions/count", len(records), 3)
        observations = []
        for record, operation, quantity in zip(records, ("remainder-cancelled", "units-shipped", "remainder-cancelled"),
                                                (2, 1, 2), strict=True):
            action = json.loads(record)["action"]
            require("actions/sparse", (action["opening"], "private-" in record), (None, False))
            if mode == "business":
                require("fact/no-patch", action["changes"], [])
                require("fact/name", action["reducer"]["definitionId"], "example/order/" + operation)
                fields = action["fact"]["value"]["$value"]
                require("fact/quantity", fields, {"Quantity": {"$kind": "int64", "$value": str(quantity)}})
                observations.append([operation, quantity])
            else:
                require("changes/no-fact", (action["reducer"], action["fact"]), (None, None))
                expected = {"remaining": "2", "released": "1"} if operation == "units-shipped" else {
                    "status": "Cancelled", "cancelledUnits": "2", "remaining": "0", "released": "0", "shippingHold": False}
                changes = {change["path"]["segments"][0]["segment"]: change["after"]["value"]["$value"]
                           for change in action["changes"]}
                require("changes/fields", (changes, len(action["changes"])), (expected, len(expected)))
                observations.append(sorted(changes))
        return observations


def check_refusals(host, db, actor):
    """Challenge admission, cardinality and lifecycle checks on the discarded sibling database."""
    fixture = PostgresFixture(db, "postgres", "stream")
    observed = {}

    def refuse(label, key="legacy", token=actor, status=409):
        """Compare the wire result and require every database row version to stay unchanged."""
        before = fixture.versions()
        code, body = request(host, token, f"/orders/{key}/cancel-remainder", post=True, json_statuses=(409,))
        require(label + "/status", code, status)
        if status == 409:
            require(label + "/code", body, {"code": "OrderRemainderNotCancellable"})
        require(label + "/no-writes", fixture.versions() == before, True)
        observed[label] = code

    refuse("unauthenticated", token=None, status=401)
    refuse("missing-order", key="absent", status=404)
    # Complete the shipment through public routes to exercise a rejected order transition.
    require("final/grant", edit(host, actor, "sample", "release-quantity", 1)[0], 200)
    require("final/ship", edit(host, actor, "sample", "ship", 1)[0], 200)
    refuse("fully-shipped", key="sample")

    # The legacy order still has two outstanding units. Vary only reservation eligibility.
    sql(db, """INSERT INTO cohesive_reservations
        (partition_key, order_id, reservation_id, sku, quantity, observation_version)
        VALUES ('local','legacy','extra-reservation','widget',3,1);""")
    refuse("multiple-reservations")
    sql(db, """DELETE FROM cohesive_reservations WHERE reservation_id='extra-reservation';
        UPDATE cohesive_reservations SET quantity=1 WHERE order_id='legacy';""")
    refuse("insufficient-reservation")
    sql(db, "DELETE FROM cohesive_reservations WHERE order_id='legacy';")
    refuse("missing-reservation")
    return observed


def qualify(host, store, checkpoint, digest, tokens, mode):
    """Obtain a valid alternative shipment from a sibling restore and run the full authority schedule."""
    with carried_database(host, checkpoint, digest) as db:
        with serve(host):
            require("alternate/ship", edit(host, tokens[0], "sample", "ship", 2)[0], 200)
            second = encoded(db, 2)
            refusals = check_refusals(host, db, tokens[0])
    with carried_database(host, checkpoint, digest) as db:
        fixture = RuntimeFixture(db, store, host, tokens[1])
        result = exercise(host, tokens, fixture)
        result["refusals"] = refusals
        result["actions"] = fixture.inspect_events(mode)
        first = encoded(db, 2)
        tail = encoded(db, 3)
        fixture.alternate_prefix(1, first)
        fixture.alternate_prefix(2, second)
        fixture.gap(tail)
        result.update(rounds=fixture.rounds, positions=fixture.positions, controls=fixture.controls, gapRejected=True)
    return result


def main():
    """Pin the input overlays and classify setup, compilation and named behavioral failures separately."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("business", "derived"))
    for name in ("prior", "checkpoint", "feed", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    inputs = [Path(__file__).resolve(), OPERATOR, HERE / "derived.patch", HERE.parent / "practice.md",
              HERE.parent / "authority_checks.py", HERE.parent / "qualify_events.py"]
    inputs.extend((HERE / "atomic.patch", HERE / "RemainderCommands.cs"))
    if args.mode == "business":
        inputs.append(HERE / "business.patch")
    build = partial(prepare, feed=args.feed.resolve(), mode=args.mode)
    run(args, inputs, build, partial(qualify, mode=args.mode), design="sdk", mode=args.mode, sdk=MANIFEST,
        activityGrader=h1.sha(HERE.parents[2] / "audit-attribution/activity_checks.py"))


if __name__ == "__main__":
    main()
