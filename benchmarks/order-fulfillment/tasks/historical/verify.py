"""Measure import control, live pages and restart against independently owned SQL and HTTP observations."""
import argparse
import json
import math
from pathlib import Path
import subprocess
import time

from fixture import BATCH, COUNT, expected_history, sql
from grade_release import DOTNET
from ranked.qualify import WrongObservation, carried_database, command, compiled_host, get as clr_get, serve as clr_serve
from cohesive_evals.http_client import HttpClient


def serve(host, *, runtime=DOTNET):
    """Use the standalone listener lifecycle or the frozen CLR launcher."""
    return host.serve() if isinstance(host, HttpClient) else clr_serve(host, runtime=runtime)


def get(host, path):
    """Read the same public URL from either transport."""
    return host.request("GET", path) if isinstance(host, HttpClient) else clr_get(host, path)


def control(host, method, suffix="", payload=None, key=BATCH):
    """Return the status and decoded job-control response, preserving unexpected HTTP replies for grading."""
    if isinstance(host, HttpClient):
        return host.request(method, f"/picking-imports/{key}{suffix}", payload)
    args = ["curl","-sS","--max-time","5","-X",method,"-w","\n%{http_code}"]
    if payload is not None:
        args.extend(["-H","Content-Type: application/json","-d",json.dumps(payload)])
    reply = command(host,*args,f"http://127.0.0.1:5088/picking-imports/{key}{suffix}").stdout
    body,status = reply.rsplit("\n",1)
    return int(status), json.loads(body) if body else None


def require(label, wanted, actual):
    """Identify the first externally observed contract violation."""
    if actual != wanted:
        raise WrongObservation(label,wanted,actual)


def job(host, method="GET", suffix="", rate=None):
    """Check the typed control representation and return its progress for schedule-specific assertions."""
    status,value = control(host,method,suffix,None if rate is None else {"rowsPerSecond":rate})
    require("job-"+method+suffix,200,status)
    require("job-fields", sorted(["batchId","state","imported","total","rowsPerSecond"]), sorted(value))
    require("job-id",BATCH,value["batchId"])
    require("job-size",COUNT,value["total"])
    if type(value["imported"]) is not int or not 0 <= value["imported"] <= COUNT:
        raise WrongObservation("progress-domain","integer 0..1024",value["imported"])
    return value


def ledger(db):
    """Count independently committed assignments, lines and exact joined source rows in one SQL snapshot."""
    statement = """SELECT (SELECT COUNT(*) FROM picking_assignment WHERE location='H'),
        (SELECT COUNT(*) FROM picking_line WHERE sku='archive'),
        (SELECT COUNT(*) FROM picking_history h JOIN picking_assignment a ON a.order_id=h.order_id
           AND a.priority=h.priority AND a.location=h.location JOIN picking_line l ON l.id=h.order_id
           AND l.order_id=h.order_id AND l.sku=h.sku AND l.quantity=h.quantity);"""
    data = subprocess.check_output(["docker","exec",db,"psql","-U","postgres","-d","orders","-At","-c",statement],text=True)
    return list(map(int,data.strip().split("|")))


def window(host, expected, rate):
    """Observe foreground reads while measuring independent low and high rate-control intervals."""
    start = job(host)
    require("window-rate",rate,start["rowsPerSecond"])
    require("window-running","Running",start["state"])
    begin = time.monotonic()
    reads = 0
    while time.monotonic()-begin < 6:
        require("foreground-page",(200,expected),get(host,"/locations/B/pick-list"))
        reads += 1
        time.sleep(.18)
    end = job(host)
    duration = time.monotonic()-begin
    count = end["imported"]-start["imported"]
    if not math.floor(3*rate) <= count <= math.ceil(duration*rate)+2:
        raise WrongObservation("controlled-rate",f"{3*rate}..{math.ceil(duration*rate)+2}",count)
    return dict(rate=rate,elapsedSeconds=round(duration,3),completed=count,reads=reads)


def visible(host, expected):
    """Allow two seconds after the writer commits for the complete live location to converge."""
    begin = time.monotonic()
    while True:
        actual = get(host,"/locations/B/pick-list")
        elapsed = time.monotonic()-begin
        if actual == (200,expected) and elapsed <= 2:
            return round(elapsed,3)
        if elapsed >= 2:
            raise WrongObservation("live-visibility",(200,expected),actual)
        time.sleep(.05)


def exercise(host, db, *, runtime=DOTNET):
    """Drive a live import through throttling, durable pause, catch-up, completion and a final cold read."""
    page = [dict(orderId="P018",priority=100)] + [dict(orderId=f"P{i:03}",priority=0) for i in range(16)]
    with serve(host, runtime=runtime):
        require("missing",404,control(host,"GET",key="absent")[0])
        require("invalid-rate",400,control(host,"PUT",payload={"rowsPerSecond":0})[0])
        job(host,"PUT",rate=16)
        first = window(host,page,16)
        job(host,"PUT",rate=4)
        second = window(host,page,4)
        paused = job(host,"POST","/pause")
        require("paused","Paused",paused["state"])
        require("atomic-progress",[paused["imported"]]*3,ledger(db))
        require("repeat-pause",paused,job(host,"POST","/pause"))
        sql(db,"UPDATE picking_stock SET units=1 WHERE location='B' AND sku='x'")
        hidden = visible(host,[])
    with serve(host, runtime=runtime):
        require("restart-paused",paused,job(host))
        require("restart-ledger",[paused["imported"]]*3,ledger(db))
        require("offline-live-page",(200,[]),get(host,"/locations/B/pick-list"))
        sql(db,"UPDATE picking_stock SET units=2 WHERE location='B' AND sku='x'")
        restored = visible(host,page)
        require("resume","Running",job(host,"POST","/resume")["state"])
        job(host,"PUT",rate=128)
        job(host,"PUT",rate=128)
        catchup = time.monotonic()
        deadline = catchup+60
        while True:
            require("drain-live",(200,page),get(host,"/locations/B/pick-list"))
            state = job(host)
            if time.monotonic() > deadline:
                raise WrongObservation("finish-deadline","completed within 60s",state)
            if state["state"] == "Completed":
                break
            time.sleep(.2)
        catchup_seconds = time.monotonic() - catchup
        require("complete-count",COUNT,state["imported"])
        require("completed-ledger",[COUNT]*3,ledger(db))
        final = expected_history()
        require("history-page",(200,final),get(host,"/locations/H/pick-list"))
    with serve(host, runtime=runtime):
        require("cold-history-page",(200,final),get(host,"/locations/H/pick-list"))
        require("cold-status",state,job(host))
        require("legacy-credit",9,get(host,"/inventory/widget")[1]["available"])
    return dict(kind="passed",windows=[first,second],pausedAt=paused["imported"],imported=COUNT,
                catchupSeconds=round(catchup_seconds, 3), liveVisibilitySeconds=[hidden,restored],historyPage=final)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("work","archive","output"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--sql", type=Path)
    parser.add_argument("--migration-arg",action="append")
    from cohesive_evals.oracles.protocol import grader_args, selected_backend

    args = grader_args(parser)
    try:
        with selected_backend(args.oracle):
            digest = json.loads((args.archive/"checkpoint.json").read_text())["databaseSha256"]
            with compiled_host(args.work.resolve()) as (host,build):
                if build.returncode:
                    result = dict(kind="build",detail=build.stdout+build.stderr)
                else:
                    with carried_database(host,args.archive/"database.dump",digest) as db:
                        if args.sql:
                            sql(db,args.sql.read_text())
                        if args.migration_arg:
                            from qualify import DLL
                            command(host,"dotnet",DLL,*args.migration_arg)
                        result = exercise(host,db)
    except WrongObservation as error:
        result = error.result
    except (OSError,RuntimeError,ValueError,subprocess.SubprocessError) as error:
        result = dict(kind="setup",detail=str(error))
    args.output.write_text(json.dumps(result,indent=2)+"\n")
