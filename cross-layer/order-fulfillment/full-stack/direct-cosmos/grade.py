"""Grade the disconnected warehouse after retirement, independently driving the producer and both durable stores."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "warehouse-broker"))
from verify_broker import (LINE, OLD, NEW, TOPIC, WrongObservation, app, command, committed_offset,
                           compiled_host, equal, request, reviews, serve, warehouse_broker, warehouse_search,
                           wanted, within)
from warehouse_cosmos import warehouse_cosmos, write
from cutover_pages import expected


def publish(broker, event):
    """Submit one committed envelope on the existing key, including deliberate historical redelivery."""
    result = subprocess.run(["docker", "exec", "-i", broker, "rpk", "topic", "produce", TOPIC,
                             "-k", event["currentLine"]["id"], "-X", "brokers=127.0.0.1:9092"],
                            input=json.dumps(event)+"\n", text=True, capture_output=True, timeout=10)
    result.check_returncode()


def exercise(host, broker, writer, history):
    """Check every ranked row, the persisted documents and the review ledger under independent pauses."""
    prior = json.loads((HERE / "starter/carried.json").read_text())["reviews"]
    ledger = prior.copy()
    offset = len(history["records"])
    alias = "/warehouse-pick-pages/_doc/"

    def versions():
        """Read Elasticsearch versions independently of the candidate's public API."""
        return {k:request(host,alias+k)[1]["_version"] for k in "ABH"}

    def pages(targets, end):
        """Require both the HTTP projection and actual Elasticsearch contents within one shared deadline."""
        for site, target in targets.items():
            within("search-"+site, lambda:request(host,alias+site)[1].get("_source",{}).get("items"),
                   lambda rows:rows==target, deadline=end)
            within("picker-"+site, lambda:app(host,"/locations/"+site+"/pick-list"),
                   lambda result:result==(200,target), deadline=end)

    def control(group, action):
        """Pause one group without affecting the other group's checkpoint."""
        equal(action+"-"+group, 200, app(host,f"/warehouse-consumers/{group}/{action}","POST")[0])

    def settle(end):
        """Confirm both application groups have committed through the last delivered record."""
        for group in history["groups"]:
            within("cursor-"+group,lambda:committed_offset(broker,group),lambda current:current==offset,deadline=end)

    initial = {site:expected(site,moved=True) for site in "ABH"}
    first_versions = versions()
    with serve(host):
        equal("carried-reviews",prior,reviews(host))
        pages(initial,time.monotonic()+5)
        equal("rebuild",202,app(host,"/warehouse-publications","POST")[0])
        events = []
        for number, parent, paused in [(101,NEW,"search"),(105,OLD,"reviews"),(107,NEW,None)]:
            before = ledger.copy()
            if paused:
                control(paused,"pause")
            result = write(writer,"move","dispatch",LINE,parent,number)
            equal("source-commit",200,result["status"])
            event = result["body"]
            events.append(event)
            publish(broker,event)
            offset += 1
            ledger.append(dict(id=str(number),lineId=LINE,previousOrderId=OLD if parent==NEW else NEW,orderId=parent))
            end = time.monotonic()+5
            targets = {site:wanted(site,parent==NEW) for site in "AB"}
            if paused=="search":
                within("independent-review",lambda:reviews(host),lambda rows:rows==ledger,deadline=end)
                pages(initial,end)
                control(paused,"resume")
                end = time.monotonic()+5
            pages(targets,end)
            if paused=="reviews":
                equal("paused-review",before,reviews(host))
                control(paused,"resume")
                end = time.monotonic()+5
            within("review-ledger",lambda:reviews(host),lambda rows:rows==ledger,deadline=end)
            settle(end)
        equal("unrelated-H",first_versions["H"],versions()["H"])
        stable = versions()
        pool = [json.loads(row["value"]) for row in history["records"]] + events
        for item in random.Random(144).choices(pool,k=12):
            publish(broker,item)
            offset += 1
        settle(time.monotonic()+5)
        equal("replay-versions",stable,versions())
        equal("replay-reviews",ledger,reviews(host))
        command(host,"sh","-ec",'kill -KILL "$(cat /tmp/web.pid)"')
    equal("correct-stock",200,write(writer,"stock","dispatch","B","x",1))
    with serve(host):
        pages({"B":[], "A":targets["A"],"H":initial["H"]},time.monotonic()+5)
        equal("after-restart",ledger,reviews(host))
        equal("restore-stock",200,write(writer,"stock","dispatch","B","x",2))
        # A real missing document distinguishes reconstruction from serving an inherited page.
        command(host,"curl","-fsS","-X","DELETE","http://127.0.0.1:9200"+alias+"B")
        equal("page-removed",404,request(host,alias+"B")[0])
        end = time.monotonic()+5
        equal("refresh",202,app(host,"/warehouse-publications","POST",seconds=5)[0])
        pages(targets,end)
        equal("unchanged-history",first_versions["H"],versions()["H"])
        return dict(kind="passed",finalOffset=offset,reviewIds=[row["id"] for row in ledger],seed=144,
                    redeliveries=12,unrelatedVersion=first_versions["H"],stockCorrections=[1,2],rebuiltMissingPage="B")


def grade(work, archive, tool):
    """Keep build, infrastructure and named behavioral failures separate."""
    facts = json.loads((archive/"checkpoint.json").read_text())
    raw = (archive/"broker.json").read_bytes()
    if hashlib.sha256(raw).hexdigest()!=facts["brokerSha256"]:
        raise ValueError("Inherited topic digest mismatch")
    history = json.loads(raw)
    with compiled_host(work) as (host, build):
        if build.returncode:
            return dict(kind="build",detail=(build.stdout+build.stderr)[-1400:])
        with warehouse_search(host,archive=archive/"search.tar.gz",digest=facts["searchSha256"]), warehouse_broker(
            host,history=history) as broker, warehouse_cosmos(host,tool,archive/"cosmos.json.gz",facts["cosmosSha256"]) as writer:
            try:
                return exercise(host,broker,writer,history)
            except WrongObservation as error:
                print(command(host,"tail","-c","2200","/tmp/web.log",check=False).stdout)
                return error.result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("work","archive","tool","output"):
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    try:
        report=grade(args.work.resolve(),args.archive.resolve(),args.tool.resolve())
    except (ValueError,RuntimeError,OSError,subprocess.SubprocessError) as error:
        report=dict(kind="setup",detail=str(error))
    args.output.write_text(json.dumps(report,indent=2)+"\n")
