"""Compare live correction and a clean deployment to the same independent historical ledger."""
import argparse
import json
from pathlib import Path
import random
import subprocess
import time
from checkpoint import app, carried_database, compiled_host, delivery, equal, request, reviews, serve, sql, warehouse_search
from report_oracle import INITIAL,LATE,ORDERS,ZONES,report
from qualify import WrongObservation

DAYS=("2026-10-31","2026-11-01","2026-11-02")


def read(host,site,day,events):
    """Require the exact report shape and integer/null fields from the public route within its correction deadline."""
    wanted=report(site,day,ZONES,ORDERS,events)
    start=time.monotonic()
    while True:
        status,body=app(host,f"/warehouses/{site}/daily-fulfillment/{day}")
        if status!=200:
            equal("report-status",200,status)
        if body==wanted and all(type(body[k]) is type(v) for k,v in wanted.items()):
            if time.monotonic()-start<=2:
                return body
        if time.monotonic()-start>=2:
            raise WrongObservation("correct-daily-report-within-two-seconds",wanted,body)
        time.sleep(.035)


def windows(host,events):
    """Compare all three sites on three local days and return complete reports for differential reconstruction."""
    return [read(host,site,day,events) for site in ZONES for day in DAYS]


def seeded():
    """Generate a deterministic mixed batch of late receipts and duplicates near time boundaries."""
    rng=random.Random(116)
    events=[]
    for i in range(32):
        order=rng.choice(ORDERS)
        event=(f"fuzz-{i}",order[0],rng.choice(("hold","ship","release")),rng.randint(1,3),
               rng.choice((order[4],"2026-11-02T07:59:59Z","2026-11-02T08:00:00Z")))
        events.append(event)
        if i%4==0:
            events.append(event)
    rng.shuffle(events)
    return events


def check(work,archive,migration):
    """Restore source twice to compare live changes and a fresh reporting deployment with equivalent facts."""
    meta=json.loads((archive/"checkpoint.json").read_text())
    changes=seeded()
    with compiled_host(work) as (host,build):
        if build.returncode:
            return dict(kind="build",detail=(build.stdout+build.stderr)[-2000:])
        def cluster():
            """Start the pinned search store with original warehouse document versions."""
            return warehouse_search(host,archive=archive/"search.tar.gz",digest=meta["searchSha256"])
        with carried_database(host,archive/"database.dump",meta["databaseSha256"]) as db,cluster():
            if migration:
                sql(db,migration.read_text())
            with serve(host):
                before=reviews(host)
                docs={s:request(host,"/warehouse-pick-pages/_doc/"+s)[1] for s in ZONES}
                equal("unknown-warehouse",404,app(host,"/warehouses/unknown/daily-fulfillment/"+DAYS[1])[0])
                windows(host,INITIAL)
                sql(db,"BEGIN;"+delivery([LATE])+"ROLLBACK;")
                read(host,"A",DAYS[1],INITIAL)
                sql(db,delivery([LATE,LATE]))
                read(host,"A",DAYS[1],INITIAL+[LATE])
                windows(host,INITIAL+[LATE])
                events=INITIAL+[LATE,LATE]
                for pos in range(0,len(changes),8):
                    batch=changes[pos:pos+8]
                    sql(db,delivery(batch))
                    events+=batch
                    windows(host,events)
            with serve(host):
                retained=windows(host,events)
                equal("reviews",before,reviews(host))
                for site,doc in docs.items():
                    after=request(host,"/warehouse-pick-pages/_doc/"+site)[1]
                    equal("quiet-page-"+site,(doc["_source"],doc["_version"]),(after["_source"],after["_version"]))
        with carried_database(host,archive/"database.dump",meta["databaseSha256"]) as db,cluster():
            # Source facts precede installing the candidate's reporting schema or starting its application.
            sql(db,delivery(list(reversed([LATE,LATE]+changes))))
            if migration:
                sql(db,migration.read_text())
            with serve(host):
                equal("clean-reconstruction",retained,windows(host,events))
    return dict(kind="passed",seed=116,sites=3,days=3,fuzzDeliveries=len(changes),distinctFuzzEvents=32,
                retainedReviews=len(before),rollback=True,lateCorrection=True,cleanReconstruction=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("work","archive","output"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--sql",type=Path)
    from cohesive_evals.oracles.protocol import grader_args, selected_backend

    args = grader_args(parser)
    try:
        with selected_backend(args.oracle):
            result=check(args.work.resolve(),args.archive,args.sql)
    except WrongObservation as error:
        result=error.result
    except (OSError,RuntimeError,ValueError,subprocess.SubprocessError) as error:
        result=dict(kind="setup",detail=str(error))
    args.output.write_text(json.dumps(result,indent=2)+"\n")
