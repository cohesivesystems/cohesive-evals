"""Exercise actual split allocations, complete search pages, asymmetric stock and publication recovery."""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import random
import subprocess
import sys

from split_oracle import Warehouse
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"reassignment"))
from verify_moves import app,carried_database,compiled_host,equal,eventually,request,reviews,serve,sql,warehouse_search
from grade import WrongObservation,http


def exercise(host,db):
    """Compare both index documents and customer pages to independently tracked ticket and stock facts."""
    model=Warehouse()
    tested="P019"
    sampled=0
    def pages():
        """Read both public pages and the actual indexed source for each warehouse."""
        return [(app(host,"/locations/"+s+"/pick-list"),request(host,"/warehouse-pick-pages/_doc/"+s)[1]["_source"]["items"])
                for s in ("A","B")]

    def check(label):
        """Require every ranked entry, the unrelated version and the current allocation totals."""
        nonlocal sampled
        equal(label+"-totals", (200,model.allocations(tested)),app(host,"/orders/"+tested+"/pick-allocations"))
        eventually(label+"-pages",pages,[((200,model.page(s)),model.page(s)) for s in ("A","B")])
        after=request(host,"/warehouse-pick-pages/_doc/H")[1]
        equal(label+"-unrelated",(untouched["_version"],untouched["_source"]),(after["_version"],after["_source"]))
        sampled+=1

    def move(line,site,rollback=False):
        """Update the line in the external writer and mirror only committed facts in the oracle."""
        value="NULL" if site is None else "'"+site+"'"
        sql(db,f"BEGIN; UPDATE picking_line SET warehouse={value} WHERE id='{line}';"+("ROLLBACK" if rollback else "COMMIT"))
        if not rollback:
            model.allocate(line,site)

    def priority(value):
        """Change one shared priority affecting every site with a local line."""
        sql(db,f"UPDATE picking_assignment SET priority={value} WHERE order_id='P019'")
        model.assignments[tested]=("A",value)

    with serve(host):
        original_reviews=reviews(host)
        untouched=request(host,"/warehouse-pick-pages/_doc/H")[1]
        equal("unknown-allocation",404,app(host,"/orders/missing/pick-allocations")[0])
        equal("unassigned",(200,[]),app(host,"/orders/legacy/pick-allocations"))
        check("inherited")
        priority(900)
        move("P019-1","B",True)
        check("rollback")
        move("P019-1","B")
        check("split-at-both-tops")
        priority(-500)
        check("below-both-cutoffs")
        priority(900)
        sql(db,"UPDATE picking_stock SET units=0 WHERE location='B' AND sku='x'")
        model.stock[("B","x")]=0
        check("only-B-short")
        sql(db,"UPDATE picking_stock SET units=2 WHERE location='B' AND sku='x'")
        model.stock[("B","x")]=2
        check("restored-stock")
        equal("hold",200,http(host,"hold",key=tested)[0])
        model.orders[tested]=replace(model.orders[tested],held=True)
        check("held-at-both")
        equal("release",200,http(host,"release-quantity",2,tested)[0])
        model.orders[tested]=replace(model.orders[tested],released=2)
        check("released-at-both")
        equal("pause",200,app(host,"/warehouse-consumers/search/pause","POST")[0])
        frozen=pages()
        move("P019-0","B")
        equal("committed-allocations-while-paused",(200,model.allocations(tested)),app(host,"/orders/P019/pick-allocations"))
    with serve(host):
        equal("restart-stays-paused",frozen,pages())
        equal("resume",200,app(host,"/warehouse-consumers/search/resume","POST")[0])
        check("last-line-off-A")
        rng=random.Random(126)
        for i in range(16):
            move("P019-"+str(rng.randrange(2)),rng.choice([None,"A","B"]))
            priority(rng.choice([-100,0,10,100]))
            check("writer-"+str(i))
    with serve(host):
        check("cold-final")
        equal("review-history",original_reviews,reviews(host))
    return dict(kind="passed",completePagePairs=sampled,initialPageSize=50,randomSeed=126,
                writerGroups=16,unrelatedVersion=untouched["_version"],retainedReviews=len(original_reviews))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("work","archive","output"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--sql",type=Path)
    from cohesive_evals.oracles.protocol import grader_args, selected_backend

    args = grader_args(parser)
    manifest=json.loads((args.archive/"checkpoint.json").read_text())
    try:
        with selected_backend(args.oracle):
            with compiled_host(args.work.resolve()) as (host,build):
                if build.returncode:
                    result=dict(kind="build",detail=(build.stdout+build.stderr)[-2400:])
                else:
                    with carried_database(host,args.archive/"database.dump",manifest["databaseSha256"]) as db,warehouse_search(
                            host,archive=args.archive/"search.tar.gz",digest=manifest["searchSha256"]):
                        if args.sql:
                            sql(db,args.sql.read_text())
                        result=exercise(host,db)
    except WrongObservation as error:
        result=error.result
    except (ValueError,RuntimeError,OSError,subprocess.SubprocessError) as error:
        result=dict(kind="setup",detail=str(error))
    args.output.write_text(json.dumps(result,indent=2)+"\n")
