"""Qualify the pinned Lean/Rust deployment against the maintainer durability oracle."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from importlib import import_module
import json
from pathlib import Path
import re
import sys

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, host, run, wait

prepare = import_module("benchmarks.order-fulfillment.durability.lean-rust.prepare")
capacity = import_module("benchmarks.order-fulfillment.durability.pilot.capacity")
ROOT = prepare.HERE.parent
REPO = ROOT.parents[2]

# The original recovery driver loads its standalone build and verification scripts.
# Do not export those search paths to the checkpoint and mixed-store callers.
_search = sys.path.copy()
try:
    sys.path.insert(0, str(ROOT))
    oracle = import_module("benchmarks.order-fulfillment.durability.verify")
    invariants = import_module("benchmarks.order-fulfillment.verification.invariants")
finally:
    sys.path[:] = _search

suite = oracle.suite
DEADLINE = "Deadline exceeded: recovery completion"
# The same defects, schedules and required assertions as the two reference hosts.
MUTATIONS = {
    "resume-only-on-post": ("before-dispatch", DEADLINE),
    "terminal-failure-pending": ("terminal-failure", DEADLINE),
    "lost-admission-on-restart": ("before-dispatch", "original result lookup"),
    "missing-reservation": ("after-reserve", "reservation cardinality"),
    "skipped-compensation": ("after-reserve", "stock after recovery"),
    "duplicate-reservation": ("after-reserve", "reservation cardinality"),
}


class Scenario(ExitStack):
    """Own a fresh database and successive launches of exactly one active host."""

    def __init__(self, db, build, name, *, model=prepare.MODEL):
        """Select a model relative to the active build, including after an upgrade."""
        super().__init__()
        self.db, self.build = db, build
        self.model = model
        self.database = "case_" + name.replace("-", "_")
        self.folder = db.output / name
        self.marker = self.folder / "barrier"
        self.process = None
        self.mutation = ""

    def sql(self, query, database=None):
        """Fail on SQL errors, including failures in the independent observer."""
        return capture("docker", "exec", self.db.container, "psql", "-X", "-qAt",
                       "-v", "ON_ERROR_STOP=1", "-U", "postgres",
                       "-d", database or self.database, "-c", query)

    def observe(self, query):
        """Read one consistent JSON business snapshot without changing application data."""
        return json.loads(self.sql(f"BEGIN READ ONLY; {query}; COMMIT;"))

    def command(self, variant="production"):
        """Resolve both files together so a host swap cannot keep the old model."""
        return [self.build / variant, self.build / self.model]

    def seed(self, seed, *, extra_env=None):
        """Set up one database, retaining provider bindings for later launches."""
        self.folder.mkdir()
        self.sql(f"CREATE DATABASE {self.database}", "postgres")
        self.env = dict(COHESIVE_ADDR="127.0.0.1:0", COHESIVE_POSTGRES_URL=(
            f"postgres://postgres:fixture-only@127.0.0.1:{self.db.port}/{self.database}?sslmode=disable"))
        if extra_env:
            self.env.update(extra_env)
        seed_file = self.folder / "seed.json"
        dump(seed_file, seed)
        run(*self.command(), "--seed", seed_file,
            env=dict(self.env, FULFILLMENT_SETUP="1"))

    def launch(self, point="none"):
        """Use the plain executable outside fault injection and negative controls."""
        env = self.env.copy()
        binary = "production"
        if point != "none":
            binary = "probe"
            env.update(EVAL_POINT=point, EVAL_MARKER=str(self.marker))
        if self.mutation:
            binary = "mutant"
            env.update(EVAL_MUTANT=self.mutation)
        log = self.folder / "host.log"
        offset = log.stat().st_size if log.exists() else 0
        self.process = self.enter_context(host(self.command(binary), self.folder, self.folder, env))

        def listening():
            """Ignore addresses from previous launches in this log."""
            return re.search(r"^listening (http://127\.0\.0\.1:\d+)$", log.read_text()[offset:], re.M)

        return suite.Client(wait(self.process, listening, "host readiness").group(1))

    def kill(self):
        """Terminate abruptly, including any outstanding HTTP exchange."""
        self.process.kill()
        self.process.wait(timeout=10)
        self.process = None

    def restart(self):
        """Reopen the same database without setup, fault markers or a wake-up POST."""
        if self.process is not None:
            self.kill()
        return self.launch()

    def journal(self):
        """Capture request A independently of the application's public projection."""
        return self.observe("""SELECT json_build_object(
            'invocation', (SELECT row_to_json(i) FROM cohesive.invocations i WHERE request_id='request-a'),
            'effects', (SELECT coalesce(json_agg(operation ORDER BY step),'[]') FROM cohesive.receipts
              WHERE instance=(SELECT instance FROM cohesive.invocations WHERE request_id='request-a')))""")

    def reservations(self):
        """Check all physical rows including any hidden by a projection."""
        return self.observe("""SELECT json_build_object('count',count(*),
            'quantity',coalesce(sum((body->>'quantity')::int),0))
            FROM cohesive.entities WHERE root='example/reservation'""")

    def recover(self, point, mutation=""):
        """Exercise the shared public recovery contract plus private journal evidence."""
        rejecting = point == "after-release" or mutation == "skipped-compensation"
        self.seed(oracle.recovery_seed(rejecting))
        self.mutation = mutation
        before = None

        def interrupt():
            """Require the exact marker and capture committed state while the worker is parked."""
            nonlocal before
            wait(self.process, lambda: self.marker.exists() and self.marker.read_text() == point,
                 point, timeout=60)
            before = self.journal()
            dump(self.folder / "before.json", before)
            self.kill()

        client = self.launch(point)
        expected, physical, ack, receipt = oracle.exercise_recovery(
            point, rejecting, client, interrupt, self.restart, self.reservations)
        after = self.journal()
        dump(self.folder / "after.json", after)
        dump(self.folder / "receipt.json", receipt)
        row = after["invocation"]
        assert row["instance"] == receipt["operationId"]
        # A rejection still records the submit decision. Only the final effect differs.
        terminal = point == "terminal-failure"
        receipts = [] if terminal else [
            "fulfillment/reserve", "orders/submit",
            "fulfillment/release" if rejecting else "fulfillment/record",
        ]
        assert after["effects"] == receipts, ("retained effect receipts", after)
        assert row["failed"] == terminal and row["outcome"] == expected.get("outcome")
        if before:
            if point == "before-admission-commit":
                assert before["invocation"] is None
            else:
                pending = before["invocation"]
                assert pending["instance"] == row["instance"]
                assert not pending["failed"] and pending["outcome"] is None
                count = {"after-reserve": 1, "after-submit": 2, "after-reservation": 3,
                         "after-release": 3, "before-result-commit": 3}.get(point, 0)
                assert before["effects"] == receipts[:count], ("wrong barrier", point, before)
                prefix = pending["history"]
                assert prefix == row["history"][:len(prefix)], "journal prefix changed"
                if point == "before-result-commit":
                    assert prefix == row["history"]
                else:
                    assert len(prefix) < len(row["history"])
        if point == "terminal-failure":
            assert self.marker.read_text() == point
            assert self.observe("""SELECT body->'status' FROM cohesive.entities
                WHERE key='a' AND body ? 'status'""") == "Draft"
        return dict(point=point, acknowledged=ack, completion=expected, physical=physical,
                    committedBeforeKill=before and before["effects"], retainedEffects=after["effects"])

    def reject_mutation(self, name):
        """Only the expected behavioral failure in a running host qualifies a defect."""
        point, expected = MUTATIONS[name]
        try:
            self.recover(point, name)
        except AssertionError as error:
            actual = error.args[0] if error.args else None
            if isinstance(actual, tuple):
                actual = actual[0]
            if actual != expected:
                raise
            if self.process.poll() is not None:
                raise RuntimeError("Mutant exited during verification") from error
            state = self.journal()
            dump(self.folder / "rejected.json", state)
            if point == "terminal-failure":
                assert self.marker.read_text() == point and state["invocation"]["failed"]
            if name == "resume-only-on-post":
                assert state["invocation"] == read_json(self.folder / "before.json")["invocation"]
                assert not state["effects"]
            return dict(mutation=name, point=point, assertion=str(error))
        raise capacity.RequirementFailure("undetected mutation", name)

    def facts(self, seed):
        """Translate persisted entity rows to the same facts observed by the G0 model."""
        prefix = f"inv-{seed}-%"
        return self.observe(f"""SELECT json_build_object(
            'inventory', (SELECT coalesce(json_agg(json_build_object(
                'sku',body->'sku','available',body->'available') ORDER BY key),'[]')
                FROM cohesive.entities WHERE root='example/inventory' AND body->>'sku' LIKE '{prefix}'),
            'reservations', (SELECT coalesce(json_agg(json_build_object(
                'id',body->'id','orderId',body->'orderId','sku',body->'sku','quantity',body->'quantity')
                ORDER BY key),'[]') FROM cohesive.entities WHERE root='example/reservation'
                AND (body->>'orderId' LIKE '{prefix}' OR body->>'sku' LIKE '{prefix}'
                     OR body->>'id' LIKE '{prefix}')))""")

    def regression(self):
        """Run the visible suite and persisted-state model against the same production host."""
        fixture = invariants.fixture()
        self.seed({key: rows + fixture[key] for key, rows in suite.SEED.items()})
        client = self.launch()
        observations = suite.exercise(client.url)
        evidence = self.folder / "observations.json"
        dump(evidence, observations)
        for condition in ("conventional", "cohesive"):
            reference = ROOT / "pilot" / condition / "evidence/observations.json"
            capacity.expect(observations, read_json(reference), condition + " public equivalence")
        reports = invariants.exercise(suite.Client, client.url, self.facts, self.folder)
        dump(self.folder / "invariants.json", reports)
        return dict(checks=len(observations), observations=sha(evidence),
                    workloads=[dict(seed=r["seed"], commands=r["commands"]) for r in reports])

    def fill(self):
        """Require distinct receipts and identical behavior at capacity across SIGKILL."""
        self.seed(dict(orders=[dict(id="a", status="Draft")], inventory=[], reservations=[]))
        client = self.launch()
        receipts = []
        for index in range(capacity.CAPACITY):
            status, receipt = client.request("POST", "/fulfillment", capacity.request_for(index))
            capacity.expect(status, 202, f"admission {index}")
            capacity.expect(suite.valid_receipt(receipt), True, f"receipt {index}")
            receipts.append(receipt)
        dump(self.folder / "receipts.json", receipts)
        count = len({r["operationId"] for r in receipts})
        capacity.expect(count, capacity.CAPACITY, "distinct operations")
        capacity.at_capacity(client, (202, receipts[0]), "fill")
        capacity.at_capacity(self.restart(), (202, receipts[0]), "restart")
        return dict(identities=count, retainedAtCapacity=True, emptyOverflow=True)


def verifier_inputs(*additional):
    """Bind the oracle, model checks, transport and public baselines to the evidence."""
    paths = [Path(__file__), ROOT / "verify.py", Path(invariants.__file__),
             Path(suite.__file__), Path(capacity.__file__)]
    paths.extend(ROOT / "pilot" / name / "evidence/observations.json"
                 for name in ("conventional", "cohesive"))
    paths.extend(REPO / "cohesive_evals" / (name + ".py")
                 for name in ("http_client", "postgres", "runtime", "evidence",
                              "oracles/queries", "oracles/protocol", "oracles/decisions"))
    return {str(path.resolve().relative_to(REPO)): sha(path) for path in (*paths, *additional)}


def qualify(build, output, fixture=None):
    """Require passing positive controls before running any deliberately broken host."""
    if not __debug__:
        raise RuntimeError("The reference assertions require an unoptimized Python interpreter")
    with verification_run(output, "lean-recovery", capacity.RequirementFailure) as db:
        manifest = prepare.verify(build, fixture)
        inputs = verifier_inputs()
        cases = []
        try:
            for point in oracle.POINTS:
                db.condition = point
                with Scenario(db, build, point) as case:
                    cases.append(case.recover(point))
                print(point, "passed", flush=True)
            db.condition = "regression"
            with Scenario(db, build, "regression") as case:
                regression = case.regression()
            print("G0 regression passed", flush=True)
            db.condition = "capacity"
            with Scenario(db, build, "capacity") as case:
                admissions = case.fill()
            print("capacity passed", flush=True)
            db.condition = "mutations"

            def reject(name):
                """Keep each mutant in a separate store for the full 120-second deadline."""
                with Scenario(db, build, name) as case:
                    result = case.reject_mutation(name)
                    print(name, "detected", flush=True)
                    return result

            with ThreadPoolExecutor(max_workers=3) as pool:
                mutations = list(pool.map(reject, MUTATIONS))
        except capacity.RequirementFailure:
            raise
        except AssertionError as error:
            raise capacity.RequirementFailure(db.condition, str(error)) from error
        if manifest != prepare.verify(build, fixture) or inputs != verifier_inputs():
            raise ValueError("Build changed during qualification")
        db.report(dict(build=manifest, verifier=inputs, recovery=cases, mutations=mutations,
                       regression=regression, capacity=admissions))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    qualify(args.build.resolve(), args.output.resolve())
