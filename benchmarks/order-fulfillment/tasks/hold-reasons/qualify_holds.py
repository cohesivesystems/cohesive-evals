"""Run both sides of a real H3 → H4 upgrade and distinguish setup, build and behavioral failures."""

import argparse
import json
from pathlib import Path
import secrets
import shutil
import sys

HERE = Path(__file__).resolve().parent
H3 = HERE.parent / "daily-shipped-units"
sys.path.insert(0, str(H3))
from qualify_daily import h1, WrongObservation, carried_database, compiled_host, grade as grade_daily
from daily_fixture import DailyFixture, SdkDailyFixture, EARLIER_DAY
from rollback import sql, scalar
from sdk_release import upgrade
from checks import require
from hold_checks import close_order, exercise, old_host, retained, MIXED, REPORT


MANIFEST = "cb90cd7bbd870839236556a1196c5acc49f44cbf3d35702f9cb61eec9218de41"


def validate(prior):
    """Accept only a verified H3 application and its private pre-report snapshot."""
    evidence = json.loads((prior / "results.json").read_text())
    arm = {"conventional": "conventional", "postgres": "cohesive"}[evidence["store"]]
    pin = json.loads((H3 / f"{arm}-results.json").read_text())
    for key in pin.keys() - {"snapshot", "parent"}:
        if evidence[key] != pin[key]:
            raise ValueError("Unexpected H3 " + key)
    for name, digest in pin["inputs"].items():
        if h1.sha(H3 / name) != digest:
            raise ValueError("H3 input drift: " + name)
    if h1.files(prior / "reference" / h1.history.PROJECT) != pin["application"]:
        raise ValueError("H3 source changed")
    if h1.sha(prior / "dispatch.dump") != evidence["snapshot"]:
        raise ValueError("H3 database changed")
    return arm, evidence


def stage(prior, work, arm, feed):
    """Apply just this evolution to a disposable copy of the sealed H3 reference."""
    shutil.copytree(prior / "reference", work)
    source = HERE / arm
    h1.history.overlay(work, source / "holds.patch")
    project = work / h1.history.PROJECT
    shutil.copy(source / "HoldHistory.cs", project)
    if arm == "cohesive":
        upgrade(work, feed, "d2c53226", MANIFEST)
    return h1.files(project)


def prepare(prior, evidence, env, tokens, snapshot):
    """Create the inherited reasonless hold through the original host before taking the upgrade dump."""
    with compiled_host(prior / "reference", environment=env) as (host, build):
        if build.returncode:
            raise RuntimeError("H3 build failed")
        with carried_database(host, prior / "dispatch.dump", evidence["snapshot"], snapshot) as db:
            fixture = SdkDailyFixture(db, host) if evidence["store"] == "postgres" else DailyFixture(db)
            fixture.install(None)
            old_host(host, tokens)


def original_events(db, table, high):
    """Fingerprint original positions and row versions, tolerating only a new absent metadata field."""
    return scalar(db, f"""
        SELECT md5(string_agg(xmin::text || jsonb_strip_nulls(to_jsonb(e))::text, ',' ORDER BY subject, position))
        FROM {table} e WHERE subject <> 'sample' OR position <= {high}
    """)


def grade(host, snapshot, report, tokens):
    """Upgrade twice, force a commit failure and reconstruct current rows from mixed history."""
    store = report["store"]
    native = store == "postgres"
    table = "cohesive_orders__events" if native else "order_recovery"
    with carried_database(host, snapshot, report["checkpoint"]) as db:
        high = int(scalar(db, f"SELECT max(position) FROM {table} WHERE subject='sample'"))
        before = original_events(db, table, high)
        if not native:
            sql(db, (HERE / "conventional/migrate.sql").read_text())
        fixture = SdkDailyFixture(db, host) if native else DailyFixture(db)
        # Reuse the H3 deferred-fault witness on the event append rather than on a shipment.
        fault = DailyFixture(db)
        fault.receipt = table

        def fingerprint():
            """Include private state and bystanders when detecting unauthorized effects."""
            return h1.postgres_versions(db)

        exercise(host, tokens, fault.abort_shipment, fingerprint)
        if not native:
            sql(db, (HERE / "conventional/migrate.sql").read_text())
        retained(host, tokens[1], "restart", fingerprint)
        fixture.verify_recovery(host, store, tokens[1])
        fixture.clean_rebuild()
        fixture.replay()
        retained(host, tokens[1], "recovered", fingerprint)
        require("immutable-prefix", original_events(db, table, high) == before, True)
        close_order(host, tokens, fingerprint)
        report.update(positions=high, reasons=MIXED, daily=REPORT, repairs=2,
                      stages=["upgrade", "validation", "rollback", "mixed", "restart", "recovered", "immutable-prefix", "closed"])


def retained_daily(host, prior, parent, out, tokens):
    """Run both unmodified H3 schedules against the H4 binary on independent pre-report restores."""
    snapshot = prior / "dispatch.dump"
    if parent["store"] == "conventional":
        upgraded = out / "schema.dump"
        with carried_database(host, snapshot, parent["snapshot"], upgraded) as db:
            sql(db, (HERE / "conventional/migrate.sql").read_text())
        snapshot = upgraded
    result = {}
    for schedule in ("observed", "midnight"):
        observed = grade_daily(host, tokens, parent["store"], snapshot, h1.sha(snapshot),
                               cross_midnight=schedule == "midnight")
        require("retained/" + schedule, observed, parent[schedule])
        result[schedule] = observed
    return result


def controls(work, arm, env, snapshot, report, tokens):
    """Require each separately compiled defect to produce its specific incorrect HTTP 200."""
    for name, assertion, wrong in (("invent", "upgrade/reason/5", "Quality"),
                                   ("overwrite", "mixed/reason/10", "Address")):
        broken = work.parent / name
        shutil.copytree(work, broken)
        h1.history.overlay(broken, HERE / arm / (name + ".patch"))
        with compiled_host(broken, environment=env) as (host, build):
            if build.returncode:
                report["kind"] = "build"
                raise RuntimeError(name + " build failed: " + (build.stdout + build.stderr)[-1200:])
            try:
                grade(host, snapshot, report.copy(), tokens)
            except WrongObservation as error:
                if (error.result["assertion"] != assertion
                        or error.result["observed"] != (200, dict(held=True, reason=wrong))):
                    raise
                report["controls"][name] = error.result
            else:
                raise RuntimeError("Undetected defect: " + name)


def qualify(args, out, report):
    """Verify provenance before compiling. Never count a setup failure as a detected defect."""
    prior = args.prior.resolve()
    arm, parent = validate(prior)
    if arm == "cohesive" and args.sdk is None:
        raise ValueError("Supply the attributed history SDK with --sdk")
    report.update(store=parent["store"], parentSdk=parent["sdk"], parent=h1.sha(prior / "results.json"),
                  sdk=MANIFEST if arm == "cohesive" else parent["sdk"])
    report["inputs"] = {path: digest for path, digest in h1.files(HERE).items()
                        if path.endswith((".py", ".sql", ".patch", ".cs", "task.md"))}
    tokens = [secrets.token_hex(20) for _ in range(3)]
    env = dict(zip(("ACTIVITY_A", "ACTIVITY_B", "ACTIVITY_Bot"), tokens))
    env["CertifiedShipmentDay"] = EARLIER_DAY
    snapshot = out / "mixed.dump"
    work = out / "reference"
    report["application"] = stage(prior, work, arm, args.sdk)
    prepare(prior, parent, env, tokens, snapshot)
    report["checkpoint"] = h1.sha(snapshot)
    with compiled_host(work, environment=env) as (host, build):
        if build.returncode:
            report["kind"] = "build"
            raise RuntimeError((build.stdout + build.stderr)[-2200:])
        grade(host, snapshot, report, tokens)
        print(arm, "mixed history passed")
        report["retained"] = retained_daily(host, prior, parent, out, tokens)
        print(arm, "retained schedules passed")
    report["controls"] = {}
    controls(work, arm, env, snapshot, report, tokens)
    report["kind"] = "passed"


def main():
    """Write evidence even when a fresh restore or a named HTTP assertion fails."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prior", type=Path, help="Qualified H3 output directory")
    parser.add_argument("output", type=Path)
    parser.add_argument("--sdk", type=Path, help="Downloaded H4 packages and manifest")
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True)
    report = dict(kind="setup")
    try:
        qualify(args, out, report)
    except WrongObservation as error:
        report.update(error.result)
        raise
    except Exception as error:
        report.update(error=type(error).__name__)
        raise
    finally:
        h1.dump(out / "results.json", report)
    print(report["store"], report["kind"], report["stages"])


if __name__ == "__main__":
    main()
