"""Restore the two cutover stores and run the serial reassignment grader on the generic Rust host."""
import argparse
from contextlib import contextmanager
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

SDK = "ca2e33a09d105bff923220a7885b2f3cd5343ed9"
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
QUEUE_EMPTY = "SELECT NOT EXISTS (SELECT FROM cohesive.stream_pending)"
REPLAY = "/warehouse-consumers/reviews/replay"


def commit_fault(app, db, *, pending_sql="SELECT count(*) FROM cohesive.stream_pending"):
    """Mirror commit_fault.py with the SDK receipt table and prove independent recovery."""
    app.sql("""
        CREATE SEQUENCE public.failed_review_commit;
        CREATE FUNCTION fail_review_commit() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN PERFORM nextval('public.failed_review_commit'); RAISE EXCEPTION 'injected failure at commit'; END $$;
        CREATE CONSTRAINT TRIGGER fail_review AFTER INSERT ON cohesive.stream_receipts
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fail_review_commit();
    """)
    with app.serve():
        moves.change(db, moves.OLD, moves.NEW)
        cutover.eventually(app, "SELECT is_called FROM public.failed_review_commit")
        for key in ("A", "B"):
            moves.eventually("independent-" + key, lambda: moves.app(app, "/locations/" + key + "/pick-list"),
                             (200, moves.wanted(key, True)))
        equal("uncommitted-review", [], moves.reviews(app))
    pending = int(app.sql(pending_sql))
    equal("pending-through-crash", 1, pending)
    app.sql("DROP TRIGGER fail_review ON cohesive.stream_receipts")
    with app.serve():
        cutover.eventually(app, f"SELECT ({pending_sql})=0")
        rows = moves.reviews(app)
        equal("one-recovered-review", 1, len(rows))
        equal("same-fact", dict(id=rows[0]["id"], lineId=moves.LINE, previousOrderId=moves.OLD,
                                orderId=moves.NEW), rows[0])
        equal("request-replay", 202, moves.app(app, REPLAY, "POST")[0])
        cutover.eventually(app, f"SELECT ({pending_sql})=0")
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
        count = int(app.sql("SELECT count(*) FROM cohesive.stream_pending"))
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
        CREATE CONSTRAINT TRIGGER delay_receipt AFTER INSERT ON cohesive.stream_receipts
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


def publications(app):
    """Fail a command at commit, then drain stock while only one subscriber is paused."""
    take = "/inventory/sku/take"
    stock = "/inventory/sku"
    control = "/reservation-control/"
    app.sql("""
        CREATE FUNCTION reject_depletion() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'injected failure after outbox insert'; END $$;
        CREATE CONSTRAINT TRIGGER rollback_publication AFTER INSERT ON cohesive.stream_events
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.stream='fulfillment/stock-depleted')
        EXECUTE FUNCTION reject_depletion();
    """)
    with app.serve():
        equal("pause-reservations", 200, app.request("POST", control + "pause")[0])
        failure = app.request("POST", take, dict(quantity=2))[0]
        equal("publication-failure", 503, failure)
        equal("stock-rolled-back", (200, dict(sku="sku", available=2)), app.get(stock))
        empty = app.sql("""
            SELECT NOT EXISTS (SELECT FROM cohesive.receipts)
               AND NOT EXISTS (SELECT FROM cohesive.stream_pending)
               AND NOT EXISTS (SELECT FROM cohesive.stream_events WHERE instance IS NOT NULL)
        """)
        equal("no-partial-publication", "t", empty)
        app.sql("DROP TRIGGER rollback_publication ON cohesive.stream_events")
        for remaining in (1, 0):
            equal("take-stock", (200, dict(sku="sku", available=remaining)),
                  app.request("POST", take, dict(quantity=1)))
        equal("domain-refusal", 409, app.request("POST", take, dict(quantity=1))[0])
        cutover.eventually(app, "SELECT count(*)=1 FROM cohesive.stream_receipts "
                                "WHERE stream='fulfillment/stock-depleted'")
        equal("paused-events", (200, []), app.get("/reservations"))
        status, drained = app.get("/depletions")
        equal("depletion-active", (200, 1), (status, len(drained)))
        equal("depletion-body", dict(id=drained[0]["id"], type="fulfillment/stock-depleted",
                                     revision=1, payload=dict(sku="sku")), drained[0])
        equal("two-pending", "2", app.sql("SELECT count(*) FROM cohesive.stream_pending"))
    with app.serve():
        equal("pause-retained", (200, []), app.get("/reservations"))
        equal("resume-publications", 200, app.request("POST", control + "resume")[0])
        cutover.eventually(app, QUEUE_EMPTY)
        status, rows = app.get("/reservations")
        equal("both-reservations", (200, 2), (status, len(rows)))
        equal("distinct-occurrences", 2, len({r["id"] for r in rows}))
        for row in rows:
            equal("reservation-body", dict(id=row["id"], type="fulfillment/stock-reserved",
                                           revision=1, payload=dict(sku="sku", quantity=1)), row)
        equal("replay-publications", 202, app.request("POST", control + "replay")[0])
        cutover.eventually(app, QUEUE_EMPTY)
        equal("same-occurrences", (200, rows), app.get("/reservations"))
        equal("independent-depletion", (200, drained), app.get("/depletions"))
    return dict(rollbackStatus=failure, noPartialPublication=empty == "t", reserved=rows, depleted=drained)


def independent_streams(session, sdk):
    """Bind image and transition streams to one coordinator without a search resource."""
    session.condition = "independent-streams"
    app = Service(session, sdk, "streams", "Streams")
    app.sql((cutover.TASKS / "ranked/writer.sql").read_text())
    app.seed(dict(orders=[], inventory=[dict(sku="sku", available=2)], reservations=[]))
    equal("without-pages", False, "pagePublication" in app.pin())
    with app.serve():
        equal("pause-sites", 200, app.request("POST", "/site-control/pause")[0])
        app.sql("""
            INSERT INTO picking_assignment VALUES ('left','A',10);
            INSERT INTO picking_line VALUES ('line','left','x',1);
            BEGIN;
            UPDATE picking_assignment SET location='B';
            UPDATE picking_line SET order_id='right';
            COMMIT;
        """)
        cutover.eventually(app, "SELECT count(*)=1 FROM cohesive.stream_receipts")
        equal("sites-paused", (200, []), app.get("/sites"))
        status, rows = app.get("/fulfillment-reviews")
        equal("stream-active", (200, 1), (status, len(rows)))
        equal("line-payload", dict(id=rows[0]["id"], lineId="line", previousOrderId="left",
                                   orderId="right"), rows[0])
    with app.serve():
        equal("paused-on-restart", (200, []), app.get("/sites"))
        equal("resume-sites", 200, app.request("POST", "/site-control/resume")[0])
        cutover.eventually(app, QUEUE_EMPTY)
        status, sites = app.get("/sites")
        equal("site-count", (200, 1), (status, len(sites)))
        equal("site-payload", dict(id=sites[0]["id"], origin="A", destination="B"), sites[0])
        equal("replay-sites", 202, app.request("POST", "/site-control/replay")[0])
        cutover.eventually(app, QUEUE_EMPTY)
        equal("site-id", (200, sites), app.get("/sites"))
        equal("line-id", (200, rows), app.get("/fulfillment-reviews"))
    session.condition = "transactional-outbox"
    events = publications(app)
    return dict(sites=sites, lines=rows, search=False, artifact=sha(app.model), events=events)


def page_routes(app, node):
    """Witness direct, then broad plus selective invalidation independently of stream delivery."""
    def versions():
        """Observe acknowledged document replacements without asking the application."""
        return {k: search.request(node, "/warehouse-pick-pages/_doc/" + k)[1]["_version"]
                for k in ("A", "B", "H")}

    settled = "SELECT published=epoch FROM cohesive.page_publication CROSS JOIN cohesive.page_epoch"
    with app.serve():
        before = versions()
        app.sql("UPDATE picking_stock SET units=1 WHERE location='B' AND sku='x'")
        cutover.eventually(app, settled)
        direct = versions()
        equal("direct-stock", ["B"], [k for k in before if before[k] < direct[k]])
        oracle.check_page(app, "B", [])
        control = "/warehouse-consumers/search/"
        equal("pause-pages", 200, app.request("POST", control + "pause")[0])
        app.sql("""
            UPDATE picking_assignment SET priority=priority+1 WHERE order_id='P001';
            UPDATE picking_stock SET units=2 WHERE location='B' AND sku='x';
        """)
        equal("paused-versions", direct, versions())
        equal("resume-pages", 200, app.request("POST", control + "resume")[0])
        cutover.eventually(app, settled)
        broad = versions()
        equal("broad-before-selective", True, all(broad[k] > direct[k] for k in direct))
    return dict(before=before, direct=direct, broad=broad)


@contextmanager
def restored(session, sdk, checkpoint, prior):
    """Restore and attest the original pair before either warehouse subscription upgrade."""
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
        yield app, node, port


def exercise(session, sdk, checkpoint, prior, scripts, *, fault=False):
    """Start fresh PostgreSQL and Elasticsearch instances for each independent schedule."""
    stores = prior["stores"]
    with restored(session, sdk, checkpoint, prior) as (app, node, port):
        session.condition = "upgrade"
        template = Service(session, sdk, "review_pin", "Reassignment")
        template.env["COHESIVE_RESOURCE_search"] = port
        template.sql((cutover.TASKS / "ranked/writer.sql").read_text())
        template.seed(dict(orders=[], inventory=[], reservations=[]))
        original, target = app.pin(), template.pin()
        equal("only-streams-and-impact-added", original,
              {k: v for k, v in target.items() if k not in ("changeStreams", "pageImpact")})
        equal("compiled-impact", {
            "picking_assignment": dict(strategy="all"),
            "picking_line": dict(strategy="through", column="order_id", parent="picking_assignment",
                                 key="order_id", page="location"),
            "picking_stock": dict(strategy="direct", column="location"),
        }, target["pageImpact"])
        cutover.migrate(app, original, target)
        for _ in range(2):
            for script in scripts:
                app.sql(script.read_text())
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
        session.condition = "impact-routes"
        versions = page_routes(app, node)
        session.condition = "pause-barrier"
        pause_barrier(app, session.container)
        return dict(observations=result, replayBatch=pending, settledAtPause=True, previousStatus=404,
                    impact=target["pageImpact"], versions=versions)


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
    for entry in (cutover.HERE / "Cutover.lean", HERE / "Reassignment.lean", HERE / "Streams.lean"):
        cutover.export_model(sdk, entry)
    if sha(sdk / "Cutover.cohesive") != prior["artifact"]:
        raise ValueError("Carried deployment changed")
    info = builder.checked(sdk)
    scripts = [sdk / "rust/src/host/postgres" / name for name in ("changes.sql", "impact.sql")]
    with verification_run(output, "lean-moves", oracle.WrongObservation) as session:
        streams = independent_streams(session, sdk)
        result = exercise(session, sdk, checkpoint, prior, scripts)
        session.condition = "independent-fault-restore"
        with verification_run(output / "fault", "lean-fault", oracle.WrongObservation) as sibling:
            fault = exercise(sibling, sdk, checkpoint, prior, scripts, fault=True)
        equal("stable-build", info, builder.checked(sdk))
        session.report(dict(build=info, predecessor=prior["build"]["sdk"], stores=prior["stores"],
                            image=search.IMAGE, entry=sha(HERE / "Reassignment.lean"), migrations={p.name: sha(p) for p in scripts},
                            independent=streams, streamEntry=sha(HERE / "Streams.lean"),
                            grader=sha(HERE.parent / "verify_moves.py"), artifact=sha(sdk / "Reassignment.cohesive"),
                            priorArtifact=prior["artifact"], fault=fault, **result))


if __name__ == "__main__":
    main()
