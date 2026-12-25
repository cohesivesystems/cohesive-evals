"""Carry the tested predictive warehouse through the delayed-reply scenario, then freeze scored planning candidates."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"predictive"))
from verify_scores import DLL,await_value,calls,carried_database,command,compiled_host,equal,exercise,features,get,predictor,read,serve,sql
from participant import files

COSTS=(24,20,20,11,13,17,19,21)


def prepare(work,arm,out):
    """Preserve closed and open scoring history; verify all candidate references from a cold source restore."""
    previous=HERE.parent/"predictive/evidence"/arm/"session"
    old=json.loads((previous/"checkpoint.json").read_text())["databaseSha256"]
    out.mkdir(parents=True,exist_ok=False)
    source=out/"work"
    shutil.copytree(work,source,ignore=shutil.ignore_patterns("bin","obj"))
    shutil.copyfile(HERE/"picking-effort.sql",source/"picking-effort.sql")
    archive=out/"database.dump"
    with compiled_host(source) as (host,build):
        build.check_returncode()
        with carried_database(host,previous/"database.dump",old,archive) as db,predictor(host) as node:
            if arm!="conventional":
                command(host,"dotnet",DLL,"--migrate-cutoff-risk")
            forecast=exercise(host,db,node)
            sql(db,(source/"picking-effort.sql").read_text())
            ids=[f"P{19+i:03d}" for i in range(len(COSTS))]
            risk={}
            with serve(host):
                for i,order in enumerate(ids):
                    priority=-120 if i==0 else 5+(i%3)*15
                    row=(1,"2026-12-02T16:00:00Z","2026-12-02T16:30:00Z",2,False,0,priority)
                    sql(db,f"BEGIN; INSERT INTO picking_effort VALUES('{order}',{COSTS[i]}); INSERT INTO carrier_outlook VALUES "
                        f"('{order}',1,'{row[1]}','{row[2]}',2,false,0,{priority}); COMMIT;")
                    estimate=await_value("candidate-score",lambda:read(host,order),lambda r:r[0]==200 and r[1]["scoreRevision"]==1)[1]
                    observed=[r for r in calls(node) if r[0]==features(order,row) and r[1]==200]
                    equal("actual-estimate",True,any(r[2]==estimate["riskBasisPoints"] for r in observed))
                    risk[order]=estimate["riskBasisPoints"]
        digest=hashlib.sha256(archive.read_bytes()).hexdigest()
        with carried_database(host,archive,digest),predictor(host),serve(host):
            for order,bps in risk.items():
                equal("cold-score",bps,read(host,order)[1]["riskBasisPoints"])
            equal("cold-closed",None,read(host)[1]["scoreRevision"])
            page=get(host,"/locations/A/pick-list")[1]
            equal("all-on-pick-page",True,set(risk)<={r["orderId"] for r in page})
    evidence=dict(arm=arm,databaseSha256=digest,priorDatabaseSha256=old,source=files(source),
                  priorForecast=forecast,scores=risk,efforts=dict(zip(ids,COSTS)))
    (out/"checkpoint.json").write_text(json.dumps(evidence,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work",type=Path)
    parser.add_argument("arm",choices=("conventional","cohesive","cohesive-mcp"))
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    prepare(args.work.resolve(),args.arm,args.output.resolve())
