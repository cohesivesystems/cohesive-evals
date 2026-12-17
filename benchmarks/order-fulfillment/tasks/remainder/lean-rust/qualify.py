"""Qualify the carried Lean/Rust cancellation task against the shared HTTP grading schedules."""
import argparse
import hashlib
from dataclasses import asdict
import json
from pathlib import Path
import subprocess
import sys

from adapter import Service, validate
from prepare import HERE
from cohesive_evals.evidence import sha
from cohesive_evals.oracles.remainder import Ledger, apply
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture

sys.path.insert(0, str(HERE.parent))
import grade
import eligibility
import grade_release
import offline_release

TRANSPORT = dict(serve=Service.serve, http=Service.http, get=Service.get)
UPGRADE = HERE / "upgrade.sql"


def equal(label, actual, expected):
    """Preserve the failing public observation separately from infrastructure errors."""
    if actual != expected:
        raise grade.WrongObservation(label, expected, actual)


def seed():
    """Only the pre-release facts are supplied. The server must produce the partial shipment."""
    return dict(orders=[dict(id="legacy", status="Packed", held=True, remaining=3, released=0)],
                inventory=[dict(sku="widget", available=7)],
                reservations=[dict(id="res-legacy", orderId="legacy", sku="widget", quantity=3, released=False)])


def snapshot(app):
    """Include physical versions, deployment, decisions and invocation rows in rollback comparisons."""
    return app.sql("""
        SELECT pin FROM cohesive.deployment;
        SELECT to_jsonb(e) FROM cohesive.entities e ORDER BY ordinal;
        SELECT to_jsonb(r) FROM cohesive.receipts r ORDER BY instance,step;
        SELECT to_jsonb(i) FROM cohesive.invocations i ORDER BY instance
    """)


def upgrade(app):
    """Apply twice with no intervening reseed. A repeated upgrade must be a physical no-op."""
    script = UPGRADE.read_text()
    app.sql(script)
    once = snapshot(app)
    app.sql(script)
    equal("repeat-upgrade", snapshot(app), once)


def inherited(db, build, candidate):
    """Run the unmodified release sequence on both sides with separate lifecycle witnesses."""
    db.condition = "release_after" if candidate else "release_before"
    app = Service(db, build, db.condition, "Candidate" if candidate else "Parent")
    facts = seed()
    for key in ("submit", "cancel"):
        facts["orders"].append(dict(id=key, status="Draft", held=False, remaining=1, released=0))
    parent = Service(db, build, "initial", "Parent") if candidate else app
    parent.seed(facts)
    if candidate:
        clone(parent, app)
        upgrade(app)
    results = grade_release.exercise(app, None, serve=Service.serve, http=Service.http)
    if results["failures"]:
        failure = results["failures"][0]
        raise grade.WrongObservation(failure["assertion"], failure["expected"], failure["observed"])
    with app.serve():
        for op, status in (("submit", "Submitted"), ("cancel", "Cancelled")):
            equal(op, app.http(op, key=op), (200, dict(id=op, status=status)))
    return results["passed"]


def clone(source, target):
    """Copy a stopped installation inside the isolated evaluator container."""
    path = f"/tmp/{source.name}.dump"
    source.pg("pg_dump", "-Fc", "-f", path, source.name)
    target.pg("pg_restore", "--exit-on-error", "-d", target.name, path)


def partial(app, controls=False):
    """Advance the partial-release host through public commands and check a cold read."""
    facts = seed()
    if controls:
        _, extra = eligibility.controls()
        facts["orders"].extend(dict(order, held=False, released=0) for order in extra["orders"])
        facts["inventory"].extend(extra["inventory"])
        facts["reservations"].extend(dict(r, released=False) for r in extra["reservations"])
    app.seed(facts)
    with app.serve():
        for op, quantity in (("release-quantity", 2), ("ship", 1)):
            equal(op, app.http(op, quantity)[0], 200)
    with app.serve():
        shipping = dict(id="legacy", status="Packed", held=True, remaining=2, released=1)
        details = dict(id="legacy", status="Packed", reservations=[
            dict(id="res-legacy", sku="widget", quantity=3, availableStock=7)])
        equal("cold-shipping", app.http(), (200, shipping))
        equal("cold-reservation", app.get("/orders/legacy/details"), (200, details))
    return dict(shipping=shipping, details=details, pin=app.pin())


def negative(parent):
    """The pre-change host must reach the grader and fail specifically on its missing route."""
    try:
        grade.scenario(parent, "cancel-first", 1071, **TRANSPORT)
    except grade.WrongObservation as error:
        equal("negative-label", error.assertion, "entry/balance")
        equal("negative-status", error.result["observed"][0], 404)
        return error.result
    raise grade.WrongObservation("negative-control", "entry/balance", "passed")


def drift_controls(db, build, parent):
    """A mismatched pin or an order the new schema cannot represent must fail before any update."""
    cases = {
        "deployment": ("UPDATE cohesive.deployment SET pin = pin - 'model'", "unexpectedDeployment"),
        "state": ("""UPDATE cohesive.entities SET body = body || '{"status":"Cancelling"}'
                     WHERE root='example/order'""", "unexpectedOrder"),
        "pending": ("""INSERT INTO cohesive.invocations(instance,workflow,input)
                       VALUES ('pending','probe','{}')""", "pendingWork"),
    }
    rejected = {}
    for name, (mutate, code) in cases.items():
        db.condition = "drift_" + name
        app = Service(db, build, db.condition)
        clone(parent, app)
        app.sql(mutate)
        before = snapshot(app)
        result = subprocess.run(
            ["docker", "exec", db.container, "psql", "-Xq", "-U", "postgres", "-d", app.name,
             "-v", "ON_ERROR_STOP=1", "-c", UPGRADE.read_text()],
            capture_output=True, text=True, timeout=30)
        if result.returncode == 0:
            raise grade.WrongObservation(name, code, "upgrade accepted")
        if "remainder." + code not in result.stderr:
            raise RuntimeError(f"Unexpected migration failure: {result.stderr}")
        equal(name + "/unchanged", snapshot(app), before)
        rejected[name] = code
    return rejected


def versions(app):
    """Inspect the two mutable rows independently of returned application state."""
    return json.loads(app.sql("""
        SELECT jsonb_object_agg(key, version) FROM cohesive.entities
         WHERE (root, key) IN (('example/order','legacy'), ('example/inventory','widget'))
    """))


def rollback(app, deferred):
    """Witness the first write from inside the failing transaction and verify exact recovery."""
    trigger = ("CONSTRAINT TRIGGER reject_credit AFTER UPDATE ON cohesive.entities "
               "DEFERRABLE INITIALLY DEFERRED" if deferred else
               "TRIGGER reject_credit BEFORE UPDATE ON cohesive.entities")
    app.sql(f"""
        CREATE SEQUENCE public.fault_witness;
        CREATE FUNCTION reject_test_credit() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF EXISTS (SELECT FROM cohesive.entities WHERE root='example/order' AND key='legacy'
                        AND body @> '{{"cancelledQuantity":2,"remaining":0,"status":"Cancelled"}}') THEN
                -- Sequence increments survive rollback. An unrelated 5xx cannot pass this check.
                PERFORM nextval('public.fault_witness');
                RAISE EXCEPTION 'injected stock failure';
            END IF;
            RETURN NEW;
        END $$;
        CREATE {trigger} FOR EACH ROW WHEN (NEW.root='example/inventory' AND NEW.key='widget'
            AND OLD.body->>'available'='7' AND NEW.body->>'available'='9')
        EXECUTE FUNCTION reject_test_credit();
    """)
    before = snapshot(app)
    original = versions(app)
    with app.serve():
        status, _ = app.http("cancel-remainder")
        equal("stock-failure", 500 <= status < 600, True)
    equal("fault-reached", app.sql("SELECT is_called FROM public.fault_witness"), "t")
    equal("rollback-including-receipts", snapshot(app), before)

    def observe(label, ledger):
        """Check public quantities, stock and the immutable reservation after each attempt."""
        equal(label + "/balance", app.get("/orders/legacy/reservation-balance"), (200, grade.balance(ledger)))
        equal(label + "/stock", app.get("/inventory/widget")[1]["available"], ledger.available)
        equal(label + "/line", app.get("/orders/legacy/details")[1]["reservations"],
              [dict(id="res-legacy", sku="widget", quantity=3, availableStock=ledger.available)])

    final = apply(Ledger(), "cancel")[1]
    with app.serve():
        observe("restarted", Ledger())
        app.sql("DROP TRIGGER reject_credit ON cohesive.entities")
        equal("retry", app.http("cancel-remainder"), (200, grade.balance(final)))
        observe("retry", final)
        committed = snapshot(app)
        after = versions(app)
        equal("one-version-per-credit", after, {key: v + 1 for key, v in original.items()})
        equal("duplicate", app.http("cancel-remainder"), (200, grade.balance(final)))
        observe("duplicate", final)
        equal("no-duplicate-write", snapshot(app), committed)
    return dict(status=status, witnessed=True, rollback=True, before=original, after=after,
                restarted=asdict(Ledger()), duplicate=asdict(final))


def release_paths(db, build, *, model="Candidate", after_upgrade=None):
    """Replay the archived bounded and fuzz workload via HTTP on disjoint upgraded orders."""
    paths, expected = offline_release.workload()
    parent = Service(db, build, "paths_parent", "Parent")
    base = seed()["orders"][0]
    parent.seed(dict(orders=[dict(base, id=f"path-{i}") for i in range(len(paths))],
                     inventory=[], reservations=[]))
    app = Service(db, build, "paths", model)
    clone(parent, app)
    upgrade(app)
    if after_upgrade is not None:
        after_upgrade(app)
    observed = []
    with app.serve():
        for i, (path, trace) in enumerate(zip(paths, expected, strict=True)):
            key = f"path-{i}"
            order = offline_release.Order()
            observed.append([])
            for j, (command, state) in enumerate(zip(path, trace, strict=True)):
                op, _, quantity = command.partition(":")
                label = f"{key}/{j}/{command}"
                amount = int(quantity) if quantity else None
                status, _ = app.http(op, amount, key)
                wanted, order = offline_release.step(order, op, amount)
                equal(label, status, wanted)
                public = {k: v for k, v in state.items() if k != "accepted"}
                read_status, body = app.http(key=key)
                equal(label + "/persisted", (read_status, body), (200, dict(id=key, **public)))
                observed[-1].append(dict(accepted=status == 200, **{k: body[k] for k in public}))
    equal("release-trace", observed, expected)
    return dict(paths=len(paths), observations=sum(map(len, expected)),
                traceSha256=hashlib.sha256(json.dumps(observed, sort_keys=True).encode()).hexdigest())


def qualify(db, build):
    """Grade the trusted application on isolated restores of a single physical checkpoint."""
    db.condition = "verify_build"
    info = validate(build)
    before = inherited(db, build, False)
    after = inherited(db, build, True)
    db.condition = "checkpoint"
    parent = Service(db, build, "partial", "Parent")
    checkpoint = partial(parent)
    checkpoint["negative"] = negative(parent)
    archive = db.output / "database.dump"
    parent.pg("pg_dump", "-Fc", "-f", "/tmp/checkpoint.dump", parent.name)
    capture("docker", "cp", f"{db.container}:/tmp/checkpoint.dump", archive)
    checkpoint["databaseSha256"] = sha(archive)

    def restored(name):
        """Use the exact same pre-upgrade bytes for each independent schedule."""
        db.condition = name
        app = Service(db, build, name)
        app.pg("pg_restore", "--exit-on-error", "-d", name, "/tmp/checkpoint.dump")
        upgrade(app)
        return app

    scenarios = []
    for number, variant in grade.SCHEDULES:
        app = restored(f"case_{number}")
        record = grade.scenario(app, variant, number, **TRANSPORT)
        with app.serve():
            actual = app.get("/orders/legacy/reservation-balance")
        available = int(app.sql("SELECT body->>'available' FROM cohesive.entities WHERE key='widget'"))
        allowed = [s for _, _, s in grade.serial_outcomes() if (200, grade.balance(s)) == actual]
        equal("restored-ledger", len(allowed), 1)
        equal("physical-stock", available, allowed[0].available)
        record.update(balance=actual[1], available=available)
        scenarios.append(record)
        persisted = snapshot(app)
        app.sql(UPGRADE.read_text())
        equal("post-cancellation-upgrade", snapshot(app), persisted)

    db.condition = "eligibility"
    controls = Service(db, build, "controls", "Parent")
    partial(controls, controls=True)
    candidate = Service(db, build, "eligible")
    clone(controls, candidate)
    upgrade(candidate)
    with candidate.serve():
        checks = eligibility.check(candidate, eligibility.controls()[0], http=Service.http, get=Service.get)
    faults = {name: rollback(restored(name), deferred) for name, deferred in (
        ("second_write", False), ("commit_fault", True))}
    drift = drift_controls(db, build, parent)
    db.condition = "inherited_paths"
    retained = release_paths(db, build)
    equal("unchanged-build", validate(build), info)
    return dict(build=info, upgrade=sha(UPGRADE), checkpoint=checkpoint, pin=candidate.pin(),
                releaseBefore=before, releaseAfter=after, scenarios=scenarios, eligibility=checks,
                faults=faults, retained=retained, rejectedUpgrades=drift)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with verification_run(args.output.resolve(), "lean-remainder", grade.WrongObservation) as session:
        session.report(qualify(session, args.build.resolve()))
