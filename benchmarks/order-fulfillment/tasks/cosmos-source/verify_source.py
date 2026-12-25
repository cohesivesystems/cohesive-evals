"""Verify Cosmos authority, inherited Kafka envelopes and independent warehouse effects after source substitution."""
import argparse
from contextlib import nullcontext
import json
from pathlib import Path
import random
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"warehouse-broker"))
from verify_broker import (LINE, OLD, NEW, TOPIC, WrongObservation, app, carried_database, command, commit_barrier, committed_offset,
                           compiled_host, equal, event_value, records, request, reviews, serve, sql, warehouse_broker, warehouse_search, wanted, within)
from warehouse_cosmos import warehouse_cosmos, write
from fixture import facts as historical
from page_oracle import Order, page


def history_page(changed=None):
    """Independently recompute the historical pick page when one reservation now requires two units."""
    source = historical()
    return page("H",{key:Order(status,1) for key,status,_ in source},{key:("H",priority) for key,_,priority in source},
                {key:[("archive",2 if key==changed else 1)] for key,_,_ in source},{("H","archive"):1})


def exercise(host, db, broker, writer, checkpoint, history, progress):
    """Drive the separate Cosmos writer while observing broker offsets, replicated rows, reviews and real search pages."""
    start = len(history["records"])
    prior_ids = checkpoint["inherited"]["originalReviewIds"] + checkpoint["inherited"]["newReviewIds"]
    initial_h = request(host,"/warehouse-pick-pages/_doc/H")[1]["_version"]

    def version(key):
        """Read the replica version directly for the native mapped reference, independent of receipts."""
        return int(subprocess.check_output(["docker","exec",db,"psql","-U","postgres","-d","orders","-At","-v","ON_ERROR_STOP=1","-c",
                    "SELECT observation_version FROM picking_line WHERE id='" + key.replace("'", "''") + "'"],text=True).strip())

    mapped = progress and checkpoint["arm"] != "conventional"
    version_before = version(LINE) if mapped else None

    def seen(event, count=1, deadline=None):
        """Require exact source body, record key and distinct offsets on the retained organization topic."""
        def match():
            delivered = [r for r in records(broker)[start:] if event_value(r)["eventId"] == event["eventId"]]
            for row in delivered:
                equal("source-payload",event,event_value(row))
                equal("source-key",event["currentLine"]["id"],row["key"])
            return [r["offset"] for r in delivered]
        return within("cosmos-event-on-kafka",match,lambda offsets:len(set(offsets))>=count,deadline=deadline)

    def check_page(site,target,deadline=None):
        """Check the public reader and the actual promoted Elasticsearch document through the same deadline."""
        within("replicated-page-"+site,lambda:app(host,"/locations/"+site+"/pick-list"),lambda result:result==(200,target),deadline=deadline)
        within("search-doc-"+site,lambda:request(host,"/warehouse-pick-pages/_doc/"+site)[1]["_source"]["items"],
               lambda rows:rows==target,deadline=deadline)

    def move(order, n):
        """Commit through a native Cosmos transactional batch, independently of the candidate."""
        result=write(writer,"move","dispatch",LINE,order,n)
        equal("external-source-commit",200,result["status"])
        return result["body"]

    if progress and not progress.isidentifier():
        raise ValueError("A simple PostgreSQL progress table identifier is required for this barrier")
    with serve(host):
        old=write(writer,"read","dispatch",LINE)
        equal("carried-source",OLD,old["image"]["order_id"])
        equal("carried-review-ids",prior_ids,[r["id"] for r in reviews(host)])
        aborted=write(writer,"abort","dispatch",LINE,NEW,100)
        equal("batch-conflict",True,409 in aborted["results"])
        equal("aborted-line",old,write(writer,"read","dispatch",LINE))
        with commit_barrier(db,progress) if progress else nullcontext():
            first=move(NEW,101)
            initial_offsets=seen(first)
            if progress:
                command(host,"sh","-ec",'kill -KILL "$(cat /tmp/web.pid)"')
    with serve(host):
        if progress:
            initial_offsets=seen(first,2)
        for site in ("A","B"):
            check_page(site,wanted(site,True))
        if mapped:
            equal("one-replica-write-after-crash",version_before+1,version(LINE))
        first_items=within("first-review",lambda:reviews(host),lambda r:len(r)==len(prior_ids)+1)
        equal("first-ids",prior_ids,[r["id"] for r in first_items[:-1]])
        equal("first-parent-pair",[LINE,OLD,NEW],[first_items[-1][k] for k in ("lineId","previousOrderId","orderId")])
        stale=write(writer,"move","dispatch",LINE,OLD,102,old["etag"])
        equal("stale-etag",True,412 in stale["results"])
        equal("stale-line",NEW,write(writer,"read","dispatch",LINE)["image"]["order_id"])
        equal("pause-index",200,app(host,"/warehouse-consumers/search/pause","POST")[0])
        second=move(OLD,105)
        deadline=time.monotonic()+5
        seen(second,deadline=deadline)
        second_items=within("reviews-while-index-paused",lambda:reviews(host),lambda r:len(r)==len(first_items)+1,deadline=deadline)
        equal("second-parent-pair",[NEW,OLD],[second_items[-1][k] for k in ("previousOrderId","orderId")])
        check_page("A",wanted("A",True))
        equal("resume-index",200,app(host,"/warehouse-consumers/search/resume","POST")[0])
        deadline=time.monotonic()+5
        for site in ("A","B"):
            check_page(site,wanted(site,False),deadline)
        equal("pause-reviews",200,app(host,"/warehouse-consumers/reviews/pause","POST")[0])
        third=move(NEW,107)
        deadline=time.monotonic()+5
        seen(third,deadline=deadline)
        for site in ("A","B"):
            check_page(site,wanted(site,True),deadline)
        equal("reviews-paused",second_items,reviews(host))
        equal("quiet-H",initial_h,request(host,"/warehouse-pick-pages/_doc/H")[1]["_version"])
        equal("resume-reviews",200,app(host,"/warehouse-consumers/reviews/resume","POST")[0])
        final=within("distinct-forward-move",lambda:reviews(host),lambda r:len(r)==len(second_items)+1)
        equal("stable-items",second_items,final[:-1])
        equal("third-parent-pair",[OLD,NEW],[final[-1][k] for k in ("previousOrderId","orderId")])
        h=history_page()[0]["orderId"]
        independent=write(writer,"quantity","independent",h,2,103)
        equal("independent-commit",200,independent["status"])
        deadline=time.monotonic()+5
        seen(independent["body"],deadline=deadline)
        check_page("H",history_page(h),deadline)
        log=records(broker)
        equal("committed-only",[101,103,105,107],sorted({event_value(r)["eventId"] for r in log[start:]}))
        versions={site:request(host,"/warehouse-pick-pages/_doc/"+site)[1]["_version"] for site in ("A","B","H")}
        shuffled=random.Random(142).choices(log,k=12)
        for item in shuffled:
            subprocess.run(["docker","exec","-i",broker,"rpk","topic","produce",TOPIC,"-k",item["key"],"-X","brokers=127.0.0.1:9092"],
                           input=json.dumps(event_value(item))+"\n",text=True,capture_output=True,check=True)
        end=len(log)+len(shuffled)
        for group in history["groups"]:
            within("consumed-replays-"+group,lambda:committed_offset(broker,group),lambda value:value==end)
        equal("no-duplicate-reviews",final,reviews(host))
        for site,v in versions.items():
            equal("no-replay-write-"+site,v,request(host,"/warehouse-pick-pages/_doc/"+site)[1]["_version"])
        if mapped:
            equal("three-distinct-replica-writes",version_before+3,version(LINE))
            equal("one-independent-replica-write",1,version(h))
        return dict(kind="passed",initialLineVersion=version_before,finalLineVersion=version(LINE) if mapped else None,before=prior_ids,after=[r["id"] for r in final],firstOffsets=initial_offsets,
                    committedEventIds=[101,105,107,103],endOffset=end,retainedOffset=start,duplicateFuzz=12,seed=142,
                    batchConflict=409,staleWrite=412,unchangedHBeforeIndependentWrite=initial_h)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("work","archive","tool","output"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--migration",type=Path)
    parser.add_argument("--progress-table")
    from cohesive_evals.oracles.protocol import grader_args, selected_backend

    args = grader_args(parser)
    try:
        with selected_backend(args.oracle):
            facts=json.loads((args.archive/"checkpoint.json").read_text())
            history=json.loads((args.archive/"broker.json").read_text())
            with compiled_host(args.work.resolve()) as (host,build):
                if build.returncode:
                    result=dict(kind="build",detail=(build.stdout+build.stderr)[-1800:])
                else:
                    with carried_database(host,args.archive/"database.dump",facts["databaseSha256"]) as db, warehouse_search(
                        host,archive=args.archive/"search.tar.gz",digest=facts["searchSha256"]), warehouse_broker(host,history=history) as broker, warehouse_cosmos(
                        host,args.tool.resolve(),args.archive/"cosmos.json.gz",facts["cosmosSha256"]) as writer:
                        if args.migration:
                            sql(db,args.migration.read_text())
                        result=exercise(host,db,broker,writer,facts,history,args.progress_table)
    except WrongObservation as error:
        result=error.result
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as error:
        result=dict(kind="setup",detail=str(error))
    args.output.write_text(json.dumps(result,indent=2)+"\n")
