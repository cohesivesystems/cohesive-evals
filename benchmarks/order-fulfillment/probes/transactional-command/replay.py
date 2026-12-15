"""Replay one passing cancellation with a local command adapter, then force a credit refusal."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tasks/driver"))
from transfer import (CANCELLATION, DOTNET, POSTGRES_ENV, carried_database, command, compiled_host,
                      continuation, digest, grade, http, read_json, record, serve, sha, sizes)

SLOT = "codex-remainder-3-map"
APP = Path("src/Fulfillment.Application")


def rollback(work, folder, image):
    """Force the second transition to reject, checking status and durable state after restart."""
    handler = work / APP / "RemainderCancellation.cs"
    source = handler.read_text()
    credit = "new StockQuantity(state.CancelledQuantity)"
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
        rollback(work, folder, image)
        report["rejectedCreditRollback"] = "passed"
        record(output, report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    replay(args.root.resolve(), args.output)
