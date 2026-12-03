"""Carry a running search publication and its exact PostgreSQL source through a verified two-store restore."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"search-cutover"))
from verify import app, carried_database, check_page, command, compiled_host, equal, exercise, expected, request, serve, sql, warehouse_search
from participant import files


def pages(host):
    """Capture actual public documents and their Elasticsearch versions at all three populated sites."""
    result={}
    for site in ("A","B","H"):
        status,doc=request(host,"/warehouse-pick-pages/_doc/"+site)
        equal("stored-"+site,(200,expected(site,moved=True)),(status,doc["_source"]["items"]))
        result[site]={"version":doc["_version"],"source":doc["_source"]}
    return result


def prepare(work,arm,output):
    """Run the prior cutover on the arm's final session database and check restored documents and cold application reads."""
    previous=HERE.parent/"search-cutover/evidence"/arm/"session"
    old=json.loads((previous/"checkpoint.json").read_text())["databaseSha256"]
    output.mkdir(parents=True,exist_ok=False)
    source=output/"work"
    shutil.copytree(work,source,ignore=shutil.ignore_patterns("bin","obj",".git"))
    pg,es=output/"database.dump",output/"search.tar.gz"
    with compiled_host(source) as (host,build):
        build.check_returncode()
        with carried_database(host,previous/"database.dump",old,pg) as db, warehouse_search(host,final_dump=es):
            sql(db,(source/"publish.sql").read_text())
            observed=exercise(host,db)
            docs=pages(host)
            # The external-only randomized diagnostic is intentionally part of the retained search index.
        pgdigest=hashlib.sha256(pg.read_bytes()).hexdigest()
        esdigest=hashlib.sha256(es.read_bytes()).hexdigest()
        with carried_database(host,pg,pgdigest),warehouse_search(host,archive=es,digest=esdigest),serve(host):
            equal("restore-documents-and-versions",docs,pages(host))
            for site in docs:
                check_page(host,site,expected(site,moved=True))
            equal("restore-active",(200,{"state":"Active"}),app(host,"/warehouse-publications"))
    result=dict(arm=arm,inputDatabaseSha256=old,databaseSha256=pgdigest,searchSha256=esdigest,
                documents=docs,priorCutover=observed,source=files(source))
    (output/"checkpoint.json").write_text(json.dumps(result,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work",type=Path)
    parser.add_argument("arm",choices=("conventional","cohesive","cohesive-mcp"))
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    prepare(args.work.resolve(),args.arm,args.output.resolve())
