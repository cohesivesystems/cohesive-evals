"""Witness stream authority independently of the reader and reducer implementations."""

from activity_checks import request
from checks import require
from grade import serve
from qualify_revisions import history
from postgres_fixture import PostgresFixture, TARGETS
from rollback import scalar, sql


class AuthorityFixture(PostgresFixture):
    """Extend the H2 schedule with read-only observations before physical repair."""

    def __init__(self, db, store, host, reader):
        """Use the same H2 database, compiled participant and authenticated reader."""
        super().__init__(db, store, "stream")
        self.host = host
        self.reader = reader
        self.rounds = []
        self.legacy_cancelled = False

    def observe(self, phase, *, gap=False):
        """Check literal balances and prove that reading cannot repair the projection."""
        before = self.versions()
        with serve(self.host):
            for key, expected in (
                ("sample", ("Cancelled", False, 0, 0)),
                ("legacy", ("Packed", True, 2, 1) if not self.legacy_cancelled else ("Cancelled", False, 0, 0)),
            ):
                label = phase + "/" + key
                status, body = request(self.host, self.reader, f"/orders/{key}/shipping")
                if gap and key == "sample":
                    require(label + "/invalid", status, 503)
                    continue
                state, held, remaining, released = expected
                require(label, (status, body), (200, dict(id=key, status=state, held=held,
                                                         remaining=remaining, released=released)))
            status, _ = request(self.host, self.reader, "/orders/absent/shipping")
            require(phase + "/absent", status, 404)
        require(phase + "/read-only", self.versions() == before, True)
        self.rounds.append(phase)

    def lose(self):
        """Make a plausible but wrong allowance visible, then remove both current rows."""
        self.legacy_cancelled = bool(self.positions)
        cycle = "second" if self.legacy_cancelled else "first"
        if cycle == "first":
            sql(self.db, f"""BEGIN;
                SET LOCAL session_replication_role = replica;
                UPDATE {self.table} SET released=0 WHERE {self.key}='legacy';
                COMMIT;""")
            # The inherited endpoint is a real projection-only negative control.
            with serve(self.host, dll="previous/" + history.DLL):
                status, row = request(self.host, self.reader, "/orders/legacy/shipping")
                require("control/stale-projection", (status, row), (200, dict(
                    id="legacy", status="Packed", held=True, remaining=2, released=0)))
            self.controls.append("stale-projection/incorrect-allowance")
            self.observe("stale")
        super().lose()
        self.observe(cycle + "/missing")

    def inspect_events(self):
        """Pin the physical event contract separately from public shipping observations."""
        actual = scalar(self.db, f"""
            SELECT subject, position, kind, units,
                (image ?| ARRAY['remaining','released','shipping_hold','status',
                    'cancelled_units','cancelled_remainder','private_note'])
            FROM order_recovery WHERE subject IN {TARGETS} AND position > 1
            ORDER BY subject, position
        """)
        require("event-facts", actual.splitlines(), [
            "legacy|2|RemainderCancelled|2|f",
            "sample|2|UnitsShipped|1|f",
            "sample|3|RemainderCancelled|2|f",
        ])
        # A valid opening and final event are insufficient evidence of a complete stream.
        sql(self.db, """BEGIN;
            SET LOCAL session_replication_role = replica;
            DELETE FROM order_recovery WHERE subject='sample' AND position=2;
            COMMIT;""")
        self.observe("interior-gap", gap=True)

    def alternate_shipments(self):
        """Change only the stream in this discarded copy and require different live answers."""
        # Replace the corrupted tail with two different intact shipment prefixes.
        # Leave the current order and public audit at Cancelled throughout.
        sql(self.db, """BEGIN;
            SET LOCAL session_replication_role = replica;
            DELETE FROM order_recovery WHERE subject='sample' AND position=3;
            INSERT INTO order_recovery VALUES ('sample', 2, 'UnitsShipped', 1, '{}');
            COMMIT;""")
        for units, remaining, released in ((1, 2, 1), (2, 1, 0)):
            if units == 2:
                sql(self.db, """BEGIN;
                    SET LOCAL session_replication_role = replica;
                    UPDATE order_recovery SET units=2 WHERE subject='sample' AND position=2;
                    COMMIT;""")
            self.observe_prefix(units, remaining, released)

    def observe_prefix(self, units, remaining, released):
        """Keep the alternate-prefix observations independent of stream representation."""
        label = f"stream-only/{units}"
        before = self.versions()
        with serve(self.host):
            observed = request(self.host, self.reader, "/orders/sample/shipping")
            require(label, observed, (200, dict(id="sample", status="Packed", held=True,
                                               remaining=remaining, released=released)))
        require(label + "/read-only", self.versions() == before, True)
        self.rounds.append(label)
