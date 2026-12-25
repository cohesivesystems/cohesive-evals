"""Grade two independently suspended consumers against the serial writer ledger and retained search versions."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"search-cutover"))
from verify import app, carried_database, command, compiled_host, DLL, equal, request, serve, sql, warehouse_search
from cutover_pages import facts
from page_oracle import page

LINE="P020-0"
OLD="P020"
NEW="P001"


def wanted(site, moved):
    """Move one unit on the original two-unit tickets, then recalculate eligibility and the cutoff."""
    orders,assignments,lines,stock=facts(moved=True)
    if moved:
        lines[NEW].append(lines[OLD].pop())
    return page(site,orders,assignments,lines,stock)


def change(db,src,dst,*,rollback=False):
    """Commit or abort an actual writer transaction, verifying it targeted the expected former parent."""
    suffix="ROLLBACK" if rollback else "COMMIT"
    sql(db,f"""BEGIN;
        DO $$ BEGIN
            UPDATE picking_line SET order_id='{dst}' WHERE id='{LINE}' AND order_id='{src}';
            IF NOT FOUND THEN RAISE EXCEPTION 'wrong writer precondition'; END IF;
        END $$; {suffix};""")


def reviews(host):
    """Check public shape, stable unique identities and the exact catalog of facts for serial moves."""
    status,rows=app(host,"/fulfillment-reviews")
    equal("review-status",200,status)
    if not isinstance(rows,list):
        equal("review-list","array",rows)
    for r in rows:
        equal("review-fields",sorted(("id","lineId","previousOrderId","orderId")),sorted(r))
        equal("review-id",True,isinstance(r["id"],str) and bool(r["id"].strip()))
    equal("unique-reviews",len(rows),len({r["id"] for r in rows}))
    return rows


def eventually(label,read,wanted):
    """Check the expected external state on a two-second convergence deadline."""
    start=time.monotonic()
    while True:
        observed=read()
        elapsed=time.monotonic()-start
        if observed==wanted and elapsed<=2:
            return
        if elapsed>=2:
            equal(label,wanted,observed)
            raise AssertionError(f"{label} deadline exceeded")
        time.sleep(.04)


def exercise(host,db):
    """Exercise rollback, asymmetric outages, reversal, distinct identical moves, replay and restart."""
    def pages():
        """Read both actual search documents and app pages; any unavailable result fails."""
        result=[]
        for site in ("A","B"):
            status,doc=request(host,"/warehouse-pick-pages/_doc/"+site)
            equal("document-"+site,200,status)
            result.extend([doc["_source"]["items"],app(host,"/locations/"+site+"/pick-list")[1]])
        return result

    def pair(moved):
        """Project the oracle once per external interface at each of the two affected sites."""
        return [wanted(site,moved) for site in ("A","B") for _ in range(2)]

    def action(consumer,op,status=200):
        """Send the public control, retaining a named failure for an unimplemented route."""
        equal(consumer+"-"+op,status,app(host,"/warehouse-consumers/"+consumer+"/"+op,"POST")[0])

    def events():
        """Return review facts in delivery-independent business order."""
        return [[r["lineId"],r["previousOrderId"],r["orderId"]] for r in reviews(host)]

    seq=[[LINE,OLD,NEW],[LINE,NEW,OLD],[LINE,OLD,NEW]]
    quiet=request(host,"/warehouse-pick-pages/_doc/H")[1]
    with serve(host):
        equal("no-history",[],reviews(host))
        equal("entry-pages",pair(False),pages())
        change(db,OLD,NEW,rollback=True)
        change(db,OLD,OLD)
        action("reviews","pause")
        change(db,OLD,NEW)
        eventually("search-with-review-paused",pages,pair(True))
        equal("review-paused",[],reviews(host))
    with serve(host):
        equal("retained-review-pause",[],reviews(host))
        action("search","pause")
        action("reviews","resume")
        eventually("catch-up-first",events,seq[:1])
        first=reviews(host)
        change(db,NEW,OLD)
        eventually("review-with-search-paused",events,seq[:2])
        equal("search-paused",pair(True),pages())
    with serve(host):
        equal("retained-search-pause",pair(True),pages())
        action("search","resume")
        eventually("reversal-pages",pages,pair(False))
        change(db,OLD,NEW)
        eventually("third-review",events,seq)
        eventually("third-pages",pages,pair(True))
        items=reviews(host)
        equal("stable-first",first,items[:1])
        action("reviews","replay",202)
    with serve(host):
        action("reviews","replay",202)
        # Watch through the full consumer deadline to catch asynchronous duplicate creation.
        until=time.monotonic()+2
        while time.monotonic()<until:
            equal("stable-replay",items,reviews(host))
            time.sleep(.1)
        other=request(host,"/warehouse-pick-pages/_doc/H")[1]
        equal("unrelated-version",quiet["_version"],other["_version"])
        equal("unrelated-page",quiet["_source"],other["_source"])
        equal("legacy-credit",9,app(host,"/inventory/widget")[1]["available"])
        equal("imported",1024,app(host,"/picking-imports/archive-01")[1]["imported"])
    return dict(kind="passed",moves=seq,items=items,unrelatedVersion=other["_version"],restartBoundaries=3)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("work","archive","output"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--sql",type=Path)
    parser.add_argument("--migration-arg",action="append")
    from cohesive_evals.oracles.protocol import grader_args, selected_backend

    args = grader_args(parser)
    from qualify import WrongObservation
    try:
        with selected_backend(args.oracle):
            checkpoint=json.loads((args.archive/"checkpoint.json").read_text())
            with compiled_host(args.work.resolve()) as (host,build):
                if build.returncode:
                    result=dict(kind="build",detail=(build.stdout+build.stderr)[-2400:])
                else:
                    with carried_database(host,args.archive/"database.dump",checkpoint["databaseSha256"]) as db, warehouse_search(
                            host,archive=args.archive/"search.tar.gz",digest=checkpoint["searchSha256"]):
                        if args.sql:
                            sql(db,args.sql.read_text())
                        if args.migration_arg:
                            command(host,"dotnet",DLL,*args.migration_arg)
                        result=exercise(host,db)
    except WrongObservation as error:
        result=error.result
    except (OSError,RuntimeError,ValueError,subprocess.SubprocessError) as error:
        result=dict(kind="setup",detail=str(error))
    args.output.write_text(json.dumps(result,indent=2)+"\n")
