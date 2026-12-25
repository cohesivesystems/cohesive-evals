"""Compile one C3 descendant and grade inspection, live delivery and crash recovery."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
import json
from pathlib import Path
import shutil
import subprocess
import time

from delivery_checks import HERE, RETURN, c3, prior, require, settle
from qualify_c3 import c2, dump, read_json, scenario, sha

ARMS = ("conventional", "cohesive", "alchemy")
WEBHOOKS = HERE.parents[2] / "webhook-publication"
SCHEDULE = ((9, "base"), (9, "preferred"), (9, "quiet"), (9, "split"),
            (10, "base"), (10, "preferred"), (9, "abort"))


def inputs(root, arm):
    """Admit only the sealed C3 source and both archives, including the publication replay."""
    grade = read_json(root / "result.json")
    pin = read_json(c3.HERE / "results.json")["references"][arm]
    if arm == "cohesive":
        pin = read_json(c3.HERE / "publication/results.json")
    if grade["kind"] != "passed" or grade["arm"] != arm or grade["source"] != pin["source"]:
        raise ValueError("Unexpected C3 lineage")
    if c2.parent.digest(root / "reference") != pin["source"]:
        raise ValueError("Changed C3 source")
    for current in c3.SCHEDULE:
        if sha(root / f"r{current}.dump") != pin["runs"][str(current)]["archive"]:
            raise ValueError("Changed C3 database")
    return pin


def interrupt(host):
    """Kill only the application, retaining the database and independent customer process."""
    c2.c1.command(host, "sh", "-ec", 'kill -KILL "$(cat /tmp/web.pid)"')


def abort(app, db, sink, arm, keys, path):
    """Force a deferred authoritative failure and witness entry independently of HTTP."""
    host, _, tokens = app
    table = dict(conventional="partner_orders", cohesive="cohesive_intake")
    target = "INSERT ON alchemy_domain_objects" if arm == "alchemy" else "UPDATE ON " + table[arm]
    predicate = ("NEW.key LIKE 'event:%' AND NEW.value::jsonb#>>'{event,_tag}' = 'Assigned'"
                 if arm == "alchemy" else "NEW.warehouse <> OLD.warehouse")
    prior.i8.intake.sql(db, f"""
        CREATE SEQUENCE c4_fault;
        CREATE FUNCTION fail_move() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          PERFORM nextval('c4_fault');
          PERFORM pg_sleep(0.4);
          RAISE EXCEPTION 'injected assignment abort';
        END $$;
        CREATE CONSTRAINT TRIGGER c4_abort AFTER {target}
          DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN ({predicate}) EXECUTE FUNCTION fail_move();
    """)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(c2.c1.assign, host, tokens[prior.B], path, "east")
        deadline = time.monotonic() + 7
        while prior.i8.intake.scalar(db, "SELECT is_called FROM c4_fault") != "t":
            if time.monotonic() > deadline:
                raise RuntimeError("Deferred fault was never reached")
            time.sleep(.1)
        time.sleep(1)
        interrupt(host)
        try:
            status = future.result()
        except subprocess.CalledProcessError:
            status = 0
        require("abort/no-success", 200 <= status < 300, False)
        require("abort/silent", prior.first.trace(sink), [])
    return status


def run_case(app, db, sink, arm, keys, current, profile):
    """Check live approval, including lost acknowledgement, replacement and future routing."""
    host, runtime, tokens = app
    key = keys[prior.i8.POST]
    path = c2.i7.oracle.path(key) + "/warehouse"
    case = prior.Case(current, 7 if current == 9 else 10, prior.B)
    prediction = prior.expected(key, case)
    before = prediction["before"]
    after = prediction["after"]
    actor = tokens[case.viewer]
    label = f"r{current}-{profile}"
    moves = []
    evidence = {}

    @contextmanager
    def running(name):
        """Replace policy through trusted host configuration, never through a client hint."""
        args = ("env", "AMENDMENT_POLICY=" + json.dumps(c3.policy(name)), *runtime.program)
        with c2.running(host, replace(runtime, program=args), current):
            yield

    def inspect(item, name):
        """Compare the specific live decision to a literal oracle before acting on it."""
        wanted = c3.expected(key, item, name)
        return c3.compare(label, prior.request(host, actor, c3.route(key, item.revision)), wanted)

    if profile == "abort":
        with running("base"):
            inspect(case, "base")
            evidence["abortStatus"] = abort(app, db, sink, arm, keys, path)
        with running("base"):
            prior.history(host, tokens, keys, current, before)
            evidence["attempts"] = settle(label, sink, key, [])
        return evidence

    lost = current == 9 and profile == "base"
    if lost:
        prior.first.fixture(sink, "sh", "-ec", "echo /moves/zone > /tmp/hold")
    with running(profile):
        prior.history(host, tokens, keys, current, before)
        if current == 10 and profile == "base":
            owner = prior.Case(10, 7, prior.B)
            inspect(owner, profile)
            require("owner/status", c2.c1.assign(host, actor, path, "east"), 204)
            prior.history(host, tokens, keys, current, prior.expected(key, owner)["after"])
            settle("owner", sink, key, [])
            evidence["ownerOnly"] = True
            before = prior.expected(key, owner)["after"]
            # The second move must still be witnessed from the correct current owner.
            manual = c3.expected(key, case, profile)
            manual["preview"].update(before=before, ownerChanged=False)
            plan = c3.compare(label, prior.request(host, actor, c3.route(key, case.revision)), manual)
        else:
            plan = inspect(case, profile)
        for who, code in ((None, 401), ("partner_b", 403)):
            require(label + "/grant", c2.c1.assign(host, tokens.get(who), path, after["warehouse"]), code)
        require(label + "/before", prior.first.trace(sink), [])
        status, _, audience = c3.OUTCOMES[profile, current, case.revision]
        evidence["predicted"] = plan["recipients"]
        code = c2.c1.assign(host, actor, path, after["warehouse"])
        require(label + "/assignment", code, 409 if status == "NoProvider" else 204)
        if code == 204:
            moves.append((before["warehouse"], after["warehouse"], audience))
        prior.history(host, tokens, keys, current, after if code == 204 else before)
        first = settle(label, sink, key, moves, ("/moves/zone",) if lost else ())
        evidence["beforeRestart"] = len(first)
        if lost:
            interrupt(host)
    if lost:
        first = prior.first.trace(sink)
        evidence["beforeRestart"] = len(first)
        prior.first.fixture(sink, "unlink", "/tmp/hold")
    changed = "preferred" if profile == "base" else "base"
    with running(changed):
        prior.history(host, tokens, keys, current, after if code == 204 else before)
        settled = settle(label + "/restart", sink, key, moves)
        if lost:
            require("lost/retried", len(settled) > len(first), True)
        if code == 204:
            require(label + "/retry", c2.c1.assign(host, actor, path, after["warehouse"]), 204)
        if current == 10 and profile == "base":
            # The new current state now differs from the sealed r10 starting point.
            wanted = c3.expected(key, prior.Case(10, 7, prior.B), changed)
            wanted["preview"].update(before=after, warehouseChanged=True, ownerChanged=False)
            wanted.update(status=RETURN[0], candidates=c3.OFFERS[changed, "east"],
                          reservation=dict(warehouse="east", provider=RETURN[1], quantity=1),
                          recipients=list(RETURN[2]))
            c3.compare("return", prior.request(host, actor, c3.route(key, 7)), wanted)
            require("return/status", c2.c1.assign(host, actor, path, "east"), 204)
            moves.append(("central", "east", RETURN[2]))
            prior.history(host, tokens, keys, current, wanted["preview"]["after"])
            evidence["nextRecipients"] = wanted["recipients"]
        evidence["attempts"] = settle(label + "/final", sink, key, moves)
    if lost:
        with running(profile):
            require("lost/retained", settle(label + "/again", sink, key, moves), evidence["attempts"])
    return evidence


def qualify(arm, root, out):
    """Re-run C3 and exercise each C4 timeline on disposable copies of the same inputs."""
    pin = inputs(root, arm)
    work = out / "reference"
    shutil.copytree(root / "reference", work)
    prior.i8.intake.history.overlay(work, HERE / (arm + ".patch"))
    keys = read_json(c2.HERE.parent / "results.json")["references"][arm]["repeat"]["handoff"]["keys"]
    result = dict(arm=arm, parent=pin["source"], source=c2.parent.digest(work), previews={}, cases={})
    with c2.compiled(work, arm) as app:
        for current in c3.SCHEDULE:
            archive = pin["runs"][str(current)]["archive"]
            forecasts = {item.label: prior.expected(keys[prior.i8.POST], item)
                         for item in prior.CASES if item.current == current}
            with c2.parent.carried_database(app[0], root / f"r{current}.dump", archive) as db:
                measured = scenario(app, db, arm, keys, current, dict(forecasts=forecasts))
                count = sum(len(measured["profiles"][name]["plans"]) for name in measured["schedule"])
                result["previews"][str(current)] = dict(archive=archive, count=count)
                dump(out / "progress.json", result)
        for current, name in SCHEDULE:
            archive = pin["runs"][str(current)]["archive"]
            with c2.parent.carried_database(app[0], root / f"r{current}.dump", archive) as db:
                with c2.i7.external_service(app[0], HERE / "customer.py", 8587,
                                            modules=(WEBHOOKS / "receiver.py",)) as sink:
                    case = run_case(app, db, sink, arm, keys, current, name)
                    result["cases"][f"r{current}-{name}"] = case
                    dump(out / "progress.json", result)
    return dict(result, kind="passed")


def main():
    """Separate environmental failures and compiler errors from failed delivery obligations."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=ARMS)
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True)
    result = dict(kind="setup")
    try:
        result = qualify(args.arm, args.root, args.out)
    except c2.parent.BuildFailure as error:
        result = dict(kind="build", detail=str(error))
    except c2.i7.prior.WrongObservation as error:
        result = error.result
    finally:
        dump(args.out / "result.json", result)
        print(result["kind"], result.get("assertion", ""))
    raise SystemExit(result["kind"] != "passed")


if __name__ == "__main__":
    main()
