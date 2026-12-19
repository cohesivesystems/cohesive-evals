"""Restore the two cutover stores and run the serial reassignment grader on the generic Rust host."""
import argparse
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import run

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "search-cutover/lean-rust"))
import run as cutover

SDK = "af8da0f83e530e8f7b8b19254fb138d16d1076bb"
oracle = cutover.oracle
search = cutover.warehouse_search
Service = cutover.Service
equal = oracle.equal


def load_grader():
    """Resolve the grader's cutover imports against the same independent page oracle."""
    spec = spec_from_file_location("moves", HERE.parent / "verify_moves.py")
    module = module_from_spec(spec)
    with patch.dict(sys.modules, verify=oracle):
        spec.loader.exec_module(module)
    return module


moves = load_grader()
QUEUE_EMPTY = "SELECT NOT EXISTS (SELECT FROM cohesive.review_pending)"
REPLAY = "/warehouse-consumers/reviews/replay"


def commit_fault(app, db):
    """Mirror commit_fault.py with the SDK receipt table and prove independent recovery."""
    app.sql("""
        CREATE SEQUENCE public.failed_review_commit;
        CREATE FUNCTION fail_review_commit() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN PERFORM nextval('public.failed_review_commit'); RAISE EXCEPTION 'injected failure at commit'; END $$;
        CREATE CONSTRAINT TRIGGER fail_review AFTER INSERT ON cohesive.reviews
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fail_review_commit();
    """)
    with app.serve():
        moves.change(db, moves.OLD, moves.NEW)
        cutover.eventually(app, "SELECT is_called FROM public.failed_review_commit")
        for key in ("A", "B"):
            moves.eventually("independent-" + key, lambda: moves.app(app, "/locations/" + key + "/pick-list"),
                             (200, moves.wanted(key, True)))
        equal("uncommitted-review", [], moves.reviews(app))
    pending = int(app.sql("SELECT count(*) FROM cohesive.review_pending"))
    equal("pending-through-crash", 1, pending)
    app.sql("DROP TRIGGER fail_review ON cohesive.reviews")
    with app.serve():
        cutover.eventually(app, QUEUE_EMPTY)
        rows = moves.reviews(app)
        equal("one-recovered-review", 1, len(rows))
        equal("same-fact", dict(id=rows[0]["id"], lineId=moves.LINE, previousOrderId=moves.OLD,
                                orderId=moves.NEW), rows[0])
        equal("request-replay", 202, moves.app(app, REPLAY, "POST")[0])
        cutover.eventually(app, QUEUE_EMPTY)
        equal("same-review", rows, moves.reviews(app))
    return dict(pendingAfterAbort=pending, searchConvergedDuringFault=True, reviewAfterReplay=rows[0])


def backlog(app, baseline):
    """Check exclusions, retained replay while paused and a backlog exceeding one delivery batch."""
    with app.serve():
        control = "/warehouse-consumers/reviews/"
        equal("method", 405, moves.app(app, control + "pause")[0])
        equal("pause", 200, moves.app(app, control + "pause", "POST")[0])
        app.sql("""
            INSERT INTO picking_line VALUES ('extra','P001','x',1);
            DELETE FROM picking_line WHERE id='extra';
            DO $$ BEGIN
              FOR i IN 1..66 LOOP
                UPDATE picking_line SET order_id=CASE order_id WHEN 'P001' THEN 'P020' ELSE 'P001' END
                WHERE id='P020-0';
              END LOOP;
            END $$;
        """)
        equal("replay-while-paused", 202, moves.app(app, REPLAY, "POST")[0])
        count = int(app.sql("SELECT count(*) FROM cohesive.review_pending"))
        equal("all-occurrences", len(baseline) + 66, count)
        equal("still-paused", baseline, moves.reviews(app))
        equal("resume", 200, moves.app(app, control + "resume", "POST")[0])
        cutover.eventually(app, QUEUE_EMPTY)
        rows = moves.reviews(app)
        equal("stable-prefix", baseline, rows[:len(baseline)])
        equal("ordered-batches", [(moves.NEW, moves.OLD), (moves.OLD, moves.NEW)] * 33,
              [(r["previousOrderId"], r["orderId"]) for r in rows[len(baseline):]])
        cutover.eventually(app, "SELECT published=epoch FROM cohesive.page_publication CROSS JOIN cohesive.page_epoch")
    return count


def pause_barrier(app, db):
    """Delay a real receipt commit and check pause returns only after that batch is visible."""
    app.sql("""
        CREATE SEQUENCE public.receipt_started;
        CREATE FUNCTION public.delay_receipt() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            PERFORM nextval('public.receipt_started');
            PERFORM pg_sleep(0.8);
            RETURN NULL;
        END $$;
        CREATE CONSTRAINT TRIGGER delay_receipt AFTER INSERT ON cohesive.reviews
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.delay_receipt();
    """)
    with app.serve():
        moves.change(db, moves.NEW, moves.OLD)
        cutover.eventually(app, "SELECT is_called FROM public.receipt_started")
        equal("commit-in-flight", "f", app.sql(QUEUE_EMPTY))
        equal("pause-barrier", 200, moves.app(app, "/warehouse-consumers/reviews/pause", "POST")[0])
        equal("settled-at-pause", "t", app.sql(QUEUE_EMPTY))
        last = moves.reviews(app)[-1]
        equal("committed-at-pause", (moves.NEW, moves.OLD), (last["previousOrderId"], last["orderId"]))


def exercise(session, sdk, checkpoint, prior, schema, *, fault=False):
    """Start fresh PostgreSQL and Elasticsearch instances for each independent schedule."""
    stores = prior["stores"]
    session.condition = "restore"
    app = Service(session, sdk, "orders", "Cutover")
    run("docker", "cp", checkpoint / "database.dump", session.container + ":/tmp/checkpoint.dump")
    app.pg("pg_restore", "--exit-on-error", "-d", app.name, "/tmp/checkpoint.dump")
    with (cutover.cluster() as (node, port),
          patch.object(moves, "serve", Service.serve),
          patch.object(oracle, "command", cutover.local_command),
          patch.object(moves, "request", lambda host, path: search.request(node, path))):
        search.restore(node, checkpoint / "search.tar.gz", stores["search"])
        app.env["COHESIVE_RESOURCE_search"] = port
        with app.serve():
            equal("no-reviews", 404, moves.app(app, "/fulfillment-reviews")[0])
            equal("publication", (200, {"state": "Active"}), moves.app(app, "/warehouse-publications"))
            for key in ("A", "B", "H"):
                page = oracle.expected(key, moved=True)
                oracle.check_page(app, key, page)
                status, doc = search.request(node, "/warehouse-pick-pages/_doc/" + key)
                equal("restore-" + key, (200, stores["versions"][key], dict(location=key, items=page)),
                      (status, doc["_version"], doc["_source"]))
        session.condition = "upgrade"
        template = Service(session, sdk, "review_pin", "Reassignment")
        template.env["COHESIVE_RESOURCE_search"] = port
        template.sql((cutover.TASKS / "ranked/writer.sql").read_text())
        template.seed(dict(orders=[], inventory=[], reservations=[]))
        original, target = app.pin(), template.pin()
        equal("only-reassignment-added", original, {k: v for k, v in target.items() if k != "reassignment"})
        cutover.migrate(app, original, target)
        for _ in range(2):
            app.sql(schema.read_text())
        app.model = template.model
        if fault:
            session.condition = "aborted-review-commit"
            return commit_fault(app, session.container)
        session.condition = "reassignment"
        result = moves.exercise(app, session.container)
        session.condition = "multi-batch-replay"
        pending = backlog(app, result["items"])
        equal("unrelated-after-batches", stores["versions"]["H"],
              search.request(node, "/warehouse-pick-pages/_doc/H")[1]["_version"])
        session.condition = "pause-barrier"
        pause_barrier(app, session.container)
        return dict(observations=result, replayBatch=pending, settledAtPause=True, previousStatus=404)


def main():
    """Validate both predecessor digests and the pinned build before retaining a report."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("sdk", "checkpoint", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--prepare", type=Path)
    args = parser.parse_args()
    sdk, checkpoint, output = args.sdk.resolve(), args.checkpoint.resolve(), args.output.resolve()
    report = read_json(checkpoint / "report.json")
    prior = report["conditions"]
    if (not report["passed"] or prior["build"]["sdk"] != cutover.SDK or prior["image"] != search.IMAGE
            or prior["stores"]["database"] != sha(checkpoint / "database.dump")):
        raise ValueError("Expected both stores from the pinned cutover")
    builder = cutover.builder
    builder.SDK = SDK
    if args.prepare:
        builder.prepare(args.prepare.resolve(), sdk)
    cutover.compile_models(sdk)
    run("lake", "build", "Examples.Reassignment", cwd=sdk / "lean", timeout=600)
    for entry in (cutover.HERE / "Cutover.lean", HERE / "Reassignment.lean"):
        cutover.export_model(sdk, entry)
    if sha(sdk / "Cutover.cohesive") != prior["artifact"]:
        raise ValueError("Carried deployment changed")
    info = builder.checked(sdk)
    schema = sdk / "rust/src/host/postgres/reassignment.sql"
    with verification_run(output, "lean-moves", oracle.WrongObservation) as session:
        result = exercise(session, sdk, checkpoint, prior, schema)
        session.condition = "independent-fault-restore"
        with verification_run(output / "fault", "lean-fault", oracle.WrongObservation) as sibling:
            fault = exercise(sibling, sdk, checkpoint, prior, schema, fault=True)
        equal("stable-build", info, builder.checked(sdk))
        session.report(dict(build=info, predecessor=prior["build"]["sdk"], stores=prior["stores"],
                            image=search.IMAGE, entry=sha(HERE / "Reassignment.lean"), migration=sha(schema),
                            grader=sha(HERE.parent / "verify_moves.py"), artifact=sha(sdk / "Reassignment.cohesive"),
                            priorArtifact=prior["artifact"], fault=fault, **result))


if __name__ == "__main__":
    main()
