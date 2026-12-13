"""Replay seeded real HTTP operations across restarts and compare each durable intent with the external ledger."""
import argparse
import json
import random
from pathlib import Path
from verify_partner import app, carried_database, compiled_host, equal, ledger, post, serve, sql, vendor, warehouse_search, within


def run(work, archive, seed):
    """Exercise concurrent-order backlog, exact replay and conflicting admissions in a deterministic command order."""
    checkpoint = json.loads((archive / "checkpoint.json").read_text())
    with compiled_host(work) as (host, build):
        build.check_returncode()
        with carried_database(host,archive / "database.dump",checkpoint["databaseSha256"]) as db, warehouse_search(
                host,archive=archive / "search.tar.gz",digest=checkpoint["searchSha256"]), vendor(host) as node:
            if (work / "partner.sql").exists():
                sql(db,(work / "partner.sql").read_text())
            return exercise(host, node, seed)


def exercise(host, node, seed):
    """Run the fixed wire workload on the caller's isolated, already migrated services."""
    rng = random.Random(seed)
    with serve(host):
        ids = [post(host,"/orders")[1]["id"] for _ in range(6)]
    intents = {}
    for _ in range(4):
        with serve(host):
            for _ in range(16):
                order = rng.choice(ids)
                quantity = rng.randint(0,3)
                status = 400 if quantity == 0 else 409 if order in intents and intents[order] != quantity else 202
                equal("admission",status,post(host,"/orders/"+order+"/partner-reservation",dict(sku="partner-widget",quantity=quantity))[0])
                if status == 202:
                    intents[order] = quantity
    with serve(host):
        rows = within("provider-ledger",lambda: ledger(node),lambda rows: len(rows)==len(intents))
        equal("provider-quantities", sorted(intents.items()), sorted((r[1],r[3]) for r in rows))
        for _,order,_,_,reference in rows:
            route = "/orders/"+order+"/partner-reservation"
            expected = (200,dict(state="Reserved",reference=reference,revision=1))
            within("reference-and-revision",lambda:app(host,route),lambda observed: observed==expected)
    return dict(seed=seed,commands=64,groups=4,orders=len(ids),providerReservations=len(rows))


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("work","archive","output"):
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    args.output.write_text(json.dumps(run(args.work.resolve(),args.archive,112),indent=2)+"\n")
