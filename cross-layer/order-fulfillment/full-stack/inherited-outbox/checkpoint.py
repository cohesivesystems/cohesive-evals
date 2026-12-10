"""Admit the deployed outbox only after its existing index subscriber survives a paired-store restore."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "reassignment"))
from verify_moves import (OLD, NEW, app, carried_database, change, compiled_host, equal,
                          eventually, request, serve, sql, wanted, warehouse_search)
from participant import files
from sdk_release import checked


def cell(database, query):
    """Inspect one scalar in the disposable warehouse to establish an independent receipt barrier."""
    return subprocess.check_output(["docker", "exec", database, "psql", "-U", "postgres", "-d", "orders",
                                    "-At", "-v", "ON_ERROR_STOP=1", "-c", query], text=True).strip()


def native_sdk(work, feed):
    """Verify the published package manifest, substitute matching SDK dependencies and restore offline."""
    manifest = checked(feed / "dependency-manifest.json", (HERE / "sdk.sha256").read_text().strip())
    release = json.loads(manifest.read_text())
    packages = {entry["file"]: entry["sha256"] for entry in release["packages"]}
    old = "0.1.0-eval.f49c3951"
    new = release["packageVersion"]
    for package in (work / "packages").glob("*." + old + ".nupkg"):
        replacement = package.name.replace(old, new)
        shutil.copyfile(checked(feed / replacement, packages[replacement]), package.with_name(replacement))
        package.unlink()
    project = work / "src/Fulfillment.Application/Fulfillment.Application.csproj"
    project.write_text(project.read_text().replace(old, new))
    # Keep machine-specific NuGet paths out of the files hashed and handed to the author.
    with TemporaryDirectory() as scratch:
        subprocess.run([
            "dotnet", "restore", str(project), "--force-evaluate",
            "--packages", str(Path(scratch) / "packages"),
            "--artifacts-path", str(Path(scratch) / "artifacts"),
        ], cwd=work, check=True)


def prepare(previous, output, arm, sdk):
    """Capture a clean deployed database and validate rollback, delivery and independent pages on a disposable copy."""
    prior = json.loads((previous / "checkpoint.json").read_text())
    work = output / "work"
    shutil.copytree(previous / "work", work, ignore=shutil.ignore_patterns("bin", "obj", ".git"))
    if arm != "conventional":
        native_sdk(work, sdk)
    subprocess.run(["git", "apply", str(HERE / "index-reader.patch")], cwd=work, check=True)
    for name in ("starting-contract.md", "deployed.sql"):
        shutil.copyfile(HERE / name, work / name)
    archive = output / "database.dump"
    search = output / "search.tar.gz"
    shutil.copyfile(checked(previous / "search.tar.gz", prior["searchSha256"]), search)
    with compiled_host(work) as (host, build):
        if build.returncode:
            raise RuntimeError(build.stdout + build.stderr)
        with carried_database(host, previous / "database.dump", prior["databaseSha256"], archive) as db:
            sql(db, (HERE / "deployed.sql").read_text())
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        with carried_database(host, archive, digest) as db, warehouse_search(host, archive=search, digest=prior["searchSha256"]), serve(host):
            idle = request(host, "/warehouse-pick-pages/_doc/H")[1]["_version"]
            change(db, OLD, NEW, rollback=True)
            equal("rollback-published-no-event", "0", cell(db, "SELECT count(*) FROM warehouse_line_events"))
            change(db, OLD, NEW)
            eventually("index-consumed", lambda: cell(db, "SELECT count(*) FROM index_line_receipts"), "1")
            for site in ("A", "B"):
                eventually("move-updated-" + site, lambda: app(host, "/locations/" + site + "/pick-list")[1], wanted(site, True))
            equal("stored-before-after", "P020:P001", cell(db, "SELECT (previous_line->>'order_id')||':'||(current_line->>'order_id') FROM warehouse_line_events"))
            equal("quiet-index-version", idle, request(host, "/warehouse-pick-pages/_doc/H")[1]["_version"])
    result = dict(arm=arm, databaseSha256=digest, searchSha256=prior["searchSha256"],
                  source=files(work), inputDatabaseSha256=prior["databaseSha256"],
                  admitted={"rolledBackEvents": 0, "committedEvents": 1, "indexReceipts": 1, "pages": ["A", "B"], "unchangedVersionH": idle})
    (output / "checkpoint.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("previous", "output", "sdk"):
        parser.add_argument(name, type=Path)
    parser.add_argument("arm", choices=("conventional", "cohesive", "cohesive-mcp"))
    args = parser.parse_args()
    prepare(args.previous.resolve(), args.output.resolve(), args.arm, args.sdk.resolve())
