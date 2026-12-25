"""Qualify the independent Lean service against the shared G0 contract and stored facts."""
import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import re
import sys

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, host, run, wait

HERE = Path(__file__).resolve().parent
CASE = HERE.parents[1]
sys.path.insert(0, str(CASE / "conditions/conventional/tests"))
sys.path.insert(0, str(CASE / "verification"))
sys.path.insert(0, str(CASE / "durability/pilot"))
import capacity
import contract_tests as suite
import invariants

EXE = HERE / ".lake/build/bin/fulfillment"
NEIGHBORS = [CASE / "durability/pilot" / name / "evidence" for name in ("cohesive", "conventional")]


def sql(db, query, database="postgres"):
    """Execute an independent PostgreSQL check, failing on the first SQL error."""
    return capture("docker", "exec", db.container, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
                   "-U", "postgres", "-d", database, "-c", query)


@contextmanager
def service(db, name, seed):
    """Seed a fresh database through the offline command and await a loopback listener."""
    folder = db.output / name
    folder.mkdir()
    sql(db, f"CREATE DATABASE {name}")
    env = dict(DATABASE_URL=f"postgres://postgres:fixture-only@127.0.0.1:{db.port}/{name}?sslmode=disable",
               LANES_HOST="127.0.0.1", LANES_ORIGIN="http://127.0.0.1")
    seed_file = folder / "seed.json"
    dump(seed_file, seed)
    with (folder / "setup.log").open("w") as log:
        run(EXE, "--seed", seed_file, env=dict(env, FULFILLMENT_SETUP="1"),
            stdout=log, stderr=log, timeout=180)
    with host([EXE], HERE, folder, env) as process:
        def address():
            """Read the actual kernel-assigned port from the application announcement."""
            line = re.search(r"listening on (http://127\.0\.0\.1:\d+)", (folder / "host.log").read_text())
            return line.group(1) if line else None

        yield wait(process, address, "HTTP readiness"), process


def facts(db, seed):
    """Recover all relevant inventory and reservations without calling the application."""
    prefix = f"inv-{int(seed)}-%"
    return json.loads(sql(db, f"""SELECT json_build_object(
      'inventory', (SELECT json_agg(i ORDER BY sku) FROM inventory i WHERE sku LIKE '{prefix}'),
      'reservations', (SELECT coalesce(json_agg(json_build_object(
          'id',id,'orderId',order_id,'sku',sku,'quantity',quantity) ORDER BY id),'[]')
        FROM reservations WHERE order_id LIKE '{prefix}' OR sku LIKE '{prefix}' OR id LIKE '{prefix}'))""",
        "regression"))


def regression(db):
    """Check every G0 observation, then compare 180 operations against the sequential model."""
    extra = invariants.fixture()
    seed = {key: rows + extra[key] for key, rows in suite.SEED.items()}
    with service(db, "regression", seed) as (url, _):
        observations = suite.exercise(url)
        dump(db.output / "observations.json", observations)
        for reference in NEIGHBORS:
            expected = read_json(reference / "observations.json")
            capacity.expect(len(observations), len(expected), "public observation count")
            for row, target in zip(observations, expected):
                capacity.expect(row, target, target["check"])
        print("Public observations matched", len(observations), flush=True)
        db.condition = "compensation"
        receipts = sql(db, "SELECT step FROM receipts WHERE subject = 'submitted-sku' ORDER BY step",
                       "regression").splitlines()
        capacity.expect(receipts, ["release", "reserve"], "compensation receipts")
        db.condition = "persisted inventory"
        reports = invariants.exercise(suite.Client, url, lambda seed: facts(db, seed), db.output)
        for reference in NEIGHBORS:
            capacity.expect(reports, read_json(reference / "g0.json")["invariantSequences"], "inventory")
        return dict(compensation=receipts, checks=len(observations), observations=sha(db.output / "observations.json"),
                    invariantSequences=reports)


def receipt_failure(db):
    """Break the final receipt and verify step atomicity and retained failure by observation."""
    seed = dict(orders=[dict(id="fault", status="Draft")],
                inventory=[dict(sku="stock", available=3)], reservations=[])
    with service(db, "fault", seed) as (url, process):
        api = suite.Client(url)
        sql(db, "ALTER TABLE receipts ADD CONSTRAINT inject CHECK (step <> 'reservation')", "fault")
        request = dict(requestId="failed", orderId="fault", sku="stock", quantity=2)
        status, receipt = api.request("POST", "/fulfillment", request)
        capacity.expect(status, 202, "admit before physical failure")
        capacity.expect(suite.valid_receipt(receipt), True, "fault receipt")

        def terminal():
            """Return the first terminal response, leaving the deadline to the shared poller."""
            reply = api.request("GET", receipt["resultUrl"])
            return reply if reply[0] != 202 else None

        failed = (500, {"code": "ExecutionFailed"})
        capacity.expect(wait(process, terminal, "receipt failure"), failed, "physical failure")
        sql(db, "ALTER TABLE receipts DROP CONSTRAINT inject", "fault")
        capacity.expect(api.request("POST", "/fulfillment", request), (202, receipt), "failed replay")
        capacity.expect(terminal(), failed, "failure retained")
        state = json.loads(sql(db, """SELECT json_build_object(
          'stock', (SELECT available FROM inventory),
          'order', (SELECT status FROM orders),
          'lines', (SELECT count(*) FROM reservations),
          'receipts', (SELECT json_agg(step ORDER BY step) FROM receipts))""", "fault"))
        capacity.expect(state, dict(stock=1, order="Submitted", lines=0, receipts=["reserve", "submit"]),
                        "only the failed step rolled back")
        return state


def fill(db):
    """Challenge admission, replay, conflict and overflow during one host lifetime."""
    with service(db, "admissions", dict(orders=[dict(id="a", status="Draft")],
                                        inventory=[], reservations=[])) as (url, _):
        api = suite.Client(url)
        blank = dict(capacity.request_for(0), requestId="\u2000\u00a0")
        capacity.expect(api.request("POST", "/fulfillment", blank)[0], 400, "Unicode blank identity")
        receipts = []
        for i in range(capacity.CAPACITY):
            status, receipt = api.request("POST", "/fulfillment", capacity.request_for(i))
            capacity.expect(status, 202, f"admit {i}")
            capacity.expect(suite.valid_receipt(receipt), True, f"receipt {i}")
            receipts.append(receipt)
        count = len({r["operationId"] for r in receipts})
        capacity.expect(count, capacity.CAPACITY, "unique operations")
        capacity.at_capacity(api, (202, receipts[0]), "G0")
        return count


def inputs():
    """Bind evidence to application source, the dependency pin and the independent checks."""
    paths = [HERE / name for name in ("Checks.lean", "Main.lean", "Orders.lean", "Orders/Web.lean", "lakefile.toml",
                                     "lake-manifest.json", "lean-toolchain", "verify.py")]
    paths.extend(Path(m.__file__).resolve() for m in (suite, invariants, capacity))
    paths.extend(ref / file for ref in NEIGHBORS for file in ("g0.json", "observations.json"))
    return {str(path.relative_to(CASE)): sha(path) for path in paths}


def verify(output):
    """Build and run the local application without modifying the original paired fixtures."""
    if not __debug__:
        raise RuntimeError("G0 assertions require unoptimized Python")
    sources = inputs()
    run("lake", "build", "--wfail", cwd=HERE, timeout=900)
    run("lake", "env", "lean", "-DwarningAsError=true", "Checks.lean", cwd=HERE)
    pin = read_json(HERE / "lake-manifest.json")["packages"][0]["rev"]
    checkout = HERE / ".lake/packages/lanes"
    git = ("git", "-C", checkout)
    if capture(*git, "rev-parse", "HEAD") != pin or capture(*git, "status", "--porcelain"):
        raise ValueError("Dependency checkout differs from the pinned SDK")
    executable = sha(EXE)
    with verification_run(output, "lean-service", capacity.RequirementFailure) as db:
        try:
            db.condition = "G0"
            result = regression(db)
            db.condition = "receipt failure"
            result["afterReceiptFailure"] = receipt_failure(db)
            db.condition = "capacity"
            identities = fill(db)
        except capacity.RequirementFailure:
            raise
        except AssertionError as error:
            raise capacity.RequirementFailure(db.condition, str(error)) from error
        if inputs() != sources or sha(EXE) != executable:
            raise ValueError("Qualification inputs changed")
        db.report(dict(lanes=pin, lean=capture("lean", "--version", cwd=HERE), executable=executable,
                       sources=sources, identities=identities, **result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    verify(parser.parse_args().output.resolve())
