"""Reproduce shared inventory recovery on the frozen guides-claude1 production sources."""
import argparse
from itertools import product
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from matched_durability import (
    DLL, DURABLE, OBSERVER_RUNTIME, POLICIES, SCHEDULER, SDK, TEST_BUILD, TEST_RUN, carried_database, command,
    compiled_host, dotnet_grade, durable_task_scheduler, install_observer, read_json, record, sha,
)
from native_history import HUB, recovery, restore

SOURCE = POLICIES / "guides-claude1"
REPORT = DURABLE / "shared-stock-01"
REFRESH = DURABLE / "shared-stock-02"
COUNT = 12


def install_storage(work):
    """Pin the diagnostic Storage build after verifying its published digest."""
    manifest = read_json(REFRESH / "dependency-manifest.json")
    package, = manifest["packages"]
    source = REFRESH / package["file"]
    if sha(source) != package["sha256"]:
        raise ValueError("Storage package digest mismatch")
    shutil.copyfile(source, work / "packages" / source.name)
    overlay = REFRESH / "storage.patch"
    subprocess.run(["git", "apply", "--include=src/*", str(overlay)], cwd=work, check=True)
    return dict(storage=manifest, storagePatchSha256=sha(overlay))


def fixture(root, *, submitted=False):
    """Reapply the frozen submission, optionally retaining the full author test program."""
    dispatch = read_json(SOURCE / "dispatch.json")
    work, snapshot, _ = restore(root, "cohesive", dispatch, SOURCE / "submission.patch")
    if not submitted:
        subprocess.run(["git", "apply", str(REPORT / "test.patch")], cwd=work, check=True)
    return work, snapshot


def run_submitted(output, refresh):
    """Run the original suite once with its normal timeout and retain its separate outcome."""
    output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        work, _ = fixture(root, submitted=True)
        metadata = install_storage(work) if refresh else {}
        result = dotnet_grade(work, SDK, tests=True, arm="cohesive", stage=root / "stage")
        record(output / "submitted.json", dict(**metadata, **result))
        print(result["kind"])


def reconcile(results, ledger, bucket):
    """Check each result independently against committed state and conservation of every SKU."""
    if set(results) != set(range(COUNT)):
        raise ValueError("Incomplete probe")
    failures = []
    expected = {}
    reservations = []
    submitted = []
    for i, (status, body) in sorted(results.items()):
        sku = "big" if bucket == "shared" else f"item{i}"
        expected.setdefault(sku, 1000)
        if status == 200 and body == dict(status="Submitted", outcome="ReservedAndSubmitted"):
            reservations.append([f"o{i}", sku, i + 1])
            submitted.append(f"o{i}")
            expected[sku] -= i + 1
        else:
            failures.append(dict(index=i, status=status, body=body))
    consistent = (ledger["stock"] == expected and sorted(ledger["rows"]) == sorted(reservations)
                  and sorted(ledger["submitted"]) == sorted(submitted))
    return dict(kind="behavior" if failures or not consistent else "passed",
                failures=failures, conserved=consistent, ledger=ledger)


def probe(host, db, bucket, schedule, restart, log, dll=DLL):
    """Exercise one schedule in an empty hub and retain only protocol results and committed facts."""
    run = command(host, "env", f"BUCKET={bucket}", f"SCHEDULE={schedule}", f"RESTART={restart}",
                  *TEST_RUN, "/tmp/work/" + dll, check=False, timeout=300)
    log.write_text(run.stdout + run.stderr)
    run.check_returncode()
    results = {}
    for line in run.stdout.splitlines():
        if line.startswith("RESULT "):
            _, index, status, body = line.split(" ", 3)
            results[int(index)] = int(status), json.loads(body)
    ledger = json.loads(recovery.scalar(db, """
        SELECT json_build_object(
          'stock',(SELECT json_object_agg(sku,available) FROM cohesive_inventory),
          'rows',(SELECT coalesce(json_agg(json_build_array(order_id,sku,quantity) ORDER BY order_id),'[]')
                  FROM cohesive_reservations),
          'submitted',(SELECT coalesce(json_agg(order_id ORDER BY order_id),'[]')
                       FROM cohesive_orders WHERE status='Submitted'))
    """))
    return reconcile(results, ledger, bucket)


def run_trials(output, repeats, observe=False, refresh=False):
    """Use a clean database and scheduler per observation. Stop on fixture or build errors."""
    output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as tmp:
        work, snapshot = fixture(Path(tmp))
        metadata = install_storage(work) if refresh else {}
        with compiled_host(work, environment=dict(ConnectionStrings__Scheduler=HUB)) as (host, build):
            build.check_returncode()
            command(host, *TEST_BUILD)
            dll = DLL
            if observe:
                observation = install_observer(host, core_replay=True, policies=True, entry=REPORT / "Program.cs",
                                               lock_patch=REFRESH / "storage.patch" if refresh else None)
                if "kind" in observation:
                    raise RuntimeError(observation)
                dll = OBSERVER_RUNTIME.program[1]
            rows = []
            for turn, bucket, schedule, restart in product(range(1, repeats + 1), ("shared", "distinct"),
                                                         ("overlap", "sequential"), ("yes", "no")):
                if observe and schedule == "sequential":
                    continue
                log = output / f"{turn}-{bucket}-{schedule}-{restart}.log"
                with carried_database(host, snapshot, sha(snapshot)) as db, durable_task_scheduler(SCHEDULER, participant=host):
                    observation = probe(host, db, bucket, schedule, restart, log, dll)
                if observe:
                    observation["transitionFailures"] = [
                        line.removeprefix("APP TRANSITION ") for line in log.read_text().splitlines()
                        if line.startswith("APP TRANSITION ")]
                rows.append(dict(turn=turn, bucket=bucket, schedule=schedule, restart=restart, **observation))
                print(log.name, observation["kind"], len(observation["failures"]), observation["conserved"], flush=True)
                record(output / "results.json", dict(patchSha256=sha(SOURCE / "submission.patch"),
                                                     testPatchSha256=sha(REPORT / "test.patch"), cases=rows,
                                                     observerSha256=sha(REPORT / "Program.cs") if observe else None,
                                                     **metadata))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--repeats", type=int, default=3)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--observe", action="store_true")
    mode.add_argument("--submitted", action="store_true", help="Run the unchanged author suite once")
    parser.add_argument("--refresh", action="store_true", help="Pin the bounded retry Storage build")
    args = parser.parse_args()
    if args.submitted:
        run_submitted(args.output.resolve(), args.refresh)
    else:
        run_trials(args.output.resolve(), args.repeats, args.observe, args.refresh)
