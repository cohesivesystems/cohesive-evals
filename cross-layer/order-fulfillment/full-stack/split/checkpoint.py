"""Freeze a step-6 warehouse with two full pages and a nullable writer-owned location on each line."""
import argparse
import json
from pathlib import Path
import shutil
import sys

from split_oracle import Warehouse
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"partner-reservation"))
from checkpoint import sha
from verify_moves import app,carried_database,compiled_host,equal,eventually,request,reviews,serve,sql,warehouse_search
from participant import files


def prepare(work,arm,out):
    """Extend the real prior stores, let both indexed pages converge, then verify the cold exported stores."""
    previous=HERE.parent/"partner-reservation/evidence"/arm
    manifest=json.loads((previous/"checkpoint.json").read_text())
    out.mkdir(parents=True,exist_ok=False)
    source=out/"work"
    shutil.copytree(work,source,ignore=shutil.ignore_patterns("bin","obj"))
    shutil.copyfile(HERE/"writer.sql",source/"split-writer.sql")
    pg,es=(out/"database.dump",out/"search.tar.gz")
    world=Warehouse()
    with compiled_host(source) as (host,build):
        build.check_returncode()
        with carried_database(host,previous/pg.name,manifest["databaseSha256"],pg) as db,warehouse_search(
                host,archive=previous/es.name,digest=manifest["searchSha256"],final_dump=es),serve(host):
            old_reviews=reviews(host)
            old_h=request(host,"/warehouse-pick-pages/_doc/H")[1]
            sql(db,(HERE/"writer.sql").read_text())
            sql(db,"UPDATE picking_assignment SET location='B' WHERE order_id BETWEEN 'P066' AND 'P105'")
            for site in ("A","B"):
                equal("full-"+site,50,len(world.page(site)))
                eventually("full-"+site,lambda:app(host,"/locations/"+site+"/pick-list"),(200,world.page(site)))
        with carried_database(host,pg,sha(pg)),warehouse_search(host,archive=es,digest=sha(es)),serve(host):
            for site in ("A","B"):
                equal("retained-"+site,(200,world.page(site)),app(host,"/locations/"+site+"/pick-list"))
            equal("retained-reviews",old_reviews,reviews(host))
            h=request(host,"/warehouse-pick-pages/_doc/H")[1]
            equal("unrelated",old_h["_version"],h["_version"])
    (out/"checkpoint.json").write_text(json.dumps(dict(arm=arm,source=files(source),databaseSha256=sha(pg),
        searchSha256=sha(es),priorDatabaseSha256=manifest["databaseSha256"],priorSearchSha256=manifest["searchSha256"],
        pageSizes={site:len(world.page(site)) for site in ("A","B")},reviewCount=len(old_reviews)),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work",type=Path)
    parser.add_argument("arm")
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    prepare(args.work.resolve(),args.arm,args.out.resolve())
