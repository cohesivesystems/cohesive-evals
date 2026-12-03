"""Observe real Kafka records and independently check both existing warehouse consumers through relay failure."""
import argparse
from contextlib import contextmanager, nullcontext
import json
import random
from pathlib import Path
import sys
import subprocess
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "reassignment"))
from verify_moves import OLD, NEW, LINE, app, carried_database, change, command, compiled_host, equal, request, reviews, serve, sql, warehouse_search, wanted
from warehouse_broker import TOPIC, records, rpk, warehouse_broker
from qualify import WrongObservation


def within(label, read, predicate, *, deadline=None):
    """Require the external result by the frozen five-second deadline and retain the last observation."""
    end = time.monotonic() + 5 if deadline is None else deadline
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
def commit_barrier(db, table):
    """Own the exclusive commit gate on a separate PostgreSQL session and confirm that it holds the lock."""
    with subprocess.Popen(["docker", "exec", "-i", db, "psql", "-U", "postgres", "-d", "orders",
                           "-v", "ON_ERROR_STOP=1"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL) as connection:
        connection.stdin.write(f"BEGIN; LOCK TABLE {table} IN SHARE MODE;\n".encode())
        connection.stdin.flush()
        try:
            within("commit-gate", lambda: subprocess.check_output(
                ["docker", "exec", db, "psql", "-U", "postgres", "-d", "orders", "-At", "-c",
                 f"SELECT count(*) FROM pg_locks WHERE relation='{table}'::regclass AND mode='ShareLock' AND granted"], text=True).strip(),
                 lambda count: count == "1")
            yield
        finally:
            connection.stdin.close()
            connection.wait(timeout=5)


def event_value(record):
    """Decode the candidate's envelope and classify malformed delivery as a product assertion."""
    try:
        body = json.loads(record["value"])
        if isinstance(body, dict) and set(body) == {"eventId", "previousLine", "currentLine", "locations"}:
            if type(body["eventId"]) is int and body["eventId"] > 0 and isinstance(body["locations"], list):
                return body
    except (KeyError, ValueError, TypeError):
        pass
    raise WrongObservation("broker-envelope", "versioned event with both line images and locations", record)


def committed_offset(node, group):
    """Read partition zero's committed next offset using the pinned rpk group's tabular output."""
    result = rpk(node, "group", "describe", group, "--print-commits", check=False)
    if result.returncode:
        raise RuntimeError(result.stderr)
    header = None
    for line in result.stdout.splitlines():
        cells = line.split()
        if "CURRENT-OFFSET" in cells:
            header = cells
        elif cells and header and cells[0] == TOPIC and cells[1] == "0":
            value = cells[header.index("CURRENT-OFFSET")]
            return int(value) if value.isdecimal() else None
    return None


def exercise(host, db, node, prior, *, progress_table=None):
    """Interrupt the relay between its broker and PostgreSQL commits, then check recovery and stable effects."""
    def page(site, moved, deadline=None):
        """Compare cold product reads and the actual search document against the full ordered page."""
        target = wanted(site, moved)
        within("public-page-" + site, lambda: app(host, "/locations/" + site + "/pick-list"), lambda result: result == (200, target), deadline=deadline)
        within("index-page-" + site, lambda: request(host, "/warehouse-pick-pages/_doc/" + site)[1]["_source"]["items"], lambda rows: rows == target, deadline=deadline)

    def deliveries(event, minimum):
        """Count matching events at separate offsets and reject a substituted key or payload."""
        found = within("broker-delivery", lambda: records(node), lambda rows: sum(
            event_value(r)["eventId"] == event["eventId"] for r in rows) >= minimum)
        matched = [r for r in found if event_value(r)["eventId"] == event["eventId"]]
        for record in matched:
            equal("envelope", event, event_value(record))
            equal("line-key", LINE, record["key"])
        return [r["offset"] for r in matched]

    quiet = prior["unrelatedVersion"]
    retained = prior["reviews"]
    if progress_table and not progress_table.isidentifier():
        raise ValueError("A simple relay progress table name is required")
    with serve(host):
        equal("retained", retained, reviews(host))
        equal("empty-cutover-log", [], records(node))
        with commit_barrier(db, progress_table) if progress_table else nullcontext():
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
            commit_deadline = time.monotonic() + 5
            deliveries(expected_event(db),1)
            if consumer=="reviews":
                page("A",moved,commit_deadline)
                page("B",moved,commit_deadline)
                equal("paused-reviews",current,reviews(host))
            else:
                within("independent-reviews", lambda: reviews(host), lambda rows: len(rows) == len(current)+1, deadline=commit_deadline)
                page("A",not moved)
                page("B",not moved)
            equal("resume-"+consumer,200,app(host,"/warehouse-consumers/"+consumer+"/resume","POST")[0])
            resume_deadline = time.monotonic() + 5
            current=within("resumed-reviews",lambda:reviews(host),lambda rows:len(rows)==len(current)+1, deadline=resume_deadline)
            equal("serial-move",[LINE,src,dst],[current[-1][key] for key in ("lineId","previousOrderId","orderId")])
            page("A",moved,resume_deadline)
            page("B",moved,resume_deadline)
        equal("quiet-H",quiet,request(host,"/warehouse-pick-pages/_doc/H")[1]["_version"])
        log=records(node)
        equal("only-three-commits",3,len({event_value(record)["eventId"] for record in log}))
        # Redeliver earlier events at new offsets after later moves have committed.
        versions = {site: request(host, "/warehouse-pick-pages/_doc/" + site)[1]["_version"] for site in ("A","B","H")}
        shuffled = random.Random(140).choices(log, k=12)
        payload = "".join(json.dumps(json.loads(item["value"]), separators=(",", ":")) + "\n" for item in shuffled)
        subprocess.run(["docker","exec","-i",node,"rpk","topic","produce",TOPIC,"-k",LINE,
                        "-X","brokers=127.0.0.1:9092"], input=payload, text=True, check=True, capture_output=True)
        log = records(node)
        cursors = {}
        for group in ("warehouse-search", "fulfillment-reviews"):
            cursors[group] = within("committed-offset-" + group, lambda: committed_offset(node, group),
                                    lambda offset: offset == log[-1]["offset"] + 1)
        equal("redelivery-preserved-reviews", current, reviews(host))
        for site in versions:
            equal("redelivery-preserved-document-" + site, versions[site],
                  request(host, "/warehouse-pick-pages/_doc/" + site)[1]["_version"])
    return dict(kind="passed",duplicateFuzzSeed=140,duplicateFuzzRecords=12,originalReviewIds=[r["id"] for r in retained],newReviewIds=[r["id"] for r in current[len(retained):]],
                consumerOffsets=cursors,firstEventOffsets=offsets,unrelatedVersion=quiet,records=len(log))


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
