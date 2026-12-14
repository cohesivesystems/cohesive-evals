"""Independently grade partner commitment and local recovery against the external SQLite ledger."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "reassignment"))
from verify_moves import app, carried_database, command, compiled_host, equal, request, reviews, serve, sql, warehouse_search
from qualify import WrongObservation
from reservation_partner import fault, ledger, vendor


def post(host, path, body=None):
    """Return the exact HTTP status and decoded JSON (or None), admitting an empty accepted response."""
    args = ["curl", "--max-time", "3", "-sS", "-w", "\n%{http_code}", "-X", "POST"]
    if body is not None:
        args += ["-H", "Content-Type: application/json", "-d", json.dumps(body)]
    reply = command(host, *args, "http://127.0.0.1:5088" + path).stdout
    value, status = reply.rsplit("\n", 1)
    return int(status), json.loads(value) if value else None


def within(label, observe, predicate):
    """Allow five seconds for a committed result and report the last observation on failure."""
    start = time.monotonic()
    while True:
        value = observe()
        elapsed = time.monotonic() - start
        if elapsed <= 5 and predicate(value):
            return value
        if elapsed >= 5:
            raise WrongObservation(label, "satisfied within five seconds", value)
        time.sleep(.04)


def simultaneous(send, clients=4):
    """Return one result per concurrent caller, propagating transport errors to the grader."""
    with ThreadPoolExecutor(max_workers=clients) as pool:
        futures = [pool.submit(send) for _ in range(clients)]
        return [future.result() for future in futures]


def race(host, route, body):
    """Submit four independent clients' identical intents and require empty acknowledgments."""
    replies = simultaneous(lambda: post(host, route, body))
    equal("concurrent-acceptance", [(202, None)] * len(replies), replies)


def exercise(host, node, *, concurrent=False):
    """Lose the provider reply, kill fulfillment, then reconcile exact provider and order facts."""
    intent = dict(sku="partner-widget", quantity=2)
    pending = dict(state="Pending", reference=None, revision=0)
    with serve(host):
        before_reviews = reviews(host)
        before_stock = app(host, "/inventory/widget")
        before_pages = {site: request(host, "/warehouse-pick-pages/_doc/" + site)[1] for site in ("A","B","H")}
        created_status, order = post(host, "/orders")
        equal("create-order", 201, created_status)
        order_id = order["id"]
        route = "/orders/" + order_id + "/partner-reservation"
        equal("initial", 404, app(host, route)[0])
        equal("invalid-quantity", 400, post(host, route, dict(intent, quantity=0))[0])
        equal("invalid-sku", 400, post(host, route, dict(intent, sku=" "))[0])
        equal("unknown-order", 404, post(host, "/orders/never-created/partner-reservation", intent)[0])
        equal("clean-provider", [], ledger(node))
        fault(node, True)
        if concurrent:
            race(host, route, intent)
        else:
            equal("accepted", (202, None), post(host, route, intent))
        external = within("external-commit", lambda: ledger(node), lambda rows: len(rows) == 1)
        equal("external-payload", [order_id, intent["sku"], 2], external[0][1:4])
        equal("pending", (200, pending), app(host, route))
        equal("pending-replay", (202, None), post(host, route, intent))
        equal("conflict", 409, post(host, route, dict(intent, quantity=3))[0])
        command(host, "sh", "-ec", 'kill -KILL "$(cat /tmp/web.pid)"')
    fault(node, False)
    reserved = dict(state="Reserved", reference=external[0][4], revision=1)
    with serve(host):
        within("recovered-reservation", lambda: app(host, route), lambda reply: reply == (200, reserved))
        equal("completed-replay", (202,None), post(host, route, intent))
        equal("completed-conflict", 409, post(host, route, dict(intent, sku="other"))[0])
    with serve(host):
        equal("retained-state", (200, reserved), app(host, route))
        equal("exact-external-ledger", external, ledger(node))
        equal("local-stock", before_stock, app(host, "/inventory/widget"))
        equal("review-history", before_reviews, reviews(host))
        for site, before in before_pages.items():
            after = request(host, "/warehouse-pick-pages/_doc/" + site)[1]
            equal("unrelated-page-" + site, (before["_version"],before["_source"]), (after["_version"],after["_source"]))
            equal("retained-read-" + site, (200,before["_source"]["items"]),app(host,"/locations/"+site+"/pick-list"))
    return dict(kind="passed", providerReservations=len(external), revision=1, orderId=order_id,
                reference=reserved["reference"], retainedReviews=len(before_reviews), restarts=2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("work", "archive", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--sql", type=Path)
    args = parser.parse_args()
    try:
        snapshot = json.loads((args.archive / "checkpoint.json").read_text())
        with compiled_host(args.work.resolve()) as (host, build):
            if build.returncode:
                result = dict(kind="build", detail=(build.stdout + build.stderr)[-2000:])
            else:
                with carried_database(host, args.archive / "database.dump", snapshot["databaseSha256"]) as db, warehouse_search(
                        host, archive=args.archive / "search.tar.gz", digest=snapshot["searchSha256"]), vendor(host) as node:
                    if args.sql:
                        sql(db,args.sql.read_text())
                    result = exercise(host,node)
    except WrongObservation as err:
        result = err.result
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as err:
        result = dict(kind="setup", detail=str(err))
    args.output.write_text(json.dumps(result,indent=2) + "\n")
