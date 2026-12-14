"""Grade prediction provenance, stale responses, outage age, recovery and closure against the service ledger."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import urlencode

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"ranked"))
from qualify import DLL, command, WrongObservation, carried_database, compiled_host, get, serve, sql
from forecast_service import calls,control,predictor

ORDER="P016"
ASOF="2026-12-02T16:35:31Z"
# (revision, observed, cutoff, remaining, held, release, priority); revision 2 is deliberately committed late.
SNAPS={i[0]:i for i in (
    (1,"2026-12-02T16:00:00Z","2026-12-02T16:30:59Z",4,True,1,10),
    (2,"2026-12-02T16:03:00Z","2026-12-02T16:30:59Z",2,False,0,2),
    (3,"2026-12-02T16:05:00Z","2026-12-02T16:45:00Z",6,True,2,4),
    (4,"2026-12-02T16:10:00Z","2026-12-02T16:32:01Z",3,False,1,7),
    (5,"2026-12-02T16:31:59Z","2026-12-02T16:29:00Z",1,True,3,11),
    (6,"2026-12-02T16:35:00Z","2026-12-02T16:45:00Z",0,False,0,4))}


def equal(label,expected,observed):
    """Report the first public or provider-side disagreement with its business assertion."""
    if observed!=expected:
        raise WrongObservation(label,expected,observed)


def await_value(label,observe,predicate,seconds=3):
    """Bound convergence by elapsed time and retain the final external observation on failure."""
    start=time.monotonic()
    while True:
        value=observe()
        elapsed=time.monotonic()-start
        if elapsed<=seconds and predicate(value):
            return value
        if elapsed>=seconds:
            raise WrongObservation(label,"satisfied within deadline",value)
        time.sleep(.04)


def snapshot(db,rev,rollback=False,order=ORDER):
    """Write an authentic warehouse revision as one SQL transaction, optionally aborting it."""
    i,seen,cut,units,held,released,priority=SNAPS[rev]
    sql(db,f"BEGIN; INSERT INTO carrier_outlook VALUES ('{order}',{i},'{seen}','{cut}',{units},{held},{released},{priority});"
        +("ROLLBACK" if rollback else "COMMIT")+";")


def features(order,row):
    """Produce independent expected point-in-time features, including negative and fractional minute boundaries."""
    rev,seen,cut,units,held,released,priority=row
    minutes=(datetime.fromisoformat(cut)-datetime.fromisoformat(seen)).total_seconds()//60
    return dict(orderId=order,revision=rev,modelVersion="carrier-v3",remainingUnits=units,
                blockedUnits=max(0,units-released) if held else 0,priority=priority,minutesToCutoff=max(0,int(minutes)))


def view(current,scored,risk,asof=ASOF):
    """Construct public provenance independently of the app using the scored snapshot's age."""
    age=None if scored is None else max(0,int((datetime.fromisoformat(asof)-datetime.fromisoformat(SNAPS[scored][1])).total_seconds()))
    return dict(currentRevision=current,scoreRevision=scored,modelVersion="carrier-v3" if scored else None,
                riskBasisPoints=risk,ageSeconds=age)


def read(host,order=ORDER,asof=ASOF):
    """Read an operator score at the explicit logical report time."""
    return get(host,"/orders/"+order+"/cutoff-risk?"+urlencode(dict(asOf=asof)))


def exercise(host,db,node):
    """Force late replies and an outage around restarts while checking immutable model input and score evidence."""
    def matched(revision,completed=True):
        """Use only a matching external observation; the model's actual return value is the score oracle."""
        def observe():
            return [r for r in calls(node) if r[0]["orderId"]==ORDER and r[0]["revision"]==revision and (not completed or r[1]==200)]
        records=await_value("provider-revision-"+str(revision),observe,bool)
        for payload,_,_ in records:
            equal("features-"+str(revision),features(ORDER,SNAPS[revision]),payload)
        return records[-1][2]

    def visible(current,scored,risk,deadline=None):
        """Await the exact operator-facing outcome including source revision, version and age."""
        await_value("visible-"+str(current),lambda:read(host),lambda result:result==(200,view(current,scored,risk)),
                    seconds=3 if deadline is None else max(0,deadline-time.monotonic()))

    with serve(host):
        pages={site:get(host,"/locations/"+site+"/pick-list") for site in ("A","B")}
        stock=get(host,"/inventory/widget")
        equal("unknown",404,read(host)[0])
        control(node,"delay-1",True)
        snapshot(db,1)
        visible(1,None,None)
        matched(1,False)
        snapshot(db,3,rollback=True)
        equal("rolled-back", (200,view(1,None,None)),read(host))
        snapshot(db,3)
        deadline=time.monotonic()+3
        second=matched(3)
        visible(3,3,second,deadline)
        control(node,"delay-1",False)
        matched(1)
        snapshot(db,2)
        for _ in range(8):
            equal("stale-reply",(200,view(3,3,second)),read(host))
            time.sleep(.06)
        snapshot(db,4)
        deadline=time.monotonic()+3
        fourth=matched(4)
        visible(4,4,fourth,deadline)
        control(node,"unavailable",True)
        snapshot(db,5)
        visible(5,4,fourth)
        equal("zero-age",(200,view(5,4,fourth,SNAPS[1][1])),read(host,asof=SNAPS[1][1]))
    with serve(host):
        equal("offline-restart",(200,view(5,4,fourth)),read(host))
        control(node,"unavailable",False)
        deadline=time.monotonic()+3
        fifth=matched(5)
        visible(5,5,fifth,deadline)
        snapshot(db,6)
        visible(6,None,None)
    with serve(host):
        equal("closure",(200,view(6,None,None)),read(host))
        actual=calls(node)
        for payload,_,_ in actual:
            index=payload["revision"]
            equal("only-open",True,index in SNAPS and SNAPS[index][3]>0)
            equal("single-cut",features(ORDER,SNAPS[index]),payload)
        equal("retained-stock",stock,get(host,"/inventory/widget"))
        for site,before in pages.items():
            equal("retained-"+site,before,get(host,"/locations/"+site+"/pick-list"))
    return dict(kind="passed",oldReplyReleasedAfterRevision=3,outageRevision=5,closedRevision=6,
                scores={"3":second,"4":fourth,"5":fifth},sameRankedPages=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("work","archive","output"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--sql",type=Path)
    parser.add_argument("--migration-arg",action="append")
    args=parser.parse_args()
    snap=json.loads((args.archive/"checkpoint.json").read_text())
    try:
        with compiled_host(args.work.resolve()) as (host,build):
            if build.returncode:
                result=dict(kind="build",detail=(build.stdout+build.stderr)[-2200:])
            else:
                with carried_database(host,args.archive/"database.dump",snap["databaseSha256"]) as db,predictor(host) as node:
                    if args.sql:
                        sql(db,args.sql.read_text())
                    if args.migration_arg:
                        command(host,"dotnet",DLL,*args.migration_arg)
                    result=exercise(host,db,node)
    except WrongObservation as err:
        result=err.result
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as err:
        result=dict(kind="setup",detail=str(err))
    args.output.write_text(json.dumps(result,indent=2)+"\n")
