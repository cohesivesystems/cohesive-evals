"""Verify I7.1 and let its own binary write every checkpoint used by I7.2."""

from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "partner-override-release"
sys.path.insert(0, str(PREVIOUS))
import qualify_release as prior
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.harness.sandbox import files
from grade_release import serve
from intake_checks import require

i7 = prior.i7
intake = i7.intake
checks = i7.checks
PROJECT = prior.PROJECT


def verify(parent):
    """Accept a passing parent with matching sources and grades. Local archive bytes may vary."""
    report = read_json(parent / "results.json")
    arm = report["arm"]
    if arm not in ("conventional", "cohesive"):
        raise ValueError("Unexpected condition")
    pin = read_json(PREVIOUS / f"{arm}-results.json")
    for field in pin.keys() - {"parent", "snapshots"}:
        if report[field] != pin[field]:
            raise ValueError("I7.1 evidence mismatch in " + field)
    if files(parent / "reference" / PROJECT) != pin["application"]:
        raise ValueError("I7.1 application source changed")
    return report


def snapshot(host, source, first, db, layout, tokens, case):
    """Confirm both parent cursors and optionally establish a real outstanding manual promise."""
    i7.formats.backfill.checks.await_event(host, first, "seed", ["live", 1, "idle"], 2)
    checks.await_idle(host, source, "seed", 0)
    if case == "linked":
        checks.await_idle(host, source, "four", 1, gate=0)
        before = i7.oracle.capture(host, db, layout, tokens)
        route = i7.oracle.path(before["actors"]["partner-b"])
        operator = tokens["ACTIVITY_A"]
        require("seed/protect", i7.oracle.reschedule(host, operator, route, "2027-02-02"), 204)
        checks.await_idle(host, source, "five", 2, gate=1)
        status, terms, identity = prior.oracle.delivery(host, operator, route)
        require("seed/legacy", (status, terms, bool(identity)),
                (200, dict(requestedShipDate="2027-02-02", deliveryNote="", protectedBy="operator-a"), True))
        return dict(i7.oracle.capture(host, db, layout, tokens), identity=identity)
    return i7.oracle.capture(host, db, layout, tokens)


def prepare(parent, pin, out, store, tokens):
    """Upgrade the original fixtures to I7.1 with no new pages, then prepare the linked order separately."""
    records = {}
    work = parent / "reference"
    with intake.compiled_host(work, environment=tokens | i7.ENV) as (host, build):
        if build.returncode:
            raise RuntimeError("I7.1 build failed " + build.stdout[-1000:])
        for case in ("linked", "idle", "matching", "omitted"):
            previous = "idle" if case == "linked" else case
            script = HERE / "opening.py" if case == "linked" else (
                i7.HERE / "amendments.py" if case == "idle" else PREVIOUS / "proposals.py")
            path = out / f"{case}.dump"
            with intake.carried_database(host, parent / f"{previous}.dump", pin["snapshots"][previous], final_dump=path) as db:
                with i7.live(host) as first, i7.external_service(host, script, 8586, modules=(i7.formats.HERE / "cartons.py",)) as source, serve(host):
                    opening = snapshot(host, source, first, db, intake.LAYOUTS[store], tokens, case)
            records[case] = dict(sha256=sha(path), opening=opening)
    return records
