"""Grade cutover availability, independent Elasticsearch pages, concurrent writer changes and cold reads."""
import argparse
import json
from pathlib import Path
import subprocess
import secrets
import time

from cutover_pages import expected
from fixture import sql
from qualify import WrongObservation, carried_database, compiled_host, DLL, command, serve
from warehouse_search import URL, request, warehouse_search
from grade_release import DOTNET


def equal(label,wanted,actual):
    """Record a named behavior failure on the first mismatch."""
    if actual != wanted:
        raise WrongObservation(label,wanted,actual)


def app(host,path,method="GET",seconds=2):
    """Bound end-user reads and classify a nonresponding reachable application as a behavioral failure."""
    reply=command(host,"curl","-sS","--max-time",str(seconds),"-X",method,"-w","\n%{http_code}",
                  "http://127.0.0.1:5088"+path,check=False)
    if reply.returncode:
        raise WrongObservation("http-"+path,"response inside deadline",reply.stderr.strip())
    body,status=reply.stdout.rsplit("\n",1)
    try:
        return int(status),json.loads(body) if body else None
    except ValueError:
        raise WrongObservation("json-"+path,"JSON response",body[:400])


def check_page(host,site,*allowed):
    """Accept only complete ordered pages from an allowed committed snapshot."""
    status,body=app(host,f"/locations/{site}/pick-list")
    if status!=200 or body not in allowed:
        raise WrongObservation("picker-"+site,list(allowed),[status,body])
    return body


def block_writes(host,enabled):
    """Coordinate the evaluator's deterministic backfill overlap using a cluster-wide write interruption."""
    payload=json.dumps({"persistent":{"cluster.blocks.read_only":True if enabled else None}})
    command(host,"curl","-fsS","--max-time","10","-X","PUT","-H","Content-Type: application/json","-d",payload,URL+"/_cluster/settings")


def document(host,site):
    """Read the product-facing Elasticsearch document independently of the candidate's HTTP adapter."""
    status,body=request(host,"/warehouse-pick-pages/_doc/"+site)
    return status,body.get("_source") if isinstance(body,dict) else body


def converge(host,site,new,old):
    """Measure time to correct complete reads from both interfaces, retaining intermediate page integrity."""
    start=time.monotonic()
    while True:
        row=check_page(host,site,new,old)
        status,doc=document(host,site)
        if status==200 and (not isinstance(doc,dict) or doc.get("items") not in (old,new)):
            raise WrongObservation("partial-document-"+site,[old,new],doc)
        elapsed=time.monotonic()-start
        if row==new and status==200 and doc.get("location")==site and doc.get("items")==new and elapsed<=2:
            return round(elapsed,3)
        if elapsed>=2:
            raise WrongObservation("converge-"+site,new,[row,doc])
        time.sleep(.05)


def read_count(host):
    """Count index search or GET operations as an independent witness of external application reads."""
    status,stats=request(host,"/warehouse-pick-pages/_stats/get,search")
    equal("search-stats",200,status)
    total=stats["_all"]["total"]
    return total["get"]["total"]+total["search"]["query_total"]


def exercise(host, db, *, runtime=DOTNET):
    """Require an old readable page through a blocked build, then mutate, restart and disconnect the source."""
    with serve(host, runtime=runtime):
        base={s:expected(s) for s in ("A","B","H")}
        for site,rows in base.items():
            check_page(host,site,rows)
        block_writes(host,True)
        try:
            equal("start",202,app(host,"/warehouse-publications","POST")[0])
            equal("repeat-start",202,app(host,"/warehouse-publications","POST")[0])
            equal("building",(200,{"state":"Building"}),app(host,"/warehouse-publications"))
            check_page(host,"H",base["H"])
            sql(db,"UPDATE picking_stock SET units=1 WHERE location='B' AND sku='x'")
            check_page(host,"B",base["B"],[])
        finally:
            block_writes(host,False)
        begin=time.monotonic()
        polls=0
        while True:
            check_page(host,"A",base["A"])
            check_page(host,"B",base["B"],[])
            polls+=1
            status,state=app(host,"/warehouse-publications")
            if time.monotonic()-begin>60:
                raise WrongObservation("activation-deadline","Active",state)
            if (status,state)==(200,{"state":"Active"}):
                break
            equal("building-while-readable",(200,{"state":"Building"}),(status,state))
            time.sleep(.08)
        for site,rows in [("A",base["A"]),("B",[]),("H",base["H"])]:
            check_page(host,site,rows)
            status,doc=document(host,site)
            equal("active-document-"+site,(200,site,rows),(status,doc and doc.get("location"),doc and doc.get("items")))
        sql(db,"UPDATE picking_stock SET units=2 WHERE location='B' AND sku='x'")
        restored=converge(host,"B",base["B"],[])
        sql(db,"UPDATE picking_assignment SET location='B',priority=200 WHERE order_id='P016'")
        commit=time.monotonic()
        converge(host,"A",expected("A",moved=True),base["A"])
        converge(host,"B",expected("B",moved=True),base["B"])
        both=time.monotonic()-commit
        if both>2:
            raise WrongObservation("both-locations-deadline","2 seconds",both)
    with serve(host, runtime=runtime):
        equal("cold-active",(200,{"state":"Active"}),app(host,"/warehouse-publications"))
        subprocess.run(["docker","pause",db],check=True,stdout=subprocess.DEVNULL)
        try:
            before=read_count(host)
            for site in ("B","H","unknown"):
                check_page(host,site,expected(site,moved=True))
            # Only the target knows this freshly written value; a cached or source-only endpoint cannot reproduce it.
            site="diagnostic-"+secrets.token_hex(8)
            sentinel=[dict(orderId=secrets.token_hex(12),priority=73)]
            command(host,"curl","-fsS","--max-time","3","-X","PUT","-H","Content-Type: application/json",
                    "-d",json.dumps(dict(location=site,items=sentinel)),URL+"/warehouse-pick-pages/_doc/"+site+"?refresh=wait_for")
            check_page(host,site,sentinel)
            delta=read_count(host)-before
            if delta<1:
                raise WrongObservation("external-read-witness","positive",delta)
        finally:
            subprocess.run(["docker","unpause",db],check=True,stdout=subprocess.DEVNULL)
        equal("historic-completion",1024,app(host,"/picking-imports/archive-01")[1]["imported"])
        equal("legacy-credit",9,app(host,"/inventory/widget")[1]["available"])
    return dict(kind="passed",activationReadRounds=polls,stockVisibilitySeconds=restored,
                movedBothSeconds=round(both,3),externalReadDelta=delta)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("work","archive","output"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--sql",type=Path)
    parser.add_argument("--migration-arg",action="append")
    from cohesive_evals.oracles.protocol import grader_args, selected_backend

    args = grader_args(parser)
    try:
        with selected_backend(args.oracle):
            digest=json.loads((args.archive/"checkpoint.json").read_text())["databaseSha256"]
            with compiled_host(args.work.resolve()) as (host,build):
                if build.returncode:
                    result=dict(kind="build",detail=(build.stdout+build.stderr)[-2000:])
                else:
                    with carried_database(host,args.archive/"database.dump",digest) as db, warehouse_search(host):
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
