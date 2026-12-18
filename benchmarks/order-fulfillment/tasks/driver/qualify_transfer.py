"""Build transfer starters and rehearse frozen changes without model calls."""
import argparse
from pathlib import Path
import shutil

from author_database import POSTGRES_ENV, carried_database, seed_for
from author_typescript import prepare, qualify_image
from participant import PROJECT, apply_overlay as apply, stage_native
from preview_release import baseline
from sdk_release import relock
from transfer import (DOTNET, HERE, MATCHED, NODE, PARENT, PLAN, RESTART, advance_database, compiled_host,
                      continuation, digest, grade, http, initial, read_json, record, request, serve, sha, sizes)
from transfer_inputs import check_shipping

BENCHMARK = HERE.parents[1]
CONDITIONS = BENCHMARK / "conditions"
CAMPAIGN = BENCHMARK / "campaigns/transfer-03"
SDK = "5e0d8be7"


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


def native(root, image=None):
    """Run the Domain starter tests with the supplied image or one built from the lock."""
    work = root / "initial-alchemy-native/inputs/alchemy-native"
    stage_native(work)
    return work, qualify_image(work, image)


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


def check_submission(host, db, arm, runtime):
    """Follow a real fulfillment through inventory, catalog, shipping and a cold restart."""
    from native_history import recovery, seed_catalog, seed_orders

    # Before partial release the raw starter treats --migrate as a server launch.
    if arm == "alchemy":
        seed_catalog(db, {"fresh": "Draft"}, 5)
    else:
        seed_orders(host, db, arm, {"fresh": "Draft"}, 5)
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


def check_starter(work, image, runtime, arm, snapshot):
    """Verify the unmodified host and separately carry a real pre-upgrade warehouse."""
    fixture = "conventional" if runtime == NODE else "cohesive"
    with compiled_host(work, image=image, runtime=runtime, environment=POSTGRES_ENV) as (host, build):
        if build.returncode:
            raise RuntimeError("Starter build failed: " + (build.stdout + build.stderr)[-1800:])
        with carried_database(host, *seed_for(fixture), snapshot):
            if runtime == NODE:
                if baseline(host)["kind"] != "passed":
                    raise ValueError(f"{arm} baseline failed")
            else:
                with serve(host):
                    if http(host) != (200, dict(id="legacy", status="Packed", held=True, remaining=3)):
                        raise ValueError("Compact baseline failed")
        # Fault injection and mutations must never enter the first task's database.
        with carried_database(host, *seed_for(fixture)) as db:
            if arm == "alchemy-native":
                verify_native(host, db)
            elif runtime == DOTNET:
                check_shipping(host)
            check_submission(host, db, arm if runtime == NODE else fixture, runtime)


def apply_change(work, arm, task):
    """Apply the native or compact reference, or verify and replay the archived raw SQL edit."""
    if arm == "alchemy":
        # Dispatch shares partial release with cancellation and never inherits the cancellation edit.
        archive = continuation.RUN if task == "partial-release" else continuation.RUN / task
        folder = archive / arm
        continuation.restore_patch(work, folder)
        return sha(folder / "submission.patch")
    patch = CAMPAIGN / arm / (task + ".patch")
    apply(work, patch)
    return sha(patch)


def rehearse(root, arm, work, image):
    """Run the transfer graph on isolated copies and keep test outcomes separate."""
    runtime = DOTNET if arm == "cohesive-compact" else NODE
    if runtime == NODE and digest(work) != read_json(MATCHED)["sources"][arm]:
        raise ValueError(f"Initial source drift for {arm}")
    evidence = root / "qualification" / arm
    evidence.mkdir(parents=True)
    snapshot = evidence / "starter.dump"
    check_starter(work, image, runtime, arm, snapshot)
    starter = dict(image=image, source=digest(work), lines=sizes(work), database=sha(snapshot))
    record(evidence / "starter.json", starter)
    print(arm, "starter passed", flush=True)
    for task, parent in PARENT.items():
        folder = evidence / task
        folder.mkdir()
        prior = evidence / parent / "work" if parent else work
        target = folder / "work"
        shutil.copytree(prior, target)
        # Dispatch starts with the same partial-release checkpoint used for remainder.
        dump = folder / "database.dump"
        metadata = dict(parent=parent, request=sha_request(task, runtime))
        if parent:
            origin = evidence / ("remainder" if task == "dispatch-view" else parent)
            previous = origin / "database.dump"
            expected = read_json(origin / "checkpoint.json")["databaseSha256"]
            metadata.update(advance_database(prior, image, runtime, task, previous, expected, dump))
        else:
            shutil.copyfile(snapshot, dump)
        metadata["reference"] = apply_change(target, arm, task)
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
    parser.add_argument("arm", choices=["cohesive-compact", "alchemy", "alchemy-native"])
    parser.add_argument("--frozen-image", action="store_true", help="Use the local transfer-03 Node image by digest")
    parser.add_argument("--original", type=Path, help="Verified transfer-02 root")
    parser.add_argument("--feed", type=Path, help="Local SDK 5e0d8be7 feed")
    args = parser.parse_args()
    root = args.root.resolve()
    if args.arm == "cohesive-compact":
        if args.frozen_image:
            parser.error("--frozen-image only applies to TypeScript")
        if not args.original or not args.feed:
            parser.error("Compact qualification requires --original and --feed")
        work, image = compact(root, args.original.resolve(), args.feed.resolve())
    else:
        image = read_json(MATCHED)["images"][args.arm] if args.frozen_image else None
        if args.arm == "alchemy":
            inputs, image = prepare(args.arm, root / "initial-alchemy", image=image)
            work = inputs / args.arm
        else:
            work, image = native(root, image)
    rehearse(root, args.arm, work, image)


if __name__ == "__main__":
    main()
