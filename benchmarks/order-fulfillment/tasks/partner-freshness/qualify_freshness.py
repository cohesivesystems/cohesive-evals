"""Exercise expiry and inherited schedules on verified I7.3 histories and independent restores."""

import argparse
from pathlib import Path

from prepare_freshness import HERE, PROJECT, SDK, i7, intake, parent, retained, seed, stage, verify
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.harness.sandbox import files
import freshness_checks as oracle


def run(work, out, records, store, tokens):
    """Classify explicit behavioral mismatches only. Setup, migrations and transport errors propagate."""
    with intake.compiled_host(work, environment=tokens | i7.formats.SECOND) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1500:])
        with intake.carried_database(host, out / "committed.dump", records["archives"]["committed"]) as db, \
                i7.external_service(host, HERE / "delayed.py", 8586,
                                    modules=(i7.formats.HERE / "cartons.py",)) as source:
            opening = records["snapshots"]["linked"]["opening"]
            try:
                return oracle.Freshness(host, db, source, tokens, store, opening).exercise()
            except i7.prior.WrongObservation as error:
                return error.result


def controls(store):
    """Use equivalent single edits and demand their specific first behavioral failures."""
    reader = "Explanation.cs"
    if store == "postgres":
        ordinary = ("PlanOrder.cs", "new ChangeService(id, input.ServiceClass)", 'new ChangeService(id, "expedited")')
        inclusive = ("TimeSpan.FromHours(24)", "TimeSpan.FromSeconds(86401)")
        omission = ("p.IssuedAt : s.IssuedAt", "p.IssuedAt : 0L")
        latest = ("DateTimeOffset.FromUnixTimeSeconds(time)", "clock.GetUtcNow()")
    else:
        ordinary = ("PartnerOrders.cs", "update.Parameters.AddWithValue(input.ServiceClass)",
                    'update.Parameters.AddWithValue("expedited")')
        inclusive = ("now - issued >= 86400", "now - issued > 86400")
        omission = ("$4 IS NULL THEN issued_at", "$4 IS NULL THEN 0")
        latest = ("asOf ?? clock.GetUtcNow()", "clock.GetUtcNow()")
    return {
        "ordinary": (*ordinary, "ordinary"),
        "inclusive": (reader, *inclusive, "boundary"),
        "omit": ("PlanOrder.cs", *omission, "before"),
        "changed-retry": ("Planning.cs", "WithdrawNote, IssuedAt })", "WithdrawNote })", "same/time"),
        "current-clock": (reader, *latest, "as-of/1800086399"),
    }


def qualify(out, records, store, tokens, cases):
    """Rebuild each variant from a clean tree and restore the same post-I7.3 order history."""
    work = out / "reference"
    panel = controls(store)
    for name in ("reference", *panel):
        source = work if name == "reference" else intake.activity.variant(work, out, name, panel)
        result = run(source, out, records, store, tokens)
        cases[name] = result
        print(name, result["kind"], result.get("assertion", ""), flush=True)
        parent.validate(name, result, panel[name][-1] if name in panel else None)


def evidence(root, out, records, arm):
    """Tie the results to the verified packages, parents, exact implementation and independent inputs."""
    inputs = ("task.md", "prepare_freshness.py", "qualify_freshness.py", "freshness_checks.py",
              "delayed.py", "fixture.patch", "FixtureClock.cs", f"{arm}/binding.patch")
    return dict(kind="incomplete", arm=arm, parent=sha(root / "results.json"),
                sdk=SDK if arm == "cohesive" else None, application=files(out / "reference" / PROJECT),
                inputs={name: sha(HERE / name) for name in inputs}, archives=records["archives"],
                snapshots={key: item["sha256"] for key, item in records["snapshots"].items()}, cases={})


def main():
    """Run I7.4 and the full retained chain. Preserve incomplete evidence on any failure."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("history", "precedence", "release", "a2", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--sdk", type=Path)
    args = parser.parse_args()
    root = args.history.resolve()
    base = args.precedence.resolve()
    report, pin = verify(root, base)
    arm = report["arm"]
    if bool(args.sdk) != (arm == "cohesive"):
        parser.error("Supply --sdk only for the Cohesive application.")
    store = "postgres" if arm == "cohesive" else arm
    tokens = parent.credentials()
    out = args.output.resolve()
    out.mkdir(parents=True)
    result = dict(kind="incomplete")
    try:
        records = seed(root, base, out, report, store, tokens)
        stage(root, out, arm, args.sdk)
        result = evidence(root, out, records, arm)
        qualify(out, records, store, tokens, result["cases"])
        result["retained"] = retained(root, args.release.resolve(), args.a2.resolve(), out, records,
                                      report, pin, store, tokens)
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
