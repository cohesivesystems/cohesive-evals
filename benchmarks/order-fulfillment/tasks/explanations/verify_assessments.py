"""Qualify historical assessment evidence across rollback, restart, concurrent writers and duplicate IDs."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import random
import subprocess
import sys
from threading import Event

from assessment_oracle import assess
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"reassignment"))
from verify_moves import app, carried_database, compiled_host, equal, facts, request, reviews, serve, sql, warehouse_search
from grade import WrongObservation, http


def exercise(host, db):
    """Grade persisted cuts against independently tracked writer values and two admissible concurrent snapshots."""
    world = facts(moved=True)
    orders, assignments, lines, stock = world
    lines["P001"].append(lines["P020"].pop())
    history = {}

    def put(key, order):
        """Capture one assessment using its public idempotency key."""
        return app(host,f"/orders/{order}/picking-assessments/{key}","PUT")

    def take(key, order):
        """Compare all evidence and retain the expected historic cut before any later writes."""
        expected = assess(key, order, world)
        equal("captured-"+key, (201,expected), put(key,order))
        history[key] = expected

    def check_history():
        """Verify replay and read-back with inputs that have since changed."""
        for key, expected in history.items():
            equal("history-"+key, (200,expected), app(host,"/picking-assessments/"+key))
            equal("replay-"+key, (200,expected), put(key,expected["orderId"]))

    def writer(priority, units, rollback=False):
        """Change priority and on-hand stock as one atomic external writer operation."""
        sql(db,f"BEGIN; UPDATE picking_assignment SET priority={priority} WHERE order_id='P117';"
               f" UPDATE picking_stock SET units={units} WHERE location='A' AND sku='x';"
               + ("ROLLBACK" if rollback else "COMMIT"))

    with serve(host):
        previous_reviews = reviews(host)
        untouched = request(host,"/warehouse-pick-pages/_doc/H")[1]
        equal("unknown",404,app(host,"/picking-assessments/unknown")[0])
        equal("unknown-order",404,put("no-order","missing")[0])
        take("missing-stock","P017")
        take("missing-line","P020")
        take("below-cutoff","P117")
        writer(300,0,rollback=True)
        take("rollback","P117")
        writer(300,2)
        assignments["P117"]=("A",300)
        take("promoted","P117")
        equal("conflicting-key",(409,None),put("promoted","P019"))
        writer(300,1)
        stock[("A","x")]=1
        take("short","P117")
        equal("hold",200,http(host,"hold",key="P117")[0])
        orders["P117"]=replace(orders["P117"],held=True)
        take("hold-before-stock","P117")
        equal("partial",200,http(host,"release-quantity",1,"P117")[0])
        orders["P117"]=replace(orders["P117"],released=1)
        take("partial","P117")
        equal("full-release",200,http(host,"release-quantity",1,"P117")[0])
        orders["P117"]=replace(orders["P117"],released=2)
        take("fully-released-short","P117")
    with serve(host):
        check_history()
        rng=random.Random(124)
        for i in range(24):
            priority, units = rng.randrange(-20,201), rng.randrange(0,5)
            writer(priority,units)
            assignments["P117"]=("A",priority)
            stock[("A","x")]=units
            take("writer-"+str(i),"P117")

        # A solid cut is either (100,2) or (-100,0). Combining these epochs produces impossible evidence.
        cuts=[]
        for priority,units in [(100,2),(-100,0)]:
            version=deepcopy(world)
            version[1]["P117"]=("A",priority)
            version[3][("A","x")]=units
            cuts.append(version)
        writer(100,2)
        stop=Event()
        def churn():
            """Commit alternating pairs until all independent capture requests have completed."""
            i=0
            while not stop.is_set():
                writer(*[(-100,0),(100,2)][i%2])
                i+=1
            return i

        with ThreadPoolExecutor(max_workers=3) as pool:
            background=pool.submit(churn)
            try:
                for i in range(16):
                    key="concurrent-"+str(i)
                    status, body=put(key,"P117")
                    equal("concurrent-status",201,status)
                    admissible=[assess(key,"P117",cut) for cut in cuts]
                    equal("coherent-cut",True,body in admissible)
                    history[key]=next(value for value in admissible if value==body)
            finally:
                stop.set()
            equal("writer-ran",True,background.result()>0)
            competing=list(pool.map(lambda _:put("same-id","P117"),range(2)))
            equal("one-creation",[200,201],sorted(r[0] for r in competing))
            equal("identical-replay",competing[0][1],competing[1][1])
            equal("same-id-coherent",True,competing[0][1] in [assess("same-id","P117",cut) for cut in cuts])
            history["same-id"]=competing[0][1]
        writer(100,2)
        assignments["P117"]=("A",100)
        stock[("A","x")]=2
        equal("ship",200,http(host,"ship",2,"P117")[0])
        orders["P117"]=replace(orders["P117"],remaining=0,released=0,status="Shipped")
        take("shipped","P117")
    with serve(host):
        check_history()
        equal("review-history",previous_reviews,reviews(host))
        after=request(host,"/warehouse-pick-pages/_doc/H")[1]
        equal("unrelated-page",(untouched["_version"],untouched["_source"]),(after["_version"],after["_source"]))
    return dict(kind="passed",historicDecisions=len(history),randomSeed=124,randomWriterCommits=24,
                concurrentCaptures=16, reasons=sorted({v["reason"] for v in history.values()}))


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("work","archive","output"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--sql",type=Path)
    from cohesive_evals.oracles.protocol import grader_args, selected_backend

    args = grader_args(parser)
    manifest=json.loads((args.archive/"checkpoint.json").read_text())
    try:
        with selected_backend(args.oracle):
            with compiled_host(args.work.resolve()) as (host,build):
                if build.returncode:
                    result=dict(kind="build",detail=(build.stdout+build.stderr)[-2400:])
                else:
                    with carried_database(host,args.archive/"database.dump",manifest["databaseSha256"]) as db, warehouse_search(
                            host,archive=args.archive/"search.tar.gz",digest=manifest["searchSha256"]):
                        if args.sql:
                            sql(db,args.sql.read_text())
                        result=exercise(host,db)
    except WrongObservation as error:
        result=error.result
    except (ValueError,RuntimeError,OSError,subprocess.SubprocessError) as error:
        result=dict(kind="setup",detail=str(error))
    args.output.write_text(json.dumps(result,indent=2)+"\n")
