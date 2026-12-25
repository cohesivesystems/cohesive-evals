"""Qualify both I7.3 implementations and their control panels with the same independent ledger."""

import argparse
from pathlib import Path

from prepare_history import HERE, PROJECT, SDK, i7, intake, parent, prepare, retained, stage, verify
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.harness.sandbox import files
import history_checks as oracle


def run(work, root, report, store, tokens, opening, faults):
    """Only explicit mismatches count as behavioral. Propagate infrastructure and readiness failures."""
    with intake.compiled_host(work, environment=tokens | i7.formats.SECOND) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1500:])
        with intake.carried_database(host, root / "offline.dump", report["offlineSnapshot"]) as db, \
                i7.external_service(host, HERE / "confirmations.py", 8586,
                                    modules=(i7.formats.HERE / "cartons.py",)) as source:
            try:
                return oracle.History(host, db, source, tokens, store, opening).exercise_history(faults)
            except i7.prior.WrongObservation as error:
                return error.result


def controls(store):
    """Plant equivalent single defects and require the designated assertion in each reference."""
    api = "Explanation.cs"
    role = '!user.HasClaim("origin", "console")'
    guess = "AND nullif(plan_patch,'')::jsonb->>'DeliveryNote'=plan_note"
    if store == "postgres":
        schema = "FulfillmentBackend.cs"
        latest = ("id, at, cancellationToken", "id, null, cancellationToken")
        attribution = ("PartnerOrders.cs", 'input.DeliveryNote != "" ? input.Revision : r.PartnerNoteRevision',
                       'input.DeliveryNote != r.DeliveryNote && input.DeliveryNote != "" ? input.Revision : r.PartnerNoteRevision')
        leak = ("new { cut.Revision,", 'new { privateKey = "internal", cut.Revision,')
        omit = ('p.Date != "" ? p.Revision : s.PlanDateRevision', 'p.Revision')
    else:
        schema = "PartnerOrders.cs"
        latest = ("(object?)at ?? DBNull.Value", "DBNull.Value")
        attribution = ("Rescheduling.cs", "CASE WHEN $6<>'' THEN", "CASE WHEN $6<>'' AND $6<>delivery_note THEN")
        leak = ("revision = row.GetInt32(0),", 'privateKey = "internal", revision = row.GetInt32(0),')
        omit = ("WHEN $4 IS NULL THEN plan_date_revision", "WHEN $4 IS NULL THEN $2")
    return {
        "unrestricted": (api, role, role + ' && !user.HasClaim("origin", "integration")', "access/ACTIVITY_Bot"),
        "disclose": (api, *leak, "opening"),
        "invent": (schema, guess, "", "other/unknown"),
        "latest": (api, *latest, "history/opening"),
        "same-value": (*attribution, "confirm"),
        "stamp-both": ("PlanOrder.cs", *omit, "independent-revisions"),
    }


def qualify(root, out, report, store, tokens, opening, cases):
    """Always build clean variants. A control earns credit only for its own named behavioral failure."""
    work = out / "reference"
    panel = controls(store)
    for name in ("reference", *panel):
        candidate = work if name == "reference" else intake.activity.variant(work, out, name, panel)
        try:
            result = run(candidate, root, report, store, tokens, opening, name == "reference")
        except Exception as error:
            cases[name] = dict(kind="setup", error=type(error).__name__)
            raise
        cases[name] = result
        print(name, result["kind"], result.get("assertion", ""), flush=True)
        parent.validate(name, result, panel[name][-1] if name in panel else None)


def evidence(root, out, report, snapshots):
    """Bind all grades to exact sources and the parent, including its raced, pre-withdrawal archive."""
    arm = report["arm"]
    inputs = ["task.md", "confirmations.py", "prepare_history.py", "history_checks.py",
              "qualify_history.py", "fixture.patch", f"{arm}/binding.patch", f"{arm}/Explanation.cs"]
    return dict(kind="incomplete", arm=arm, parent=sha(root / "results.json"),
                sdk=SDK if arm == "cohesive" else None, application=files(out / "reference" / PROJECT),
                inputs={name: sha(HERE / name) for name in inputs}, opening=report["offlineSnapshot"],
                snapshots={key: item["sha256"] for key, item in snapshots.items()}, cases={})


def main():
    """Use one I7.2 output and its I7.1 and A2 parents. Retain partial evidence on any failure."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("precedence", type=Path)
    parser.add_argument("release", type=Path)
    parser.add_argument("a2", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sdk", type=Path)
    args = parser.parse_args()
    root = args.precedence.resolve()
    report = verify(root)
    arm = report["arm"]
    if bool(args.sdk) != (arm == "cohesive"):
        parser.error("Supply --sdk only for the Cohesive application.")
    store = "postgres" if arm == "cohesive" else arm
    out = args.output.resolve()
    out.mkdir(parents=True)
    tokens = parent.credentials()
    result = dict(kind="incomplete")
    try:
        snapshots = prepare(root, out, report, store, tokens)
        stage(root, out, arm, args.sdk)
        result = evidence(root, out, report, snapshots)
        qualify(root, out, report, store, tokens, snapshots["linked"]["opening"], result["cases"])
        result["retained"] = retained(root, args.release.resolve(), args.a2.resolve(), out, snapshots,
                                      report, store, tokens)
        result["kind"] = "passed"
    except i7.prior.WrongObservation as error:
        result["failure"] = error.result
        raise
    except Exception as error:
        result["error"] = type(error).__name__
        raise
    finally:
        dump(out / "results.json", result)


if __name__ == "__main__":
    main()
