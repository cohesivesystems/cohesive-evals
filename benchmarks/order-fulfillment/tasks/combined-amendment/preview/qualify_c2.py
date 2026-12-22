"""Run C2 against sealed C1 data and compare each forecast with the unchanged C1 binary."""

import argparse
from contextlib import contextmanager
from dataclasses import replace
import json
from pathlib import Path
import shutil

from preview_checks import CASES, HERE, OP, c1, execute, first, history, i7, i8, inspect, require
import qualify_c1 as parent
from cohesive_evals.evidence import dump, read_json, sha

# Cluster transport state can change on reads. Include native domain objects, events and the SQL mirror.
BOOKKEEPING = ("cluster_locks", "cluster_messages", "cluster_migrations", "cluster_replies",
               "cluster_runner_migrations", "cluster_runners")


def witness(db, arm):
    """Fingerprint committed rows including xmin, plus non-cluster sequences, from the isolated catalog."""
    skip = ",".join(f"'{name}'" for name in BOOKKEEPING) if arm == "alchemy" else "''"
    sequences = "'cluster_messages_rowid_seq','cluster_replies_rowid_seq','cluster_runners_machine_id_seq'"
    ignore = sequences if arm == "alchemy" else "''"
    # Return a digest per table so a same-value rewrite has a precise diagnostic.
    raw = i8.intake.scalar(db, f"""
        SELECT jsonb_object_agg(relation, digest) FROM (
            SELECT format('%I.%I', schemaname, tablename) AS relation,
                md5(query_to_xml(format('SELECT xmin::text AS version, to_jsonb(t)::text AS contents
                    FROM %I.%I t ORDER BY 1, 2', schemaname, tablename),false,false,'')::text) AS digest
            FROM pg_tables WHERE schemaname NOT IN ('pg_catalog','information_schema')
                AND schemaname NOT LIKE 'pg_%' AND tablename NOT IN ({skip})
            UNION ALL
            SELECT format('%I.%I', schemaname, sequencename), md5(coalesce(last_value::text,'unused'))
            FROM pg_sequences WHERE schemaname='public' AND sequencename NOT IN ({ignore})
        ) AS observations
    """)
    if not raw:
        raise RuntimeError("No PostgreSQL evidence")
    return json.loads(raw)


def check_silence(before, after, traffic):
    """Detect unexpected side effects independently of any returned projection."""
    changed = sorted(name for name in before.keys() | after.keys() if before.get(name) != after.get(name))
    require("preview/writes", changed, [])
    require("preview/calls", traffic, [0, 0])


def manifest(current):
    """Expose the extra position only on the fixture carrying the second conflict."""
    document = c1.dispatch()
    if current == 10:
        row = dict(externalId="ext-17", revision=10, publishedAt=c1.CLOCK - 10)
        document[i8.POST].append(dict(after="after/10+", changes=[row]))
    return json.dumps(document)


@contextmanager
def compiled(work, arm):
    """Compile one source tree in the same toolchain and network sandbox as C1."""
    tokens = i8.credentials()
    env = tokens | i7.ENV | dict(Coverage__Now=str(c1.CLOCK))
    options = {}
    runtime = parent.DOTNET
    if arm == "alchemy":
        env.update(parent.POSTGRES_ENV)
        runtime = parent.NODE
        options["image"] = parent.IMAGE
    with parent.compiled_host(work, runtime=runtime, environment=env, **options) as (host, build):
        if build.returncode:
            raise parent.BuildFailure((build.stdout + build.stderr)[-1400:])
        yield host, runtime, tokens


@contextmanager
def running(host, runtime, current, *, staging=False):
    """Keep real source servers available and witness startup separately from preview traffic."""
    interval = 250 if staging else 3600000
    args = ("env", "Coverage__Manifest=" + manifest(current), f"CartonFeed__IntervalMs={interval}",
            f"PartnerFeed__IntervalMs={interval}", *runtime.program)
    with i7.live(host) as live, i7.external_service(host, HERE / "next_carton.py", 8586,
                                                  modules=(i7.formats.HERE / "cartons.py",)) as post:
        with parent.serve(host, runtime=replace(runtime, program=args)):
            first.await_event(host, live, "startup/live", ["live", 2, "idle"])
            position = 1 if current == 10 and not staging else 0
            first.await_event(host, post, "startup/cartons", ["cartons", position, "idle"])
            yield live, post
        if not staging:
            require("polls/get", first.trace(live), [["live", 2, "idle"]])
            require("polls/post", first.trace(post), [["cartons", position, "idle"]])


def extend(app, snapshot, target, keys):
    """Use C1 itself to assign east and receive a new blocked warehouse request on a fork."""
    host, runtime, tokens = app
    route = i7.oracle.path(keys[i8.POST]) + "/warehouse"
    with parent.carried_database(host, *snapshot, final_dump=target):
        with running(host, runtime, 10, staging=True) as (_, post):
            require("stage/assign", c1.assign(host, tokens[OP], route, "east"), 204)
            i7.checks.await_idle(host, post, "stage", 1, gate=0)
            i7.formats.checks.check_source("stage", first.trace(post), "cartons", 0, 1)
            history(host, tokens, keys, 10, dict(warehouse="east", protectedBy="operator-a"))
    return target, sha(target)


def preview(app, arm, snapshot, current, keys, final):
    """Measure two reads across a process restart. Never use this database to test a commit."""
    host, runtime, tokens = app
    assignment = dict(warehouse="west" if current == 9 else "east", protectedBy="operator-a")
    results = []
    with parent.carried_database(host, *snapshot, final_dump=final) as db:
        for _ in range(2):
            with running(host, runtime, current) as sources:
                history(host, tokens, keys, current, assignment)
                prior = witness(db, arm)
                before = [len(first.trace(site)) for site in sources]
                forecasts = inspect(host, tokens, keys, current)
                after = witness(db, arm)
                calls = [len(first.trace(site)) - size for site, size in zip(sources, before, strict=True)]
                check_silence(prior, after, calls)
                history(host, tokens, keys, current, assignment)
                results.append(dict(forecasts=forecasts, checked=sorted(prior), addedCalls=calls))
    require("restart", results[1], results[0])
    return results[0] | dict(starts=len(results), archive=sha(final))


def compare_commits(original, snapshot, keys, current, predictions):
    """Use an independent database per operator and revision, reading the committed C1 assignment."""
    host, runtime, tokens = original
    receipts = {}
    for case in CASES:
        if case.current == current:
            with parent.carried_database(host, *snapshot), running(host, runtime, current):
                receipts[case.label] = execute(host, tokens, keys, case, predictions[case.label])
    return receipts


def inputs(root, arm):
    """Admit only the specified arm's C1 source, confirmed final dump and parent key handoff."""
    pin = read_json(HERE.parent / "results.json")["references"][arm]["repeat"]
    prior = root / arm
    final = root / (arm + "-final")
    grade = read_json(final / "result.json")
    handoff = read_json(prior / "handoff.json")
    if grade["kind"] != "passed" or grade["arm"] != arm or handoff["arm"] != arm:
        raise ValueError("Expected a qualified C1 path")
    if handoff["parent"] != grade["parent"] or handoff["source"] != pin["handoff"]["source"]:
        raise ValueError("Invalid C1 parent")
    if parent.digest(final / "reference") != grade["source"] or grade["source"] != pin["grade"]["source"]:
        raise ValueError("Unexpected application")
    if sha(final / "final.dump") != grade["database"]:
        raise ValueError("C1 database mismatch")
    return final / "reference", (final / "final.dump", grade["database"]), handoff["keys"]


def qualify(root, arm, out, control=None):
    """Apply a reviewable delta and grade both timelines without mixing snapshots between arms."""
    source, snapshot, keys = inputs(root, arm)
    work = out / "reference"
    shutil.copytree(source, work)
    i8.intake.history.overlay(work, HERE / (arm + ".patch"))
    if control:
        i8.intake.history.overlay(work, HERE / "controls" / (control + ".patch"))
    runs = {}
    with compiled(source, arm) as original, compiled(work, arm) as candidate:
        for current in (9, 10):
            base = snapshot if current == 9 else extend(original, snapshot, out / "extended.dump", keys)
            result = preview(candidate, arm, base, current, keys, out / f"r{current}.dump")
            receipts = compare_commits(original, base, keys, current, result["forecasts"])
            runs[str(current)] = result | dict(input=base[1], committed=receipts)
    return dict(kind="passed", arm=arm, priorSource=parent.digest(source), source=parent.digest(work), runs=runs)


def main():
    """Write a grade even if the participant fails before a behavioral observation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="C1 handoffs and graded <arm>-final applications")
    parser.add_argument("arm", choices=("conventional", "cohesive", "alchemy"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--control", choices=("actor", "retained", "write", "transition"))
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True)
    result = dict(kind="setup")
    try:
        result = qualify(args.root.resolve(), args.arm, out, args.control)
    except parent.BuildFailure as error:
        result = dict(kind="build", detail=str(error))
    except i7.prior.WrongObservation as error:
        result = error.result
    finally:
        dump(out / "result.json", result)
        print(args.arm, result["kind"], result.get("assertion", ""), flush=True)
    raise SystemExit(result["kind"] != "passed")


if __name__ == "__main__":
    main()
