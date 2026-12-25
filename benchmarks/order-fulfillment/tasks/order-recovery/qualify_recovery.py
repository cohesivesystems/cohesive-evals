"""Build a real H1 checkpoint once and qualify both policies on separate offline restores."""

import argparse
import json
from contextlib import contextmanager
from pathlib import Path
import secrets
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "historical-balance"))
import qualify_revisions as h1
from activity_checks import request
from checks import require
from grade import WrongObservation, carried_database, compiled_host, serve
from grade_release import command
from postgres.binding import installation
from postgres_fixture import PostgresFixture
from recovery_checks import edit, exercise
from rollback import sql


def checkpoint(host, tokens, prior, store, target):
    """Carry forward A1's grant and A2's second grant, then start H1 and verify both tails."""
    source = prior / "inherited.dump"
    with carried_database(host, source, h1.sha(source), target) as db:
        if store == "conventional":
            sql(db, (h1.activity.SOURCE / "migrate.sql").read_text())
        with serve(host, dll="previous/" + h1.history.DLL):
            require("prior/grant", edit(host, tokens[0], "sample", "release-quantity", 1)[0], 200)
            require("prior/bystander", request(host, tokens[0], "/orders", post=True)[0], 201)
        with serve(host):
            for key, index, released in (("sample", 2, 2), ("legacy", 0, 1)):
                status, body = request(host, tokens[1], f"/orders/{key}/revisions/{index}")
                require("prior/" + key, (status, body["released"]), (200, released))


def qualify(host, store, design, snapshot, digest, tokens):
    """Only the independent observer may classify a wrong product result."""
    with carried_database(host, snapshot, digest) as db:
        sql(db, installation(store, design))
        fixture = PostgresFixture(db, store, design)
        try:
            result = exercise(host, tokens, fixture)
        except WrongObservation as error:
            return error.result
        result.update(detected=fixture.controls)
        if fixture.stream:
            result.update(positions=fixture.positions, rejected=["stream-gap", "stale-projection", "rewrite"])
        return result


@contextmanager
def retained_database(host, prior, store, design, *, opening=False):
    """Install recovery before replaying an earlier schedule on its own original checkpoint."""
    source = prior / ("a1/opening.dump" if opening else "inherited.dump")
    with carried_database(host, source, h1.sha(source)) as db:
        def migrate():
            """Repeat only the inherited migrations. H2 enrollment itself is a one-time cutover."""
            if store == "conventional":
                if opening:
                    sql(db, (h1.history.REFERENCE / "migrate.sql").read_text())
                sql(db, (h1.activity.SOURCE / "migrate.sql").read_text())

        migrate()
        if design != "sdk":  # The bound runtime installs its own stream on host startup.
            sql(db, installation(store, design))
        yield PostgresFixture(db, store, design), migrate


def retained(host, prior, tokens, store, design):
    """Run the original public oracles with recovery capture enabled, including competing writers."""
    with retained_database(host, prior, store, design) as (fixture, _):
        revisions = h1.exercise(host, tokens, "previous/" + h1.history.DLL, fixture.interrupt, fixture.versions)
    # Legacy checks predate the explicit credential parameter. The newer curl -q calls ignore this.
    command(host, "sh", "-ec", """printf 'header = "Authorization: Bearer %s"\\n' "$ACTIVITY_A" > "$HOME/.curlrc" """)
    with retained_database(host, prior, store, design) as (fixture, migrate):
        attribution = h1.activity.exercise_activity(host, tokens, fixture.interrupt, migrate)
    with retained_database(host, prior, store, design, opening=True) as (fixture, migrate):
        audit = h1.history.exercise(host, fixture.interrupt, migrate)
    schedules = []
    for seed, name in enumerate(("cancel-first", "ship-first", "race", "race", "race"), 1071):
        with retained_database(host, prior, store, design, opening=True):
            observed = h1.activity.scenario(host, name, seed)
            schedules.append(dict(schedule=name, seed=seed, observations=len(observed["checks"])))
    return dict(revisions=revisions["exactBalances"], attribution=len(attribution["checkpoints"]),
                audit=len(audit["checkpoints"]), cancellation=schedules)


def main():
    """Require passing predecessor evidence and record setup separately from graded obligations."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prior", type=Path, help="Fresh H1 qualification directory")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prior = args.prior.resolve()
    old = json.loads((prior / "results.json").read_text())
    store = old["store"]
    if store not in ("postgres", "conventional"):
        parser.error("Use a PostgreSQL reference")
    if old["results"]["reference"]["kind"] != "passed" or old["retained"]["kind"] != "passed":
        parser.error("Prior qualification failed")
    if old["snapshot"] != h1.sha(prior / "inherited.dump"):
        parser.error("Parent archive changed")
    pinned = json.loads((h1.HERE / f"{store}-results.json").read_text())
    for name in ("runner", "oracle", "fixture", "inputs", "previousProject", "sdk", "results"):
        if old.get(name) != pinned.get(name):
            parser.error("Unrecognized parent evidence for " + name)
    work = prior / "reference"
    if h1.files(work / h1.history.PROJECT) != h1.files(prior / "revision" / h1.history.PROJECT):
        parser.error("Application differs from the staged H1 build")
    out = args.output.resolve()
    out.mkdir(parents=True)
    source = {k: v for k, v in h1.files(HERE / "postgres").items() if "__pycache__" not in k}
    report = dict(store=store, parent=h1.sha(prior / "results.json"), application=h1.files(work / h1.history.PROJECT),
                  contract=h1.sha(HERE / "task.md"), practice=h1.sha(HERE / "practice.md"),
                  runner=h1.sha(Path(__file__)), oracle=h1.sha(HERE / "recovery_checks.py"),
                  fixture=h1.sha(HERE / "postgres_fixture.py"), reference=source,
                  sdk=old.get("sdk"), results={})
    tokens = [secrets.token_hex(20) for _ in range(3)]
    environment = dict(zip(("ACTIVITY_A", "ACTIVITY_B", "ACTIVITY_Bot"), tokens))
    snapshot = out / "checkpoint.dump"
    with compiled_host(work, environment=environment) as (host, build):
        if build.returncode:
            h1.dump(out / "results.json", dict(report, kind="build"))
            raise RuntimeError("H1 build failed")
        try:
            command(host, *h1.PREVIOUS.build, timeout=120)
            checkpoint(host, tokens, prior, store, snapshot)
        except Exception as error:
            h1.dump(out / "results.json", dict(report, kind="setup", error=type(error).__name__))
            raise
        report["checkpoint"] = h1.sha(snapshot)
        for design in ("open", "stream"):
            try:
                result = qualify(host, store, design, snapshot, report["checkpoint"], tokens)
                if result["kind"] == "passed":
                    result["retained"] = retained(host, prior, tokens, store, design)
            except WrongObservation as error:
                report["results"][design] = dict(error.result, phase="retained")
                raise
            except Exception as error:
                report["results"][design] = dict(kind="setup", error=type(error).__name__)
                raise
            else:
                report["results"][design] = result
            finally:
                h1.dump(out / "results.json", report)
            print(store, design, result, flush=True)
            if result["kind"] != "passed":
                raise RuntimeError("Recovery failed")


if __name__ == "__main__":
    main()
