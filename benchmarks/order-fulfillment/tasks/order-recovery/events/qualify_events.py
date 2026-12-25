"""Qualify event authority on an exact H2 cutover, retaining the original product checks."""

import argparse
import json
from pathlib import Path
import secrets
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from qualify_recovery import h1, retained
from authority_checks import AuthorityFixture
from grade import WrongObservation, carried_database, compiled_host
from grade_release import command
from postgres.binding import installation
from recovery_checks import exercise
from rollback import sql


def verify_recovery(origin):
    """Accept the archived or requalified H2 harness as a unit, with identical behavior."""
    store = origin["store"]
    if store not in ("conventional", "postgres"):
        raise ValueError("PostgreSQL parent required")
    pin = json.loads((HERE.parent / f"{store}-results.json").read_text())
    for key in ("application", "sdk", "results", "oracle", "contract", "practice"):
        if pin[key] != origin[key]:
            raise ValueError("Unrecognized H2 evidence for " + key)
    # The event replay extended the binding and split fixture hooks. Keep the
    # historical run reproducible without admitting a mix of the two generations.
    archived = (pin["runner"], pin["fixture"], pin["reference"])
    updated = (
        "1ae02b610e3e0bd8470087de5bdf169e0e39835cd9762aefc5fe9bf22b7b97f7",
        "b7f52c2ce59c2421dbb66841cc8b2afdee2dbd9defdc6c7b0ab5cb31872e5d29",
        {**pin["reference"], "binding.py": "227d28ef3cf14b728cb21715a0aea546451c4b7e947301644032f3e8e0484851"},
    )
    if (origin["runner"], origin["fixture"], origin["reference"]) not in (archived, updated):
        raise ValueError("Unrecognized H2 harness")
    return store


def copy_parent(prior, checkpoint, out):
    """Verify both checkpoints and return a clean copy of the exact H1 application."""
    origin = json.loads((checkpoint.parent / "results.json").read_text())
    store = verify_recovery(origin)
    if origin["parent"] != h1.sha(prior / "results.json") or origin["checkpoint"] != h1.sha(checkpoint):
        raise ValueError("H2 archive mismatch")
    h1_parent = json.loads((prior / "results.json").read_text())
    if h1_parent["snapshot"] != h1.sha(prior / "inherited.dump"):
        raise ValueError("H1 archive mismatch")
    work = out / "reference"
    shutil.copytree(prior / "reference", work)
    project = work / h1.history.PROJECT
    if h1.files(project) != origin["application"]:
        raise ValueError("H1 application mismatch")
    return work, store, origin


def prepare(prior, checkpoint, out):
    """Apply the original application-owned SQL reader to a verified parent."""
    work, store, origin = copy_parent(prior, checkpoint, out)
    project = work / h1.history.PROJECT
    h1.history.overlay(work, HERE / f"{store}.patch")
    shutil.copy(HERE / "ShippingRead.cs", project)
    return work, store, origin


def qualify(host, store, checkpoint, digest, tokens):
    """Exercise the real HTTP routes and verify broken history in a disposable database."""
    with carried_database(host, checkpoint, digest) as db:
        sql(db, installation(store, "events"))
        fixture = AuthorityFixture(db, store, host, tokens[1])
        result = exercise(host, tokens, fixture)
        fixture.inspect_events()
        fixture.alternate_shipments()
        result.update(rounds=fixture.rounds, positions=fixture.positions, controls=fixture.controls)
    return result


def main():
    """Classify build, setup and named assertion failures separately and preserve evidence."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prior", type=Path, help="H1 directory")
    parser.add_argument("checkpoint", type=Path, help="H2 checkpoint.dump beside results.json")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    inputs = [p for p in HERE.iterdir() if p.suffix in (".py", ".cs", ".patch", ".sql", ".md")
              and p.name != "README.md"]
    inputs.extend(HERE.parent / name for name in ("postgres/binding.py", "postgres/append_only.sql"))
    run(args, inputs, prepare, qualify, design="events")


def run(args, inputs, build_source, observe, *, design, **metadata):
    """Build both hosts, run independent controls and preserve comparable evidence for each storage design."""
    out = args.output.resolve()
    out.mkdir(parents=True)
    prior = args.prior.resolve()
    checkpoint = args.checkpoint.resolve()
    report = dict(kind="setup", **metadata)
    try:
        work, store, origin = build_source(prior, checkpoint, out)
        inputs.extend(HERE.parent / name for name in ("qualify_recovery.py", "postgres_fixture.py", "recovery_checks.py"))
        report.setdefault("sdk", origin["sdk"])
        report.update(store=store, parent=h1.sha(checkpoint.parent / "results.json"),
                      checkpoint=origin["checkpoint"], application=h1.files(work / h1.history.PROJECT),
                      inputs={str(p.relative_to(HERE.parent)): h1.sha(p) for p in sorted(inputs)})
        tokens = [secrets.token_hex(20) for _ in range(3)]
        environment = dict(zip(("ACTIVITY_A", "ACTIVITY_B", "ACTIVITY_Bot"), tokens))
        with compiled_host(work, environment=environment) as (host, build):
            if build.returncode:
                report["kind"] = "build"
                raise RuntimeError((build.stdout + build.stderr)[-1600:])
            command(host, *h1.PREVIOUS.build, timeout=120)
            report["result"] = observe(host, store, checkpoint, origin["checkpoint"], tokens)
            print(store, report["result"], flush=True)
            report["retained"] = retained(host, prior, tokens, store, design)
            report["kind"] = "passed"
            print(store, report["retained"], flush=True)
    except WrongObservation as error:
        report.update(error.result)
        raise
    except Exception as error:
        report["error"] = type(error).__name__
        raise
    finally:
        h1.dump(out / "results.json", report)


if __name__ == "__main__":
    main()
