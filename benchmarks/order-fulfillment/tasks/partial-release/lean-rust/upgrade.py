"""Run the shared release grader across a real host replacement and a second migration."""
from contextlib import contextmanager
from dataclasses import asdict
import json
import subprocess
import sys

from cohesive_evals.evidence import dump, sha
from cohesive_evals.runtime import wait
from release import CASE, HERE, prepare
import qualify

DRIVER = CASE / "full-stack/driver"
sys.path.insert(0, str(DRIVER))
sys.path.insert(0, str(CASE / "full-stack"))
import grade_release
import release_oracle
from checkpoint.lifecycle_checks import Mismatch, before_restart, expect, shipping, state

MIGRATION = HERE / "migrate.sql"


def migrate(case, rejection=None):
    """Run the offline operator script. A negative control must fail for its named reason."""
    result = subprocess.run(
        ["docker", "exec", "-i", case.db.container, "psql", "-Xq", "-v", "ON_ERROR_STOP=1",
         "-U", "postgres", "-d", case.database], text=True, input=MIGRATION.read_text(),
        capture_output=True, timeout=30)
    if rejection is None:
        result.check_returncode()
    elif not result.returncode or rejection not in result.stderr:
        raise Mismatch("migration refusal", rejection, result.stderr)


def snapshot(case):
    """Observe physical versions, business rows, retained calls and receipts together."""
    return case.observe("""SELECT json_build_object(
        'pin', (SELECT pin FROM cohesive.deployment),
        'rows', (SELECT json_agg(e ORDER BY ordinal) FROM cohesive.entities e),
        'calls', (SELECT json_agg(i ORDER BY arrival) FROM cohesive.invocations i),
        'receipts', (SELECT json_agg(r ORDER BY instance,step) FROM cohesive.receipts r))""")


def reject_wrong_host(case, build, checks):
    """Verify both directions of the deployment fence without permitting a worker to start."""
    result = subprocess.run([build / "production", build / prepare.MODEL, "--inspect-infra"],
                            env=case.env, capture_output=True, text=True, timeout=20)
    expect("deployment fence", result.returncode != 0 and
           "database deployment mismatch" in result.stderr, True, checks)


def request(api, operation="shipping", quantity=None, key="legacy"):
    """Adapt the shared commands to the host's ephemeral loopback port."""
    return api.request("GET" if operation == "shipping" else "POST", f"/orders/{key}/{operation}",
                       None if quantity is None else {"quantity": quantity})


def carried(case, new):
    """Migrate a held order alongside a completed fulfillment with its original receipt."""
    checks = []
    old = case.build
    case.seed(dict(orders=[dict(id="legacy", status="Submitted", remaining=3),
                           dict(id="booked", status="Draft")],
                   inventory=[dict(sku="stock", available=5)], reservations=[]))
    api = case.launch()
    intent, receipt = api.fulfill("prior", "booked", "stock", 2, "ReservedAndSubmitted")
    before_restart(api, checks)
    expect("old restart", shipping(case.restart()), (200, state(3, True)), checks)
    case.kill()
    reject_wrong_host(case, new, checks)
    case.build = new

    migrated = False

    @contextmanager
    def open_host():
        """At both launches check the exact migration delta before issuing another command."""
        nonlocal migrated
        before = snapshot(case)
        migrate(case)
        after = snapshot(case)
        if not migrated:
            migrated = True
            # The authored deployment uses default scope, identity and composite
            # routing respectively. Inspect physical keys before comparing the
            # complete row set after migration, including every route.
            expect("stored roots", sorted({row["root"] for row in before["rows"]}),
                   ["example/inventory", "example/order", "example/reservation"], checks)
            for row in before["rows"]:
                expected = {
                    "example/order": ["local"],
                    "example/inventory": [row["key"]],
                    "example/reservation": ["line", "local", row["key"]],
                }
                expect("route " + row["root"], row["route"], expected[row["root"]], checks)
                if row["root"] == "example/order":
                    row["body"]["released"] = 0
                    row["version"] += 1
            before["pin"]["model"] = after["pin"]["model"]
            expect("backfill", after, before, checks)
            reject_wrong_host(case, old, checks)
        else:
            expect("migration replay after consumption", after, before, checks)
        api = case.launch()
        expect("retained result", api.request("GET", receipt["resultUrl"]),
               (200, dict(status="Submitted", outcome="ReservedAndSubmitted")), checks)
        expect("retry", api.request("POST", "/fulfillment", intent), (202, receipt), checks)
        expect("conflict", api.request("POST", "/fulfillment", {**intent, "quantity": 3}),
               (409, dict(code="RequestIdentityConflict")), checks)
        expect("no second debit", api.request("GET", "/inventory/stock"),
               (200, dict(sku="stock", available=3)), checks)
        yield lambda *args: request(api, *args)
        case.kill()

    result = grade_release.exercise_host(open_host)
    dump(case.folder / "driver.json", result)
    expect("release example", result["failures"], [], checks)
    return dict(upgrade=checks, scenario=result["passed"])


def refuse_pending(case):
    """Leave real acknowledged work at the dispatcher barrier and verify rollback and recovery."""
    case.seed(qualify.oracle.recovery_seed(False))
    api = case.launch("before-dispatch")
    intent = dict(requestId="request-a", orderId="a", sku="stock", quantity=3)
    status, receipt = api.request("POST", "/fulfillment", intent)
    expect("pending admission", status, 202, [])
    wait(case.process, case.marker.exists, "pending before upgrade")
    case.kill()
    prior = snapshot(case)
    migrate(case, "release.upgrade.pendingWork")
    expect("pending rollback", snapshot(case), prior, [])
    api = case.launch()

    def completed():
        """Only poll the retained URL after refused migration."""
        reply = api.request("GET", receipt["resultUrl"])
        return reply if reply[0] != 202 else None

    expect("old dispatcher recovered", wait(case.process, completed, "old dispatcher", timeout=120),
           (200, dict(status="Submitted", outcome="ReservedAndSubmitted")), [])
    return dict(migrationRefused=True, rollbackVerified=True, originalReceiptRecovered=True)


def explore(case):
    """Drive every bounded oracle edge through HTTP on a separate order with its own prefix."""
    edges = list(release_oracle.explore())
    orders = [dict(id=f"edge-{i}", status="Packed", remaining=3) for i in range(len(edges))]
    case.seed(dict(orders=orders, inventory=[], reservations=[]))
    api = case.launch()
    records = []
    for index, (prefix, before, command, qty, expected, after) in enumerate(edges):
        key = orders[index]["id"]
        for verb, amount in (("hold", None), *prefix):
            expect("reach " + key, request(api, verb, amount, key)[0], 200, [])
        expect("before " + key, request(api, key=key), (200, dict(id=key, **asdict(before))), [])
        status, body = request(api, command, qty, key)
        actual = request(api, key=key)
        records.append(dict(order=key, command=command, quantity=qty, status=status, state=actual))
        expect("decision " + key, status, expected, [])
        view = dict(id=key, **asdict(after))
        expect("persisted " + key, actual, (200, view), [])
        if status == 200 and command not in ("pack", "unpack"):
            expect("body " + key, body, view, [])
    path = case.folder / "edges.json"
    dump(path, records)
    return dict(states=len({edge[1] for edge in edges}), edges=len(edges), trace=sha(path))


def refuse_drift(case):
    """Reject unknown deployments and mixed row shapes without publishing any changes."""
    case.seed(qualify.oracle.recovery_seed(False))
    checks = []
    case.sql("UPDATE cohesive.deployment SET pin = jsonb_set(pin, '{capacity}', '999')")
    prior = snapshot(case)
    migrate(case, "release.upgrade.unexpectedDeployment")
    expect("wrong deployment rollback", snapshot(case), prior, checks)
    case.sql("""UPDATE cohesive.deployment SET pin = jsonb_set(pin, '{capacity}', '1000');
        UPDATE cohesive.entities SET route = ARRAY['wrong']
        WHERE root='example/order' AND key='c'""")
    prior = snapshot(case)
    migrate(case, "release.upgrade.unexpectedOrder")
    expect("wrong route rollback", snapshot(case), prior, checks)
    case.sql("""UPDATE cohesive.entities SET route = ARRAY['local'],
        body = body || '{"released":1}'::jsonb
        WHERE root='example/order' AND key='c'""")
    prior = snapshot(case)
    migrate(case, "release.upgrade.unexpectedOrder")
    expect("mixed order rollback", snapshot(case), prior, checks)
    return checks


def fresh(case, packing, routes):
    """Exercise legacy lifecycle routes, validation and allowance revocation after restart."""
    orders = packing["fixture"]()["orders"]
    orders.append(dict(id="legacy", status="Packed", remaining=3))
    case.seed(dict(orders=orders, inventory=[], reservations=[]))
    api = case.launch()
    results = routes(api, packing)
    checks = []
    for media, raw, status, code in [
        ("application/json", b"{", 400, "http.invalidJson"),
        ("text/plain", b'{"quantity":1}', 415, "http.unsupportedMediaType"),
    ]:
        actual = api.request_bytes("POST", "/orders/legacy/release-quantity", raw=raw,
                                   content_type=media)
        expect(code, (actual[0], json.loads(actual[1])), (status, dict(code=code, status=status)), checks)
    expect("hold", shipping(api, "hold"), (200, state(3, True, 0)), checks)
    expect("grant", shipping(api, "release-quantity", 1), (200, state(3, True, 1)), checks)
    expect("unpack", shipping(api, "unpack")[0], 200, checks)
    api = case.restart()
    expect("unpacked restart", shipping(api), (200, state(3, True, 1, "Submitted")), checks)
    expect("repack", shipping(api, "pack")[0], 200, checks)
    expect("additive", shipping(api, "release-quantity", 2), (200, state(3, True, 3)), checks)
    expect("revoke", shipping(api, "hold"), (200, state(3, True, 0)), checks)
    expect("grant again", shipping(api, "release-quantity", 1), (200, state(3, True, 1)), checks)
    expect("clear", shipping(api, "release"), (200, state(3, False, 0)), checks)
    status, created = api.request("POST", "/orders")
    expect("create", status, 201, checks)
    expect("draft", request(api, key=created["id"]),
           (200, dict(id=created["id"], status="Draft", held=False, remaining=1, released=0)), checks)
    return dict(routes=results, checks=checks)
