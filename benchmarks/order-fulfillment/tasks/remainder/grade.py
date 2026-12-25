"""Compare actual PostgreSQL-backed HTTP outcomes with the frozen serial ledger, including races and retries."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import random
import subprocess
import sys
from threading import Barrier

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "driver"))
from author_database import carried_database
from grade_release import DOTNET, DLL, command, compiled_host, http, serve
from cohesive_evals.oracles.remainder import Ledger, serial_outcomes
from cohesive_evals.oracles.protocol import transition


def get(name, route):
    """Read an application's exact JSON payload and HTTP status over its isolated loopback."""
    raw = command(name, "curl", "-sS", "--max-time", "5", "-w", "\n%{http_code}",
                  "http://127.0.0.1:5088" + route).stdout
    body, status = raw.rsplit("\n", 1)
    return int(status), json.loads(body) if body else None


def balance(state):
    """Project the independently specified ledger into the public response."""
    return dict(id="legacy", status="Cancelled" if state.cancelled else "Packed", shipped=state.shipped,
                cancelled=state.cancelled, outstanding=state.outstanding)


class WrongObservation(AssertionError):
    """Identify the exact obligation and both observed values in a failed behavioral grade."""

    def __init__(self, label, expected, observed):
        """Retain JSON-serializable evidence for the failing observation."""
        super().__init__(label)
        self.assertion = label
        self.result = dict(kind="behavioral", assertion=label, expected=expected, observed=observed)


SCHEDULES = tuple(enumerate(("cancel-first", "ship-first", "race", "race", "race"), 1071))


def scenario(name, variant, seed, *, runtime=DOTNET, oracle=None, serve=serve, http=http, get=get):
    """Check sequential orders or a simultaneous pair, inject deterministic duplicates and restart the host."""
    checks = []

    def apply(before, operation):
        """Use the selected reference for both serial scenarios and both race linearizations."""
        return transition("remainder", before, operation, executable=oracle)

    def equal(label, observed, expected):
        """Require exact external evidence and record a named assertion on success."""
        if observed != expected:
            raise WrongObservation(label, expected, observed)
        checks.append(label)

    def effect(operation):
        """Send one competing command and retain the reply that must agree with the ledger."""
        return http(name, "ship", 1) if operation == "ship" else http(name, "cancel-remainder")

    def settled(label, state):
        """Require the financial credit, order state and original reservation to agree across public reads."""
        equal(label+"/balance", get(name, "/orders/legacy/reservation-balance"), (200, balance(state)))
        equal(label+"/stock", get(name, "/inventory/widget")[1]["available"], state.available)
        equal(label+"/shipping", http(name), (200, dict(id="legacy", status=balance(state)["status"],
              held=not bool(state.cancelled), remaining=state.outstanding, released=state.allowance)))
        equal(label+"/reservation", get(name, "/orders/legacy/details")[1]["reservations"],
              [dict(id="res-legacy", sku="widget", quantity=3, availableStock=state.available)])

    state = Ledger()
    with serve(name, runtime=runtime):
        settled("entry", state)
        equal("unknown", http(name, "cancel-remainder", key="absent")[0], 404)
        if variant == "race":
            gate = Barrier(2, timeout=10)

            def compete(op):
                """Release both client threads together and return their individual responses."""
                gate.wait()
                return effect(op)

            with ThreadPoolExecutor(max_workers=2) as executor:
                ship, cancel = list(executor.map(compete, ("ship", "cancel")))
            legal = {(s, c): outcome for s, c, outcome in serial_outcomes(apply)}
            if (ship[0], cancel[0]) not in legal:
                raise WrongObservation("linearizable-replies", sorted(legal), (ship[0], cancel[0]))
            state = legal[ship[0], cancel[0]]
            equal("racing-cancel-body", cancel[1], balance(state))
        else:
            path = ("ship", "cancel") if variant == "ship-first" else ("cancel", "ship")
            for op in path:
                status, state = apply(state, op)
                reply = effect(op)
                equal(op+"/status", reply[0], status)
                if op == "cancel":
                    equal(op+"/receipt", reply[1], balance(state))
                settled(op, state)
        settled("commit", state)
    rng = random.Random(seed)
    schedule = ["cancel", "ship"] + rng.choices(["cancel", "ship"], k=6)
    _, state = apply(state, "restart")
    with serve(name, runtime=runtime):
        settled("restart", state)
        for i, op in enumerate(schedule):
            status, state = apply(state, op)
            reply = effect(op)
            equal(f"retry-{i}", reply[0], status)
            if op == "cancel":
                equal(f"receipt-{i}", reply[1], balance(state))
            settled(f"settled-{i}", state)
    return dict(scenario=variant, seed=seed, checks=checks, retries=schedule)


def grade(work, seed_dir, migration, sql, *, oracle=None):
    """Distinguish build, deployment and named HTTP failures for each freshly restored test schedule."""
    records = []
    digest = json.loads((seed_dir / "checkpoint.json").read_text())["databaseSha256"]
    with compiled_host(work) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-2400:])
        for seed, variant in SCHEDULES:
            with carried_database(host, seed_dir / "database.dump", digest) as db:
                for _ in range(2):
                    if sql:
                        with sql.open("rb") as stream:
                            subprocess.run(["docker","exec","-i",db,"psql","-U","postgres","-d","orders",
                                            "-v","ON_ERROR_STOP=1"], stdin=stream, check=True)
                    if migration:
                        command(host, "dotnet", DLL, *migration)
                try:
                    records.append(scenario(host, variant, seed, oracle=oracle))
                except WrongObservation as error:
                    return dict(**error.result, scenario=variant, prior=records)
    return dict(kind="passed", scenarios=records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("work", "seed", "output"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--sql", type=Path)
    parser.add_argument("--migration-arg", action="append")
    parser.add_argument("--oracle", nargs=argparse.REMAINDER,
                        help="Trusted oracle executable and arguments (last option). Defaults to in-process Python.")
    args = parser.parse_args()
    try:
        result = grade(args.work.resolve(), args.seed, args.migration_arg, args.sql, oracle=args.oracle)
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as error:
        result = dict(kind="setup", detail=str(error))
    args.output.write_text(json.dumps(result, indent=2) + "\n")
