"""Exercise reporting on an isolated PostgreSQL restore and synchronize a real concurrent write."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
import time

from grade_release import command
from postgres_fixture import PostgresFixture
from sdk.replay import RuntimeFixture
from postgres.binding import LAYOUT
from qualify_events import h1
from rollback import scalar, sql


HERE = Path(__file__).resolve().parent
EARLIER_DAY = "2027-03-31"


class DailyFixture:
    """Operate the reference schema. The independent ledger never reads these tables."""

    def __init__(self, db):
        """Bind a restored, disposable database for one reference or control."""
        self.db = db
        self.rebuild = (HERE / "rebuild.sql").read_text()

    def install(self, host, store, control):
        """Enroll the retained window with writers drained and advance the trusted clock."""
        table, key, _ = LAYOUT[store]
        capture = (HERE / "capture.sql").read_text().replace("@orders", table).replace("@id", key)
        sql(self.db, (HERE / "report.sql").read_text() + capture)
        self.set_time("2027-04-01 23:59:59+00")
        if control:
            sql(self.db, (HERE / "controls" / f"{control}.sql").read_text())
        if store == "conventional":
            script = (HERE / "conventional/enroll.sql").read_text()
            sql(self.db, f"\\set day '{EARLIER_DAY}'\n" + script)
        else:
            run = command(host, "dotnet", h1.history.DLL, "enroll-shipments", EARLIER_DAY, check=False)
            if run.returncode:
                raise RuntimeError("Enrollment failed: " + (run.stdout + run.stderr)[-1200:])

    def set_time(self, instant):
        """Change only the trusted clock. The application converts to a reporting date."""
        sql(self.db, f"""CREATE OR REPLACE FUNCTION shipping_clock() RETURNS timestamptz
                        LANGUAGE sql STABLE AS $$ SELECT TIMESTAMPTZ '{instant}' $$;""")

    def verify_recovery(self, host, store, reader):
        """Reuse H2 loss, repair and bystander checks with the new projection installed."""
        if store == "postgres":
            recovery = RuntimeFixture(self.db, store, host, reader)
        else:
            recovery = PostgresFixture(self.db, store, "stream")
        before = recovery.state()
        if len(before) != 2 or not all(before):
            raise RuntimeError("Missing recovery observations")
        # H2's additional stale-projection challenge expects that step's exact old balances.
        PostgresFixture.lose(recovery)
        for repeat in (False, True):
            recovery.restore(repeat=repeat)
            recovery.compare(before, "repeat" if repeat else "restore")

    @contextmanager
    def abort_shipment(self):
        """Refuse commit after the facts were prepared. Require proof the fault ran."""
        sql(self.db, (HERE / "abort.sql").read_text())
        try:
            yield
            if scalar(self.db, "SELECT is_called FROM shipment_aborted") != "t":
                raise RuntimeError("Missing commit fault witness")
        finally:
            sql(self.db, "DROP FUNCTION fail_dispatch() CASCADE")

    def replay(self):
        """Catch up using all retained facts, even those already counted."""
        sql(self.db, self.rebuild)

    def clear(self):
        """Discard only projection data before starting the clean scan."""
        sql(self.db, "TRUNCATE daily_shipped, applied_shipment")

    def clean_rebuild(self):
        """Rebuild on a quiescent history to expose any difference from live totals."""
        self.clear()
        self.replay()

    @contextmanager
    def overlap(self):
        """Hold the backfill inside its scan until the HTTP write has returned."""
        self.clear()
        sql(self.db, (HERE / "barrier.sql").read_text())
        with ThreadPoolExecutor(max_workers=1) as pool:
            task = pool.submit(sql, self.db, "SET application_name = 'daily-rebuild';\n" + self.rebuild)
            deadline = time.monotonic() + 12
            try:
                while scalar(self.db, "SELECT is_called FROM rebuild_entered") != "t":
                    if task.done():
                        task.result()
                        raise RuntimeError("Rebuild missed the synchronization point")
                    if time.monotonic() > deadline:
                        raise RuntimeError("Rebuild did not enter the scan")
                    time.sleep(0.05)
                yield
                if task.done():
                    raise RuntimeError("Rebuild finished before release")
            finally:
                sql(self.db, "SELECT nextval('rebuild_released')")
                task.result()
