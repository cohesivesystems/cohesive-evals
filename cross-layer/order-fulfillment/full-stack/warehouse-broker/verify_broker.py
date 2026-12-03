"""Observe real Kafka records and independently check both existing warehouse consumers through relay failure."""
import argparse
from contextlib import contextmanager, nullcontext
import json
from pathlib import Path
import sys
import subprocess
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "reassignment"))
from verify_moves import OLD, NEW, LINE, app, carried_database, change, command, compiled_host, equal, request, reviews, serve, sql, warehouse_search, wanted
from warehouse_broker import TOPIC, records, rpk, warehouse_broker
from qualify import WrongObservation


def within(label, read, predicate):
    """Require the external result by the frozen five-second deadline and retain the last observation."""
    end = time.monotonic() + 5
    while True:
        observed = read()
        if predicate(observed) and time.monotonic() <= end:
            return observed
        if time.monotonic() >= end:
            raise WrongObservation(label, "expected external state within five seconds", observed)
        time.sleep(.06)


def expected_event(db):
    """Read the committed producer row independently and preserve old and new row images verbatim."""
    reply = subprocess.check_output(["docker","exec",db,"psql","-U","postgres","-d","orders","-At","-c",
        """SELECT json_build_object('eventId',event_id,'previousLine',previous_line,
        'currentLine',current_line,'locations',locations) FROM warehouse_line_events ORDER BY event_id DESC LIMIT 1"""],text=True)
    return json.loads(reply)


@contextmanager
def commit_barrier(db):
    """Own the exclusive commit gate on a separate PostgreSQL session and confirm that it holds the lock."""
    with subprocess.Popen(["docker", "exec", "-i", db, "psql", "-U", "postgres", "-d", "orders",
                           "-v", "ON_ERROR_STOP=1"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL) as connection:
        connection.stdin.write(b"SELECT pg_advisory_lock(140);\n")
        connection.stdin.flush()
        try:
            within("commit-gate", lambda: subprocess.check_output(
                ["docker", "exec", db, "psql", "-U", "postgres", "-d", "orders", "-At", "-c",
                 "SELECT count(*) FROM pg_locks WHERE locktype='advisory' AND objid=140 AND granted"], text=True).strip(),
                 lambda count: count == "1")
            yield
        finally:
            connection.stdin.close()
            connection.wait(timeout=5)


def exercise(host, db, node, prior, *, progress_table=None):
    """Interrupt the relay between its broker and PostgreSQL commits, then check recovery and stable effects."""
    def page(site, moved):
        """Compare cold product reads and the actual search document against the full ordered page."""
        target = wanted(site, moved)
        within("public-page-" + site, lambda: app(host, "/locations/" + site + "/pick-list"), lambda result: result == (200, target))
        within("index-page-" + site, lambda: request(host, "/warehouse-pick-pages/_doc/" + site)[1]["_source"]["items"], lambda rows: rows == target)

    def deliveries(event, minimum):
        """Count matching events at separate offsets and reject a substituted key or payload."""
        found = within("broker-delivery", lambda: records(node), lambda rows: sum(
            json.loads(r["value"])["eventId"] == event["eventId"] for r in rows) >= minimum)
        matched = [r for r in found if json.loads(r["value"])["eventId"] == event["eventId"]]
        for record in matched:
            equal("envelope", event, json.loads(record["value"]))
            equal("line-key", LINE, record["key"])
        return [r["offset"] for r in matched]

    quiet = prior["unrelatedVersion"]
    retained = prior["reviews"]
    if progress_table:
        # A shared advisory lock held by the grader blocks the deferred trigger at the commit boundary.
        # Use lock state only to position the fault. Kafka, HTTP and storage provide independent observations.
        if not progress_table.isidentifier():
            raise ValueError("A simple relay progress table name is required")
        sql(db, f"""CREATE FUNCTION block_relay_progress() RETURNS trigger LANGUAGE plpgsql AS $$
                    BEGIN PERFORM pg_advisory_xact_lock(140); RETURN NULL; END $$;
                    CREATE CONSTRAINT TRIGGER pause_relay AFTER INSERT OR UPDATE ON {progress_table}
                    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION block_relay_progress();""")
    with serve(host):
        equal("retained", retained, reviews(host))
        equal("empty-cutover-log", [], records(node))
        with commit_barrier(db) if progress_table else nullcontext():
            change(db, NEW, OLD, rollback=True)
            change(db, NEW, OLD)
            event = expected_event(db)
            offsets = deliveries(event, 1)
            # The caller supplies a progress barrier for implementations that declare one.
            if progress_table:
                command(host, "sh", "-ec", 'kill -KILL "$(cat /tmp/web.pid)"')
    with serve(host):
        if progress_table:
            offsets = deliveries(event, 2)
        for site in ("A","B"):
            page(site, False)
        current = within("first-new-review", lambda: reviews(host), lambda rows: len(rows) == len(retained) + 1)
        equal("original-identities", retained, current[:-1])
        equal("first-review", [LINE, NEW, OLD], [current[-1][key] for key in ("lineId","previousOrderId","orderId")])
        for consumer, src, dst, moved in (("reviews", OLD, NEW, True),("search", NEW, OLD, False)):
            equal("pause-"+consumer, 200, app(host,"/warehouse-consumers/"+consumer+"/pause","POST")[0])
            change(db,src,dst)
            deliveries(expected_event(db),1)
            if consumer=="reviews":
                page("A",moved)
                page("B",moved)
                equal("paused-reviews",current,reviews(host))
            else:
                within("independent-reviews", lambda: reviews(host), lambda rows: len(rows) == len(current)+1)
                page("A",not moved)
                page("B",not moved)
            equal("resume-"+consumer,200,app(host,"/warehouse-consumers/"+consumer+"/resume","POST")[0])
            current=within("resumed-reviews",lambda:reviews(host),lambda rows:len(rows)==len(current)+1)
            equal("serial-move",[LINE,src,dst],[current[-1][key] for key in ("lineId","previousOrderId","orderId")])
            page("A",moved)
            page("B",moved)
        equal("quiet-H",quiet,request(host,"/warehouse-pick-pages/_doc/H")[1]["_version"])
        log=records(node)
        equal("only-three-commits",3,len({json.loads(record["value"])["eventId"] for record in log}))
        groups=rpk(node,"group","list","--format","json").stdout
        for group in ("warehouse-search","fulfillment-reviews"):
            equal("broker-group-"+group,True,group in groups)
    return dict(kind="passed",originalReviewIds=[r["id"] for r in retained],newReviewIds=[r["id"] for r in current[len(retained):]],
                firstEventOffsets=offsets,unrelatedVersion=quiet,records=len(log))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("work","archive","output"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--migration",type=Path)
    parser.add_argument("--progress-table")
    args=parser.parse_args()
    try:
        facts=json.loads((args.archive/"checkpoint.json").read_text())
        with compiled_host(args.work.resolve()) as (host,build):
            if build.returncode:
                result=dict(kind="build",detail=(build.stdout+build.stderr)[-1800:])
            else:
                with carried_database(host,args.archive/"database.dump",facts["databaseSha256"]) as db, warehouse_search(
                        host,archive=args.archive/"search.tar.gz",digest=facts["searchSha256"]), warehouse_broker(host) as node:
                    if args.migration:
                        sql(db,args.migration.read_text())
                    result=exercise(host,db,node,facts,progress_table=args.progress_table)
    except WrongObservation as error:
        result=error.result
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as error:
        result=dict(kind="setup",detail=str(error))
    args.output.write_text(json.dumps(result,indent=2)+"\n")
