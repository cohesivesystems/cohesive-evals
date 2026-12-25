"""Check seeded out-of-order writer batches against external model inputs and each order's final score."""
import argparse
from datetime import datetime,timedelta,timezone
import json
from pathlib import Path
import random
from verify_scores import (DLL,await_value,calls,carried_database,command,compiled_host,control,equal,features,predictor,read,serve,sql)


def run(work,archive,migrate):
    """Inject 48 revision facts over six orders and restart twice; verify latest scores and every physical request."""
    rng=random.Random(118)
    start=datetime(2026,12,2,16,tzinfo=timezone.utc)
    facts={}
    groups=[]
    for batch in range(4):
        batch_rows=[]
        for j in range(6):
            order=f"P{16+j:03d}"
            for rev in (2*batch+1,2*batch+2):
                at=start+timedelta(seconds=65*rev)
                cut=at+timedelta(seconds=rng.randint(-200,1800))
                row=(rev,at.isoformat(),cut.isoformat(),rng.randint(1,7),rng.choice((False,True)),rng.randint(0,5),rng.randint(1,25))
                facts[(order,rev)]=row
                batch_rows.append((order,row))
        rng.shuffle(batch_rows)
        groups.append(batch_rows)
    expected = {key: features(key[0], row) for key, row in facts.items()}
    digest=json.loads((archive/"checkpoint.json").read_text())["databaseSha256"]
    with compiled_host(work) as (host,build):
        build.check_returncode()
        with carried_database(host,archive/"database.dump",digest) as db,predictor(host) as node:
            if migrate:
                command(host,"dotnet",DLL,"--migrate-cutoff-risk")
            for batch,rows in enumerate(groups):
                with serve(host):
                    values=[]
                    for order,(rev,seen,cut,remaining,held,released,priority) in rows:
                        values.append(f"('{order}',{rev},'{seen}','{cut}',{remaining},{held},{released},{priority})")
                    sql(db,"INSERT INTO carrier_outlook VALUES "+",".join(values)+";")
                    revision=2*batch+2
                    for j in range(6):
                        order=f"P{16+j:03d}"
                        def visible():
                            """Read the current score and check that both revision coordinates match the latest snapshot."""
                            return read(host,order)
                        result=await_value("latest-cohort",visible,lambda x:x[0]==200 and x[1]["scoreRevision"]==revision)
                        matches=[r for r in calls(node) if r[0]==expected[order, revision] and r[1]==200]
                        equal("actual-external-score",True,any(r[2]==result[1]["riskBasisPoints"] for r in matches))
                        equal("current",revision,result[1]["currentRevision"])
            for data,status,risk in calls(node):
                equal("input-provenance",expected[data["orderId"], data["revision"]],data)
    return dict(seed=118,snapshots=48,orders=6,restartGroups=4,qualifiedLatestScores=24)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("work","archive","output"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--migrate",action="store_true")
    args=parser.parse_args()
    args.output.write_text(json.dumps(run(args.work.resolve(),args.archive,args.migrate),indent=2)+"\n")
