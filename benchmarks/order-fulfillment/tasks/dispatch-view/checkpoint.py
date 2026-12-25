"""Add a real unrelated source order and verify both orders after cold restoring each inherited warehouse."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import shutil
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"remainder"))
from grade import DLL,carried_database,command,compiled_host,http,serve
from participant import files

POSITION_KEY=base64.b64encode(hashlib.sha256(b"public-test-fixture/dispatch-view").digest()).decode()


def prepare(work,arm,out):
    """Preserve the prior partially shipped order, seed the control and pin the restored source and archive."""
    prior=HERE.parent/"remainder/evidence"/arm
    facts=json.loads((prior/"checkpoint.json").read_text())
    out.mkdir(parents=True,exist_ok=False)
    source=out/"work"
    shutil.copytree(work,source)
    pg=out/"database.dump"
    seed=dict(orders=[dict(id="control",status="Packed",remaining=4)],inventory=[],reservations=[])
    with compiled_host(source) as (host,build):
        build.check_returncode()
        with carried_database(host,prior/pg.name,facts["databaseSha256"],pg,logical=True):
            command(host,"sh","-ec",'printf "%s" "$1" >/tmp/control.json',"sh",json.dumps(seed))
            command(host,"env","FULFILLMENT_SETUP=1","dotnet",DLL,"--seed","/tmp/control.json")
        digest=hashlib.sha256(pg.read_bytes()).hexdigest()
        with carried_database(host,pg,digest,logical=True),serve(host):
            for order,remaining,held,released in [("control",4,False,0),("legacy",2,True,1)]:
                expected=dict(id=order,status="Packed",remaining=remaining,held=held,released=released)
                if http(host,key=order)!=(200,expected):
                    raise RuntimeError(f"Carried shipping state changed for {order}")
    (out/"checkpoint.json").write_text(json.dumps(dict(arm=arm,source=files(source),databaseSha256=digest,
        priorDatabaseSha256=facts["databaseSha256"],logicalReplication=True,fixturePositionKey=POSITION_KEY),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work",type=Path)
    parser.add_argument("arm")
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    prepare(args.work.resolve(),args.arm,args.out.resolve())
