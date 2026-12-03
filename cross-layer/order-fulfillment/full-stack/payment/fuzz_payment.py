"""Exercise random payment payloads at provider thresholds and restart boundaries on real isolated stores."""
import argparse
import json
import random
from pathlib import Path
from verify_payment import app, carried_database, compiled_host, equal, ledger, post, serve, sql, vendor, warehouse_search, within


def run(work,archive):
    """Pin the first admitted amount per order and compare provider decisions and local revisions after four batches."""
    rng=random.Random(114)
    snapshot=json.loads((archive/"checkpoint.json").read_text())
    with compiled_host(work) as (host,build):
        build.check_returncode()
        with carried_database(host,archive/"database.dump",snapshot["databaseSha256"]) as db, warehouse_search(
                host,archive=archive/"search.tar.gz",digest=snapshot["searchSha256"]), vendor(host,initial=archive/"provider-ledger.json") as inv, vendor(host,payment=True) as processor:
            if (work/"payment.sql").exists():
                sql(db,(work/"payment.sql").read_text())
            ids=[]
            with serve(host):
                for _ in range(6):
                    order=post(host,"/orders")[1]["id"]
                    ids.append(order)
                    route="/orders/"+order+"/partner-reservation"
                    equal("eligible-start",202,post(host,route,dict(sku="partner-widget",quantity=1))[0])
                    within("eligible",lambda:app(host,route),lambda r:r[0]==200 and r[1]["state"]=="Reserved")
                prior=ledger(inv)
            amounts={}
            for group in range(4):
                with serve(host):
                    for step in range(16):
                        # Ensure both threshold outcomes have a witness before randomizing identity and amount.
                        order=ids[step] if group==0 and step<2 else rng.choice(ids)
                        amount=(50000,50001)[step] if group==0 and step<2 else rng.choice((-1,0,1,50000,50001,99999))
                        expect=400 if amount<=0 else 409 if order in amounts and amount!=amounts[order] else 202
                        equal("admit",expect,post(host,"/orders/"+order+"/payment-authorization",dict(amountMinor=amount))[0])
                        if expect==202:
                            amounts[order]=amount
            with serve(host):
                rows=within("effects",lambda:ledger(processor,payment=True),lambda x:len(x)==len(amounts))
                equal("ledger-intents",sorted(amounts.items()),sorted((r[1],r[2]) for r in rows))
                for _,order,amount,currency,receipt,declined in rows:
                    equal("provider-classification",("USD",amount>50000),(currency,bool(declined)))
                    decision=dict(state="Declined" if amount>50000 else "Authorized",reference=receipt,revision=1)
                    within("local-decision",lambda:app(host,"/orders/"+order+"/payment-authorization"),lambda x:x==(200,decision))
                equal("reservation-effects",prior,ledger(inv))
    return dict(seed=114,commands=64,restartGroups=4,authorized=sum(r[5]==0 for r in rows),declined=sum(r[5]==1 for r in rows))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("work","archive","output"):
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    args.output.write_text(json.dumps(run(args.work.resolve(),args.archive),indent=2)+"\n")
