"""Demonstrate the mixed host's recovery limit with a real acknowledged interruption."""
import argparse
from pathlib import Path
import re
import sys
from threading import Event

from cohesive_evals.evidence import dump, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import host, run, wait
from grade import capacity, documents, emulator_image, expect, inputs, qualify, serving, suite, verify


def interrupt_after_debit(db, build, sdk, port):
    """Hold the provider reply after commit. Kill only the Rust host and inspect both stores."""
    seed = qualify.oracle.recovery_seed(False)
    gateway = sdk.Gateway(port)
    committed, release, expired = Event(), Event(), Event()

    def withhold(path, body):
        """Forward real requests, pausing only the first acknowledged conditional replacement."""
        response = gateway(path, body)
        if path == "/write" and body["etag"] is not None and response[0] == 200:
            committed.set()
            if not release.wait(10):
                expired.set()
        return response

    command = [build / "production", build / "Mixed.cohesive"]
    with sdk.serve(withhold) as inventory, qualify.Scenario(db, build, "restart") as case:
        case.folder.mkdir()
        case.database = "postgres"
        env = dict(COHESIVE_ADDR="127.0.0.1:0", COHESIVE_INVENTORY_PORT=inventory,
                   COHESIVE_POSTGRES_URL=f"postgres://postgres:fixture-only@127.0.0.1:{db.port}/postgres?sslmode=disable")
        seed_file = db.output / "seed.json"
        dump(seed_file, seed)
        run(*command, "--seed", seed_file, env=dict(env, FULFILLMENT_SETUP="1"))

        def address():
            """Wait for the initial HTTP listener on the ephemeral port."""
            return re.search(r"^listening (http://127\.0\.0\.1:\d+)$",
                             (db.output / "host.log").read_text(), re.M)

        def interrupt():
            """The shared driver has already required a valid HTTP 202 and operation URL."""
            wait(case.process, committed.is_set, "Cosmos commit", timeout=15)
            case.kill()
            release.set()

        def restart():
            """Reopen both stores without seeding or posting a replacement request."""
            url = case.enter_context(serving(command, case, env))
            return suite.Client(url)

        db.condition = "after-reserve"
        with host(command, db.output, db.output, env) as case.process:
            url = wait(case.process, address, "mixed host readiness").group(1)
            try:
                qualify.oracle.exercise_recovery("after-reserve", False, suite.Client(url),
                                                 interrupt, restart, case.reservations)
            except AssertionError as error:
                # Only a missing original poll URL after this exact interruption is evidence.
                if error.args != (("original result lookup", (404, None)),):
                    raise
            else:
                raise ValueError("Recovery succeeded. Revisit the host-local classification.")
            finally:
                release.set()
        if not committed.is_set() or expired.is_set():
            raise RuntimeError("Unqualified interruption timing")
        doc = documents(gateway, {"local": ["stock", "untouched"]})["local"]["value"]
        expect([row["available"] for _, row in doc["rows"]], [2, 9], "retained balances")
        expect([r["operation"] for _, _, r in doc["receipts"]], ["fulfillment/reserve"], "single debit")
        expect(case.reservations(), dict(count=0, quantity=0), "unrecorded reservation")
        state = case.observe("SELECT body->'status' FROM cohesive.entities WHERE root='example/order' AND key='a'")
        expect(state, "Draft", "order stayed draft")
        return dict(profile="Mixed", point="after-reserve", acknowledged=202, originalResult=404,
                    stockBefore=5, stockAfter=2, inventoryReceipts=1, order=state, reservations=0,
                    qualifiedForDurableExecution=False)


def observe(build, output):
    """Record a capability gap separately from positive G0 evidence and setup errors."""
    with verification_run(output, "mixed-loss", capacity.RequirementFailure) as db:
        db.condition = "setup"
        manifest = verify(build)
        image = emulator_image()
        sys.path.insert(0, str(build / "rust/examples"))
        import realization as sdk
        with sdk.emulator() as port:
            result = interrupt_after_debit(db, build, sdk, port)
        if verify(build) != manifest or image != emulator_image():
            raise ValueError("Build or emulator changed during interruption")
        dump(output / "observed.json", dict(
            **result, postgresImageId=db.image_id, cosmosImage=image, build=sha(build / "build.json"),
            control=sha(Path(__file__)), inputs=inputs()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    observe(args.build.resolve(), args.output.resolve())
