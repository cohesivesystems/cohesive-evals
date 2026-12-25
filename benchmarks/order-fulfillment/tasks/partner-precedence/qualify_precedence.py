"""Qualify source precedence on the application's own I7.1 databases."""

import argparse
from pathlib import Path
import secrets
import shutil

from prepare import HERE, PROJECT, i7, intake, prior, prepare, verify
import precedence_checks as oracle
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.harness.sandbox import files
from grade_release import serve


def credentials():
    """Give each principal a distinct, ephemeral credential for this run."""
    return {key: secrets.token_hex(20) for key in
            ("ACTIVITY_A", "ACTIVITY_B", "ACTIVITY_Bot", "partner_a", "partner_b", "planner")}


def stage(parent, out, arm):
    """Apply the common fixture, condition-specific persistence changes and shared field rules."""
    work = out / "reference"
    shutil.copytree(parent / "reference", work)
    for patch in (HERE / "fixture.patch", HERE / arm / "binding.patch"):
        intake.history.overlay(work, patch)
    for src in (HERE / "Planning.cs", HERE / arm / "PlanOrder.cs"):
        shutil.copyfile(src, work / PROJECT / src.name)
    return work


def run(work, out, opening, store, tokens, planning_first, faults, final_dump=None):
    """Run one isolated schedule. Only a named assertion can qualify a control."""
    with intake.compiled_host(work, environment=tokens | i7.formats.SECOND) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-2000:])
        with intake.carried_database(host, out / "linked.dump", opening["sha256"], final_dump=final_dump) as db, \
                i7.external_service(host, HERE / "changes.py", 8586, modules=(i7.formats.HERE / "cartons.py",)) as source:
            try:
                return oracle.Schedule(host, db, source, tokens, store, opening["opening"]).exercise(planning_first, faults)
            except i7.prior.WrongObservation as error:
                return error.result


def retained(parent, a2, out, snapshots, pin, tokens, store):
    """Regrade I7.1 and every retained positive schedule, comparing exact results to the parent."""
    work = out / "reference"
    grades = {}
    with intake.compiled_host(work, environment=tokens) as (host, build):
        if build.returncode:
            raise RuntimeError("Retained build failed " + build.stdout[-1200:])
        # Reuse the pre-I7.1 archive to exercise the original cold migration, with both feeds disabled.
        with intake.carried_database(host, parent / "known.dump", pin["snapshots"]["known"]) as db:
            actors = snapshots["idle"]["opening"]["actors"]
            grades["known"] = prior.oracle.known_dates(host, db, tokens, actors, store)
    for name in ("matching", "omitted"):
        grades[name] = prior.run(work, out, snapshots[name], store, tokens, name, extended=name == "omitted")
    for name, grade in grades.items():
        if grade != pin["cases"][name]:
            raise RuntimeError(f"I7.1 {name} regression: {grade}")
    print("I7.1", grades, flush=True)
    arm = pin["arm"]
    earlier = read_json(i7.HERE / f"{arm}-results.json")
    grades["previous"] = prior.retained(parent, a2, out, snapshots, earlier, tokens, arm)
    if grades["previous"] != pin["retained"]:
        raise RuntimeError("Retained I7 or earlier grades changed")
    return grades


def controls(store):
    """Select single-edit controls with the same expected observations in both implementations."""
    if store == "postgres":
        link = "s.Partner == p.Partner && "
        omit = ('p.Date != "" ? p.Date : s.PlanDate', "p.Date")
        hidden = ('PartnerOrders.cs', 'input.RequestedShipDate != "" ? input.RequestedShipDate : r.PartnerDate)',
                  'r.PlanDate == "" && input.RequestedShipDate != "" ? input.RequestedShipDate : r.PartnerDate)')
    else:
        link = "row.GetString(0) != input.Partner || "
        omit = ("coalesce($4,plan_date)", "coalesce($4,'')")
        hidden = ("Rescheduling.cs", "partner_date=CASE WHEN $5<>''",
                  "partner_date=CASE WHEN plan_date='' AND $5<>''")
    return {
        "ambiguous": ("PlanOrder.cs", link, "", "link/other"),
        "manual": ("Planning.cs", 'owner != "" || ', "", "manual-wins"),
        "note": ("Planning.cs", 'partnerNote != "" ? partnerNote : planNote',
                 'planNote != "" ? planNote : partnerNote', "partner-note"),
        "omit": ("PlanOrder.cs", *omit, "omitted-date"),
        "hidden": (*hidden, "reprotect/partner"),
    }


def validate(name, result, expected=None):
    """Require a clean pass or the exact intentional failure. A timeout cannot kill a mutant."""
    if expected is None:
        matched = result["kind"] == "passed"
    else:
        matched = result["kind"] == "behavioral" and result.get("assertion") == expected
    if not matched:
        raise RuntimeError(f"{name} expected {expected or 'pass'}, observed {result}")


def qualify(work, out, linked, store, tokens, cases):
    """Compare both arrival orders, restore without feeds and then run each defect on a clean restore."""
    edits = controls(store)
    path = out / "offline.dump"
    for name in ("planning-first", "partner-first", *edits):
        first = name == "planning-first"
        candidate = intake.activity.variant(work, out, name, edits) if name in edits else work
        try:
            result = run(candidate, out, linked, store, tokens, name != "partner-first",
                         first, final_dump=path if first else None)
        except Exception as error:
            cases[name] = dict(kind="setup", error=type(error).__name__)
            raise
        cases[name] = result
        print(name, result, flush=True)
        validate(name, result, edits[name][-1] if name in edits else None)
    cases["offline"] = offline(work, path, store, tokens, linked["opening"])
    validate("offline", cases["offline"])


def offline(work, path, store, tokens, opening):
    """Carry the completed live schedule to a fresh host without either partner service."""
    with intake.compiled_host(work, environment=tokens) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1500:])
        with intake.carried_database(host, path, sha(path)) as db:
            return oracle.Schedule(host, db, None, tokens, store, opening).disconnected()


def evidence(parent, arm, snapshots, work):
    """Record the qualified sources and fixture inputs separately from local dump identities."""
    inputs = ["task.md", "prepare.py", "opening.py", "changes.py", "precedence_checks.py",
              "qualify_precedence.py", "fixture.patch", "Planning.cs", f"{arm}/binding.patch", f"{arm}/PlanOrder.cs"]
    return dict(kind="incomplete", arm=arm, parent=sha(parent / "results.json"),
                sdk=read_json(parent / "results.json")["sdk"], application=files(work / PROJECT),
                inputs={name: sha(HERE / name) for name in inputs},
                snapshots={name: data["sha256"] for name, data in snapshots.items()})


def main():
    """Rebuild from verified I7.1 and attribution outputs, preserving incomplete evidence on failure."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    parser.add_argument("a2", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True)
    parent = args.release.resolve()
    report = dict(kind="incomplete")
    try:
        pin = verify(parent)
        arm = pin["arm"]
        store = "postgres" if arm == "cohesive" else arm
        tokens = credentials()
        snapshots = prepare(parent, pin, out, store, tokens)
        work = stage(parent, out, arm)
        report = evidence(parent, arm, snapshots, work)
        report["cases"] = {}
        qualify(work, out, snapshots["linked"], store, tokens, report["cases"])
        report["offlineSnapshot"] = sha(out / "offline.dump")
        report["retained"] = retained(parent, args.a2.resolve(), out, snapshots, pin, tokens, store)
        report["kind"] = "passed"
    except i7.prior.WrongObservation as error:
        report["failure"] = error.result
        raise
    except Exception as error:
        report["error"] = type(error).__name__
        raise
    finally:
        dump(out / "results.json", report)


if __name__ == "__main__":
    main()
