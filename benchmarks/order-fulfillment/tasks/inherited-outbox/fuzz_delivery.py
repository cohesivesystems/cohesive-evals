"""Exercise shuffled commits, rollbacks and repeated deliveries against a per-commit ledger and full pages."""
import argparse
import json
import random
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "reassignment"))
from verify_moves import (LINE, OLD, NEW, app, carried_database, change, compiled_host, equal, eventually,
                          request, reviews, serve, sql, warehouse_search, wanted)


def run(work, archive, seed):
    """Compare search and review projections after every action, including reused parent pairs."""
    facts = json.loads((archive / "checkpoint.json").read_text())
    schedule = ["move"] * 5 + ["rollback"] * 3 + ["rewrite"] * 3 + ["redeliver"] * 5
    random.Random(seed).shuffle(schedule)
    parent = OLD
    ledger = []
    with compiled_host(work) as (host, build):
        build.check_returncode()
        with carried_database(host, archive / "database.dump", facts["databaseSha256"]) as db, warehouse_search(
                host, archive=archive / "search.tar.gz", digest=facts["searchSha256"]):
            sql(db, (work / "review.sql").read_text())
            with serve(host):
                quiet = request(host, "/warehouse-pick-pages/_doc/H")[1]["_version"]
                for action in schedule:
                    other = NEW if parent == OLD else OLD
                    if action == "redeliver":
                        equal("redelivery-request", 202, app(host, "/warehouse-consumers/reviews/replay", "POST")[0])
                    elif action == "move":
                        change(db, parent, other)
                        ledger.append([LINE, parent, other])
                        parent = other
                    else:
                        change(db, parent, other if action == "rollback" else parent, rollback=action == "rollback")
                    eventually("per-event-review", lambda: [[r["lineId"], r["previousOrderId"], r["orderId"]]
                                                             for r in reviews(host)], ledger)
                    for site in ("A", "B"):
                        eventually("per-event-page-" + site, lambda: app(host, "/locations/" + site + "/pick-list")[1],
                                   wanted(site, parent == NEW))
                equal("quiet-H", quiet, request(host, "/warehouse-pick-pages/_doc/H")[1]["_version"])
    return dict(seed=seed, actions=schedule, committedMoves=len(ledger), unchangedVersionH=quiet)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("work", "archive", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--seed", type=int, default=138)
    args = parser.parse_args()
    args.output.write_text(json.dumps(run(args.work.resolve(), args.archive, args.seed), indent=2) + "\n")
