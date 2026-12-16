"""Deliver stale and repeated expiry notices while observing the independent partner and warehouse."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import random
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "partner-reservation"))
from verify_partner import WrongObservation, app, carried_database, command, compiled_host, equal, ledger, post, request, reviews, serve, sql, vendor, warehouse_search, within


def private(node, statement, *parameters):
    """Read or change fixture facts outside the application using parameterized SQLite statements."""
    script = ("import json,sqlite3,sys; con=sqlite3.connect('/tmp/partner.sqlite'); "
              "rows=con.execute(sys.argv[1],json.loads(sys.argv[2])).fetchall(); con.commit(); print(json.dumps(rows))")
    result = subprocess.check_output(["docker", "exec", node, "python", "-c", script, statement,
                                      json.dumps(parameters)], text=True)
    return json.loads(result)


def check_replacement(before, after, order, original, replacement):
    """Preserve every inherited reservation and require exactly one matching new allocation."""
    sources = [row for row in before if row[1] == order and row[4] == original]
    if len(sources) != 1:
        raise ValueError("Expected one source reservation for the expired reference")
    equal("retained-reservations", before, after[:len(before)])
    expected = [*sources[0][1:4], replacement]
    equal("reserved-quantities", [expected], [row[1:] for row in after[len(before):]])


def exercise(host, node, order, original):
    """Lose a replacement reply, restart, then expire the replacement and deliver shuffled old notices."""
    route = f"/orders/{order}/partner-reservation"
    events = f"/orders/{order}/partner-expiries"

    def deliver(reference):
        """Use the client's public notice endpoint and require its durable acceptance response."""
        equal("accepted-notice", (202, None), post(host, events, {"reference": reference}))

    def visible(state, ref, revision):
        """Poll public state to the independent current provider identity and exact monotonic revision."""
        wanted = (200, dict(state=state, reference=ref, revision=revision))
        within(state, lambda: app(host, route), lambda result: result == wanted)

    def active():
        """Read provider commitments that have no expiry, independently of the application's state."""
        return private(node, "SELECT reference FROM reservations WHERE order_id=? AND reference NOT IN "
                       "(SELECT reference FROM expiries) ORDER BY reference", order)

    reservations = ledger(node)
    with serve(host):
        visible("Reserved", original, 1)
        before = reviews(host)
        stock = app(host, "/inventory/widget")
        pages = {k: request(host, "/warehouse-pick-pages/_doc/" + k)[1] for k in ("A","B","H")}
        equal("initial-review-inbox", (200, []), app(host, "/partner-recovery-reviews"))
        equal("blank-notice", 400, post(host, events, {"reference": " "})[0])
        equal("missing-order", 404, post(host, "/orders/missing/partner-expiries", {"reference": original})[0])
        private(node, "INSERT INTO expiries VALUES(?,1)", original)
        subprocess.run(["docker", "exec", node, "touch", "/tmp/lose-replacement"], check=True)
        deliver(original)
        replaced = within("external-replacement", active, lambda rows: len(rows) == 1)
        replacement = replaced[0][0]
        equal("fresh-reference", True, replacement != original)
        visible("Replacing", original, 1)
        command(host, "sh", "-ec", 'kill -KILL "$(cat /tmp/web.pid)"')
    subprocess.run(["docker", "exec", node, "unlink", "/tmp/lose-replacement"], check=True)
    with serve(host):
        visible("Reserved", replacement, 2)
        deliver(original)
        visible("Reserved", replacement, 2)
        equal("preserved-active", [[replacement]], active())
        private(node, "INSERT INTO expiries VALUES(?,0)", replacement)
        deliver(replacement)
        visible("NeedsReview", replacement, 3)
    rng = random.Random(122)
    for _ in range(4):
        with serve(host):
            notices = [rng.choice([original, replacement, "unrelated-reference"]) for _ in range(12)]
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(deliver, notices))
            visible("NeedsReview", replacement, 3)
            equal("one-review", (200, [dict(orderId=order, reference=replacement, reason="NoStock")]),
                  app(host, "/partner-recovery-reviews"))
    with serve(host):
        equal("no-active-after-no-stock", [], active())
        equal("one-replacement-and-one-decline", [[original, replacement, 201], [replacement, None, 422]],
              private(node, "SELECT expired,replacement,status FROM replacements ORDER BY rowid"))
        check_replacement(reservations, ledger(node), order, original, replacement)
        equal("preserved-reviews", before, reviews(host))
        equal("preserved-inventory", stock, app(host, "/inventory/widget"))
        for site, doc in pages.items():
            after = request(host, "/warehouse-pick-pages/_doc/" + site)[1]
            equal("retained-page-" + site, (doc["_version"], doc["_source"]), (after["_version"], after["_source"]))
    return dict(kind="passed", providerCommits=1, terminalNoStock=1, finalRevision=3,
                replayedNotices=48, replaySeed=122, restartGroups=4)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("work", "archive", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--sql", type=Path)
    args = parser.parse_args()
    facts = json.loads((args.archive / "checkpoint.json").read_text())
    rows = json.loads((args.archive / "provider-ledger.json").read_text())
    try:
        with compiled_host(args.work.resolve()) as (host, build):
            if build.returncode:
                result = dict(kind="build", detail=(build.stdout + build.stderr)[-2400:])
            else:
                with carried_database(host,args.archive/"database.dump",facts["databaseSha256"]) as db, warehouse_search(
                        host,archive=args.archive/"search.tar.gz",digest=facts["searchSha256"]), vendor(
                        host,initial=args.archive/"provider-ledger.json",expiry=True) as node:
                    if args.sql:
                        sql(db,args.sql.read_text())
                    result = exercise(host, node, rows[0][1], rows[0][4])
    except WrongObservation as error:
        result = error.result
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as error:
        result = dict(kind="setup", detail=str(error))
    args.output.write_text(json.dumps(result,indent=2)+"\n")
