"""Build the two transfer starters and rehearse independent reference changes without model calls."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess

from author_database import POSTGRES_ENV, carried_database, seed_for
from author_typescript import qualify_image
from participant import PROJECT
from preview_release import baseline
from sdk_release import relock
from transfer import (DOTNET, HERE, NODE, PARENT, PLAN, RESTART, advance_database, compiled_host,
                      continuation, digest, grade, http, initial, read_json, record, request, serve, sha, sizes)
from transfer_inputs import check_shipping

BENCHMARK = HERE.parents[1]
CONDITIONS = BENCHMARK / "conditions"
CAMPAIGN = BENCHMARK / "campaigns/transfer-03"
SDK = "5e0d8be7"


def apply(work, patch):
    """Apply a checked-in overlay inside the isolated tree, never in the outer Git checkout."""
    subprocess.run(["git", "apply", "--whitespace=nowarn", str(patch)], cwd=work, check=True,
                   env=dict(os.environ, GIT_CEILING_DIRECTORIES=str(work.parent)))


def compact(root, original, feed):
    """Upgrade a verified transfer-02 guard starter and regenerate both locks with offline NuGet."""
    work = root / "dotnet/cohesive-compact"
    shutil.copytree(initial(original, "cohesive", read_json(RESTART)), work)
    apply(work, CONDITIONS / "cohesive-compact/starter.patch")
    packages = list((work / "packages").glob("Cohesive.*.a84bf476.nupkg"))
    if not packages:
        raise ValueError("Missing transfer-02 SDK packages")
    for old in packages:
        name = old.name.replace("a84bf476", SDK)
        shutil.copyfile(feed / name, old.with_name(name))
        old.unlink()
    for project in (PROJECT, "tests/Fulfillment.Tests"):
        relock(work, str(project))
    return work, read_json(PLAN)["images"]["dotnet"]


def native(root):
    """Keep the raw starter intact and assemble the Domain host with its existing native lock."""
    work = root / "initial-alchemy-native/inputs/alchemy-native"
    source = CONDITIONS / "alchemy-native"
    shutil.copytree(CONDITIONS / "alchemy", work, ignore=shutil.ignore_patterns("node_modules", "dist"))
    for name in ("package.json", "package-lock.json"):
        shutil.copyfile(BENCHMARK / "durability/typescript/native/alchemy" / name, work / name)
    for name in ("tsconfig.json", "README.md"):
        shutil.copyfile(source / name, work / name)
    shutil.copyfile(BENCHMARK / "probes/alchemy-native/host.mjs", work / "src/host.mjs")
    apply(work, source / "starter.patch")
    return work, qualify_image(work)


def verify_native(host, db):
    """Force projection failure after a native shipment, then verify repair and warehouse reimport."""
    sql = continuation.sql
    sql(db, "INSERT INTO orders(id,status,remaining) VALUES ('warehouse','Packed',7)")
    with serve(host, runtime=NODE):
        if http(host, key="warehouse")[1]["remaining"] != 7:
            raise ValueError("Warehouse seed was ignored")
        sql(db, """
            CREATE FUNCTION fail_mirror() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'fixture mirror failure'; END $$;
            CREATE TRIGGER fail_mirror BEFORE UPDATE ON orders FOR EACH ROW EXECUTE FUNCTION fail_mirror();
        """)
        if http(host, "ship", 2, key="warehouse")[0] != 500:
            raise ValueError("The injected projection failure was not observed")
    sql(db, "DROP TRIGGER fail_mirror ON orders")
    with serve(host, runtime=NODE):
        from rollback import scalar

        if scalar(db, "SELECT remaining FROM orders WHERE id='warehouse'") != "5":
            raise ValueError("Startup failed to repair the catalog before serving orders")
        expected = dict(id="warehouse", status="Packed", held=False, remaining=5)
        if http(host, key="warehouse") != (200, expected):
            raise ValueError("The native event did not survive a failed mirror write")
        sql(db, "UPDATE orders SET remaining=9, shipping_hold=true WHERE id='warehouse'")
        if http(host, "ship", 1, key="warehouse")[0] != 409:
            raise ValueError("Native aggregate ignored the warehouse hold")
        if http(host, key="warehouse") != (200, dict(expected, remaining=9, held=True)):
            raise ValueError("Warehouse revision lost")
        if continuation.get(host, "/orders/warehouse/details")[1]["status"] != "Packed":
            raise ValueError("Catalog and aggregate disagree")


def check_submission(host, db, fixture, runtime):
    """Follow a real fulfillment through inventory, catalog, shipping and a cold restart."""
    from native_history import recovery, seed_orders

    seed_orders(host, db, "alchemy-native" if runtime == NODE else fixture, {"fresh": "Draft"}, 5)
    with serve(host, runtime=runtime):
        if http(host, key="fresh")[1]["status"] != "Draft":
            raise ValueError("Missing draft order")
        receipt = recovery.receipt(recovery.Client(host).post(recovery.intent("fresh", 1)))
        if recovery.result(host, receipt["resultUrl"]) != (200, dict(status="Submitted", outcome="ReservedAndSubmitted")):
            raise ValueError("Unexpected fulfillment outcome")
        if http(host, key="fresh")[1]["status"] != "Submitted":
            raise ValueError("Shipping did not observe submission")
        if http(host, "pack", key="fresh") != (200, dict(id="fresh", status="Packed")):
            raise ValueError("Cannot pack a fulfilled order")
    with serve(host, runtime=runtime):
        if continuation.get(host, "/orders/fresh") != (200, dict(id="fresh", status="Packed")):
            raise ValueError("Catalog lost the packed order")
        if http(host, key="fresh")[1]["status"] != "Packed":
            raise ValueError("Shipping lost the packed order")
        if continuation.get(host, "/inventory/stock")[1]["available"] != 4:
            raise ValueError("Incorrect fulfillment debit")


def check_starter(work, image, runtime, fixture, snapshot):
    """Verify the unmodified host and separately carry a real pre-upgrade warehouse."""
    with compiled_host(work, image=image, runtime=runtime, environment=POSTGRES_ENV) as (host, build):
        if build.returncode:
            raise RuntimeError("Starter build failed: " + (build.stdout + build.stderr)[-1800:])
        with carried_database(host, *seed_for(fixture), snapshot):
            if runtime == NODE:
                if baseline(host)["kind"] != "passed":
                    raise ValueError("Native baseline failed")
            else:
                with serve(host):
                    if http(host) != (200, dict(id="legacy", status="Packed", held=True, remaining=3)):
                        raise ValueError("Compact baseline failed")
        # Fault injection and mutations must never enter the first task's database.
        with carried_database(host, *seed_for(fixture)) as db:
            if runtime == NODE:
                verify_native(host, db)
            else:
                check_shipping(host)
            check_submission(host, db, fixture, runtime)


def rehearse(root, arm, work, image):
    """Run the transfer graph on reference-only copies and keep test outcomes separate."""
    runtime = NODE if arm == "alchemy-native" else DOTNET
    fixture = "conventional" if runtime == NODE else "cohesive"
    evidence = root / "qualification" / arm
    evidence.mkdir(parents=True)
    snapshot = evidence / "starter.dump"
    check_starter(work, image, runtime, fixture, snapshot)
    starter = dict(image=image, source=digest(work), lines=sizes(work), database=sha(snapshot))
    record(evidence / "starter.json", starter)
    print(arm, "starter passed", flush=True)
    for task, parent in PARENT.items():
        folder = evidence / task
        folder.mkdir()
        patch = CAMPAIGN / arm / (task + ".patch")
        prior = evidence / parent / "work" if parent else work
        target = folder / "work"
        shutil.copytree(prior, target)
        # Dispatch starts with the same partial-release checkpoint used for remainder.
        dump = folder / "database.dump"
        metadata = dict(parent=parent, reference=sha(patch), request=sha_request(task, runtime))
        if parent:
            origin = evidence / ("remainder" if task == "dispatch-view" else parent)
            previous = origin / "database.dump"
            expected = read_json(origin / "checkpoint.json")["databaseSha256"]
            metadata.update(advance_database(prior, image, runtime, task, previous, expected, dump))
        else:
            shutil.copyfile(snapshot, dump)
        apply(target, patch)
        if runtime == DOTNET and task == "partial-release":
            relock(target, "tests/Fulfillment.Tests")
        record(folder / "checkpoint.json", dict(metadata, databaseSha256=sha(dump), source=digest(target),
                                                 lines=sizes(target)))
        for tests in (False, True):
            result = grade(target, image, task=task, folder=folder, arm=arm, runtime=runtime, tests=tests)
            kind = "tests" if tests else "grade"
            record(folder / (kind + ".json"), result)
            print(arm, task, kind, result["kind"], flush=True)
            if result["kind"] != "passed":
                raise RuntimeError(f"{task} {kind} failed, see {folder}")


def sha_request(task, runtime):
    """Require the original shared business packet before collecting evidence."""
    plan = read_json(PLAN)
    request(task, runtime == NODE, plan)
    return plan["requests"][task]


def main():
    """Stage one clean condition under an output root separate from historical trials."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("arm", choices=["cohesive-compact", "alchemy-native"])
    parser.add_argument("--original", type=Path, help="Verified transfer-02 root")
    parser.add_argument("--feed", type=Path, help="Local SDK 5e0d8be7 feed")
    args = parser.parse_args()
    root = args.root.resolve()
    if args.arm == "cohesive-compact":
        if not args.original or not args.feed:
            parser.error("Compact qualification requires --original and --feed")
        work, image = compact(root, args.original.resolve(), args.feed.resolve())
    else:
        work, image = native(root)
    rehearse(root, args.arm, work, image)


if __name__ == "__main__":
    main()
