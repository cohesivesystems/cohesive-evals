"""Qualify service diagnostics and optional PostgreSQL preparation on isolated #355 copies."""
import argparse
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from author_database import CONNECTION, carried_database
from check_pause import check
from cohesive_evals.evidence import dump, read_json
from export_trial import DATA as ORIGINAL, ORDER
from grade_release import command, compiled_host, DLL, PROJECT
from mounts import extract_tool
from sdk_release import checked, relock
from stage_sdk import change_sdk
from study import IMAGE
from trial import apply
from verify_membership import query
from verify_pause import CHECKPOINT, tool_digest

DATA = ORIGINAL / "registration"
SDK = read_json(DATA / "sdk.json")
RESULTS = "0001051aaadd2d47c3b76ecc83b3aaaadeca0a2ae33fdd9ea5d9d1bd2e231286"
# Only these two hosts reached service readiness on the original SDK.
PREPARE = ("1-cli", "2-source")


def stage(source, work, feed, slot):
    """Verify the original tree and relock a copy with only the documented preflight edits."""
    rows = read_json(checked(ORIGINAL / "results.json", RESULTS))
    expected = next(row["tree"] for row in rows if row["slot"] == slot)
    if tool_digest(source) != expected:
        raise ValueError(f"Submission drift in {slot}")
    shutil.copytree(source, work)
    apply(work, DATA / "registration.patch")
    if slot in PREPARE:
        apply(work, DATA / (slot + ".patch"))
    change_sdk(work, feed, SDK)
    project = work / "Development/Fulfillment.Development.csproj"
    project.write_text(project.read_text().replace(SDK["previous"], SDK["revision"][:8]))
    relock(work, "Development")
    shutil.copyfile(feed / "dependency-manifest.json", work / "dependency-manifest.json")
    extract_tool(feed, "Cohesive.Sdk.Cli", work / "tool")
    return expected


def offline(host):
    """Compare the application's export report to the CLI before any database exists."""
    result = check(host)
    snapshot = "artifacts/development.json"
    before = command(host, "sha256sum", snapshot).stdout
    run = command(host, "dotnet", "run", "--project", "Development", "--", "/tmp/work", check=False)
    prefix = "cohesive.check/v1 "
    reports = [json.loads(line.removeprefix(prefix)) for line in run.stdout.splitlines() if line.startswith(prefix)]
    if result.get("build") != "passed" or reports != [result["checks"]] or run.returncode != result["exit"]:
        raise RuntimeError((result, (run.stdout + run.stderr)[-650:]))
    after = command(host, "sha256sum", snapshot).stdout
    return dict(cli=result, exportExit=run.returncode, refreshed=before != after)


def migration(host, archive):
    """Prepare the authored delivery command read-only, then independently try the actual migration."""
    seed = read_json(archive / "checkpoint.json")
    with carried_database(host, archive / "database.dump", seed["databaseSha256"]) as db:
        table = "SELECT to_regclass('public.cohesive_partner_commitment_policies') IS NOT NULL"
        before = query(db, table)
        target = CONNECTION + ";Options=-c default_transaction_read_only=on"
        check_run = command(host, "env", f"ConnectionStrings__Validation={target}",
                            "dotnet", "tool/Cohesive.Sdk.Cli.dll", "check", "--project",
                            f"{PROJECT}/Fulfillment.Application.csproj", check=False)
        preflight = json.loads(check_run.stdout)
        after = query(db, table)
        if before != "f" or after != before:
            raise RuntimeError("Unexpected policy table before migration")
        # This is the first write-capable invocation. Preserve the original PostgreSQL failure.
        statuses = []
        for _ in range(2):
            run = command(host, "dotnet", DLL, "--migrate-only", check=False)
            if run.returncode:
                if "42601" not in run.stderr:
                    raise RuntimeError(run.stderr[-750:])
                statuses.append("42601")
                break
            statuses.append("passed")
        return dict(cli=dict(exit=check_run.returncode, **preflight), tableBefore=before == "t",
                    tableAfterPrepare=after == "t", migrations=statuses, tableAfterMigration=query(db, table) == "t")


def main():
    """Run the requested cases once without altering any submitted files or first grades."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "feed", "archive", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("slots", nargs="*")
    args = parser.parse_args()
    checked(args.archive / "checkpoint.json", CHECKPOINT)
    args.output.mkdir(parents=True, exist_ok=True)
    for slot in args.slots or ORDER:
        if slot not in ORDER:
            parser.error("Unknown slot")
        path = args.output / (slot + ".json")
        if path.exists():
            raise FileExistsError(path)
        with TemporaryDirectory() as scratch:
            work = Path(scratch) / "app"
            tree = stage(args.source / slot, work, args.feed, slot)
            with compiled_host(work, image=IMAGE) as (host, build):
                if build.returncode:
                    raise RuntimeError(build.stdout[-1000:] + build.stderr[-300:])
                result = dict(tree=tree, revision=SDK["revision"], offline=offline(host))
                if slot in PREPARE:
                    result["validation"] = migration(host, args.archive)
            dump(path, result)
            print(slot, result["offline"]["cli"]["exit"], result.get("validation", {}).get("migrations"), flush=True)


if __name__ == "__main__":
    main()
