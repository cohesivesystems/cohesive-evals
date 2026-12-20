"""Grade warehouse rollout and retained behavior on independent restores of real I7.4 orders."""

import argparse
from pathlib import Path

from prepare_rollout import HERE, roster, PROJECT, SDK, i7, intake, parent, retained, seed, stage, verify
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.harness.sandbox import files
import rollout_checks as oracle


def run(work, out, records, store, tokens):
    """Classify explicit behavioral mismatches only. Setup, migrations and transport errors propagate."""
    with intake.compiled_host(work, environment=tokens | i7.formats.SECOND | roster(records["ids"])) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1500:])
        with intake.carried_database(host, out / "rollout.dump", records["archives"]["rollout"]) as db, \
                i7.external_service(host, HERE / "amendment.py", 8586,
                                    modules=(i7.formats.HERE / "cartons.py",)) as source:
            opening = records["snapshots"]["linked"]["opening"]
            try:
                return oracle.Rollout(host, db, source, tokens, store, opening).exercise(records["ids"])
            except i7.prior.WrongObservation as error:
                return error.result


def controls(store):
    """Plant the same three independent faults in both implementations."""
    if store == "postgres":
        priority = ('"date/v3", "operator", "partner", "planning"', '"date/v3", "operator", "planning", "partner"')
        history = ("Dates.Explain(cut, instant)", "at.HasValue ? Dated.Explain(cut, instant) : Dates.Explain(cut, instant)")
    else:
        priority = ("PartnerFirst, manual, origin, planning", "PartnerFirst, manual, planning, origin")
        history = ("evaluatedAt, row.GetString(13)", 'evaluatedAt, at.HasValue ? "" : row.GetString(13)')
    return {
        "priority": ("Explanation.cs", *priority, "partial/first"),
        "all-warehouses": ("WarehouseRoster.cs", 'x.Warehouse == "north"', 'x.Warehouse != ""', "final/other"),
        "historical": ("Explanation.cs", *history, "history/first/3"),
    }


def qualify(out, records, store, tokens, cases):
    """Rebuild each variant from a clean tree and restore the same post-I7.4 order history."""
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
    inputs = ("task.md", "prepare_rollout.py", "qualify_rollout.py", "rollout_checks.py",
              "amendment.py", "fixture.patch", "WarehouseRoster.cs", f"{arm}/Rollout.cs", f"{arm}/binding.patch")
    return dict(kind="incomplete", arm=arm, parent=sha(root / "results.json"),
                sdk=SDK if arm == "cohesive" else None, application=files(out / "reference" / PROJECT),
                inputs={name: sha(HERE / name) for name in inputs}, archives=records["archives"],
                snapshots={key: item["sha256"] for key, item in records["snapshots"].items()}, cases={})


def main():
    """Run I7.5 and the full retained chain. Preserve incomplete evidence on any failure."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("freshness", "history", "precedence", "release", "a2", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--sdk", type=Path)
    args = parser.parse_args()
    root = args.freshness.resolve()
    base = args.precedence.resolve()
    report, earlier, pin = verify(root, args.history.resolve(), base)
    arm = report["arm"]
    if bool(args.sdk) != (arm == "cohesive"):
        parser.error("Supply --sdk only for the Cohesive application.")
    store = "postgres" if arm == "cohesive" else arm
    tokens = parent.credentials()
    out = args.output.resolve()
    out.mkdir(parents=True)
    result = dict(kind="incomplete")
    try:
        records = seed(root, out, report, store, tokens)
        stage(root, out, arm, args.sdk)
        result = evidence(root, out, records, arm)
        qualify(out, records, store, tokens, result["cases"])
        result["retained"] = retained(root, args.release.resolve(), args.a2.resolve(), out, records,
                                      report, earlier, pin, store, tokens)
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
