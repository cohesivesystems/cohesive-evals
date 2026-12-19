"""Qualify independent subscriptions over the installed warehouse feed on restored cutover stores."""
import argparse
from pathlib import Path
import sys

from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import run

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "reassignment/lean-rust"))
from qualify_moves import Service, commit_fault, cutover, equal, moves, oracle, restored, search

SDK = "23a0480e8410dee6fa4ddec74fe33073ce52b7fb"
DEPLOYED = HERE.parent / "deployed.sql"
ENTRIES = [cutover.HERE / "Cutover.lean", HERE / "Index.lean", HERE / "ReviewsOnly.lean", HERE / "Reviews.lean"]
LINE = dict(id="warehouse/line", revision=1)
OUTBOX = {"picking_line": dict(subject=LINE, config=dict(table="warehouse_line_events",
                                                        identity="event_id", before="previous_line",
                                                        after="current_line"))}
INBOX = {"picking_line": dict(subject=LINE, config=dict(poll="index_warehouse_line_events",
                                                       table="pick_dirty", key="location"))}
QUEUE = "CREATE TABLE pick_dirty(location text PRIMARY KEY);"
PENDING = """
    SELECT count(*) FROM warehouse_line_events e WHERE NOT EXISTS (
        SELECT FROM cohesive.stream_seen r
        WHERE r.subscriber='warehouse/reassignments' AND r.id=e.event_id)
"""
INDEXED = """SELECT NOT EXISTS (SELECT event_id FROM warehouse_line_events
             EXCEPT SELECT event_id FROM index_line_receipts)"""
TRIGGERS = """SELECT pg_get_triggerdef(oid) FROM pg_trigger
              WHERE tgrelid='picking_line'::regclass AND NOT tgisinternal ORDER BY tgname"""


def reviews_only(session, sdk):
    """Read existing history without any search objects, connection or consumer."""
    session.condition = "outbox-only"
    app = Service(session, sdk, "reviews_only", "ReviewsOnly")
    app.sql((cutover.TASKS / "ranked/writer.sql").read_text() + """
        CREATE TABLE warehouse_line_events(event_id bigint PRIMARY KEY, previous_line jsonb, current_line jsonb);
        INSERT INTO warehouse_line_events VALUES (41,
            '{"id":"P020-0","order_id":"P020","sku":"x","quantity":1}',
            '{"id":"P020-0","order_id":"P001","sku":"x","quantity":1}');
    """)
    app.seed(dict(orders=[], inventory=[], reservations=[]))
    pin = app.pin()
    equal("outbox-only", OUTBOX, pin["outboxes"])
    equal("no-search", [], [k for k in ("pagePublication", "pageImpact", "pageInboxes") if k in pin])
    expected = [dict(id="41", lineId=moves.LINE, previousOrderId=moves.OLD, orderId=moves.NEW)]
    with app.serve():
        moves.eventually("preexisting-review", lambda: app.get("/fulfillment-reviews"), (200, expected))
        return app.get("/fulfillment-reviews")[1]


def template(session, sdk, port, model):
    """Ask the SDK for its exact storage pin in an isolated empty installation."""
    app = Service(session, sdk, model.lower() + "_pin", model)
    app.env["COHESIVE_RESOURCE_search"] = port
    app.sql((cutover.TASKS / "ranked/writer.sql").read_text() + QUEUE + DEPLOYED.read_text())
    app.seed(dict(orders=[], inventory=[], reservations=[]))
    return app


def install(session, sdk, app, port, scripts):
    """Establish the inherited index before attaching consumers, retaining the original SQL objects."""
    session.condition = "index-only"
    index = template(session, sdk, port, "Index")
    app.sql(QUEUE + DEPLOYED.read_text())
    old, pinned = app.pin(), index.pin()
    equal("inbox-only", INBOX, pinned["pageInboxes"])
    equal("index-only-delta", old, {k: v for k, v in pinned.items() if k not in ("pageImpact", "pageInboxes")})
    cutover.migrate(app, old, pinned)
    app.sql(scripts["impact"].read_text())
    app.model = index.model
    with app.serve():
        equal("no-review-route", 404, app.get("/fulfillment-reviews")[0])
        moves.change(session.container, moves.OLD, moves.NEW, rollback=True)
        equal("rollback", "0", app.sql("SELECT count(*) FROM warehouse_line_events"))
        moves.change(session.container, moves.OLD, moves.OLD)
        cutover.eventually(app, INDEXED)
        previous = app.sql("SELECT event_id FROM index_line_receipts")
        equal("existing-receipt", True, previous.isdigit())
    triggers = app.sql(TRIGGERS)
    equal("external-capture", True, "pick_line_change" in triggers and "cohesive_invalidate" not in triggers)
    session.condition = "add-subscriptions"
    reviews = template(session, sdk, port, "Reviews")
    target = reviews.pin()
    equal("same-outbox", OUTBOX, target["outboxes"])
    equal("only-review-bindings", pinned, {k: v for k, v in target.items()
                                           if k not in ("externalStreams", "subscriptions", "outboxes")})
    equal("shared-projection", 1, len(target["externalStreams"]))
    cutover.migrate(app, pinned, target)
    for _ in range(2):
        app.sql(scripts["changes"].read_text())
    app.model = reviews.model
    equal("identical-triggers", triggers, app.sql(TRIGGERS))
    equal("receipt-preserved", previous, app.sql("SELECT event_id FROM index_line_receipts"))
    return previous


def independent(app, db, baseline):
    """Force a multi-batch catch-up and prove replay preserves both subscribers and source IDs."""
    with app.serve():
        equal("archive-still-paused", (200, []), app.get("/archive"))
        # The review subscriber must advance through insertions, deletions and
        # unchanged updates without inventing any additional review entries.
        app.sql("""
            INSERT INTO picking_line VALUES ('temporary','P020','x',1);
            DELETE FROM picking_line WHERE id='temporary';
            DO $$ BEGIN FOR i IN 1..65 LOOP
                UPDATE picking_line SET order_id=order_id WHERE id='P020-0';
            END LOOP; END $$;
        """)
        cutover.eventually(app, f"SELECT ({PENDING})=0")
        cutover.eventually(app, INDEXED)
        total = int(app.sql("SELECT count(*) FROM warehouse_line_events"))
        equal("multi-batch", True, total > 64)
        equal("no-spurious-reviews", baseline, moves.reviews(app))
        equal("archive-paused", (200, []), app.get("/archive"))
        equal("resume-archive", 200, app.request("POST", "/archive-control/resume")[0])
        moves.eventually("archive-catchup", lambda: app.get("/archive"), (200, baseline))
        ids = app.sql("""
            SELECT event_id FROM warehouse_line_events WHERE previous_line IS NOT NULL
              AND current_line IS NOT NULL AND previous_line->>'order_id' <> current_line->>'order_id'
            ORDER BY event_id
        """).splitlines()
        equal("source-ids", ids, [row["id"] for row in baseline])
        equal("one-copy", len(ids), int(app.sql("SELECT count(*) FROM cohesive.stream_events")))
        equal("pause-archive", 200, app.request("POST", "/archive-control/pause")[0])
        equal("replay-archive", 202, app.request("POST", "/archive-control/replay")[0])
        equal("replay-isolated", str(total), app.sql("SELECT count(*) FROM cohesive.stream_seen"))
        equal("preserved-visibility", (200, baseline), app.get("/archive"))
        moves.change(db, moves.NEW, moves.OLD)
        moves.eventually("fourth-review", lambda: len(moves.reviews(app)), 4)
        equal("paused-after-replay", (200, baseline), app.get("/archive"))
    with app.serve():
        equal("resume-archive", 200, app.request("POST", "/archive-control/resume")[0])
        current = moves.reviews(app)
        moves.eventually("stable-replayed-ids", lambda: app.get("/archive"), (200, current))
        cutover.eventually(app, INDEXED)
        equal("caught-up", str(2 * (total + 1)), app.sql("SELECT count(*) FROM cohesive.stream_seen"))
        return dict(sourceIds=ids, retained=total + 1, replayed=current)


def qualify(session, sdk, checkpoint, prior, scripts, *, fault=False):
    """Run the original grader or the deferred-commit failure from a fresh paired restore."""
    with restored(session, sdk, checkpoint, prior) as (app, node, port):
        previous = install(session, sdk, app, port, scripts)
        if fault:
            session.condition = "commit-failure"
            return commit_fault(app, session.container, pending_sql=PENDING)
        session.condition = "inherited-outbox"
        with app.serve():
            equal("pause-archive", 200, app.request("POST", "/archive-control/pause")[0])
        result = moves.exercise(app, session.container)
        session.condition = "independent-archive"
        archive = independent(app, session.container, result["items"])
        version = search.request(node, "/warehouse-pick-pages/_doc/H")[1]["_version"]
        equal("quiet-page", prior["stores"]["versions"]["H"], version)
        return dict(existingReceipt=previous, observations=result, archive=archive, quietVersion=version)


def main():
    """Check build and checkpoint provenance before retaining any observations."""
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
        raise ValueError("Expected the original paired cutover stores")
    cutover.builder.SDK = SDK
    if args.prepare:
        cutover.builder.prepare(args.prepare.resolve(), sdk)
    cutover.compile_models(sdk)
    run("lake", "build", "Examples.Reassignment", cwd=sdk / "lean", timeout=600)
    for entry in ENTRIES:
        cutover.export_model(sdk, entry)
    if sha(sdk / "Cutover.cohesive") != prior["artifact"]:
        raise ValueError("Previous artifact changed")
    info = cutover.builder.checked(sdk)
    scripts = {s: sdk / "rust/src/host/postgres" / (s + ".sql") for s in ("changes", "impact")}
    with verification_run(output, "inherited", oracle.WrongObservation) as session:
        standalone = reviews_only(session, sdk)
        result = qualify(session, sdk, checkpoint, prior, scripts)
        with verification_run(output / "fault", "inherited-fault", oracle.WrongObservation) as sibling:
            fault = qualify(sibling, sdk, checkpoint, prior, scripts, fault=True)
        equal("stable-build", info, cutover.builder.checked(sdk))
        session.report(dict(build=info, stores=prior["stores"], predecessor=cutover.SDK,
                            image=search.IMAGE, producer=sha(DEPLOYED), grader=sha(Path(moves.__file__)),
                            entries={e.name: sha(e) for e in ENTRIES},
                            models={e.stem: sha(sdk / (e.stem + ".cohesive")) for e in ENTRIES},
                            scripts={k: sha(p) for k, p in scripts.items()}, fault=fault, standalone=standalone, **result))


if __name__ == "__main__":
    main()
