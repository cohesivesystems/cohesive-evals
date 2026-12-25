"""Fork the qualified step-six warehouses and add the reporting writer's existing source records."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"reassignment"))
from verify_moves import app, carried_database, compiled_host, equal, request, reviews, serve, sql, warehouse_search
from participant import files
from sdk_release import upgrade
from report_oracle import INITIAL,ORDERS,ZONES


def rows(table,columns,values):
    """Render trusted fixture facts as PostgreSQL literals with quote doubling."""
    parts=[]
    for row in values:
        parts.append("("+",".join(str(v) if isinstance(v,int) else "'"+v.replace("'","''")+"'" for v in row)+")")
    return f"INSERT INTO {table}({columns}) VALUES "+",".join(parts)+";"


def delivery(events):
    """Insert committed delivery copies with independently allocated delivery identities."""
    return rows("report_delivery","event_id,order_id,kind,units,effective_at",events)


def prepare(arm, root, out, feed):
    """Verify the original dual-store archive, initialize source-only facts and cold-start the inherited host."""
    base=HERE.parent/"partner-reservation/evidence"/arm
    previous=json.loads((base/"checkpoint.json").read_text())
    if files(root)!=previous["source"]:
        raise ValueError("Wrong fork application source")
    out.mkdir(parents=True,exist_ok=False)
    work=out/"work"
    shutil.copytree(root,work)
    if arm!="conventional":
        upgrade(work,feed,"4a2396da","a7a058ee375bfb9fe869be64cc668cf6ae4fbe6f6c4db1bc2a9ca1c96719405a","c9ab455020332005b56d190005450f8bfffb139012d2749480538c325d339426")
    shutil.copyfile(HERE/"warehouse-report.sql",work/"warehouse-report.sql")
    pg,es=out/"database.dump",out/"search.tar.gz"
    shutil.copyfile(base/es.name,es)
    with compiled_host(work) as (host,build):
        build.check_returncode()
        with carried_database(host,base/pg.name,previous["databaseSha256"],pg) as db:
            sql(db,(work/"warehouse-report.sql").read_text()+rows("report_warehouse","site,time_zone",ZONES.items())
                +rows("report_manifest","order_id,site,quantity,created_at,promised_at",ORDERS)+delivery(INITIAL))
        digest=hashlib.sha256(pg.read_bytes()).hexdigest()
        with carried_database(host,pg,digest),warehouse_search(host,archive=es,digest=previous["searchSha256"]),serve(host):
            equal("inherited-reviews",previous["priorReassignment"]["items"],reviews(host))
            for site,version in previous["versions"].items():
                doc=request(host,"/warehouse-pick-pages/_doc/"+site)[1]
                equal("inherited-version",version,doc["_version"])
                equal("inherited-page",(200,doc["_source"]["items"]),app(host,"/locations/"+site+"/pick-list"))
    result=dict(arm=arm,source=files(work),databaseSha256=digest,searchSha256=previous["searchSha256"],
                forkSourceDatabase=previous["databaseSha256"],reviews=previous["priorReassignment"]["items"])
    (out/"checkpoint.json").write_text(json.dumps(result,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm",choices=("conventional","cohesive","cohesive-mcp"))
    for name in ("root","output","feed"):
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    prepare(args.arm,args.root.resolve(),args.output.resolve(),args.feed.resolve())
