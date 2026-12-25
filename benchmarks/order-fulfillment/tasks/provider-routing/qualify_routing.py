"""Qualify warehouse routing on the frozen v1 reservation apps and independent provider ledgers."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.harness.sandbox import files

HERE = Path(__file__).resolve().parent
TASKS = HERE.parent
sys.path.insert(0, str(TASKS / "partner-reservation"))
from repair import replace
import verify_partner as v1
from reservation_partner import external_service
from warehouse_grade import verify_reservation

INTENT = dict(sku="partner-widget", quantity=2)
PENDING = dict(state="Pending", reference=None, revision=0)
NORTH = "North"
SOUTH = "South"


def reservation(order):
    """Use the original per-order endpoint for every command and observation."""
    return f"/orders/{order}/partner-reservation"


def seed_ledger(node, records):
    """Restore provider facts privately and reject a partial restoration."""
    script = """import json, sqlite3, sys
with sqlite3.connect('/tmp/partner.sqlite') as db:
    db.executemany('INSERT INTO reservations VALUES(?,?,?,?,?)', json.load(sys.stdin))
"""
    subprocess.run(["docker", "exec", "-i", node, "python", "-c", script],
                   input=json.dumps(records), text=True, check=True, timeout=10)
    if v1.ledger(node) != records:
        raise ValueError("Incomplete provider restore")


def lose_next(node, count):
    """Block subsequent calls only after one new request commits beyond the inherited count."""
    subprocess.run(["docker", "exec", node, "sh", "-ec", 'echo "$1" >/tmp/lose-reply', "fault", str(count)],
                   check=True, timeout=10)


def attempts(node):
    """Read every attempted method and request key through the grader's private side channel."""
    script = ("import json,sqlite3; db=sqlite3.connect('/tmp/partner.sqlite'); "
              "print(json.dumps(db.execute('SELECT method,key FROM attempts ORDER BY rowid').fetchall()))")
    return json.loads(subprocess.check_output(["docker", "exec", node, "python", "-c", script],
                                              text=True, timeout=10))


def retained(host):
    """Compare physical page versions, public pages, inventory and the full review history."""
    pages = {}
    for site in ("A", "B", "H"):
        status, doc = v1.request(host, "/warehouse-pick-pages/_doc/" + site)
        v1.equal("page/" + site, 200, status)
        v1.equal("read/" + site, (200, doc["_source"]["items"]), v1.app(host, f"/locations/{site}/pick-list"))
        pages[site] = [doc["_version"], doc["_source"]]
    return dict(pages=pages, reviews=v1.reviews(host), inventory=list(v1.app(host, "/inventory/widget")))


def admit(host):
    """Create a fresh order and race identical admissions under the current warehouse assignment."""
    status, order = v1.post(host, "/orders")
    v1.equal("create", 201, status)
    route = reservation(order["id"])
    v1.equal("unsubmitted", 404, v1.app(host, route)[0])
    v1.equal("invalid-quantity", 400, v1.post(host, route, dict(INTENT, quantity=0))[0])
    v1.equal("invalid-sku", 400, v1.post(host, route, dict(INTENT, sku=" "))[0])
    v1.race(host, route, INTENT)
    return order["id"]


def crash(host, order):
    """Require pending replay and conflict semantics before killing the worker without shutdown."""
    route = reservation(order)
    v1.equal("pending", (200, PENDING), v1.app(host, route))
    v1.equal("pending-retry", (202, None), v1.post(host, route, INTENT))
    v1.equal("pending-conflict", 409, v1.post(host, route, dict(INTENT, quantity=3))[0])
    v1.command(host, "sh", "-ec", 'kill -KILL "$(cat /tmp/web.pid)"')


def committed(label, node, prior, order):
    """Observe one new external effect with the requested payload and the exact retained prefix."""
    rows = v1.within(label, lambda: v1.ledger(node), lambda value: len(value) > len(prior))
    v1.equal(label + "/prefix", prior, rows[:-1])
    v1.equal(label + "/intent", [order, INTENT["sku"], INTENT["quantity"]], rows[-1][1:4])
    return rows[-1]


def resolved(host, row, label):
    """Check the provider-issued reference and a single revision through the original HTTP surface."""
    route = reservation(row[1])
    expected = (200, dict(state="Reserved", reference=row[4], revision=1))
    v1.within(label, lambda: v1.app(host, route), lambda reply: reply == expected)
    v1.equal(label + "/replay", (202, None), v1.post(host, route, INTENT))
    v1.equal(label + "/conflict", 409, v1.post(host, route, dict(INTENT, sku="other"))[0])


def prepare(parent, archive, out):
    """Create the unresolved handoff once with the unmodified v1 executable, before installing P1."""
    pin = read_json(archive / "checkpoint.json")
    if files(parent) != pin["source"]:
        raise ValueError("Expected the exact v1 reservation application named by the payment dispatch")
    verify_reservation(archive, pin, pin["priorPartner"])
    book = archive / "provider-ledger.json"
    north = read_json(book)
    with v1.compiled_host(parent) as (host, build):
        build.check_returncode()
        with (v1.carried_database(host, archive / "database.dump", pin["databaseSha256"], out / "pending.dump"),
              v1.warehouse_search(host, archive=archive / "search.tar.gz", digest=pin["searchSha256"]),
              v1.vendor(host, initial=book) as node, v1.serve(host)):
            resolved(host, north[0], "legacy-completed")
            prior = retained(host)
            lose_next(node, len(north))
            order = admit(host)
            north.append(committed("legacy-commit", node, north, order))
            crash(host, order)
            v1.equal("legacy-ledger", north, v1.ledger(node))
    dump(out / "north.json", north)
    dump(out / "retained.json", prior)
    return dict(checkpoint=sha(archive / "checkpoint.json"), database=sha(out / "pending.dump"),
                north=sha(out / "north.json"), retained=sha(out / "retained.json"), search=pin["searchSha256"])


def check_attempts(label, records, calls):
    """Reject foreign lookups even when the wrong provider returned 404 and committed nothing."""
    # Each provider has its own key namespace. A miss still exposes the request key.
    for provider in (NORTH, SOUTH):
        allowed = {row[0] for row in records[provider]}
        unexpected = [method for method, key in calls[provider] if key not in allowed]
        v1.equal(label + "/unexpected-attempt/" + provider, [], unexpected)


def audit(nodes, expected, label):
    """Verify both complete ledgers and all attempts independently of the application's claims."""
    calls = {name: attempts(node) for name, node in nodes.items()}
    check_attempts(label, expected, calls)
    for name, node in nodes.items():
        v1.equal(label + "/ledger/" + name, expected[name], v1.ledger(node))
    return calls


def configure(host, a, b):
    """Replace trusted host settings between process lifetimes without touching application data."""
    routes = json.dumps({"PartnerRoutes": {"A": a, "B": b}})
    v1.command(host, "sh", "-ec", 'printf "%s" "$1" > appsettings.json', "configure", routes)


def recover(host, nodes, expected, provider, label):
    """Require the original receipt and classify wrong-provider traffic before a generic timeout."""
    row = expected[provider][-1]
    try:
        resolved(host, row, label)
    except v1.WrongObservation:
        audit(nodes, expected, label)
        raise
    calls = audit(nodes, expected, label)
    v1.equal(label + "/original-key", True, any(key == row[0] for _, key in calls[provider]))


def fresh(host, nodes, expected, provider, label):
    """Admit a distinct intent and reject a wrong destination even if the response was successful."""
    order = admit(host)
    other = NORTH if provider == SOUTH else SOUTH
    try:
        row = committed(label, nodes[provider], expected[provider], order)
    except v1.WrongObservation:
        v1.equal(label + "/wrong-provider", len(expected[other]), len(v1.ledger(nodes[other])))
        raise
    expected[provider].append(row)
    return row


def exercise(host, nodes, north, prior):
    """Recover the v1 intent, then reverse both warehouse routes during a second lost reply."""
    expected = {NORTH: north.copy(), SOUTH: []}
    configure(host, SOUTH, NORTH)
    with v1.serve(host, site="A"):
        recover(host, nodes, expected, NORTH, "inherited")
        resolved(host, north[0], "completed")
        v1.equal("missing-order", 404, v1.post(host, reservation("unknown"), INTENT)[0])
        lose_next(nodes[SOUTH], 0)
        row = fresh(host, nodes, expected, SOUTH, "first-new")
        crash(host, row[1])
    before = audit(nodes, expected, "before-change")
    configure(host, NORTH, SOUTH)
    v1.fault(nodes[SOUTH], False)
    with v1.serve(host, site="A"):
        recover(host, nodes, expected, SOUTH, "changed")
        after = attempts(nodes[SOUTH])[len(before[SOUTH]):]
        v1.equal("changed/reconciled", True, any(key == row[0] for _, key in after))
        resolved(host, fresh(host, nodes, expected, NORTH, "new-A"), "new-A")
    with v1.serve(host, site="B"):
        resolved(host, fresh(host, nodes, expected, SOUTH, "new-B"), "new-B")
        for provider, records in expected.items():
            for index, receipt in enumerate(records):
                resolved(host, receipt, f"retained/{provider}/{index}")
        v1.equal("retained-warehouse", prior, retained(host))
    calls = audit(nodes, expected, "final")
    return dict(kind="passed", recovered=[NORTH, SOUTH], newOrders=[SOUTH, NORTH, SOUTH],
                commitments={name: len(rows) for name, rows in expected.items()},
                attempts={name: {verb: sum(op == verb for op, _ in log) for verb in ("GET", "POST")}
                          for name, log in calls.items()}, retainedReviews=len(prior["reviews"]))


def grade(work, archive, out, pin):
    """Run one clean restore. Build and setup failures cannot count as detected controls."""
    for filename, key in (("north.json", "north"), ("retained.json", "retained")):
        if sha(out / filename) != pin[key]:
            raise ValueError("Changed handoff " + filename)
    if sha(archive / "checkpoint.json") != pin["checkpoint"]:
        raise ValueError("Changed v1 parent")
    north = read_json(out / "north.json")
    prior = read_json(out / "retained.json")
    with v1.compiled_host(work) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1600:])
        with (v1.carried_database(host, out / "pending.dump", pin["database"]) as db,
              v1.warehouse_search(host, archive=archive / "search.tar.gz", digest=pin["search"]),
              external_service(host, HERE / "observed_provider.py", 8181) as first,
              external_service(host, HERE / "south.py", 8182, modules=[HERE / "observed_provider.py"]) as second):
            seed_ledger(first, north)
            for _ in range(2):
                v1.sql(db, (work / "routing.sql").read_text())
            try:
                return exercise(host, {NORTH: first, SOUTH: second}, north, prior)
            except v1.WrongObservation as failure:
                return failure.result


PROJECT = Path("src/Fulfillment.Application")
CONTROLS = {
    "reroute": ("PartnerReservationStore.cs", "reader.GetString(4)", "route.Provider",
                "inherited/unexpected-attempt/South"),
    "sticky": ("ReservationRoute.cs", "return new(provider);", 'return new("North");',
               "first-new/wrong-provider"),
}


def stage(parent, work, arm, control):
    """Apply only the route delta and optionally one independently selected defect."""
    shutil.copytree(parent, work)
    subprocess.run(["git", "apply", "--no-index", str(HERE / (arm + ".patch"))], cwd=work, check=True)
    shutil.copyfile(HERE / "routing.sql", work / "routing.sql")
    shutil.copyfile(HERE / "ReservationRoute.cs", work / PROJECT / "ReservationRoute.cs")
    if control in CONTROLS:
        filename, anchor, replacement, _ = CONTROLS[control]
        replace(work / PROJECT / filename, anchor, replacement)


def qualify(arm, parent, out):
    """Freeze v1 once and independently restore each implementation on the same starting facts."""
    archive = TASKS / "payment/evidence" / arm
    out.mkdir(parents=True)
    pin = prepare(parent, archive, out)
    dump(out / "pin.json", pin)
    panel(arm, parent, out, pin)


def panel(arm, parent, out, pin):
    """Run a positive reference and named negative controls, preserving failure classifications."""
    results = {}
    archive = TASKS / "payment/evidence" / arm
    for name in ("reference", *CONTROLS):
        work = out / name
        stage(parent, work, arm, name)
        try:
            result = grade(work, archive, out, pin)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            dump(out / (name + ".json"), dict(kind="setup", error=type(error).__name__))
            raise
        dump(out / (name + ".json"), result)
        print(arm, name, result["kind"], result.get("assertion", ""), flush=True)
        if name == "reference":
            if result["kind"] != "passed":
                raise RuntimeError(f"Failed reference: {result}")
        elif result["kind"] != "behavioral" or result["assertion"] != CONTROLS[name][-1]:
            raise RuntimeError(f"Missed control {name}: {result}")
        results[name] = result
    inputs = ("task.md", "observed_provider.py", "south.py", "qualify_routing.py", "routing.sql",
              "ReservationRoute.cs", arm + ".patch")
    dump(out / "results.json", dict(arm=arm, handoff=pin, cases=results,
                                    inputs={name: sha(HERE / name) for name in inputs},
                                    application=files(out / "reference" / PROJECT)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=("conventional", "cohesive"))
    parser.add_argument("parent", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    qualify(args.arm, args.parent.resolve(), args.output.resolve())
