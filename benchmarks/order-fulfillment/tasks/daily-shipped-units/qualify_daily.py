"""Qualify the same daily report on two authenticated event-sourcing references."""

import argparse
import json
from pathlib import Path
import secrets
import shutil
import sys

HERE = Path(__file__).resolve().parent
EVENTS = HERE.parent / "order-recovery/events"
sys.path.insert(0, str(EVENTS))
from qualify_events import h1, verify_recovery
from grade import WrongObservation, carried_database, compiled_host, serve
from postgres.binding import installation
from rollback import sql
from daily_checks import LIVE, check_report, dispatch_before_upgrade, exercise_daily
from daily_fixture import DailyFixture, SdkDailyFixture, EARLIER_DAY
from sdk_release import upgrade

MANIFEST = "a3616d46b97c0d0599f298a11c6af062822715abaf4779691466a335c3e3b021"


# A crash, authorization failure or missing route cannot qualify as the planted defect.
CONTROLS = {"forget-history": ("earlier", []), "drop-live": ("concurrent", LIVE)}


def parent(prior, checkpoint):
    """Require the qualified event application, checkpoint and all inherited outcomes."""
    evidence = json.loads((prior / "results.json").read_text())
    origin = checkpoint.parent / "results.json"
    source = json.loads(origin.read_text())
    store = verify_recovery(source)
    if (evidence["parent"] != h1.sha(origin) or evidence["checkpoint"] != h1.sha(checkpoint)
            or evidence["checkpoint"] != source["checkpoint"]):
        raise ValueError("Unrelated recovery checkpoint")
    pin = "conventional-results.json" if store == "conventional" else "sdk/business-results.json"
    expected = json.loads((EVENTS / pin).read_text())
    for field in ("store", "sdk", "application", "kind", "result", "retained"):
        if evidence[field] != expected[field]:
            raise ValueError("Unrecognized event reference: " + field)
    if h1.files(prior / "reference" / h1.history.PROJECT) != expected["application"]:
        raise ValueError("Changed event application")
    return evidence


def stage(prior, work, store, feed):
    """Add the report to a copy of the qualified application, leaving H2 unchanged."""
    shutil.copytree(prior / "reference", work)
    project = work / h1.history.PROJECT
    h1.history.overlay(work, HERE / "http.patch")
    variant = HERE / ("cohesive" if store == "postgres" else "conventional")
    shutil.copy(variant / "DailyShipments.cs", project)
    if store == "postgres":
        h1.history.overlay(work, variant / "report.patch")
        upgrade(work, feed, "eb8d653f", MANIFEST)
    return h1.files(project)


def grade(host, tokens, store, snapshot, digest, *, control=None, cross_midnight=False):
    """Restore the prior shipment independently for each implementation and deliberate defect."""
    with carried_database(host, snapshot, digest) as db:
        fixture = SdkDailyFixture(db, host) if store == "postgres" else DailyFixture(db)
        fixture.install(control)
        result = exercise_daily(host, tokens, fixture, cross_midnight=cross_midnight)
        fixture.verify_recovery(host, store, tokens[1])
        with serve(host):
            check_report(host, tokens[1], "after-order-recovery", result["totals"])
        return dict(result, repairs=2)


def qualify(prior, checkpoint, out, report, feed):
    """Create the historical order through H2 and grade a clean upgrade and both controls."""
    evidence = parent(prior, checkpoint)
    store = evidence["store"]
    if store == "postgres" and feed is None:
        raise ValueError("The event relation reference requires --sdk")
    report.update(store=store, parent=h1.sha(prior / "results.json"), parentSdk=evidence["sdk"],
                  sdk=MANIFEST if store == "postgres" else evidence["sdk"],
                  checkpoint=evidence["checkpoint"])
    report["inputs"] = {path: digest for path, digest in h1.files(HERE).items()
                        if path.endswith((".py", ".sql", ".patch", ".cs", "task.md"))}
    tokens = [secrets.token_hex(20) for _ in range(3)]
    env = dict(zip(("ACTIVITY_A", "ACTIVITY_B", "ACTIVITY_Bot"), tokens))
    snapshot = out / "dispatch.dump"
    with compiled_host(prior / "reference", environment=env) as (host, build):
        if build.returncode:
            raise RuntimeError("H2 parent build failed")
        with carried_database(host, checkpoint, evidence["checkpoint"], snapshot) as db:
            if store == "conventional":
                sql(db, installation(store, "events"))
            dispatch_before_upgrade(host, tokens[0])

    digest = h1.sha(snapshot)
    work = out / "reference"
    report.update(snapshot=digest, application=stage(prior, work, store, feed))
    env["CertifiedShipmentDay"] = EARLIER_DAY
    with compiled_host(work, environment=env) as (host, build):
        if build.returncode:
            report["kind"] = "build"
            raise RuntimeError((build.stdout + build.stderr)[-1800:])
        report["observed"] = grade(host, tokens, store, snapshot, digest)
        report["midnight"] = grade(host, tokens, store, snapshot, digest, cross_midnight=True)
        report["controls"] = {}
        for defect, (assertion, wrong_totals) in CONTROLS.items():
            try:
                grade(host, tokens, store, snapshot, digest, control=defect)
            except WrongObservation as error:
                if (error.result["assertion"] != assertion
                        or error.result["observed"] != (200, wrong_totals)):
                    raise
                report["controls"][defect] = error.result
            else:
                raise RuntimeError("Undetected defect: " + defect)
    report["kind"] = "passed"


def main():
    """Keep setup and build errors separate from mismatches on a named product assertion."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prior", type=Path, help="Qualified conventional or SDK business event directory")
    parser.add_argument("checkpoint", type=Path, help="Original H2 checkpoint.dump")
    parser.add_argument("output", type=Path)
    parser.add_argument("--sdk", type=Path, help="Downloaded evaluation packages and manifest")
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True)
    report = dict(kind="setup")
    try:
        qualify(args.prior.resolve(), args.checkpoint.resolve(), out, report, args.sdk)
    except WrongObservation as error:
        report.update(error.result)
        raise
    except Exception as error:
        report.update(error=type(error).__name__)
        raise
    finally:
        h1.dump(out / "results.json", report)
    print(report["store"], report["kind"], report["observed"])


if __name__ == "__main__":
    main()
