"""Grade fixed-revision previews, apply them on separate restores and retain the full ingestion chain."""

import argparse
from pathlib import Path

from prepare_preview import HERE, roster, PROJECT, SDK, i7, intake, parent, retained, seed, stage, verify
from cohesive_evals.evidence import dump, sha
from cohesive_evals.harness.sandbox import files
import preview_checks as oracle


def run(work, out, records, store, tokens):
    """Reuse a binary across three independent databases. Never classify setup faults as behavioral kills."""
    ids = records["ids"]
    # One real startup poll witnesses the inherited cursor. No scheduled poll is due during preview.
    env = tokens | i7.formats.SECOND | roster(ids) | {"CartonFeed__IntervalMs": "600000"}
    with intake.compiled_host(work, environment=env) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1500:])
        with i7.external_service(host, HERE / "idle.py", 8586, modules=(i7.formats.HERE / "cartons.py",)) as source:
            opening = records["snapshots"]["linked"]["opening"]
            try:
                grades = []
                for index in range(3):
                    with intake.carried_database(host, out / "approved.dump", records["archives"]["approved"]) as db:
                        case = oracle.Preview(host, db, source, tokens, store, opening)
                        if index == 0:
                            predictions = case.live(ids)
                        else:
                            rows = predictions[index - 1]
                            case.approve(ids, rows, index == 2, index)
                            grades.append(dict(revisions=[row["revision"] for row in rows],
                                               values=[n for n, r in zip(oracle.NORTH, rows) if r["valueChanged"]],
                                               sources=[n for n, r in zip(oracle.NORTH, rows) if r["sourceChanged"]]))
                return dict(kind="passed", approvals=grades, replayed=True, cutoff=oracle.NOW,
                            updated=oracle.LATER, provider=i7.checks.trace(source))
            except i7.prior.WrongObservation as error:
                return error.result


def controls(store):
    """Exercise time, history, write detection and external traffic with one fault per copy."""
    window = ("TimeSpan.FromMinutes(30)", "TimeSpan.FromHours(24)") if store == "postgres" else (
        "? 1800 : 86400", "? 86400 : 86400")
    anchor = "return await preview(ids, revisions, DateTimeOffset"
    write = f'await using var edit = app.Services.GetRequiredService<Npgsql.NpgsqlDataSource>().CreateCommand("UPDATE {i7.oracle.INTAKE[store]} SET date_policy=date_policy");'
    send = 'using var client = new HttpClient(); await client.PostAsJsonAsync("http://127.0.0.1:8586/changes", new { after = "thirteenth" }, ct);'
    proposed = "DeliveryPolicy.Proposed.Rule" if store == "postgres" else "DeliveryPolicy.Proposed"
    existing = "DeliveryPolicy.Preferred.Rule" if store == "postgres" else "DeliveryPolicy.PartnerFirst"
    return {
        "wrong-target": ("Rollout.cs", proposed, existing, "commit/first"),
        "window": ("Explanation.cs", *window, "initial/live"),
        "latest": ("Preview.cs", "ids[i], revisions[i],", "ids[i], null,", "pinned/live"),
        "rewrite": ("PreviewRoute.cs", anchor, write + " await edit.ExecuteNonQueryAsync(ct); " + anchor, "initial/no-write"),
        "refetch": ("PreviewRoute.cs", anchor, send + " " + anchor, "initial/no-calls"),
    }


def qualify(out, records, store, tokens, cases):
    """Rebuild each variant from a clean tree and restore the same approved I7.5 order history."""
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
    inputs = ("task.md", "prepare_preview.py", "qualify_preview.py", "preview_checks.py",
              "idle.py", "fixture.patch", "PreviewRoute.cs", f"{arm}/Preview.cs", f"{arm}/binding.patch")
    return dict(kind="incomplete", arm=arm, parent=sha(root / "results.json"),
                sdk=SDK if arm == "cohesive" else None, application=files(out / "reference" / PROJECT),
                inputs={name: sha(HERE / name) for name in inputs}, archives=records["archives"],
                snapshots={key: item["sha256"] for key, item in records["snapshots"].items()}, cases={})


def main():
    """Run I7.6 and the full retained chain. Preserve incomplete evidence on any failure."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("rollout", "freshness", "history", "precedence", "release", "a2", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--sdk", type=Path)
    args = parser.parse_args()
    root = args.rollout.resolve()
    base = args.precedence.resolve()
    report, earlier = verify(root, args.freshness.resolve(), args.history.resolve(), base)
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
                                      report, earlier, store, tokens)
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
