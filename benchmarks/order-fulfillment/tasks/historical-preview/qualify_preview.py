"""Qualify historical previews against live H4 forks and the independent shipping ledger."""

import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import secrets
import shutil
import sys

HERE = Path(__file__).resolve().parent
H4 = HERE.parent / "hold-reasons"
sys.path.insert(0, str(H4))
import qualify_holds as h4
from qualify_holds import h1, compiled_host, carried_database, WrongObservation, require, sql, scalar
from grade_release import command, serve
from sdk_release import upgrade
from activity_checks import request
from preview_checks import PATHS, advance, check_plans, fork


def validate(prior):
    """Check the prior application's seals before executing any live counterfactual."""
    evidence = json.loads((prior / "results.json").read_text())
    arm = {"postgres": "cohesive", "conventional": "conventional"}[evidence["store"]]
    pin = json.loads((H4 / f"{arm}-results.json").read_text())
    # Native dumps include timestamps. Their hashes belong to the individual run.
    for key in pin.keys() - {"checkpoint", "parent"}:
        if evidence[key] != pin[key]:
            raise ValueError("Unexpected H4 " + key)
    for path, digest in pin["inputs"].items():
        if h1.sha(H4 / path) != digest:
            raise ValueError("H4 input drift: " + path)
    if h1.files(prior / "reference" / h1.history.PROJECT) != pin["application"]:
        raise ValueError("H4 application changed")
    if h1.sha(prior / "mixed.dump") != evidence["checkpoint"]:
        raise ValueError("H4 checkpoint changed")
    return arm, evidence


@contextmanager
def built(work, env, report):
    """Keep compiler failures separate from assertion failures, including in controls."""
    with compiled_host(work, environment=env) as (host, build):
        if build.returncode:
            report["kind"] = "build"
            raise RuntimeError((build.stdout + build.stderr)[-1600:])
        yield host


def forks(prior, parent, env, tokens, report):
    """Run actual H4 endpoints on fresh restores. No H5 code participates."""
    results = {}
    with built(prior / "reference", env, report) as host:
        for revision in PATHS:
            if revision < 5:
                continue
            with carried_database(host, prior / "mixed.dump", parent["checkpoint"]) as db:
                if parent["store"] == "conventional":
                    sql(db, (H4 / "conventional/migrate.sql").read_text())
                results[revision] = fork(host, tokens, revision)
                print("Verified H4 fork", revision, flush=True)
    return results


MANIFEST = "9f6f19eb1f0a7ed0d7a14ece77f2dcecf400925648b38392064ff3e129f3ae4b"


def stage(prior, work, arm, sdk):
    """Overlay the application first. Exclude the grader's HTTP listener from its source seal."""
    shutil.copytree(prior / "reference", work)
    project = work / h1.history.PROJECT
    h1.history.overlay(work, HERE / arm / "preview.patch")
    shutil.copy(HERE / arm / "OrderPreview.cs", project)
    shutil.copy(HERE / "PreviewContracts.cs", project)
    if arm == "cohesive":
        if sdk is None:
            raise ValueError("The Cohesive reference requires the H5 SDK release")
        upgrade(work, sdk, "8fe6feb3", MANIFEST)
    return h1.files(project)


def closed_fixture(host, prior, parent, snapshot, tokens):
    """Advance a fresh H4 restore to cancellation so a current-row shortcut gives the wrong answer."""
    with carried_database(host, prior / "mixed.dump", parent["checkpoint"], snapshot) as db:
        if parent["store"] == "conventional":
            sql(db, (H4 / "conventional/migrate.sql").read_text())
        with serve(host):
            advance(host, tokens[0], 13)
            require("live/cancelled", request(host, tokens[1], "/orders/sample/shipping"),
                    (200, dict(id="sample", status="Cancelled", held=False, remaining=0, released=0)))


def probe(host, db, tokens, observed):
    """Detect attempted writes even on rollback and HTTP sends even to a disconnected host."""
    with serve(host):
        sql(db, (HERE / "fixture/writes.sql").read_text())
        before = h1.postgres_versions(db)
        traces = check_plans(host, tokens, observed)
        require("preview/no-writes", scalar(db, "SELECT is_called FROM preview_writes"), "f")
        require("preview/unchanged", h1.postgres_versions(db) == before, True)
    require("preview/no-http", command(host, "test", "!", "-e", "/tmp/preview-http", check=False).returncode, 0)
    return traces


def control(work, name, arm):
    """Compile one defect at a unique source anchor, preserving all production routes."""
    project = work / h1.history.PROJECT
    path = project / "OrderPreview.cs"
    source = path.read_text()
    if name == "reset" and arm == "cohesive":
        anchor = "var trace = await simulation.RunAsync(partition, id, revision, plan, ct);"
        replacement = """var trace = new List<HistoricalStep<Order>>();
        foreach (var step in plan)
        {
            var single = await simulation.RunAsync(partition, id, revision, [step], ct);
            if (single is null) return Results.NotFound();
            trace.Add(single.Single());
        }"""
    elif name == "reset":
        anchor = "foreach (var step in plan)\n        {"
        replacement = "var original = order;\n        " + anchor + "\n            order = original;"
    else:
        anchor = "return Results.Ok(decisions);"
        if name == "send":
            injected = """using var client = new HttpClient();
        using var reply = await client.GetAsync("http://127.0.0.1:5088/orders/sample/shipping", ct);"""
        else:
            injected = """await using var db = Npgsql.NpgsqlDataSource.Create(Environment.GetEnvironmentVariable("ConnectionStrings__Orders")!);
        await using var connection = await db.OpenConnectionAsync(ct);
        await using var tx = await connection.BeginTransactionAsync(ct);
        await using var canary = new Npgsql.NpgsqlCommand("INSERT INTO preview_canary VALUES (1)", connection, tx);
        await canary.ExecuteNonQueryAsync(ct);
        await tx.RollbackAsync(ct);"""
        replacement = injected + "\n        " + anchor
    if source.count(anchor) != 1:
        raise ValueError("Control anchor changed: " + name)
    path.write_text(source.replace(anchor, replacement))


def qualify(args, out, report):
    """Validate the parent, qualify the real binary, then require each control's exact failure."""
    prior = args.prior.resolve()
    arm, parent = validate(prior)
    work = out / "reference"
    tokens = [secrets.token_hex(20) for _ in range(3)]
    env = dict(zip(("ACTIVITY_A", "ACTIVITY_B", "ACTIVITY_Bot"), tokens))
    env["CertifiedShipmentDay"] = h4.EARLIER_DAY
    report.update(arm=arm, sdk=MANIFEST if arm == "cohesive" else None,
                  parentSdk=parent["sdk"], parent=h1.sha(prior / "results.json"),
                  application=stage(prior, work, arm, args.sdk), controls={})
    report["inputs"] = {name: digest for name, digest in h1.files(HERE).items()
                        if name.endswith((".py", ".cs", ".patch", ".sql", "task.md"))}
    snapshot = out / "closed.dump"
    with built(work, env, report) as host:
        closed_fixture(host, prior, parent, snapshot, tokens)
        report["snapshot"] = h1.sha(snapshot)
        retained = dict(store=parent["store"], checkpoint=parent["checkpoint"])
        h4.grade(host, prior / "mixed.dump", retained, tokens)
        for key in ("stages", "positions", "reasons", "daily", "repairs"):
            require("retained/" + key, retained[key], parent[key])
        report["retained"] = retained["stages"]
        print("H4 retained", flush=True)
    observed = forks(prior, parent, env, tokens, report)
    report["forkSteps"] = {rev: len(steps) for rev, steps in observed.items()}
    instrumented = out / "observed"
    shutil.copytree(work, instrumented)
    shutil.copy(HERE / "fixture/HttpWitness.cs", instrumented / h1.history.PROJECT)
    for source in (work, instrumented):
        with built(source, env, report) as host, carried_database(host, snapshot, report["snapshot"]) as db:
            report["previews"] = probe(host, db, tokens, observed)
            print("Preview passed", source.name, flush=True)
    report["isolation"] = ["unchanged", "no-writes", "no-http"]
    for name, label in (("reset", "preview/5"), ("send", "preview/no-http"), ("write", "preview/no-writes")):
        broken = out / name
        shutil.copytree(instrumented, broken)
        control(broken, name, arm)
        with built(broken, env, report) as host, carried_database(host, snapshot, report["snapshot"]) as db:
            try:
                probe(host, db, tokens, observed)
            except WrongObservation as error:
                if error.assertion != label:
                    raise
                if name == "reset":
                    code, decisions = error.result["observed"]
                    if code != 200 or decisions[3]["accepted"] is not False:
                        raise
                elif error.result["observed"] != {"send": 1, "write": "t"}[name]:
                    raise
                report["controls"][name] = error.result
                print("Detected", label, flush=True)
            else:
                raise RuntimeError("Undetected control: " + name)
    report["kind"] = "passed"


def main():
    """Grade one sealed H4 application and keep partial evidence for failed runs."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prior", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sdk", type=Path, help="Verified H5 SDK release for Cohesive")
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
    print(report["arm"], report["kind"])


if __name__ == "__main__":
    main()
