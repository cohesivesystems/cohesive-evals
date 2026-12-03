"""Force a review delivery to abort on commit while the independent search consumer remains live."""
import argparse
import json
from pathlib import Path

from verify_moves import (HERE, LINE, OLD, NEW, app, carried_database, change, compiled_host,
                          equal, request, reviews, serve, sql, warehouse_search, wanted)
from replay_fault import eventually
from rollback import scalar


def exercise(work, archive):
    """Restore both stores and verify pending delivery, exact review identity and independent search recovery."""
    checkpoint = json.loads((archive / "checkpoint.json").read_text())
    with compiled_host(work) as (host, build):
        build.check_returncode()
        with carried_database(host, archive / "database.dump", checkpoint["databaseSha256"]) as db, warehouse_search(
                host, archive=archive / "search.tar.gz", digest=checkpoint["searchSha256"]):
            sql(db, (work / "review.sql").read_text())
            sql(db, """CREATE SEQUENCE failed_review_commit;
                CREATE FUNCTION fail_review_commit() RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN PERFORM nextval('failed_review_commit'); RAISE EXCEPTION 'injected failure at commit'; END $$;
                CREATE CONSTRAINT TRIGGER fail_review AFTER INSERT ON warehouse_reviews DEFERRABLE INITIALLY DEFERRED
                FOR EACH ROW EXECUTE FUNCTION fail_review_commit();""")
            with serve(host):
                change(db, OLD, NEW)
                eventually("commit-fault-fired", lambda: scalar(db, "SELECT is_called FROM failed_review_commit"), lambda v: v == "t")
                for site in ("A", "B"):
                    eventually("independent-page-" + site, lambda: app(host, "/locations/" + site + "/pick-list"), lambda v: v == (200, wanted(site, True)))
                equal("uncommitted-review", [], reviews(host))
            equal("pending-after-crash", "1", scalar(db, "SELECT count(*) FROM review_pending"))
            sql(db, "DROP TRIGGER fail_review ON warehouse_reviews")
            with serve(host):
                rows = eventually("delivered-after-restart", lambda: reviews(host), lambda rows: len(rows) == 1)
                row = rows[0]
                equal("move", [LINE, OLD, NEW], [row["lineId"], row["previousOrderId"], row["orderId"]])
                equal("replay", 202, app(host, "/warehouse-consumers/reviews/replay", "POST")[0])
                eventually("replay-settled", lambda: scalar(db, "SELECT count(*) FROM review_pending"), lambda v: v == "0")
                equal("same-review", rows, reviews(host))
    return dict(injected="deferred constraint at review commit", pendingAfterRestart=1,
                searchConvergedDuringFault=True, reviewAfterReplay=row)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("work", "archive", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(exercise(args.work.resolve(), args.archive), indent=2) + "\n")
