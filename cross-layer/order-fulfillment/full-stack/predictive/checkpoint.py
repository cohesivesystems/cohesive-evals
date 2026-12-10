"""Fork ranked fulfillment before historical ingestion and add only the carrier writer's snapshot table."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"ranked"))
from qualify import carried_database, compiled_host, exercise, sql
from participant import files
from sdk_release import checked, upgrade


def prepare(arm,root,out,feed):
    """Rebuild the 120-order ranked cohort on the final ranked session DB and preserve that exact state."""
    previous=HERE.parent/"ranked/evidence"/arm/"session"
    version=json.loads((previous/"checkpoint.json").read_text())["databaseSha256"]
    out.mkdir(exist_ok=False,parents=True)
    source=out/"work"
    shutil.copytree(root,source,ignore=shutil.ignore_patterns("bin","obj",".git"))
    if arm!="conventional":
        upgrade(source,feed,"e8c90c47","207f595825037a7b0454db8eb7b32f7c01ef261a537d6d96d6b333589bd1f621","b49a95a680037338c50f9ee395c503722d778f59732fc0555a2cd6b812594da8")
        manifest=json.loads((feed/"dependency-manifest.json").read_text())
        integration, = [p for p in manifest["packages"] if p["file"].startswith("Cohesive.Integrations.")]
        shutil.copyfile(checked(feed/integration["file"],integration["sha256"]),source/"packages"/integration["file"])
    shutil.copyfile(HERE/"carrier-outlook.sql",source/"carrier-outlook.sql")
    archive=out/"database.dump"
    with compiled_host(source) as (host,build):
        build.check_returncode()
        with carried_database(host,previous/archive.name,version,archive) as db:
            if arm!="conventional":
                sql(db,(HERE.parent/"ranked/repairs/read-model.sql").read_text())
            ranked=exercise(host,db)
            if ranked["kind"]!="passed":
                raise AssertionError(ranked)
            sql(db,(source/"carrier-outlook.sql").read_text())
        digest=hashlib.sha256(archive.read_bytes()).hexdigest()
        with carried_database(host,archive,digest):
            from qualify import serve,get
            with serve(host):
                status,page=get(host,"/locations/A/pick-list")
                if status!=200 or len(page)!=50:
                    raise ValueError("Ranked warehouse did not cold-restore")
    result=dict(arm=arm,source=files(source),ranked=ranked,databaseSha256=digest,priorDatabaseSha256=version)
    (out/"checkpoint.json").write_text(json.dumps(result,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm",choices=("conventional","cohesive","cohesive-mcp"))
    for name in ("root","output","feed"):
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    prepare(args.arm,args.root.resolve(),args.output.resolve(),args.feed.resolve())
