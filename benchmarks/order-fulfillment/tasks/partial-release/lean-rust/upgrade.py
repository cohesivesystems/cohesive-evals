"""Run the shared release grader across a real host replacement and a second migration."""
from contextlib import contextmanager
from dataclasses import asdict
from importlib import import_module
from pathlib import Path
import json
import subprocess
import sys

from cohesive_evals.evidence import dump, sha
from cohesive_evals.runtime import wait
from cohesive_evals.oracles import protocol, release as release_oracle

qualify = import_module("benchmarks.order-fulfillment.durability.lean-rust.qualify")
prepare = import_module("benchmarks.order-fulfillment.durability.lean-rust.prepare")
checkpoint = import_module("benchmarks.order-fulfillment.tasks.checkpoint.lean-rust.check")
contract = import_module("benchmarks.order-fulfillment.tasks.checkpoint.lifecycle_checks")
expect, shipping, state = contract.expect, contract.shipping, contract.state
HERE = Path(__file__).resolve().parent
DRIVER = HERE.parents[1] / "driver"
MIGRATION = HERE / "migrate.sql"

# The standalone grade_release script imports its local author_database module.
_search = sys.path.copy()
try:
    sys.path.insert(0, str(DRIVER))
    grade_release = import_module("benchmarks.order-fulfillment.tasks.driver.grade_release")
finally:
    sys.path[:] = _search


def inputs(*additional):
    """Pin the HTTP driver and its actual transition and exploration oracles."""
    return checkpoint.inputs(
        Path(__file__), Path(grade_release.__file__), Path(release_oracle.__file__),
        Path(protocol.__file__), checkpoint.HERE / "evidence/shipping.json", *additional)


def migrate(case, rejection=None):
    """Run the offline operator script. A negative control must fail for its named reason."""
    result = subprocess.run(
        ["docker", "exec", "-i", case.db.container, "psql", "-Xq", "-v", "ON_ERROR_STOP=1",
         "-U", "postgres", "-d", case.database], text=True, input=MIGRATION.read_text(),
        capture_output=True, timeout=30)
    if rejection is None:
        result.check_returncode()
    elif not result.returncode or rejection not in result.stderr:
        raise contract.Mismatch("migration refusal", rejection, result.stderr)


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


def carried(case, new):
    """Migrate a held order alongside a completed fulfillment with its original receipt."""
    checks = []
    old = case.build
    case.seed(dict(orders=[dict(id="legacy", status="Submitted", remaining=3),
                           dict(id="booked", status="Draft")],
                   inventory=[dict(sku="stock", available=5)], reservations=[]))
    api = case.launch()
    intent, receipt = api.fulfill("prior", "booked", "stock", 2, "ReservedAndSubmitted")
    contract.before_restart(api, checks)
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
        yield lambda *args: shipping(api, *args)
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
            expect("reach " + key, shipping(api, verb, amount, key)[0], 200, [])
        expect("before " + key, shipping(api, key=key), (200, dict(id=key, **asdict(before))), [])
        status, body = shipping(api, command, qty, key)
        actual = shipping(api, key=key)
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
    """Reject changed pins, physical routes and mixed order shapes without backfill."""
    case.seed(qualify.oracle.recovery_seed(False))
    api = case.launch()
    api.fulfill("prior", "a", "stock", 2, "ReservedAndSubmitted")
    case.kill()
    checks = []

    def refuse(reason, label):
        """Verify the exact migration error and absence of all database changes."""
        prior = snapshot(case)
        migrate(case, "release.upgrade." + reason)
        expect(label + " rollback", snapshot(case), prior, checks)

    case.sql("UPDATE cohesive.deployment SET pin = jsonb_set(pin, '{capacity}', '999')")
    refuse("unexpectedDeployment", "wrong deployment")
    case.sql("UPDATE cohesive.deployment SET pin = jsonb_set(pin, '{capacity}', '1000')")

    def routes(phase):
        """Corrupt one placement at a time and restore the independently expected route."""
        clean = snapshot(case)
        for root, invalid, valid in (
            ("order", "ARRAY['wrong']", "ARRAY['local']"),
            ("inventory", "ARRAY['wrong', key]", "ARRAY[key]"),
            ("reservation", "ARRAY['local', 'line', key]", "ARRAY['line', 'local', key]"),
        ):
            case.sql(f"UPDATE cohesive.entities SET route={invalid} WHERE root='example/{root}'")
            refuse("unexpectedRoute", phase + " " + root + " route")
            case.sql(f"UPDATE cohesive.entities SET route={valid} WHERE root='example/{root}'")
            expect(phase + " " + root + " restored", snapshot(case), clean, checks)

    routes("prior")
    case.sql("""UPDATE cohesive.entities SET body = body || '{"released":1}'::jsonb
        WHERE root='example/order' AND key='c'""")
    refuse("unexpectedOrder", "mixed order")
    case.sql("UPDATE cohesive.entities SET body = body - 'released' WHERE root='example/order' AND key='c'")
    migrate(case)
    routes("retry")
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
    expect("draft", shipping(api, key=created["id"]),
           (200, dict(id=created["id"], status="Draft", held=False, remaining=1, released=0)), checks)
    return dict(routes=results, checks=checks)
