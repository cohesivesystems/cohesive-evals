"""Interrupt the PostgreSQL checkpoint after an acknowledged Elasticsearch replacement and observe replay."""
import argparse
import json
from pathlib import Path
import time

from verify import WrongObservation, app, carried_database, check_page, compiled_host, equal, request, serve, sql, warehouse_search
from cutover_pages import expected
from rollback import scalar
from grade_release import DOTNET


def eventually(label,observe,predicate,seconds=20):
    """Require an independently observed state before a deadline and report the final value on failure."""
    end=time.monotonic()+seconds
    while True:
        value=observe()
        if predicate(value):
            return value
        if time.monotonic()>=end:
            raise WrongObservation(label, "condition met before deadline", value)
        time.sleep(.1)


def run(work,archive,migration):
    """Keep the dirty claim uncommitted while checking the acknowledged destination, then restart and release."""
    digest=json.loads((archive/"checkpoint.json").read_text())["databaseSha256"]
    with compiled_host(work) as (host,build):
        build.check_returncode()
        with carried_database(host,archive/"database.dump",digest) as db, warehouse_search(host):
            sql(db,migration.read_text())
            return exercise(host, db)


def exercise(host, db, *, runtime=DOTNET):
    """Lose the local acknowledgment after a successful replacement, then check idempotent replay."""
    with serve(host, runtime=runtime):
        equal("start",202,app(host,"/warehouse-publications","POST")[0])
        eventually("active",lambda:app(host,"/warehouse-publications"),lambda r:r==(200,{"state":"Active"}))
        before=request(host,"/warehouse-pick-pages/_doc/B")[1]["_version"]
        sql(db,"""CREATE SEQUENCE es_ack_failed;
            CREATE FUNCTION hold_dirty_ack() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN PERFORM nextval('es_ack_failed'); RAISE EXCEPTION 'injected lost local checkpoint'; END; $$;
            CREATE CONSTRAINT TRIGGER block_ack AFTER DELETE ON pick_dirty DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW WHEN (OLD.location='B') EXECUTE FUNCTION hold_dirty_ack();
            UPDATE picking_stock SET units=1 WHERE location='B' AND sku='x';""")
        eventually("fault-fired",lambda:scalar(db,"SELECT is_called FROM es_ack_failed"),lambda v:v=="t")
    equal("claim-retained","1",scalar(db,"SELECT count(*) FROM pick_dirty WHERE location='B'"))
    _,written=request(host,"/warehouse-pick-pages/_doc/B")
    equal("destination-acknowledged",[],written["_source"]["items"])
    if written["_version"]<=before:
        raise WrongObservation("replacement", f"version above {before}", written["_version"])
    sql(db,"DROP TRIGGER block_ack ON pick_dirty;")
    with serve(host, runtime=runtime):
        eventually("replayed-claim",lambda:scalar(db,"SELECT count(*) FROM pick_dirty WHERE location='B'"),lambda v:v=="0")
        _,after=request(host,"/warehouse-pick-pages/_doc/B")
        equal("same-document",written["_source"],after["_source"])
        if after["_version"]<=written["_version"]:
            raise WrongObservation("replay", f"version above {written['_version']}", after["_version"])
        check_page(host,"B",[])
        check_page(host,"H",expected("H"))
    return dict(fault="destination acknowledged, local transaction aborted",retainedClaims=1,finalClaims=0,
                beforeVersion=before,acknowledgedVersion=written["_version"],replayedVersion=after["_version"],
                sameLogicalDocument=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("work","archive","output"):
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    args.output.write_text(json.dumps(run(args.work.resolve(),args.archive,args.work/"publish.sql"),indent=2)+"\n")
