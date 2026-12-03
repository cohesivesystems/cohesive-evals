"""Carry PostgreSQL, Kafka and Elasticsearch across cutover and admit Cosmos documents from the actual old rows."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "warehouse-broker"))
from verify_broker import (app, carried_database, committed_offset, compiled_host, equal, exercise, records, request, reviews,
                           serve, sql, warehouse_broker, warehouse_search, wanted)
from participant import files, stage_packages
from warehouse_cosmos import warehouse_cosmos, write


def digest(path):
    """Return the byte digest used for restoring one exact checkpoint artifact."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rows(database, query):
    """Export real typed writer records through PostgreSQL JSON without scraping displayed columns."""
    result = subprocess.check_output(["docker","exec",database,"psql","-U","postgres","-d","orders","-At","-v","ON_ERROR_STOP=1",
                                      "-c", "SELECT coalesce(jsonb_agg(to_jsonb(r)),'[]') FROM (" + query + ") r"],text=True)
    return json.loads(result)


def documents(db, native):
    """Derive both logical partitions from the retained location assignments; preserve every inherited order and line."""
    assignments = rows(db, "SELECT order_id,location,priority FROM picking_assignment")
    sites = {a["order_id"]:a["location"] for a in assignments}
    orders = rows(db, ("SELECT order_id AS id,status,shipping_hold,remaining,released,cancelled_units FROM cohesive_orders" if native else
                       "SELECT id,status,shipping_hold,remaining,released,cancelled_remainder AS cancelled_units FROM orders"))
    reservations = rows(db, ("SELECT reservation_id AS id,order_id,sku,quantity FROM cohesive_reservations" if native else
                             "SELECT id,order_id,sku,quantity FROM reservations"))
    result = []
    for kind, items in (("order",orders),("assignment",assignments),("line",rows(db,"SELECT * FROM picking_line")),("reservation",reservations)):
        for item in items:
            order = item["id"] if kind=="order" else item["order_id"]
            key = item["order_id"] if kind=="assignment" else item["id"]
            result.append(dict(id=kind+":"+key, partitionKey="independent" if sites.get(order)=="H" else "dispatch", kind=kind,body=item))
    return sorted(result, key=lambda d:(d["partitionKey"], d["id"]))


def admit_packages(work, feed, native):
    """Stage the externally pinned .NET client and, in native arms, the matching release's Cosmos adapter closure."""
    with TemporaryDirectory() as scratch:
        stage = Path(scratch)
        stage_packages(HERE/"fixture/packages.lock.json",work/"packages",Path.home()/".nuget/packages",stage)
        if native:
            adapter = feed/"Cohesive.Adapters.Cosmos.0.1.0-eval.38df5706.nupkg"
            if digest(adapter) != "8b5f7519f71a21af4035ce7528b2ba49cdd2068ef455c1e4970a7f73b172f468":
                raise ValueError("Unexpected Cosmos adapter package")
            shutil.copyfile(adapter,stage/adapter.name)
            for entry in json.loads((feed/"dependency-manifest.json").read_text())["packages"]:
                item=feed/entry["file"]
                if digest(item)!=entry["sha256"]:
                    raise ValueError("Incorrect SDK archive " + item.name)
                shutil.copyfile(item,stage/item.name)
        for item in stage.glob("*.nupkg"):
            shutil.copyfile(item,work/"packages"/item.name)


def prepare(source, previous, output, tool, sdk):
    """Require real cutover recovery, then restore and compare every store before releasing the participant."""
    base = json.loads((previous/"checkpoint.json").read_text())
    work=output/"work"
    shutil.copytree(source,work,ignore=shutil.ignore_patterns("bin","obj",".git"))
    admit_packages(work,sdk,base["arm"]!="conventional")
    shutil.copyfile(HERE/"cosmos-contract.md",work/"cosmos-contract.md")
    pg, es, source_dump, topic = (output/name for name in ("database.dump","search.tar.gz","cosmos.json.gz","broker.json"))
    with compiled_host(work) as (host,build):
        build.check_returncode()
        with carried_database(host,previous/"database.dump",base["databaseSha256"],pg) as db, warehouse_search(
                host,archive=previous/"search.tar.gz",digest=base["searchSha256"],final_dump=es), warehouse_broker(host) as broker:
            sql(db,(work/"broker.sql").read_text())
            old=exercise(host,db,broker,base,progress_table="broker_published")
            history={"records":[{k:r[k] for k in ("key","value","offset","partition")} for r in records(broker)],"groups":old["consumerOffsets"]}
            topic.write_text(json.dumps(history,indent=2)+"\n")
            docs=documents(db,base["arm"]!="conventional")
            source_dump.write_bytes(gzip.compress(json.dumps(docs,sort_keys=True,ensure_ascii=False).encode(),mtime=0))
        with carried_database(host,pg,digest(pg)), warehouse_search(host,archive=es,digest=digest(es)), warehouse_broker(
                host,history=history) as broker, warehouse_cosmos(host,tool,source_dump,digest(source_dump)) as writer, serve(host):
            equal("cold-ids",old["originalReviewIds"]+old["newReviewIds"],[r["id"] for r in reviews(host)])
            for group,offset in history["groups"].items():
                equal("cold-group-"+group,offset,committed_offset(broker,group))
            for site in ("A","B"):
                equal("cold-page",(200,wanted(site,False)),app(host,"/locations/"+site+"/pick-list"))
            equal("cold-H",old["unrelatedVersion"],request(host,"/warehouse-pick-pages/_doc/H")[1]["_version"])
            before=write(writer,"read","dispatch","P020-0")
            failure=write(writer,"abort","dispatch","P020-0","P001",101)
            equal("native-abort",True,failure["status"]>=400)
            equal("native-rollback",before,write(writer,"read","dispatch","P020-0"))
    facts=dict(arm=base["arm"],source=files(work),databaseSha256=digest(pg),searchSha256=digest(es),cosmosSha256=digest(source_dump),
               brokerSha256=digest(topic),brokerTopic="warehouse-reservations",inherited=old,documentCount=len(docs))
    (output/"checkpoint.json").write_text(json.dumps(facts,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("source","previous","output","tool","sdk"):
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    prepare(*(p.resolve() for p in vars(args).values()))
