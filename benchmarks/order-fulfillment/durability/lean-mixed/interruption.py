"""Demonstrate the mixed host's recovery limit with a real acknowledged interruption."""
import argparse
from pathlib import Path
from threading import Event

from cohesive_evals.evidence import dump, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import wait
from grade import capacity, documents, emulator_image, expect, inputs, qualify, transport
from mixed_build import verify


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

    with sdk.serve(withhold) as inventory, qualify.Scenario(
            db, build, "restart", model="Mixed.cohesive") as case:
        case.seed(seed, extra_env={"COHESIVE_INVENTORY_PORT": inventory})

        def interrupt():
            """The shared driver has already required a valid HTTP 202 and operation URL."""
            wait(case.process, committed.is_set, "Cosmos commit", timeout=15)
            case.kill()
            release.set()

        db.condition = "after-reserve"
        client = case.launch()
        try:
            qualify.oracle.exercise_recovery("after-reserve", False, client,
                                             interrupt, case.restart, case.reservations)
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
    if not __debug__:
        raise RuntimeError("Run without Python optimization")
    with verification_run(output, "mixed-loss", capacity.RequirementFailure) as db:
        db.condition = "setup"
        manifest = verify(build)
        image = emulator_image()
        control = sha(Path(__file__))
        sources = inputs()
        sdk = transport(build)
        with sdk.emulator() as port:
            result = interrupt_after_debit(db, build, sdk, port)
        if (verify(build) != manifest or image != emulator_image()
                or inputs() != sources or sha(Path(__file__)) != control):
            raise ValueError("Qualification inputs changed during interruption")
        dump(output / "observed.json", dict(
            **result, postgresImageId=db.image_id, cosmosImage=image, build=sha(build / "build.json"),
            control=control, inputs=sources))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    observe(args.build.resolve(), args.output.resolve())
