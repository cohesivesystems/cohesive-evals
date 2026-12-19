"""Adapter for the trusted, pinned DurableMixed example. Never run participant binaries here."""
from contextlib import contextmanager
import json
import re
import sys
from threading import Event

import concurrency_audit as contention
import native_history as native
from native_history import recovery
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.http_client import HttpClient
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, host, run, wait

MODEL = "DurableMixed.cohesive"
REMOTE = {"after-reserve": "fulfillment/reserve", "after-release": "fulfillment/release"}
IMAGE = "mcr.microsoft.com/cosmosdb/linux/azure-cosmos-emulator:vnext-EN20260810"


def verify_build(build, pin):
    """Admit only trusted local builds of the pinned sources, gateway and portable model."""
    manifest = read_json(build / "build.json")
    if any(manifest[key] != pin[key] for key in ("runtime", "sourceArchive")):
        raise ValueError("Unqualified SDK")
    hashes = manifest["hashes"]
    for name, digest in pin["hashes"].items():
        if hashes[name] != digest:
            raise ValueError(f"Fixture drift in {name}")
        if ("/" in name or name == MODEL) and sha(build / name) != digest:
            raise ValueError(f"Installed transport or deployment changed in {name}")
    # Executables and logs can differ across rebuilds. They must match
    # the local builder's manifest and remain constant during this replay.
    for name in ("production", "probe", "build.log"):
        if sha(build / name) != hashes[name]:
            raise ValueError(f"Local build changed in {name}")
    return manifest


@contextmanager
def fixture(build, pin):
    """Load the verified SDK transport and bind it to the emulator image digest."""
    manifest = verify_build(build, pin)
    actual = json.loads(capture("docker", "image", "inspect", IMAGE))[0]
    if IMAGE.split(":")[0] + "@" + pin["emulator"] not in actual["RepoDigests"]:
        raise ValueError("Cosmos emulator image drift")
    sys.path.insert(0, str(build / "rust/examples"))
    import realization
    if realization.__file__ != str(build / "rust/examples/realization.py"):
        raise ValueError("Unexpected gateway")
    yield realization, dict(fixture=pin["fixture"], build=manifest, emulator=pin["emulator"])
    if verify_build(build, pin) != manifest:
        raise ValueError("Build changed during replay")


class Service(HttpClient):
    """Control successive launches and read physical facts outside the HTTP application."""

    def __init__(self, db, build, gateway, name):
        """Bind a fresh database, remote authority and interruption marker to one case."""
        super().__init__("")
        self.db, self.build, self.gateway = db, build, gateway
        self.database = "case_" + name.replace("-", "_")
        self.folder = db.output / name
        self.folder.mkdir()
        self.marker = self.folder / "barrier"
        self.release = Event()
        self.expired = False
        self.armed = None
        self.changes = []
        self.watch = False

    def transport(self, path, body):
        """Hold an acknowledged write for a crash or independently reread a committed effect."""
        reply = self.gateway(path, body)
        if path != "/write" or body["etag"] is None or reply[0] != 200:
            return reply
        if self.watch:
            # In the single-request history probes each successful conditional
            # replace is one independent commit. Read it before releasing the reply.
            current = self.gateway.read()
            self.changes.append((body["etag"], current["_etag"], stock(current)["stock"]))
        if self.armed and body["value"]["receipts"][-1][2]["operation"] == REMOTE[self.armed]:
            self.marker.write_text(self.armed)
            self.armed = None
            if not self.release.wait(30):
                self.expired = True
        return reply

    def sql(self, query, db=None):
        """Read the coordinator through a separate PostgreSQL process."""
        return capture("docker", "exec", self.db.container, "psql", "-X", "-qAt",
                       "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", db or self.database, "-c", query)

    def seed(self, seed, port):
        """Use the production initializer once, before any fault injection."""
        self.sql(f"CREATE DATABASE {self.database}", "postgres")
        self.env = dict(COHESIVE_ADDR="127.0.0.1:0", COHESIVE_INVENTORY_PORT=port,
                        COHESIVE_POSTGRES_URL=(
                            f"postgres://postgres:fixture-only@127.0.0.1:{self.db.port}/{self.database}?sslmode=disable"))
        seed_file = self.folder / "seed.json"
        dump(seed_file, seed)
        run(self.build / "production", self.build / MODEL, "--seed", seed_file,
            env=dict(self.env, FULFILLMENT_SETUP="1"))

    @contextmanager
    def start(self, point="none"):
        """Launch the plain host except where the evaluator injects a local barrier."""
        env = self.env.copy()
        binary = "production"
        if point in REMOTE:
            self.armed = point
        elif point != "none":
            binary = "probe"
            env.update(EVAL_POINT=point, EVAL_MARKER=str(self.marker))
        log = self.folder / "host.log"
        offset = log.stat().st_size if log.exists() else 0
        with host([self.build / binary, self.build / MODEL], self.folder, self.folder, env) as self.process:
            def listening():
                """Only accept the address printed by the current process."""
                return re.search(r"^listening (http://127\.0\.0\.1:\d+)$", log.read_text()[offset:], re.M)

            self.url = wait(self.process, listening, "host readiness").group(1)
            yield

    def stop(self):
        """Release any withheld acknowledgment only after the host has died."""
        self.process.kill()
        self.process.wait(timeout=10)
        self.release.set()
        if self.expired:
            raise recovery.UnobservedBoundary("Provider reply escaped before kill")

    def post(self, payload):
        """Submit one intent without polling."""
        return self.request("POST", "/fulfillment", payload)

    def read(self, path):
        """Read one public observation from the active host."""
        return self.request("GET", path)

    def poll(self, path):
        """Use the same result deadline and polling cadence as Docker clients."""
        return recovery.poll(self.read, path)

    def ledger(self):
        """Observe both stores only at parked or settled boundaries."""
        facts = json.loads(self.sql("""SELECT json_build_object(
           'orders', json_object_agg(key,body->>'status') FILTER (WHERE root='example/order'),
           'stockRows', count(*) FILTER (WHERE root='example/inventory'),
           'rows', coalesce(json_agg(json_build_array(body->>'orderId',body->>'sku',body->'quantity')
                   ORDER BY body->>'orderId') FILTER (WHERE root='example/reservation'),'[]'))
           FROM cohesive.entities"""))
        recovery.expect(facts.pop("stockRows"), 0, "inventory authority")
        return dict(**facts, stock=stock(self.gateway.read()))

    def facts(self):
        """Project the same three facts used by the matched single-intent oracle."""
        row = self.ledger()
        return dict(status=row["orders"]["a"], available=row["stock"]["stock"], rows=row["rows"])


def stock(document):
    """Reject a missing or misrouted point read and preserve all inventory balances."""
    recovery.expect(document["partitionKey"], "local", "inventory partition")
    rows = document["value"]["rows"]
    balances = {key: row["available"] for key, row in rows}
    recovery.expect(len(balances), len(rows), "unique stock keys")
    return balances


@contextmanager
def service(db, build, sdk, name, seed):
    """Provision a dedicated inventory emulator alongside each isolated SQL database."""
    db.condition = name
    with sdk.emulator() as port:
        app = Service(db, build, sdk.Gateway(port), name)
        with sdk.serve(app.transport) as inventory:
            app.seed(seed, inventory)
            try:
                yield app
            finally:
                app.release.set()


def schedule(app, record):
    """Interrupt this application at the shared boundaries and check the original result first."""
    point = record["point"]

    def observe():
        """Require the named marker and physical state before killing the API and worker."""
        wait(app.process, lambda: app.marker.exists() and app.marker.read_text() == point, point)
        recovery.check_barrier(point, record, app.facts())

    def finish(original):
        """Run the matched completion oracle before the second process kill."""
        recovery.check_completion(app, recovery.intent("a", 3), original, record,
                                  read=app.read, poll=app.poll, facts=app.facts)
        app.stop()

    recovery.exercise(record, app, recovery.intent("a", 3),
                      start=lambda first: app.start(point if first else "none"),
                      stop=app.stop, observe=observe, finish=finish, read=app.read, facts=app.facts)


def capacity(app, record):
    """Use direct loopback HTTP for batches and the same duplicate and overflow checks."""
    def send(requests):
        """Preserve raw response bytes until the shared assertion decodes each reply."""
        for request in requests:
            status, body = app.request_bytes("POST", "/fulfillment", request)
            yield status, body.decode()

    with app.start():
        first = recovery.fill(app, record, send)
        app.stop()
    with app.start():
        recovery.at_capacity(app, (202, first), "restart")


def changes(initial, writes):
    """Require an unbroken chain of distinct successful conditional replacements."""
    etag, available = initial["_etag"], stock(initial)["stock"]
    seen, result = {etag}, []
    for index, (before, after, balance) in enumerate(writes, 1):
        recovery.expect(before, etag, "previous ETag")
        recovery.expect(after in seen, False, "new ETag")
        seen.add(after)
        if balance != available:
            result.append([available, balance, index])
        etag, available = after, balance
    return result


def history(invocation, claims, local, remote):
    """Count only distinct journaled commands confirmed by an exact owner receipt."""
    instance = invocation["instance"]
    slots = {step["slot"]: step["passed"] for step in invocation["history"]}
    recovery.expect(len(slots), len(invocation["history"]), "unique observed steps")
    for entry in local:
        recovery.expect(entry["root"] != "example/inventory", True, "local owner")
    receipts = list(local)
    for owner, step, receipt in remote:
        recovery.expect(receipt["root"], "example/inventory", "remote owner")
        receipts.append(dict(receipt, instance=owner, step=step))
    receipts.sort(key=lambda r: r["step"])
    recovery.expect(len(receipts), len(claims), "one receipt per intent")
    activities = []
    for claim, receipt in zip(claims, receipts, strict=True):
        recovery.expect(claim["instance"], instance, "command instance")
        recovery.expect({k: receipt[k] for k in claim}, claim, "exact intent")
        step = claim["step"]
        recovery.expect(step in slots, True, "journaled command")
        recovery.expect(slots.pop(step), receipt["decision"]["applied"], "retained decision")
        activities.append(dict(id=step, name=claim["operation"], completed=True))
    return [dict(workflow=invocation["workflow"], status="Completed", activities=activities)]


def audit(app, compensate):
    """Read scheduler history and committed Cosmos changes on an otherwise empty installation."""
    def rows(table, order=""):
        """Read every row so unrelated activity cannot be counted as part of this workflow."""
        return json.loads(app.sql(f"SELECT coalesce(json_agg(t {order}),'[]') FROM cohesive.{table} t"))

    initial = app.gateway.read()
    baseline = rows("invocations")
    recovery.expect(baseline, [], "empty journal")
    recovery.expect(initial["value"]["receipts"], [], "empty remote receipts")
    app.watch = True
    with app.start():
        saved = recovery.receipt(app.post(recovery.intent("a", 3)))
        completion = app.poll(saved["resultUrl"])
        expected = dict(status="Rejected", outcome="OrderRejected") if compensate else dict(
            status="Submitted", outcome="ReservedAndSubmitted")
        recovery.expect(completion, (200, expected), "completion")
        facts = app.facts()
        recovery.expect(facts, dict(available=5 if compensate else 2, status="Submitted",
                                    rows=[] if compensate else [["a", "stock", 3]]), "ledger")
        invocations = rows("invocations")
        recovery.expect(len(invocations), 1, "single invocation")
        invocation = invocations[0]
        recovery.expect((invocation["instance"], invocation["outcome"], invocation["failed"]),
                        (saved["operationId"], expected["outcome"], False), "retained workflow")
        runs = history(invocation, rows("command_intents", "ORDER BY step"), rows("receipts"),
                       app.gateway.read()["value"]["receipts"])
        return dict(kind=native.classify(runs), baseline=baseline, ledger=facts, completion=completion,
                    runs=runs, inventoryChanges=changes(initial, app.changes))


def grade(build, output, spec):
    """Use fresh stores per case. Never classify setup errors as behavioral failures."""
    from durability.pilot.capacity import RequirementFailure
    with (fixture(build, spec["arms"]["lean-rust"]) as (sdk, source),
          verification_run(output / "stores", "paired-lean", RequirementFailure) as db):
        if db.image_id != spec["postgres"]:
            raise ValueError("Unexpected PostgreSQL image")
        records = []
        for point in (*recovery.protocol.POINTS, "capacity"):
            record = dict(point=point)
            seed = recovery.seed(point)
            with service(db, build, sdk, point, seed) as app:
                try:
                    (capacity if point == "capacity" else schedule)(app, record)
                    record["kind"] = "passed"
                except RequirementFailure as error:
                    record.update(kind="behavior", detail=str(error))
            records.append(record)
            print(point, record["kind"], record.get("detail", ""), flush=True)
        dump(output / "grade.json", dict(cases=records, kind=verdict(records)))
        probes = {}
        for name in ("fulfillment", "compensation"):
            compensate = name == "compensation"
            seed = dict(orders=[dict(id="a", status="Submitted" if compensate else "Draft")],
                        inventory=[dict(sku="stock", available=5)], reservations=[])
            with service(db, build, sdk, name, seed) as app:
                try:
                    probes[name] = audit(app, compensate)
                except RequirementFailure as error:
                    probes[name] = dict(kind="behavior", detail=str(error))
            print(name, probes[name]["kind"], flush=True)
        report = dict(protocol="committed-effects-v2", cases=probes)
        dump(output / "native.json", dict(**report, compliance=native.compliance(report)))
        cases = []
        for initial in (12, 5):
            case = dict(initial=initial)
            seed = dict(orders=[dict(id=key, status="Draft") for key in contention.ORDERS],
                        inventory=[dict(sku="stock", available=initial)], reservations=[])
            with service(db, build, sdk, f"stock-{initial}", seed) as app:
                try:
                    contention.exercise(case, app, start=app.start, stop=app.stop, read=app.read, facts=app.ledger)
                    case["kind"] = "passed"
                except RequirementFailure as error:
                    case.update(kind="behavior", failure=error.assertion)
            cases.append(case)
            print(initial, case["kind"], flush=True)
        dump(output / "concurrency.json", dict(cases=cases, kind=verdict(cases)))
    return source


def verdict(records):
    """Aggregate completed behavioral cases. Infrastructure failures abort the run separately."""
    return "passed" if all(case["kind"] == "passed" for case in records) else "behavior"
