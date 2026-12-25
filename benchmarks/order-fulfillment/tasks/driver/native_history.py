"""Replay fulfillment and compensation and audit scheduler history separately from HTTP grades."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from author_typescript import NODE, POSTGRES_ENV, temporal_service
from matched_durability import (
    ARMS, DOTNET, DOTNET_ARMS, DURABLE_TASK_ARMS, TEMPORAL_NET, DURABLE, HUB, PILOT, SDK, carried_database,
    command, compiled_host, dotnet_engine, dotnet_environment,
    configuration_for, dotnet_stage, expose_guides, files, fixture_flags, read_json, record, sha, stage_inputs, supplement,
)

sys.path.insert(0, str(PILOT))
import recovery

REPORT = DURABLE / "native-history-01"


def archive(provider, arm):
    """Select the ten frozen submissions compared in the cross-stack preview."""
    if arm == "cohesive":
        return DURABLE / ("test-contract-01" if provider == "gpt" else "claude-01") / "run"
    return DURABLE / ("matched-01" if provider == "gpt" else "claude-02") / arm


def restore(root, arm, dispatch, patch):
    """Reapply the archived delta only to the verified starting files and matching services."""
    if arm in DOTNET_ARMS:
        flags = fixture_flags(dispatch["source"]) if arm == "cohesive" else {}
        options = dict(retention=flags.get("service_retention", False), observer=flags.get("observer", False),
                       fixed_core=flags.get("fixed_core", False), policies=flags.get("policies", False),
                       concurrency=flags.get("concurrency", False))
        stage = dotnet_stage(arm, root, **options)
        if flags.get("package_guides"):
            expose_guides(root, example=flags["example"], **options)
            configuration = configuration_for(dispatch["source"])
            if configuration != "control":
                supplement(root, configuration)
    else:
        stage, _ = stage_inputs(arm, root, dispatch.get("temporalImage"), image=dispatch["authorImage"])
    work = root / "trees" / arm / "work"
    folder = stage / "evidence" / arm
    digest = read_json(folder / "checkpoint.json")["databaseSha256"]
    # Conventional .NET exports a fresh empty pg_dump with a new archive timestamp.
    if arm not in ("conventional", TEMPORAL_NET) and digest != dispatch["databaseSha256"]:
        raise ValueError("Database differs from dispatch")
    if dispatch["arm"] != arm or files(work) != dispatch["source"]:
        raise ValueError("Source differs from dispatch")
    subprocess.run(["git", "apply", str(patch)], cwd=work, check=True)
    return work, folder / "database.dump", digest


def durable_runs(host, feed, *, failures=False):
    """Query the hub with an offline SDK client in a separate container without candidate code."""
    output = subprocess.run([
        "docker", "run", "--rm", "--network", f"container:{host}", "--read-only",
        "--user", "1654:1654", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--tmpfs", "/tmp:rw,exec,mode=1777", "-e", "HOME=/tmp", "-e", "DOTNET_NOLOGO=1",
        "-v", f"{REPORT / 'reader'}:/reader:ro", "-v", f"{feed}:/feed:ro", SDK,
        "sh", "-ec", 'cp -r /reader /tmp/app; cd /tmp/app; dotnet build --source /feed -m:1 >&2; '
        'dotnet bin/Debug/net10.0/History.dll "$@"', "reader", HUB, *(["--failures"] if failures else []),
    ], text=True, capture_output=True, timeout=60)
    if output.returncode:
        raise RuntimeError(output.stderr[-1600:])
    return json.loads(output.stdout)


def temporal_runs(scheduler):
    """Join Temporal activity completions to scheduled event IDs within each execution."""
    def query(*args):
        """Read CLI JSON without recording workflow inputs or outputs."""
        return json.loads(subprocess.check_output(
            ["docker", "exec", scheduler, "temporal", "workflow", *args, "--output", "json"],
            text=True, timeout=15))

    runs = []
    for row in query("list") or []:
        execution = row["execution"]
        history = query("show", "--workflow-id", execution["workflowId"], "--run-id", execution["runId"])
        events = history["events"] if isinstance(history, dict) else history
        completed = {e["activityTaskCompletedEventAttributes"]["scheduledEventId"]
                     for e in events if "activityTaskCompletedEventAttributes" in e}
        activities = [dict(id=e["eventId"], name=e["activityTaskScheduledEventAttributes"]["activityType"]["name"],
                           completed=e["eventId"] in completed)
                      for e in events if "activityTaskScheduledEventAttributes" in e]
        runs.append(dict(workflow=row["type"]["name"], status=row["status"], activities=activities))
    return runs


def cluster_runs(db):
    """Join Cluster requests to their final replies by execution and request ID."""
    # An RPC can succeed with a suspended workflow. Require a completed inner exit.
    return json.loads(recovery.scalar(db, """
        WITH messages AS (
            SELECT m.entity_type, m.entity_id, m.tag, m.request_id, m.payload::jsonb->>'name' AS name,
                   CASE WHEN r.payload::jsonb->>'_tag' = 'Success'
                             AND r.payload::jsonb #>> '{value,_tag}' = 'Complete'
                        THEN r.payload::jsonb #>> '{value,exit,_tag}'
                   END AS reply
            FROM cluster_messages m LEFT JOIN cluster_replies r
                ON r.id=m.last_reply_id AND r.request_id=m.request_id
            WHERE m.entity_type LIKE 'Workflow/%' AND m.tag IN ('run','activity')
        )
        SELECT coalesce(json_agg(json_build_object(
            'workflow', w.entity_type, 'status', w.reply,
            'activities', (SELECT coalesce(json_agg(json_build_object(
                'id', a.request_id::text, 'name', a.name, 'completed', coalesce(a.reply='Success',false)
            ) ORDER BY a.request_id),'[]') FROM messages a
            WHERE a.tag='activity' AND a.entity_type=w.entity_type AND a.entity_id=w.entity_id)
        )), '[]') FROM messages w WHERE w.tag='run'
    """))


def classify(runs):
    """Count distinct completed requests within one workflow, never across sibling orchestrations."""
    if not runs:
        return "no-workflow"
    successful = {"Completed", "Success", "WORKFLOW_EXECUTION_STATUS_COMPLETED"}
    if any(run["status"] not in successful for run in runs):
        return "incomplete"
    # The admission orchestration may finish separately from the process it starts.
    active = [run for run in runs if run["activities"]]
    if not active:
        return "workflow-only"
    if len(active) > 1:
        return "ambiguous"
    activities = active[0]["activities"]
    if any(not a["completed"] or not a["name"] or a["id"] is None for a in activities):
        return "incomplete"
    ids = {a["id"] for a in activities}
    return "separate-activities" if len(ids) >= 2 else "single-activity"


def seed_catalog(db, orders, stock):
    """Append fixed evaluator orders and stock to an existing TypeScript catalog without migrating."""
    # All identities and statuses are fixed evaluator literals, independent of the submission.
    values = ",".join(f"('{key}','{status}')" for key, status in orders.items())
    recovery.sql(db, f"""INSERT INTO orders(id,status) VALUES {values};
                        INSERT INTO inventory(sku,available) VALUES ('stock',{stock});""")


def seed_orders(host, db, arm, orders, stock):
    """Seed the same fresh stock bucket through the .NET CLI or the TypeScript migration boundary."""
    if arm in DOTNET_ARMS:
        seed = dict(orders=[dict(id=key, status=status) for key, status in orders.items()],
                    inventory=[dict(sku="stock", available=stock)], reservations=[])
        command(host, "sh", "-ec", 'echo "$1" >/tmp/seed.json', "seed", json.dumps(seed))
        command(host, "env", "FULFILLMENT_SETUP=1", *DOTNET.program, "--seed", "/tmp/seed.json")
    else:
        seed_catalog(db, orders, stock)
        command(host, *NODE.program, "--migrate")


def watch_inventory(db, arm):
    """Record committed stock changes after setup, including their transaction boundaries."""
    table = "cohesive_inventory" if arm == "cohesive" else "inventory"
    # Trigger writes roll back with the application transaction. A no-op update is not a debit.
    recovery.sql(db, f"""
        CREATE TABLE public.eval_inventory_changes (
            seq bigserial PRIMARY KEY, txn bigint NOT NULL, before_units integer, after_units integer);
        CREATE FUNCTION public.eval_inventory_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO public.eval_inventory_changes(txn, before_units, after_units)
            VALUES (txid_current(), OLD.available, NEW.available);
            RETURN NULL;
        END $$;
        CREATE TRIGGER eval_inventory_update AFTER UPDATE ON public.{table}
        FOR EACH ROW WHEN (OLD.sku = 'stock' AND OLD.available IS DISTINCT FROM NEW.available)
        EXECUTE FUNCTION public.eval_inventory_change();
    """)


def inventory_changes(db):
    """Read committed effects in order, replacing local transaction IDs with ordinal numbers."""
    return json.loads(recovery.scalar(db, """
        SELECT coalesce(json_agg(json_build_array(before_units, after_units, batch)
               ORDER BY seq), '[]') FROM (
          SELECT *, dense_rank() OVER (ORDER BY txn) AS batch FROM public.eval_inventory_changes
        ) AS changes
    """))


def verified_effects(changes, compensate):
    """Require the exact reserve and, on rejection, a later separately committed refund."""
    if changes is None:
        return "unverified"
    if not compensate:
        return "passed" if changes == [[5, 2, 1]] else "failed"
    expected = [[5, 2], [2, 5]]
    if [row[:2] for row in changes] != expected:
        return "failed"
    return "passed" if {row[2] for row in changes} == {1, 2} else "failed"


def observe(host, db, arm, scheduler, work, compensate):
    """Compare a blank scheduler with history after one successful or compensated operation."""
    status = "Submitted" if compensate else "Draft"
    dotnet = arm in DOTNET_ARMS
    seed_orders(host, db, arm, {"a": status}, 5)
    watch_inventory(db, arm)

    def history():
        """Read the native service independently of the public receipt and application state."""
        if arm in DURABLE_TASK_ARMS:
            return durable_runs(host, work / "packages")
        if scheduler:
            return temporal_runs(scheduler)
        return cluster_runs(db)

    with recovery.serve(host, runtime=DOTNET if dotnet else NODE):
        baseline = history()
        if baseline:
            return dict(kind="ambiguous", baseline=baseline)
        client = recovery.Client(host)
        saved = recovery.receipt(client.post(recovery.intent("a", 3)))
        completion = recovery.result(host, saved["resultUrl"])
        expected = dict(status="Rejected", outcome="OrderRejected") if compensate else dict(
            status="Submitted", outcome="ReservedAndSubmitted")
        recovery.expect(completion, (200, expected), "completion")
        facts = recovery.ledger(db, arm)
        recovery.expect(facts, dict(available=5 if compensate else 2, status="Submitted",
                                    rows=[] if compensate else [["a", "stock", 3]]), "ledger")
        # A publication activity can commit the HTTP result before its scheduler acknowledgment.
        deadline = time.monotonic() + 20
        while True:
            runs = history()
            kind = classify(runs)
            if kind not in ("incomplete", "no-workflow") or time.monotonic() >= deadline:
                break
            time.sleep(1)
        return dict(kind=kind, baseline=baseline, ledger=facts, completion=completion, runs=runs,
                    inventoryChanges=inventory_changes(db))


def replay(root, arm, dispatch, patch):
    """Use fresh infrastructure per submission and keep setup, build and behavioral failures distinct."""
    work, snapshot, digest = restore(root, arm, dispatch, patch)
    return probe(work, dispatch, snapshot, digest)


def compliance(result):
    """Report only demonstrated activity separation or a completed workflow violating it."""
    cases = result.get("cases", {})
    if set(cases) != {"fulfillment", "compensation"}:
        return "unverified"
    kinds = {case["kind"] for case in cases.values()}
    if kinds == {"separate-activities"}:
        # Historical evidence predates transaction observation. Preserve its count-only verdict.
        if result.get("protocol") == "committed-effects-v2":
            effects = {verified_effects(case.get("inventoryChanges"), name == "compensation")
                       for name, case in cases.items()}
            if "failed" in effects:
                return "failed"
            if "unverified" in effects:
                return "unverified"
        return "passed"
    if kinds & {"workflow-only", "single-activity"}:
        return "failed"
    return "unverified"


def audit(work, dispatch, stage):
    """Run the native checks on the exact replay and seed admitted by the matched grader."""
    snapshot = stage / "evidence" / dispatch["arm"] / "database.dump"
    try:
        result = probe(work, dispatch, snapshot, dispatch["databaseSha256"])
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as error:
        result = dict(kind="setup", detail=str(error)[-1600:])
    return dict(compliance=compliance(result), **result)


def candidate_host(work, dispatch):
    """Build the dispatched runtime in an isolated container with its engine connection settings."""
    dotnet = dispatch["arm"] in DOTNET_ARMS
    env = dotnet_environment(dispatch["arm"]) if dotnet else dict(POSTGRES_ENV, HOME="/tmp", npm_config_offline="true")
    if not dotnet and dispatch.get("temporalImage"):
        env["TEMPORAL_ADDRESS"] = "127.0.0.1:7233"
    return compiled_host(work, image=SDK if dotnet else dispatch["authorImage"], environment=env,
                         runtime=DOTNET if dotnet else NODE)


def scheduler_for(host, dispatch):
    """Provision the service for one case, leaving Postgres-backed engines self-contained."""
    if dispatch["arm"] in DOTNET_ARMS:
        return dotnet_engine(host, dispatch["arm"])
    return temporal_service(host, dispatch.get("temporalImage"))


def verified_feed(work, source):
    """Return the offline reader feed only when it still matches the dispatched packages."""
    feed = work / "packages"
    actual = {f"packages/{name}": value for name, value in files(feed).items()}
    if not actual or actual != {k: v for k, v in source.items() if k.startswith("packages/")}:
        raise ValueError("Submission changed the offline feed")
    return feed


def probe(work, dispatch, snapshot, digest):
    """Build a verified replay and provision separate databases and schedulers for both probes."""
    arm = dispatch["arm"]
    if arm in DOTNET_ARMS:
        verified_feed(work, dispatch["source"])
    with candidate_host(work, dispatch) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1600:])
        cases = {}
        for case in ("fulfillment", "compensation"):
            service = scheduler_for(host, dispatch)
            try:
                with carried_database(host, snapshot, digest) as db, service as scheduler:
                    cases[case] = observe(host, db, arm, scheduler, work, case == "compensation")
            except AssertionError as error:
                cases[case] = dict(kind="behavior", detail=str(error))
            except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as error:
                cases[case] = dict(kind="setup", detail=str(error)[-1600:])
        kinds = {case["kind"] for case in cases.values()}
        return dict(protocol="committed-effects-v2", kind=kinds.pop() if len(kinds) == 1 else "mixed", cases=cases)


def main():
    """Record one diagnostic per chosen arm without authoring or changing archived grades."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=["gpt", "claude"])
    parser.add_argument("output", type=Path)
    parser.add_argument("arms", nargs="+", choices=[*DURABLE_TASK_ARMS, *ARMS])
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    for arm in args.arms:
        source = archive(args.provider, arm)
        patch = source / "submission.patch"
        dispatch = source / "dispatch.json"
        with tempfile.TemporaryDirectory() as tmp:
            try:
                result = replay(Path(tmp) / "trial", arm, read_json(dispatch), patch)
            except AssertionError as error:
                result = dict(kind="behavior", detail=str(error))
            except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as error:
                result = dict(kind="setup", detail=str(error)[-1600:])
        record(args.output / f"{arm}.json", dict(patchSha256=sha(patch), dispatchSha256=sha(dispatch), **result))
        print(arm, result["kind"], result.get("detail", ""), flush=True)


if __name__ == "__main__":
    main()
