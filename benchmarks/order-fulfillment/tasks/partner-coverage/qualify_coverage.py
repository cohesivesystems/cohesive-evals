"""Restore the I7 handoff, drive independent dispatch and polling schedules, and grade I8 reports."""

import argparse
import json
from pathlib import Path
import secrets
import shutil
import sys

import coverage_oracle as oracle

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "partner-overrides"))
import qualify_overrides as i7
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.harness.sandbox import files
from grade_release import serve
from intake_checks import request, require

intake = i7.intake
PROJECT = i7.updates.PROJECT
SDK = "037be60da7e739a3fa24b69929b7c3d1a8953696e910f73d91fb56657039d74a"
NOW = 1_800_000_900
GET = "partner-a"
POST = "partner-b"


def manifest():
    """Build the dispatch-only partner documents. No issue disposition or oracle data is supplied."""
    def page(token, minute, *rows):
        """Preserve page order and actual repeat deliveries including the repair timestamp."""
        return dict(after=token, changes=[
            dict(externalId=f"ext-{key}", revision=version, publishedAt=1_800_000_000 + minute * 60)
            for key, version in rows
        ])

    return {
        GET: [page("live+/=2", 0, (17, 1)), page("live&1", 2, (17, 2))],
        POST: [
            page("ct+/&=漢", 0, (17, 2)),
            page("mixed/+", 1, (18, 1), (17, 3), (19, 1), (20, 1)),
            page("bad?=", 3, (18, 2), (17, 3)),
            page("fixed&", 4, (17, 3)),
            page("end!4", 5, (17, 3), (17, 3)),
            page("date+4", 6, (17, 4)),
            page("date/5", 7, (17, 5)),
            page("fix/original", 8, (18, 2)),
            page("fix earlier", 9, (19, 1)),
            page("repeat&bad", 10, (19, 1)),
        ],
    }


def prepare(parent, out, tokens):
    """Verify the I7 sources and record a new application-owned opening before installing I8."""
    pin = read_json(parent / "results.json")
    arm = {"conventional": "conventional", "postgres": "cohesive"}[pin["store"]]
    expected = read_json(i7.HERE / f"{arm}-results.json")
    for field in expected.keys() - {"opening", "parent"}:
        if pin[field] != expected[field]:
            raise ValueError("Unexpected I7 " + field)
    work = parent / "reference"
    if files(work / PROJECT) != expected["application"]:
        raise ValueError("I7 source seal mismatch")
    snapshot = out / "idle.dump"
    with intake.compiled_host(work, environment=tokens | i7.ENV) as (host, build):
        if build.returncode:
            raise RuntimeError("Parent build failed " + (build.stdout + build.stderr)[-1200:])
        with intake.carried_database(host, parent / "i6.dump", pin["opening"], final_dump=snapshot) as db:
            with i7.live(host) as first, cartons(host) as second, serve(host):
                idle(host, first, second)
                opening = i7.oracle.capture(host, db, intake.LAYOUTS[pin["store"]], tokens)
                require("seed/counts", opening["counts"], [6, 6, 0])
    return pin, arm, opening


def cartons(host):
    """Expose only the continuations still available after the upgrade."""
    return i7.external_service(host, HERE / "repairs.py", 8586,
                               modules=(i7.formats.HERE / "cartons.py", i7.HERE / "amendments.py"))


def idle(host, first, second):
    """Observe two polls at each expected saved cursor before allowing further progress."""
    i7.formats.backfill.checks.await_event(host, first, "get", ["live", 1, "idle"], 2)
    i7.checks.await_idle(host, second, "cartons", 0)


def stage(parent, out, arm, sdk):
    """Apply the report implementation, fixture identity route and host-only clock to a copy."""
    work = out / "reference"
    shutil.copytree(parent / "reference", work)
    intake.history.overlay(work, HERE / arm / "binding.patch")
    sources = [HERE / "FixtureClock.cs", *(HERE / arm).glob("*.cs")]
    if arm == "cohesive":
        i7.upgrade(work, sdk, "7e54b993", SDK)
    else:
        sources.append(HERE / "common/DispatchManifest.cs")
    for source in sources:
        shutil.copyfile(source, work / PROJECT / source.name)
    return work


def retained(parent, a2, out, pin, arm, opening, tokens):
    """Exercise the original override, rollback and earlier protocols on separate restored copies."""
    grades = {}
    for name in ("reference", "rollback"):
        result = i7.oracle.run(out / "reference", out / "idle.dump", sha(out / "idle.dump"),
                               pin["store"], tokens, opening, i7.live, rollback=name == "rollback")
        if result != pin["results"][name]:
            raise RuntimeError(f"Changed I7 {name} grade: {result}")
        grades[name] = result
        print("I7", name, "passed", flush=True)
    prior = read_json(i7.prior.HERE / f"{arm}-results.json")
    grades["earlier"] = i7.retained(parent / "reference", out / "reference", a2, prior, tokens, out, arm)
    return grades


def credentials():
    """Issue credentials for one set of isolated grades and never persist their values."""
    return {key: secrets.token_hex(20) for key in ("ACTIVITY_A", "ACTIVITY_B", "ACTIVITY_Bot", "partner_a", "partner_b")}


def read_pair(host, db, tokens, label, first, second, now):
    """Require exact reports and independent issue receipts while checking for physical writes."""
    before = intake.postgres_versions(db)
    reports = {}
    for source, pages in ((GET, first), (POST, second)):
        path = f"/partners/{source}/coverage"
        expected = oracle.expected(source, pages, now)
        for token in ("ACTIVITY_A", "ACTIVITY_B"):
            actual = request(host, tokens[token], path)
            require(label + "/" + source, actual, (200, expected))
        reports[source] = actual[1]
    for key, revision, closed in ((17, 3, True), (18, 2, second >= 8), (19, 1, second >= 9)):
        path = f"/partners/{POST}/issues/ext-{key}/{revision}"
        require(f"{label}/issue-{key}", request(host, tokens["ACTIVITY_A"], path),
                (200, i7.checks.issue(key, revision, closed)))
    require(label + "/read-only", intake.postgres_versions(db), before)
    return reports


def access(host, tokens):
    """Ensure authorization runs before lookup, even for unrecognized sources."""
    for source in (POST, "unknown"):
        path = f"/partners/{source}/coverage"
        for who, status in i7.oracle.TRUST:
            require(f"access/{source}/{who}", request(host, tokens.get(who), path)[0], status)
    require("access/missing", request(host, tokens["ACTIVITY_A"], path)[0], 404)


def exercise(host, db, tokens, store, opening):
    """Hold GET while POST moves, correct in reverse order and observe both source traces."""
    reports = {}
    layout = intake.LAYOUTS[store]
    with i7.live(host) as first, cartons(host) as second, serve(host):
        idle(host, first, second)
        require("opening/orders", i7.oracle.capture(host, db, layout, tokens), opening)
        access(host, tokens)
        reports["opening"] = read_pair(host, db, tokens, "opening", 1, 5, NOW)
        for gate, label in enumerate(("advance", "gapped", "later", "earlier", "duplicate")):
            i7.checks.await_idle(host, second, label, gate + 1, gate=gate)
            reports[label] = read_pair(host, db, tokens, label, 1, gate + 6, NOW)
            if label == "earlier":
                settled = intake.counts(db, layout)
                require("repair/balances", settled, (7, 7, 0))
        require("retry/balances", intake.counts(db, layout), settled)
        i7.formats.backfill.checks.await_event(host, first, "resume", ["live", 2, "idle"], 2, "live-1")
        reports["resume"] = read_pair(host, db, tokens, "resume", 2, 10, NOW)
        i7.formats.checks.check_source("first", i7.checks.trace(first), "live", 1, 1)
        i7.formats.checks.check_source("second", i7.checks.trace(second), "cartons", 0, 5)
    return reports


def quiet(host, db, tokens, now):
    """Allow one startup poll per feed and detect any further calls while the next tick is an hour away."""
    with i7.live(host) as first, cartons(host) as second, serve(host):
        await_event = i7.formats.backfill.checks.await_event
        await_event(host, first, "quiet/get", ["live", 1, "idle"])
        await_event(host, second, "quiet/post", ["cartons", 0, "idle"])
        reports = read_pair(host, db, tokens, "quiet", 1, 5, now)
        require("quiet/get-trace", i7.checks.trace(first), [["live", 1, "idle"]])
        require("quiet/post-trace", i7.checks.trace(second), [["cartons", 0, "idle"]])
        return reports


def run(work, snapshot, digest, store, tokens, mode="live"):
    """Use the same binary inputs for online and disconnected reports, returning only named mismatches."""
    dispatch = manifest()
    if mode == "unknown":
        dispatch[GET][0]["after"] = "not-the-inherited-cursor"
    if mode == "new":
        dispatch["new-partner"] = dispatch.pop(GET)
    now = NOW if mode == "live" else NOW + 37
    # Keep both bindings on restart. Only live and quiet cases start partner servers.
    # Clearing the URLs also unmaps the existing Cohesive issue endpoint.
    env = tokens | i7.ENV | dict(Coverage__Now=str(now), Coverage__Manifest=json.dumps(dispatch))
    if mode == "quiet":
        env.update(PartnerFeed__IntervalMs="3600000", CartonFeed__IntervalMs="3600000")
    if mode == "new":
        env["PartnerFeed__Partner"] = "new-partner"
    with intake.compiled_host(work, environment=env) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1200:])
        with intake.carried_database(host, snapshot, digest) as db:
            try:
                if mode == "quiet":
                    reports = quiet(host, db, tokens, now)
                elif mode == "live":
                    reports = exercise(host, db, tokens, store, read_json(snapshot.parent / "opening.json"))
                else:
                    with serve(host):
                        if mode == "new":
                            actual = request(host, tokens["ACTIVITY_A"], "/partners/new-partner/coverage")
                            expected = oracle.expected(GET, 0, now) | dict(partner="new-partner")
                            require("new/empty", actual, (200, expected))
                            return dict(kind="passed", report=actual[1])
                        if mode == "unknown":
                            route = f"/partners/{GET}/coverage"
                            require("unmatched/status", request(host, tokens["ACTIVITY_A"], route)[0], 503)
                            return dict(kind="passed", status=503)
                        reports = read_pair(host, db, tokens, "offline", 1, 5, now)
                return dict(kind="passed", reports=reports)
            except i7.prior.WrongObservation as error:
                return error.result


def controls(store):
    """Bind each single-source fault to the first exact report it must break."""
    file = "DispatchManifest.cs"
    if store == "postgres":
        # The SDK owns dispatch selection. Break the application's public projection
        # at the same observation boundaries without modifying the published library.
        send = "return Results.Ok(new"
        closed = (HERE / "include-resolved.cs").read_text()
        raw_count = ('announced = System.Text.Json.JsonDocument.Parse(app.Configuration["Coverage:Manifest"]!)'
                     '.RootElement.GetProperty(partner).EnumerateArray().Sum(p => p.GetProperty("changes").GetArrayLength())')
        return {
            "hide-gaps": (file, "report.Through", "through = report.Processed", "offline/partner-b"),
            "reopen": (file, send, closed + send, "offline/partner-b"),
            "ignore-pause": (file, "report.LagSeconds",
                             "lagSeconds = report.Unresolved.IsEmpty ? 0 : report.LagSeconds", "offline/partner-a"),
            "count-retries": (file, "report.Announced", raw_count, "offline/partner-b"),
        }
    return {
        "hide-gaps": (file, "Math.Min(through, i)", "processed", "offline/partner-b"),
        "reopen": ("FeedProgress.cs", "issue is { Resolved: false }", "issue is not null", "offline/partner-b"),
        "ignore-pause": (file, "lag = Math.Max(lag, age);", "if (i < processed) lag = Math.Max(lag, age);",
                         "offline/partner-a"),
        "count-retries": (file, ".DistinctBy(c => (c.ExternalId, c.Revision)).Count();", ".Count();",
                          "offline/partner-b"),
    }


def check_reads(out, store, tokens, digest, cases):
    """Cover an untouched source and prove a report cannot make a hidden feed call."""
    work = out / "reference"
    for name in ("new", "quiet"):
        grade = run(work, out / "idle.dump", digest, store, tokens, name)
        cases[name] = grade
        if grade["kind"] != "passed":
            raise RuntimeError(f"{name} report failed: {grade}")
    anchor = "var report = await reader.ReadAsync(" if store == "postgres" else "return await FeedProgress.Read("
    call = 'await http.RequestServices.GetRequiredService<IHttpClientFactory>()' \
           '.CreateClient("PartnerFeed").GetAsync("/orders", ct);'
    fault = ("DispatchManifest.cs", anchor, call + "\n            " + anchor, "quiet/get-trace")
    broken = intake.activity.variant(work, out, "refetch", {"refetch": fault})
    grade = run(broken, out / "idle.dump", digest, store, tokens, "quiet")
    cases["refetch"] = grade
    if grade["kind"] != "behavioral" or grade["assertion"] != fault[-1]:
        raise RuntimeError(f"Missed hidden source call: {grade}")


def disconnected(out, store, tokens, digest, cases):
    """Run disconnected controls on separate clean restores of the exact same I7 checkpoint."""
    faults = controls(store)
    for name in ("offline", "unknown", *faults):
        work = out / "reference"
        if name in faults:
            work = intake.activity.variant(work, out, name, faults)
        mode = "unknown" if name == "unknown" else "offline"
        grade = run(work, out / "idle.dump", digest, store, tokens, mode)
        cases[name] = grade
        print(store, name, grade["kind"], grade.get("assertion", ""), flush=True)
        if name in faults:
            if grade["kind"] != "behavioral" or grade["assertion"] != faults[name][-1]:
                raise RuntimeError(f"Control {name} missed {faults[name][-1]}: {grade}")
        elif grade["kind"] != "passed":
            raise RuntimeError(f"Disconnected reference failed: {grade}")


def evidence(parent, arm, out):
    """Seal the exact I7 handoff and each I8 implementation, check and fixture."""
    inputs = ("FixtureClock.cs", "task.md", "coverage_oracle.py", "qualify_coverage.py", "repairs.py")
    if arm == "cohesive":
        inputs += ("include-resolved.cs",)
    return dict(arm=arm, parent=sha(parent / "results.json"), snapshot=sha(out / "idle.dump"),
                opening=sha(out / "opening.json"), sdk=SDK if arm == "cohesive" else None,
                application=files(out / "reference" / PROJECT), common=files(HERE / "common") if arm == "conventional" else {},
                binding=files(HERE / arm), inputs={name: sha(HERE / name) for name in inputs})


def main():
    """Recreate I8 from the original I7 application and A2 fixtures. Refuse to overwrite earlier evidence."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent", type=Path)
    parser.add_argument("a2", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sdk", type=Path, help="Verified coverage SDK feed for the Cohesive condition")
    args = parser.parse_args()
    parent = args.parent.resolve()
    if (read_json(parent / "results.json")["store"] == "postgres") != bool(args.sdk):
        parser.error("Supply --sdk exactly for the Cohesive parent")
    out = args.output.resolve()
    out.mkdir(parents=True)
    tokens = credentials()
    report = dict(kind="incomplete", cases={})
    try:
        pin, arm, opening = prepare(parent, out, tokens)
        dump(out / "opening.json", opening)
        work = stage(parent, out, arm, args.sdk)
        report.update(evidence(parent, arm, out))
        live = run(work, out / "idle.dump", report["snapshot"], pin["store"], tokens)
        report["cases"]["live"] = live
        if live["kind"] != "passed":
            raise RuntimeError(f"Reference failed: {live}")
        disconnected(out, pin["store"], tokens, report["snapshot"], report["cases"])
        check_reads(out, pin["store"], tokens, report["snapshot"], report["cases"])
        report["retained"] = retained(parent, args.a2.resolve(), out, pin, arm, opening, tokens)
        report["kind"] = "passed"
    except Exception as error:
        report["error"] = type(error).__name__
        raise
    finally:
        dump(out / "results.json", report)


if __name__ == "__main__":
    main()
