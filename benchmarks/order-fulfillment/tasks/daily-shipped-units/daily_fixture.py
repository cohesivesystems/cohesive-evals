"""Exercise reporting on an isolated PostgreSQL restore and synchronize a real concurrent write."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
import time

from grade_release import command
from postgres_fixture import PostgresFixture
from sdk.replay import RuntimeFixture
from qualify_events import h1
from rollback import scalar, sql


HERE = Path(__file__).resolve().parent
EARLIER_DAY = "2027-03-31"


class DailyFixture:
    """Operate the reference schema. The independent ledger never reads these tables."""

    receipt = "applied_shipment"

    def __init__(self, db):
        """Bind a restored, disposable database for one reference or control."""
        self.db = db
        self.drop_live = False

    def inject(self, script):
        """Aim the same grader triggers at the reference's contribution receipt."""
        sql(self.db, (HERE / script).read_text().replace("@receipt", self.receipt))

    def install(self, control):
        """Enroll the retained window with writers drained and advance the trusted clock."""
        source = HERE / "conventional"
        sql(self.db, (source / "report.sql").read_text() + (source / "capture.sql").read_text())
        self.set_time("2027-04-01 23:59:59+00")
        self.drop_live = control == "drop-live"
        if control == "forget-history":
            self.inject("controls/forget-history.sql")
        sql(self.db, f"\\set day '{EARLIER_DAY}'\n" + (source / "enroll.sql").read_text())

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
        self.inject("abort.sql")
        try:
            yield
            if scalar(self.db, "SELECT is_called FROM shipment_aborted") != "t":
                raise RuntimeError("Missing commit fault witness")
        finally:
            sql(self.db, "DROP FUNCTION fail_dispatch() CASCADE")

    def replay(self):
        """Catch up using all retained facts, even those already counted."""
        sql(self.db, (HERE / "conventional/rebuild.sql").read_text())

    def clean_rebuild(self):
        """Discard only projection data before starting the clean scan."""
        sql(self.db, "TRUNCATE daily_shipped, applied_shipment")
        self.replay()

    @contextmanager
    def overlap(self):
        """Hold the backfill inside its scan until the HTTP write has returned."""
        self.inject("barrier.sql")
        if self.drop_live:
            self.inject("controls/drop-live.sql")
        with ThreadPoolExecutor(max_workers=1) as pool:
            task = pool.submit(self.clean_rebuild)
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
                if self.drop_live and scalar(self.db, "SELECT is_called FROM live_suppressed") != "t":
                    raise RuntimeError("Missing witness for the suppressed live receipt")
            finally:
                sql(self.db, "SELECT nextval('rebuild_released')")
                task.result()


class SdkDailyFixture(DailyFixture):
    """Drive the SDK operator commands and control the clock below event capture."""

    receipt = "daily_shipped__applied"

    def __init__(self, db, host):
        """Use the same binary and database for the HTTP host and operator."""
        super().__init__(db)
        self.host = host

    def install(self, control):
        """Bind once before enabling the fixture clock and optional planted fault."""
        self.replay()
        self.set_time("2027-04-01 23:59:59+00")
        sql(self.db, "ALTER TABLE cohesive_orders__events ALTER COLUMN occurred_at SET DEFAULT shipping_clock()")
        if control == "forget-history":
            self.inject("controls/sdk-forget-history.sql")
            self.clean_rebuild()
        self.drop_live = control == "drop-live"

    def operate(self, action):
        """Treat failure to run an operator command as infrastructure failure."""
        run = command(self.host, "dotnet", h1.history.DLL, action, check=False)
        if run.returncode:
            raise RuntimeError(action + " failed: " + (run.stdout + run.stderr)[-1200:])

    def replay(self):
        """Apply any unseen positions without emptying the target."""
        self.operate("catch-up-report")

    def clean_rebuild(self):
        """Ask the SDK to clear the target and process the full retained stream."""
        self.operate("rebuild-report")
