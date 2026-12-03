"""Interrupt the actual shipment host while PostgreSQL and its scheduler survive, then grade retained effects."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
from pathlib import Path
import selectors
import subprocess
import sys
import time
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"remainder"))
from grade import WrongObservation, carried_database, command, compiled_host, get, http, serve
from rollback import scalar
sys.path.insert(0, str(HERE.parents[3]))
from cohesive_evals.runtime import durable_task_scheduler


def equal(label, expected, actual):
    """Capture the first exact behavioral disagreement and preserve both observations."""
    if actual != expected:
        raise WrongObservation(label, expected, actual)


def submit(host, identity, order, quantity):
    """Post one intent through the public endpoint with a bounded acknowledgement deadline."""
    data = json.dumps(dict(requestId=identity, orderId=order, quantity=quantity))
    raw = command(host, "curl", "-sS", "--max-time", "3", "-w", "\n%{http_code}", "-H",
                  "Content-Type: application/json", "-d", data, "http://127.0.0.1:5088/shipments", check=False)
    if raw.returncode == 28:
        raise WrongObservation("acknowledgement-deadline", "reply within three seconds", "timed out")
    raw.check_returncode()
    body, status = raw.stdout.rsplit("\n", 1)
    return int(status), json.loads(body) if body else None


def receipt(reply):
    """Require one exact retained receipt and keep polling confined to the product result route."""
    status, body = reply
    equal("accepted", 202, status)
    equal("receipt-fields", {"operationId","resultUrl"}, set(body or {}))
    equal("operation-id", True, isinstance(body["operationId"],str) and bool(body["operationId"].strip()))
    url = urlsplit(body["resultUrl"])
    equal("result-route", True, not (url.netloc or url.scheme or url.fragment or url.query)
          and url.path.startswith("/shipments/") and bool(url.path.removeprefix("/shipments/"))
          and ".." not in url.path)
    return body


def terminal(host, accepted, order, quantity, status):
    """Poll the original acknowledgement, accepting only empty pending and the exact final outcome."""
    expected = dict(orderId=order,quantity=quantity,status=status)
    deadline = time.monotonic()+20
    while time.monotonic()<deadline:
        response = get(host, accepted["resultUrl"])
        if response[0] == 200:
            equal("retained-outcome", expected, response[1])
            return
        equal("pending", (202,None), response)
        time.sleep(.06)
    raise WrongObservation("completion-deadline", expected, "pending after 20 seconds")


@contextmanager
def lock_order(db, table, key, order):
    """Lock one existing row until the caller leaves, confirming lock acquisition on the same SQL connection."""
    with subprocess.Popen(["docker","exec","-i",db,"psql","-U","postgres","-d","orders","-At","-v","ON_ERROR_STOP=1"],
                          stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as proc:
        try:
            proc.stdin.write(f"BEGIN; SELECT 'locked' FROM {table} WHERE {key}='{order}' FOR UPDATE;\n".encode())
            proc.stdin.flush()
            with selectors.DefaultSelector() as ready:
                ready.register(proc.stdout,selectors.EVENT_READ)
                output=b""
                until=time.monotonic()+8
                while b"locked\n" not in output:
                    if not ready.select(max(0,until-time.monotonic())):
                        raise RuntimeError("Database lock acquisition deadline")
                    chunk=proc.stdout.read1(1024)
                    if not chunk:
                        raise RuntimeError("Lock holder exited before acknowledgement")
                    output+=chunk
            yield
        finally:
            proc.stdin.close()
            proc.wait(timeout=10)


def exercise(host, db, arm):
    """Verify acknowledgement, pending reads, two crash boundaries, replay conflicts and exact quantities."""
    table,key,version=("orders","id","xmin::text") if arm=="conventional" else ("cohesive_orders","order_id","observation_version::text")
    def stamp(order):
        """Read the physical order version without depending on the candidate's receipt or outcome."""
        return scalar(db,f"SELECT {version} FROM {table} WHERE {key}='{order}'")

    def kill():
        """Terminate the actual application immediately; database and scheduler remain running."""
        command(host,"sh","-ec",'kill -KILL "$(cat /tmp/web.pid)"')

    with serve(host):
        original = stamp("legacy")
        control = stamp("control")
        equal("unknown-result",404,get(host,"/shipments/not-retained")[0])
        for identity,order,n in [("", "legacy",1),("bad"," ",1),("bad","legacy",0)]:
            equal("invalid",400,submit(host,identity,order,n)[0])
        with lock_order(db,table,key,"legacy"):
            accepted=receipt(submit(host,"dispatch-1","legacy",1))
            equal("blocked-pending",(202,None),get(host,accepted["resultUrl"]))
            equal("pending-replay",accepted,receipt(submit(host,"dispatch-1","legacy",1)))
            equal("pending-conflict",409,submit(host,"dispatch-1","control",1)[0])
            equal("before-effect",original,stamp("legacy"))
            kill()
    with serve(host):
        terminal(host,accepted,"legacy",1,"Shipped")
        equal("legacy-after",dict(id="legacy",status="Packed",remaining=1,held=True,released=0),http(host)[1])
        changed=stamp("legacy")
        equal("single-native-observation" if arm!="conventional" else "new-tuple",True,
              int(changed)==int(original)+1 if arm!="conventional" else changed!=original)
        equal("unrelated-order",control,stamp("control"))
        equal("completed-conflict",409,submit(host,"dispatch-1","legacy",2)[0])
        failed=receipt(submit(host,"obsolete","legacy",1))
        terminal(host,failed,"legacy",1,"Rejected")
        equal("stale-preserved",changed,stamp("legacy"))
        missing=receipt(submit(host,"missing","absent",1))
        terminal(host,missing,"absent",1,"Rejected")
        # The unheld witness can ship several times; an accidental second effect is observable.
        with ThreadPoolExecutor(max_workers=8) as pool:
            replies=list(pool.map(lambda _: receipt(submit(host,"race","control",1)),range(8)))
        equal("concurrent-receipts",True,all(item==replies[0] for item in replies))
        until=time.monotonic()+20
        while stamp("control")==control:
            if time.monotonic()>until:
                raise WrongObservation("visible-effect","changed control order","unchanged")
            time.sleep(.01)
        kill()
    with serve(host):
        terminal(host,replies[0],"control",1,"Shipped")
        after=stamp("control")
        equal("control-after",dict(id="control",status="Packed",remaining=3,held=False,released=0),http(host,key="control")[1])
        equal("original-url-still-valid",accepted,receipt(submit(host,"dispatch-1","legacy",1)))
        equal("repeat-control",replies[0],receipt(submit(host,"race","control",1)))
        equal("no-repeat-effect",after,stamp("control"))
        terminal(host,accepted,"legacy",1,"Shipped")
        equal("native-race-increment",True,arm=="conventional" or int(after)==int(control)+1)
    return dict(kind="passed",hardKills=2,concurrentSubmissions=8,oldResultPolledBeforeResubmit=True,
                legacyVersionBefore=original,legacyVersionAfter=changed,controlVersionBefore=control,controlVersionAfter=after)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("work","checkpoint","output"):
        parser.add_argument(name,type=Path)
    parser.add_argument("arm")
    args=parser.parse_args()
    facts=json.loads((args.checkpoint/"checkpoint.json").read_text())
    env={"Shippable__PositionKey":facts["fixturePositionKey"],
         "ConnectionStrings__Scheduler":"Endpoint=http://127.0.0.1:8080;TaskHub=default;Authentication=None"}
    try:
        with compiled_host(args.work.resolve(),environment=env) as (host,build):
            if build.returncode:
                result=dict(kind="build",detail=(build.stdout+build.stderr)[-1600:])
            else:
                with carried_database(host,args.checkpoint/"database.dump",facts["databaseSha256"],logical=True) as db, durable_task_scheduler(facts["schedulerImage"],participant=host):
                    result=exercise(host,db,args.arm)
    except WrongObservation as error:
        result=error.result
        if isinstance(result.get("expected"),set):
            result["expected"]=sorted(result["expected"])
        if isinstance(result.get("observed"),set):
            result["observed"]=sorted(result["observed"])
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as error:
        result=dict(kind="setup",detail=str(error))
    args.output.write_text(json.dumps(result,indent=2)+"\n")
