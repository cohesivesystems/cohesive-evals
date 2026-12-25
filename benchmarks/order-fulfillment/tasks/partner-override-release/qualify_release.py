"""Rebuild and exercise I7.1 on two verified I7 upgrades and fresh retained restores."""

import argparse
import secrets
import shutil
from pathlib import Path

import audit_release as audit
import release_checks as oracle
from audit_release import HERE, i7
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.harness.sandbox import files
from grade_release import serve

intake = i7.intake
PROJECT = i7.updates.PROJECT


def prepare(parent, out, tokens):
    """Run I7 to save an idle opening, provable dates and the two ambiguous histories."""
    report = read_json(parent / "results.json")
    arm = {"conventional": "conventional", "postgres": "cohesive"}[report["store"]]
    pin = read_json(i7.HERE / f"{arm}-results.json")
    for field in pin.keys() - {"parent", "opening"}:
        if report[field] != pin[field]:
            raise ValueError("I7 manifest mismatch " + field)
    work = parent / "reference"
    if files(work / PROJECT) != pin["application"]:
        raise ValueError("I7 application changed")
    layout = intake.LAYOUTS[report["store"]]
    snapshots = {}
    modules = (i7.formats.HERE / "cartons.py", i7.HERE / "amendments.py")
    with intake.compiled_host(work, environment=tokens | i7.ENV) as (host, build):
        if build.returncode:
            raise RuntimeError("Parent build failed " + build.stdout[-900:])
        for case in ("idle", "known", "omitted", "matching"):
            path = out / (case + ".dump")
            with intake.carried_database(host, parent / "i6.dump", report["opening"], final_dump=path) as db:
                with i7.live(host) as first, i7.external_service(host, HERE / "contrast.py", 8586, modules=modules) as source, serve(host):
                    i7.formats.backfill.checks.await_event(host, first, "live", ["live", 1, "idle"], 2)
                    i7.checks.await_idle(host, source, "old", 0)
                    if case == "known":
                        # The last revision itself contains a conflicting date. The other order is unprotected.
                        i7.checks.await_idle(host, source, "four", 1, gate=0)
                        actors = i7.oracle.capture(host, db, layout, tokens)["actors"]
                        key = i7.oracle.path(actors["partner-b"])
                        status = i7.oracle.reschedule(host, tokens["ACTIVITY_A"], key, "2027-02-02")
                        if status != 204:
                            raise RuntimeError("Failed to prepare a protected I7 order")
                        i7.checks.await_idle(host, source, "five", 2, gate=1)
                        i7.formats.backfill.checks.await_event(host, first, "other", ["live", 2, "idle"], 2, "live-1")
                    elif case != "idle":
                        audit.observe(host, db, source, layout, tokens, case == "matching")
                    opening = i7.oracle.capture(host, db, layout, tokens)
            snapshots[case] = dict(sha256=sha(path), opening=opening)
    return arm, report, snapshots


def run(work, out, evidence, store, tokens, case, extended):
    """Only an explicit oracle mismatch counts as a detected defect."""
    with intake.compiled_host(work, environment=tokens | i7.formats.SECOND) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1500:])
        with intake.carried_database(host, out / (case + ".dump"), evidence["sha256"]) as db, \
                i7.external_service(host, HERE / "proposals.py", 8586, modules=(i7.formats.HERE / "cartons.py",)) as source:
            try:
                return oracle.exercise(host, db, store, tokens, source, evidence["opening"]["actors"],
                                       case == "matching", extended=extended)
            except i7.prior.WrongObservation as error:
                return error.result


def retained(parent, a2, out, snapshots, report, tokens, arm):
    """Keep the prior application as the opening writer and replay all earlier positive schedules."""
    store = report["store"]
    before = snapshots["idle"]
    work = out / "reference"
    grades = {}
    for name in ("reference", "rollback"):
        grade = i7.oracle.run(work, out / "idle.dump", before["sha256"], store, tokens,
                              before["opening"], i7.live, rollback=name == "rollback")
        if grade != report["results"][name]:
            raise RuntimeError(f"I7 {name}: {grade}")
        grades[name] = grade
    # Prepare older fixture boundaries using I7, so every upgraded feed starts from its direct parent.
    prior = read_json(i7.prior.HERE / f"{arm}-results.json")
    grades["earlier"] = i7.retained(parent / "reference", work, a2, prior, tokens, out, arm)
    return grades


def stage(parent, out, arm):
    """Apply the same evaluator-owned disconnect hook and one application patch to the pinned parent."""
    work = out / "reference"
    shutil.copytree(parent / "reference", work)
    intake.history.overlay(work, HERE / "fixture.patch")
    intake.history.overlay(work, HERE / f"{arm}.patch")
    return work


def controls(store):
    """Specify one concrete defect per requirement, its input history and the exact failing assertion."""
    api = "Rescheduling.cs"
    if store == "postgres":
        schema = "FulfillmentBackend.cs"
        proposal = "PartnerOrders.cs"
        last = ("SELECT requested FROM skipped_dates d WHERE split_part(d.id,'/',1)=p.id "
                "ORDER BY split_part(d.id,'/',2)::int DESC LIMIT 1")
        keep = 'input.RequestedShipDate != "" ? input.RequestedShipDate : r.PartnerDate)'
        equal = 'input.RequestedShipDate != "" && input.RequestedShipDate != r.RequestedShipDate ? input.RequestedShipDate : r.PartnerDate)'
        clear = "input.RequestedShipDate)"
        guard = "s.OverrideId == cmd.Observed"
        stale = 's.OverrideId == cmd.Observed || s.PartnerDate != ""'
    else:
        schema = "PartnerOrders.cs"
        proposal = api
        last = "SELECT requested FROM skipped_dates d WHERE d.order_id=p.order_id ORDER BY revision DESC LIMIT 1"
        keep = "CASE WHEN $5<>'' THEN $5 ELSE partner_date END"
        equal = "CASE WHEN $5<>'' AND $5<>requested_ship_date THEN $5 ELSE partner_date END"
        clear = "$5"
        guard = "current != observed"
        stale = 'current != observed && row.GetString(1) == ""'
    marker = "WHERE protected_by<>'' AND override_id='';"
    guess = marker + f" UPDATE {i7.oracle.INTAKE[store]} p SET partner_date=coalesce(({last}),'') WHERE protected_by<>'';"
    return {
        "latest-skip": ("matching", (schema, marker, guess, "legacy/unknown")),
        "drop-equal": ("matching", (proposal, keep, equal, "fallback/matching")),
        "clear-omitted": ("omitted", (proposal, keep, clear, "release")),
        "stale-release": ("omitted", (api, guard, stale, "stale/release")),
    }


def qualify(out, store, snapshots, tokens, report):
    """Require both positive schedules and reject any control that fails for a different reason."""
    work = out / "reference"
    panel = controls(store)
    edits = {name: defect for name, (_, defect) in panel.items()}
    cases = report["cases"] = {}
    # No provider or feed configuration is available for this restore.
    known = snapshots["known"]
    with intake.compiled_host(work, environment=tokens) as (host, build):
        if build.returncode:
            cases["known"] = dict(kind="build", detail=(build.stdout + build.stderr)[-1500:])
            raise RuntimeError(cases["known"])
        with intake.carried_database(host, out / "known.dump", known["sha256"]) as db:
            try:
                cases["known"] = oracle.known_dates(host, db, tokens, known["opening"]["actors"], store)
            except i7.prior.WrongObservation as error:
                cases["known"] = error.result
                raise
    print("known", cases["known"], flush=True)
    for name in ("omitted", "matching", *panel):
        if name in panel:
            case, defect = panel[name]
            candidate = intake.activity.variant(work, out, name, edits)
        else:
            case = name
            candidate = work
        try:
            result = run(candidate, out, snapshots[case], store, tokens, case, extended=name == "omitted")
        except Exception as error:
            cases[name] = dict(kind="setup", error=type(error).__name__)
            raise
        print(name, result, flush=True)
        cases[name] = result
        if name in panel:
            if result["kind"] != "behavioral" or result.get("assertion") != defect[-1]:
                raise RuntimeError(f"Control {name} missed {defect[-1]}")
        elif result["kind"] != "passed":
            raise RuntimeError(f"Failed {case}")


def evidence(parent, arm, snapshots, work):
    """Tie results to the qualified parent, exact application sources, fixture, grader and packet."""
    inputs = ["task.md", "proposals.py", "contrast.py", "audit_release.py", "release_checks.py",
              "qualify_release.py", "fixture.patch", f"{arm}.patch"]
    return dict(kind="incomplete", arm=arm, parent=sha(parent / "results.json"),
                sdk=read_json(parent / "results.json")["sdk"], application=files(work / PROJECT),
                inputs={name: sha(HERE / name) for name in inputs},
                snapshots={name: data["sha256"] for name, data in snapshots.items()})


def main():
    """Take a passing I7 directory and A2 checkpoint. Never overwrite a prior run's evidence."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("i7", type=Path)
    parser.add_argument("a2", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True)
    parent = args.i7.resolve()
    tokens = {key: secrets.token_hex(20) for key in ("ACTIVITY_A", "ACTIVITY_B", "ACTIVITY_Bot", "partner_a", "partner_b")}
    report = dict(kind="incomplete")
    try:
        arm, pin, snapshots = prepare(parent, out, tokens)
        work = stage(parent, out, arm)
        report = evidence(parent, arm, snapshots, work)
        qualify(out, pin["store"], snapshots, tokens, report)
        report["retained"] = retained(parent, args.a2.resolve(), out, snapshots, pin, tokens, arm)
        report["kind"] = "passed"
    except i7.prior.WrongObservation as error:
        report["failure"] = error.result
        raise
    except Exception as error:
        # A build failure or missed barrier never earns a control detection.
        report["error"] = type(error).__name__
        raise
    finally:
        dump(out / "results.json", report)


if __name__ == "__main__":
    main()
