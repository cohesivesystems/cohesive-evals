"""Qualify local payment decisions against private processor and reservation ledgers across actual process death."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "partner-reservation"))
from verify_partner import (WrongObservation, app, carried_database, command, compiled_host, equal, fault, ledger,
                            post, race, request, reviews, serve, sql, vendor, warehouse_search, within)


def lost_decline(host, inventory, processor, key, *, replace=None):
    """Drop a negative decision on a fresh processor and check exclusive recovery under the same key. Optionally replace the stopped host."""
    route = f"/orders/{key}/payment-authorization"
    before = ledger(inventory)
    amount = {"amountMinor": 50001}
    terminal = (200, dict(state="Declined", reference=None, revision=1))
    with serve(host):
        fault(processor, True)
        race(host, route, amount)
        decisions = within("decline-commit", lambda: ledger(processor, payment=True), lambda rows: len(rows) == 1)
        equal("declined-by-provider", [key, 50001, "USD", None, 1], decisions[0][1:])
        equal("pending-decline", (200, dict(state="Pending", reference=None, revision=0)), app(host, route))
        command(host, "sh", "-ec", 'kill -KILL "$(cat /tmp/web.pid)"')
    if replace is not None:
        replace()
    fault(processor, False)
    with serve(host):
        within("declined-after-loss", lambda: app(host, route), lambda observation: observation == terminal)
        race(host, route, amount)
        equal("cannot-replace-decline", 409, post(host, route, {"amountMinor": 1200})[0])
    with serve(host):
        equal("retained-decline", terminal, app(host, route))
        equal("one-decision", decisions, ledger(processor, payment=True))
        equal("original-reservation", before, ledger(inventory))
    return dict(kind="passed", declines=1, revision=1, racingPosts=8, restarts=2)


def exercise(host, inventory, processor, key, *, replace=None):
    """Check both decisions and prior reads, optionally swapping hosts after a lost approval."""
    route = "/orders/"+key+"/payment-authorization"
    money = {"amountMinor":1200}
    pending = {"state":"Pending","reference":None,"revision":0}
    inv = ledger(inventory)
    original = next(r for r in inv if r[1]==key)
    with serve(host):
        prior_reviews = reviews(host)
        stock = app(host,"/inventory/widget")
        docs = {k:request(host,"/warehouse-pick-pages/_doc/"+k)[1] for k in ("A","B","H")}
        equal("no-authorization",404,app(host,route)[0])
        for invalid in (0,-1,"wrong"):
            equal("invalid-amount",400,post(host,route,{"amountMinor":invalid})[0])
        equal("unknown-order",404,post(host,"/orders/absent/payment-authorization",money)[0])
        status, order = post(host,"/orders")
        equal("new-order",201,status)
        second = "/orders/"+order["id"]
        equal("reservation-required",409,post(host,second+"/payment-authorization",money)[0])
        equal("no-early-charge",[],ledger(processor,payment=True))
        fault(processor,True)
        race(host, route, {"amountMinor": 1200})
        first = within("processor-commit",lambda:ledger(processor,payment=True),lambda rows:len(rows)==1)[0]
        equal("processor-intent",[key,1200,"USD"],first[1:4])
        equal("approved-by-provider",True,not first[5] and isinstance(first[4],str) and bool(first[4]))
        equal("pending", (200,pending),app(host,route))
        equal("pending-conflict",409,post(host,route,{"amountMinor":1201})[0])
        command(host,"sh","-ec",'kill -KILL "$(cat /tmp/web.pid)"')
    if replace is not None:
        replace()
    fault(processor, False)
    approved = dict(state="Authorized",reference=first[4],revision=1)
    declined = dict(state="Declined",reference=None,revision=1)
    with serve(host):
        within("approved-after-loss",lambda:app(host,route),lambda observed:observed==(200,approved))
        race(host, route, {"amountMinor": 1200})
        equal("post-completion-conflict",409,post(host,route,{"amountMinor":1201})[0])
        equal("reservation-ledger-unchanged",inv,ledger(inventory))
        equal("partner-order",(200,dict(state="Reserved",reference=original[4],revision=1)),app(host,"/orders/"+key+"/partner-reservation"))
        equal("second-reserve",202,post(host,second+"/partner-reservation",{"sku":"partner-widget","quantity":1})[0])
        within("second-eligible",lambda:app(host,second+"/partner-reservation"),lambda reply:reply[0]==200 and reply[1]["state"]=="Reserved")
        before_decline = ledger(inventory)
        race(host, second+"/payment-authorization", {"amountMinor": 50001})
        within("terminal-decline",lambda:app(host,second+"/payment-authorization"),lambda observed:observed==(200,declined))
    with serve(host):
        race(host, second+"/payment-authorization", {"amountMinor": 50001})
        equal("retained-decline",(200,declined),app(host,second+"/payment-authorization"))
        equal("retained-approval",(200,approved),app(host,route))
        rows=ledger(processor,payment=True)
        equal("total-decisions",2,len(rows))
        equal("original-authorization",first,rows[0])
        equal("single-decline",[order["id"],50001,"USD",None,1],rows[1][1:])
        equal("no-additional-reservations",before_decline,ledger(inventory))
        equal("local-stock",stock,app(host,"/inventory/widget"))
        equal("review-history",prior_reviews,reviews(host))
        for site,before in docs.items():
            after=request(host,"/warehouse-pick-pages/_doc/"+site)[1]
            equal("unchanged-page-"+site,(before["_version"],before["_source"]),(after["_version"],after["_source"]))
            equal("retained-page-"+site,(200,before["_source"]["items"]),app(host,"/locations/"+site+"/pick-list"))
    return dict(kind="passed",authorizations=1,declines=1,localRevisions=[1,1],racingPosts=16,retainedReviews=len(prior_reviews))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("work","archive","output"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--order",required=True)
    parser.add_argument("--sql", type=Path)
    args=parser.parse_args()
    snapshot=json.loads((args.archive/"checkpoint.json").read_text())
    try:
        with compiled_host(args.work.resolve()) as (host,build):
            if build.returncode:
                result=dict(kind="build",detail=(build.stdout+build.stderr)[-2200:])
            else:
                with carried_database(host,args.archive/"database.dump",snapshot["databaseSha256"]) as db, warehouse_search(
                        host,archive=args.archive/"search.tar.gz",digest=snapshot["searchSha256"]), vendor(
                        host,initial=args.archive/"provider-ledger.json") as inv, vendor(host,payment=True,initial=(args.archive/"payment-ledger.json") if (args.archive/"payment-ledger.json").exists() else None) as processor:
                    if args.sql:
                        sql(db,args.sql.read_text())
                    result=exercise(host,inv,processor,args.order)
    except WrongObservation as error:
        result=error.result
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as error:
        result=dict(kind="setup",detail=str(error))
    args.output.write_text(json.dumps(result,indent=2)+"\n")
