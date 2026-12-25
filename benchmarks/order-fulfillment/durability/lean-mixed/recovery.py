"""Qualify the receipt journal with the maintainer oracle and independent mixed-store reads."""
import argparse
from copy import deepcopy
from importlib import import_module
from pathlib import Path
from threading import Event

from cohesive_evals.evidence import read_json
from cohesive_evals.postgres import verification_run
import grade
from grade import capacity, expect
import interruption
from recovery_build import Fixture

prepare = import_module("benchmarks.order-fulfillment.durability.lean-rust.prepare")
qualify = import_module("benchmarks.order-fulfillment.durability.lean-rust.qualify")

# At these two barriers the production binary must still be waiting for its
# provider reply. All other crash points use the original evaluator overlay.
REMOTE = {"after-reserve": "fulfillment/reserve", "after-release": "fulfillment/release"}


def inputs():
    """Bind both the interruption control and the independent verifier to this run."""
    return grade.inputs(Path(__file__), Path(interruption.__file__))


def check_claims(claims, local, remote):
    """Require exactly one matching owner receipt per command at each parked boundary."""
    receipts = []
    for step, receipt in remote:
        expect(receipt["root"], grade.INVENTORY, "remote receipt owner")
        receipts.append([step, *(receipt[k] for k in ("root", "key", "operation", "payload"))])
    for row in local:
        expect(row[1] != grade.INVENTORY, True, "local receipt owner")
        receipts.append(row)
    receipts.sort(key=lambda r: r[0])
    expect(receipts, claims, "intent and receipt correspondence")
    return [row[3] for row in receipts]


class Mixed(qualify.Scenario):
    """Keep the oracle and process lifecycle intact and change only placement and observation."""

    def __init__(self, db, build, name, sdk):
        """Own a disposable inventory authority for each PostgreSQL database."""
        super().__init__(db, build, name, model="DurableMixed.cohesive")
        self.sdk = sdk
        self.release = Event()
        self.withheld = None
        self.armed = None
        self.expired = False

    def transport(self, path, body):
        """Block after the real conditional write, before the host can see the result."""
        response = self.gateway(path, body)
        if self.armed and path == "/write" and body["etag"] is not None and response[0] == 200:
            receipts = body["value"]["receipts"]
            if receipts and receipts[-1][2]["operation"] == REMOTE[self.armed]:
                self.withheld, self.armed = self.armed, None
                self.marker.write_text(self.withheld)
                if not self.release.wait(30):
                    self.expired = True
        return response

    def seed(self, seed):
        """Use the same setup path as PostgreSQL with an additional loopback gateway."""
        self.layout = grade.routes("Mixed", [row["sku"] for row in seed["inventory"]])
        self.gateway = self.sdk.Gateway(self.enter_context(self.sdk.emulator()))
        port = self.enter_context(self.sdk.serve(self.transport))
        self.callback(self.release.set)
        super().seed(seed, extra_env={"COHESIVE_INVENTORY_PORT": port})

    def launch(self, point="none"):
        """Arm the gateway instead of the PostgreSQL barrier for remote writes."""
        if point in REMOTE:
            self.armed = point
            return super().launch()
        return super().launch(point)

    def kill(self):
        """Release any parked response only after the process has died."""
        super().kill()
        self.release.set()
        if self.expired:
            raise RuntimeError("Provider reply escaped the interruption window")

    def journal(self):
        """Read both stores at a parked or settled boundary, never during dispatch."""
        # Take one PostgreSQL snapshot. Only the remote inventory receipts
        # require a second read, while dispatch is parked or complete.
        state = self.observe("""WITH target AS (
                SELECT * FROM cohesive.invocations WHERE request_id = 'request-a')
            SELECT json_build_object(
                'invocation', (SELECT row_to_json(i) FROM target i),
                'claims', (SELECT coalesce(json_agg(
                    json_build_array(step,root,key,operation,payload) ORDER BY step),'[]')
                    FROM cohesive.command_intents WHERE instance = (SELECT instance FROM target)),
                'local', (SELECT coalesce(json_agg(
                    json_build_array(step,root,key,operation,payload) ORDER BY step),'[]')
                    FROM cohesive.receipts WHERE instance = (SELECT instance FROM target)))""")
        row = state["invocation"]
        value = grade.documents(self.gateway, self.layout)["local"]["value"]
        if row is None:
            expect(value["receipts"], [], "unadmitted inventory command")
            return dict(invocation=None, effects=[])

        remote = [(step, receipt) for instance, step, receipt in value["receipts"]
                  if instance == row["instance"]]
        effects = check_claims(state["claims"], state["local"], remote)
        return dict(invocation=row, effects=effects)

    def facts(self, seed):
        """Reuse the independent G0 model with physical inventory from Cosmos."""
        return grade.facts(super().facts(seed), self.gateway, self.layout, seed)

    def check_drift(self):
        """Isolate a foreign installation and an unlogged intent table after a clean run."""
        self.kill()
        command = self.command()
        grade.inspect(command, self.env)

        def foreign(_key, document):
            """Change only the installation identity in the observed copy."""
            value = deepcopy(document["value"])
            value["pin"]["deployment"]["installation"] = "different"
            return 200, dict(etag=document["_etag"], value=value)

        self.gateway.fault = foreign
        try:
            grade.inspect(command, self.env, "wrong Cosmos scope")
        finally:
            self.gateway.fault = None
        grade.inspect(command, self.env)
        self.sql("ALTER TABLE cohesive.command_intents SET UNLOGGED")
        grade.inspect(command, self.env, "loggedInvocations")
        return ["foreignInstallation", "unloggedIntents"]


def exercise(db, build, sdk):
    """Exercise all schedules, G0, admission capacity and the acknowledged-loss control."""
    recovery, withheld = [], []
    for point in qualify.oracle.POINTS:
        db.condition = point
        with Mixed(db, build, point, sdk) as case:
            recovery.append(case.recover(point))
            if point in REMOTE:
                expect(case.withheld, point, "provider reply withheld")
                withheld.append(point)
            if point == "none":
                drift = case.check_drift()
        print(point, "passed", flush=True)

    db.condition = "regression"
    with Mixed(db, build, "regression", sdk) as case:
        regression = case.regression()
        expect(read_json(case.folder / "invariants.json"), read_json(grade.FACTS), "settled inventory")
        ownership = grade.ownership(case, "Mixed")
    print("mixed G0 passed", flush=True)
    db.condition = "capacity"
    with Mixed(db, build, "capacity", sdk) as case:
        admissions = case.fill()
    print("capacity passed", flush=True)
    db.condition = "host-local control"
    with sdk.emulator() as port:
        control = interruption.interrupt_after_debit(db, build, sdk, port)
    print("host-local loss reproduced", flush=True)
    result = dict(recovery=recovery, regression=regression, capacity=admissions)
    reference = read_json(grade.BASE / "report.json")["conditions"]
    for key, value in result.items():
        expect(value, reference[key], "PostgreSQL reference " + key)
    return dict(**result, withheld=withheld, drift=drift, ownership=ownership, control=control)


def verify_mixed(build, output):
    """Grade only a verified build and separate infrastructure errors from assertions."""
    if not __debug__:
        raise RuntimeError("The reference assertions require an unoptimized Python interpreter")
    with verification_run(output, "mixed-recovery", capacity.RequirementFailure) as db:
        manifest = prepare.verify(build, Fixture())
        image, verifier = grade.emulator_image(), inputs()
        sdk = grade.transport(build)
        try:
            result = exercise(db, build, sdk)
        except capacity.RequirementFailure:
            raise
        except AssertionError as error:
            raise capacity.RequirementFailure(db.condition, str(error)) from error
        if manifest != prepare.verify(build, Fixture()) or image != grade.emulator_image() or verifier != inputs():
            raise ValueError("Qualification inputs changed")
        db.report(dict(build=manifest, cosmosImage=image, verifier=verifier, **result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("mixed", "postgres"))
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.profile == "postgres":
        qualify.qualify(args.build.resolve(), args.output.resolve(), Fixture())
    else:
        verify_mixed(args.build.resolve(), args.output.resolve())
