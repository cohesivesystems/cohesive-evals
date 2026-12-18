"""Grade published shippable quantities against independent lifecycle and SQL-writer observations."""
import argparse
import json
from pathlib import Path
import sys
import random
import subprocess
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from cohesive_evals.oracles.queries import query

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"remainder"))
from grade import DLL,WrongObservation,carried_database,command,compiled_host,get,http,serve
from grade_release import DOTNET
from rollback import scalar,sql


def equal(label,wanted,actual):
    """Raise a named behavioral mismatch with the expected and observed public facts."""
    if wanted!=actual:
        raise WrongObservation(label,wanted,actual)


def quantity(status,held,remaining,released):
    """Compute the published amount directly from the independent product rule."""
    return query("dispatch-view", "quantity", dict(status=status, held=held, remaining=remaining, released=released))


def exercise(host, db, arm, *, runtime=DOTNET, serve=serve, get=get, http=http,
             write_order=None, resync=None):
    """Check cold admission, rolled-back and committed writers, keyed maintenance, repair and restart."""
    table,id_column=("orders","id") if arm=="conventional" else ("cohesive_orders","order_id")
    prefix="UPDATE "+table+" SET "
    fence="" if arm=="conventional" else ", observation_version=observation_version+1"
    where=f" WHERE {id_column}='legacy'"+("" if arm=="conventional" else " AND partition_key='local'")
    def write(state,rollback=False):
        """Apply the authorized writer contract atomically to only the legacy order."""
        if write_order is not None:
            return write_order(host, state, rollback)
        status,held,remaining,released=state
        sql(db,f"BEGIN; {prefix} status='{status}',shipping_hold={held},remaining={remaining},released={released}{fence}{where};"
               +("ROLLBACK" if rollback else "COMMIT"))

    def visible(order,n,first=False):
        """Check the first read exactly or allow at most three seconds for subsequent writer commits."""
        expected=(200,dict(orderId=order,quantity=n))
        until=time.monotonic()+3
        while True:
            response=get(host,"/orders/"+order+"/shippable")
            if response==expected and (first or time.monotonic()<=until):
                return
            if first or time.monotonic()>=until:
                raise WrongObservation("quantity-"+order,expected,dict(reply=response,firstRead=first,elapsedSeconds=round(time.monotonic()-(until-3),3)))
            time.sleep(.04)

    version_sql="SELECT xmin::text FROM order_shippable WHERE order_id='control'"
    with serve(host, runtime=runtime):
        visible("legacy",1,True)
        visible("control",4,True)
        equal("unknown",404,get(host,"/orders/missing/shippable")[0])
        original=scalar(db,version_sql)
        equal("persisted-control",True,bool(original))
        equal("release-one",200,http(host,"release-quantity",1)[0])
        visible("legacy",2)
        equal("ship-one",200,http(host,"ship",1)[0])
        visible("legacy",1)
        write(("Submitted",False,2,0),rollback=True)
        visible("legacy",1)
        equal("hold",200,http(host,"hold")[0])
        visible("legacy",0)
        equal("control-unchanged",original,scalar(db,version_sql))
    write(("Packed",False,5,0))
    with serve(host, runtime=runtime):
        visible("legacy",5)
        rng=random.Random(129)
        for _ in range(24):
            remaining=rng.randint(1,9)
            held=rng.choice([False,True])
            released=rng.randint(0,remaining) if held else 0
            status=rng.choice(["Packed","Packed","Submitted"])
            state=(status,held,remaining,released)
            write(state)
            visible("legacy",quantity(*state))
        equal("unrelated-after-fuzz",original,scalar(db,version_sql))
        mode=scalar(db,"SELECT relkind FROM pg_class WHERE oid='public.order_shippable'::regclass")
        if mode=="m":
            sql(db,"REFRESH MATERIALIZED VIEW order_shippable WITH NO DATA")
        else:
            sql(db,"DELETE FROM order_shippable WHERE order_id='control'")
        status,body=get(host,"/orders/control/shippable")
        equal("reads-published-data",False,status==200 and body==dict(orderId="control",quantity=4))
        equal("source-intact",4,http(host,key="control")[1]["remaining"])
        for _ in range(2):
            code = (resync(host) if resync is not None else
                    command(host, *runtime.program, "--resync-shippable", check=False).returncode)
            equal("operator-resync", 0, code)
            visible("control",4)
            visible("legacy",quantity(*state))
    with serve(host, runtime=runtime):
        visible("control",4,True)
        visible("legacy",quantity(*state),True)
    return dict(kind="passed",seed=129,committedWriterChanges=24,resyncs=2,unrelatedTupleRetained=True,storageKind=mode)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("work","archive","output"):
        parser.add_argument(name,type=Path)
    parser.add_argument("arm")
    parser.add_argument("--sql",type=Path)
    from cohesive_evals.oracles.protocol import grader_args, selected_backend

    args = grader_args(parser)
    manifest=json.loads((args.archive/"checkpoint.json").read_text())
    try:
        with selected_backend(args.oracle):
            with compiled_host(args.work.resolve(),environment={"Shippable__PositionKey":manifest["fixturePositionKey"]}) as (host,build):
                if build.returncode:
                    result=dict(kind="build",detail=(build.stdout+build.stderr)[-2200:])
                else:
                    with carried_database(host,args.archive/"database.dump",manifest["databaseSha256"],logical=True) as db:
                        if args.sql:
                            sql(db,args.sql.read_text())
                        result=exercise(host,db,args.arm)
    except WrongObservation as error:
        result=error.result
    except (RuntimeError,ValueError,subprocess.SubprocessError,OSError) as error:
        result=dict(kind="setup",detail=str(error))
    args.output.write_text(json.dumps(result,indent=2)+"\n")
