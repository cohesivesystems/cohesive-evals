"""Qualify cancellation with the local adapter or the packaged atomic process."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tasks/driver"))
from command_inputs import qualify
from qualify_transfer import apply
from sdk_release import upgrade
from transfer import (CANCELLATION, DOTNET, POSTGRES_ENV, carried_database, command, compiled_host,
                      continuation, digest, grade, http, read_json, record, serve, sha, sizes)

SLOT = "codex-remainder-3-map"
APP = Path("src/Fulfillment.Application")


def rollback(work, folder, image, credit):
    """Force the second transition to reject, checking status and durable state after restart."""
    handler = work / APP / "RemainderCancellation.cs"
    source = handler.read_text()
    if source.count(credit) != 1:
        raise ValueError("Expected exactly one credit step")
    handler.write_text(source.replace(credit, "new StockQuantity(0)"))
    with compiled_host(work, image=image, runtime=DOTNET, environment=POSTGRES_ENV) as (host, build):
        build.check_returncode()
        with carried_database(host, folder / "database.dump", read_json(folder / "checkpoint.json")["databaseSha256"]):
            command(host, *DOTNET.program, "--migrate")
            with serve(host):
                if http(host, "cancel-remainder")[0] != 409:
                    raise AssertionError("A refused inventory credit must fail the command")
            with serve(host):
                expected = dict(id="legacy", status="Packed", shipped=1, cancelled=0, outstanding=2)
                if continuation.get(host, "/orders/legacy/reservation-balance") != (200, expected):
                    raise AssertionError("The order change survived a refused credit")
                if continuation.get(host, "/inventory/widget")[1]["available"] != 7:
                    raise AssertionError("Stock changed after a refused credit")
                if http(host) != (200, dict(id="legacy", status="Packed", held=True, remaining=2, released=1)):
                    raise AssertionError("Shipping state was not restored")


def verify(work, folder, image, report):
    """Run the independent schedules and submitted tests, rejecting setup or behavioral failures."""
    for tests in (False, True):
        observed = grade(work, image, task="remainder", folder=folder, arm="cohesive-compact",
                         runtime=DOTNET, tests=tests)
        if observed["kind"] != "passed":
            raise RuntimeError(str(observed)[:1800])
        if tests:
            report["tests"] = observed["kind"]
        else:
            report["scenarios"] = [s["scenario"] for s in observed["scenarios"]]
        print("tests" if tests else "grade", "passed", flush=True)


def inspect_service(work, folder, image, output, release, report):
    """Validate registered metadata with the SDK in a disposable copy and preserve both documents."""
    probe = release / "inspect.cs.txt"
    report["inspectionPatch"] = sha(probe)
    with TemporaryDirectory() as temp:
        copy = Path(temp) / "work"
        shutil.copytree(work, copy)
        program = copy / APP / "Program.cs"
        source = program.read_text()
        if source.count("await app.RunAsync();") != 1:
            raise ValueError("Missing inspection entry point")
        program.write_text(source.replace("await app.RunAsync();", probe.read_text()))
        with compiled_host(copy, image=image, runtime=DOTNET, environment=POSTGRES_ENV) as (host, build):
            if build.returncode:
                raise RuntimeError(f"Inspection build failed: {build.stdout[-1800:]} {build.stderr[-400:]}")
            with carried_database(host, folder / "database.dump", report["starters"]["remainder"]["database"]):
                command(host, *DOTNET.program, "--migrate")
                result = command(host, *DOTNET.program, check=False)
                if result.returncode:
                    raise RuntimeError(f"Inspection failed: {result.stderr[-1500:]}")
                for kind in ("service", "process"):
                    document = output / f"{kind}.json"
                    document.write_text(command(host, "cat", f"/tmp/{kind}.json").stdout)
                    report[f"{kind}Document"] = sha(document)


def atomic(root, output, feed, *, prepared=False, declarative=False, service=False):
    """Stage clean compact starters and qualify a separate reference copy without author calls."""
    campaign = HERE.parents[1] / "campaigns/atomic-01"
    typed = campaign.with_name("atomic-02")
    mappings = campaign.with_name("atomic-03")
    declarative = declarative or service
    release = typed if prepared else campaign
    if declarative:
        release = campaign.with_name("atomic-04") if service else mappings
    manifest = release / "dependency-manifest.json"
    plan = read_json(CANCELLATION)
    image = plan["images"]["dotnet"]
    report = dict(sdk=read_json(manifest)["sourceRevision"], manifest=sha(manifest),
                  patch=sha(campaign / "remainder.patch"), image=image, starters={})
    output.mkdir(parents=True, exist_ok=False)
    for task, pin in plan["independent"].items():
        source = root / "inputs" / task
        folder = output / "inputs" / task
        if digest(source / "fixture") != pin["sources"]["fixture"] or sha(source / "database.dump") != pin["database"]:
            raise ValueError(f"Unverified transfer-05 input for {task}")
        work = folder / "fixture"
        shutil.copytree(source / "fixture", work)
        shutil.copyfile(source / "database.dump", folder / "database.dump")
        record(folder / "checkpoint.json", {"databaseSha256": pin["database"]})
        upgrade(work, feed, plan["sdk"][:8], report["manifest"], include_tests=True)
        report["starters"][task] = dict(source=digest(work), database=pin["database"])
    shutil.copytree(output / "inputs/partial-release/fixture", output / "dotnet/cohesive-compact")
    qualify(output, plan)
    folder = output / "inputs/remainder"
    work = output / "qualification/cohesive-compact/remainder/work"
    shutil.copytree(folder / "fixture", work)
    apply(work, campaign / "remainder.patch")
    if prepared or declarative:
        prior = read_json(campaign / "results.json")
        if prior["patch"] != report["patch"]:
            raise ValueError("Original cancellation reference changed")
        report["before"] = sizes(work)
        report["hostPatch"] = sha(typed / "host.patch")
        apply(work, typed / "host.patch")
    if declarative:
        if report["hostPatch"] != read_json(typed / "results.json")["hostPatch"]:
            raise ValueError("Prepared host changed")
        report["before"] = sizes(work)
        report["cancellationPatch"] = sha(mappings / "cancellation.patch")
        apply(work, mappings / "cancellation.patch")
    if service:
        if report["cancellationPatch"] != read_json(mappings / "results.json")["cancellationPatch"]:
            raise ValueError("Declarative reference changed")
        report["before"] = sizes(work)
        report["servicePatch"] = sha(release / "service.patch")
        apply(work, release / "service.patch")
    report["application"] = sizes(work)
    report["source"] = digest(work)
    if service:
        inspect_service(work, folder, image, output, release, report)
    verify(work, folder, image, report)
    # Fault injection must never contaminate a starter or the qualified reference.
    with TemporaryDirectory() as temp:
        fault = Path(temp) / "work"
        shutil.copytree(work, fault)
        quantity = "reservation.Remaining" if declarative else "rows[0].Remaining"
        rollback(fault, folder, image, f"new StockQuantity({quantity})")
    report["rejectedCreditRollback"] = "passed"
    record(output / "results.json", report)


def replay(root, output):
    """Validate the original source and replay the adaptation without altering benchmark evidence."""
    slot = root / "transfer" / SLOT
    frozen = read_json(HERE.parents[1] / "campaigns/transfer-05/results.json")
    result = next(r for r in frozen["slots"] if r["id"] == SLOT)
    plan = read_json(CANCELLATION)
    image = plan["images"]["dotnet"]
    folder = slot / "stage/evidence/map"
    patch = slot / "evidence/submission.patch"
    source = slot / "trees/map/work"
    if digest(source) != result["source"] or sha(patch) != result["patch"]:
        raise ValueError("Original submission changed")
    if sha(folder / "database.dump") != plan["independent"]["remainder"]["database"]:
        raise ValueError("Original warehouse changed")
    with TemporaryDirectory() as temp:
        work = Path(temp) / "work"
        shutil.copytree(source, work)
        subprocess.run(["git", "apply", str(patch)], cwd=work, check=True)
        handler = work / APP / "RemainderCancellation.cs"
        if sha(handler) != sha(HERE / "Before.cs"):
            raise ValueError("Original handler changed")
        report = dict(slot=SLOT, sdk=plan["sdk"], patch=result["patch"], before=sizes(work))
        shutil.copyfile(HERE / "After.cs", handler)
        report["application"] = sizes(work)
        shutil.copyfile(HERE / "LocalCommands.cs", work / APP / "LocalCommands.cs")
        report["withAdapter"] = sizes(work)
        verify(work, folder, image, report)
        rollback(work, folder, image, "new StockQuantity(state.CancelledQuantity)")
        report["rejectedCreditRollback"] = "passed"
        record(output, report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--atomic-feed", type=Path, help="Use the pinned atomic SDK and a fresh output directory")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--declarative", action="store_true", help="Qualify singleton reads and declarative HTTP responses")
    mode.add_argument("--service", action="store_true", help="Inspect and qualify the atomic POST Service")
    mode.add_argument("--prepared", action="store_true", help="Compare the typed host against the original atomic reference")
    args = parser.parse_args()
    if (args.prepared or args.declarative or args.service) and not args.atomic_feed:
        parser.error("Host comparisons require --atomic-feed")
    if args.atomic_feed:
        atomic(args.root.resolve(), args.output.resolve(), args.atomic_feed.resolve(),
               prepared=args.prepared, declarative=args.declarative, service=args.service)
    else:
        replay(args.root.resolve(), args.output)
