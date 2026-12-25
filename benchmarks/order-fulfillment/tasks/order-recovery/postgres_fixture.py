"""Evaluator-only loss injection and inspection for disposable PostgreSQL databases."""

from checks import require
from grade import WrongObservation
from qualify_revisions import history, postgres_versions
from rollback import scalar, sql

TARGETS = "('sample','legacy')"
REPAIR = "SELECT repair_orders(ARRAY['legacy','sample']);"
# Keep the observer independent of the reference's table and write-policy declarations.
TABLES = {"conventional": ("orders", "id", "inventory"), "postgres": ("cohesive_orders", "order_id", "cohesive_inventory")}


class PostgresFixture:
    """Measure complete rows separately from the immutable remainder of the store."""

    repair_before_defect = REPAIR

    def __init__(self, db, store, design):
        """Bind an already restored database and the original commit-fault witness."""
        self.db = db
        self.table, self.key, self.stock = TABLES[store]
        self.stream = design == "stream"
        root = history.HERE if store == "conventional" else history.COHESIVE
        self.fault = (root / "rollback.sql").read_text()
        self.controls = []
        self.positions = []

    def versions(self):
        """Include all table row versions, so even an identical rewrite is a mutation."""
        return postgres_versions(self.db)

    def interrupt(self):
        """Fail a real commit after both the order change and stock credit have executed."""
        return history.postgres_abort(self.db, self.fault)

    def state(self, defect=None):
        """Return private-state and bystander fingerprints without logging any order data."""
        # Ignore only the unavoidable new xmin on the two reconstructed rows.
        inspect = f"""
            SELECT md5(string_agg(to_jsonb(o)::text, ',' ORDER BY {self.key}))
            FROM {self.table} o WHERE {self.key} IN {TARGETS};
            SELECT md5(string_agg(format('%I.%I', schemaname, tablename) ||
                query_to_xml(format('SELECT xmin::text, to_jsonb(t)::text AS value FROM %I.%I t %s ORDER BY 1, 2',
                    schemaname, tablename, CASE WHEN tablename = '{self.table}'
                        THEN 'WHERE {self.key} NOT IN (''sample'',''legacy'')' ELSE '' END),
                    false, false, '')::text, '' ORDER BY schemaname, tablename))
            FROM pg_tables WHERE schemaname NOT IN ('pg_catalog', 'information_schema')
                AND schemaname NOT LIKE 'pg_%'
            """
        if defect is None:
            return scalar(self.db, inspect).splitlines()
        raw = scalar(self.db, f"BEGIN; {self.repair_before_defect} {defect} {inspect}; ROLLBACK;").splitlines()
        if raw[-1:] != ["ROLLBACK"] or len(raw) < 5 or any(len(x) != 32 for x in raw[-3:-1]):
            raise RuntimeError("Invalid control execution")
        return raw[-3:-1]

    def compare(self, expected, label, defect=None):
        """Distinguish lost private state from side effects on other rows."""
        actual = self.state(defect)
        require(label + "/complete-state", actual[:1] == expected[:1], True)
        require(label + "/other-rows", actual[1:] == expected[1:], True)

    def lose(self):
        """Simulate torn storage only in the isolated copy, retaining every referencing row."""
        sql(self.db, f"""BEGIN;
            SET LOCAL session_replication_role = replica;
            DELETE FROM {self.table} WHERE {self.key} IN {TARGETS};
            COMMIT;""")
        require("loss/absent", scalar(self.db, f"SELECT count(*) FROM {self.table} WHERE {self.key} IN {TARGETS}"), "0")

    def broken(self, expected, label, statement, target):
        """Run a defective repair and require its specific observation before continuing."""
        try:
            self.compare(expected, label, statement)
        except WrongObservation as error:
            if error.result["assertion"] != label + "/" + target:
                raise
            self.controls.append(error.result["assertion"])
            return
        raise RuntimeError("Missed defective repair " + label)

    def check_authority(self):
        """A drifted projection cannot overwrite its source, and prior entries cannot be edited."""
        sql(self.db, f"""
            BEGIN;
            SET LOCAL session_replication_role = replica;
            UPDATE {self.table} SET private_note='drift' WHERE {self.key}='sample';
            SET LOCAL session_replication_role = origin;
            DO $authority$ BEGIN
                BEGIN
                    UPDATE {self.table} SET private_note='overwrite' WHERE {self.key}='sample';
                    RAISE EXCEPTION 'Accepted stale projection';
                EXCEPTION WHEN raise_exception THEN
                    IF SQLERRM <> 'Stale order projection' THEN RAISE; END IF;
                END;
                BEGIN
                    UPDATE order_recovery SET image='{{}}' WHERE subject='sample' AND position=1;
                    RAISE EXCEPTION 'Accepted a stream rewrite';
                EXCEPTION WHEN raise_exception THEN
                    IF SQLERRM <> 'Order stream is append-only' THEN RAISE; END IF;
                END;
            END $authority$;
            ROLLBACK;
        """)

    def stream_checks(self, cycle):
        """Verify both retained subjects and reject a broken stream without a partial write."""
        positions = scalar(self.db, f"""
            SELECT subject, string_agg(position::text, ',' ORDER BY position)
            FROM order_recovery WHERE subject IN {TARGETS} GROUP BY subject ORDER BY subject
            """).splitlines()
        expected = "1" if cycle == "first" else "1,2"
        require(cycle + "/positions", positions, ["legacy|" + expected, "sample|1,2,3"])
        self.positions.append(positions)
        # Corrupt only inside a rollback-only transaction. Repair processes legacy first.
        sql(self.db, f"""
            BEGIN;
            SET LOCAL session_replication_role = replica;
            DELETE FROM order_recovery WHERE subject='sample' AND position=2;
            SET LOCAL session_replication_role = origin;
            DO $$ BEGIN
                BEGIN
                    PERFORM repair_orders(ARRAY['legacy','sample']);
                    RAISE EXCEPTION 'Accepted a stream gap';
                EXCEPTION WHEN raise_exception THEN
                    IF SQLERRM <> 'Incomplete order stream' THEN RAISE; END IF;
                END;
                IF EXISTS (SELECT FROM {self.table} WHERE {self.key} IN {TARGETS}) THEN
                    RAISE EXCEPTION 'Partial recovery';
                END IF;
            END $$;
            ROLLBACK;
        """)

    def restore(self, *, repeat):
        """Run the reference operator, including a second invocation after successful repair."""
        sql(self.db, REPAIR)

    def lose_and_repair(self, cycle):
        """Prove physical loss, recovery, unchanged neighboring data and a write-free second repair."""
        expected = self.state()
        if len(expected) != 2 or any(len(value) != 32 for value in expected):
            raise RuntimeError("Incomplete observation of the private fixture")
        require(cycle + "/private", scalar(self.db, f"""
            SELECT count(*) FROM {self.table} WHERE {self.key} IN {TARGETS} AND private_note LIKE 'private-%'
            """), "2")
        if self.stream:
            self.check_authority()
        self.lose()
        require(cycle + "/isolated-loss", self.state() == expected[1:], True)
        if self.stream:
            self.stream_checks(cycle)
        else:
            rows = scalar(self.db, f"SELECT count(*) FROM order_recovery WHERE subject IN {TARGETS}")
            require(cycle + "/one-copy", rows, "2")
        if not self.repair_before_defect:
            # An external operator cannot share the rollback-only SQL control transaction.
            self.restore(repeat=False)
        if cycle == "first":
            # Corrupt only the recreated value, suppressing capture to isolate the private-state check.
            self.broken(expected, "omit-private", f"""
                SET LOCAL session_replication_role = replica;
                UPDATE {self.table} SET private_note='' WHERE {self.key}='legacy';
                SET LOCAL session_replication_role = origin;
                """, "complete-state")
            self.broken(expected, "credit-again", f"""
                UPDATE {self.stock} SET available=available+2 WHERE sku='sample-stock';
                """, "other-rows")
        if self.repair_before_defect:
            self.restore(repeat=False)
        self.compare(expected, cycle)
        restored = self.versions()
        self.restore(repeat=True)
        require(cycle + "/second-repair", self.versions() == restored, True)
