"""Qualify step-one repairs and freeze each arm's partially shipped order for the remainder task."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "driver"))
from author_database import carried_database
from grade_release import DLL, command, compiled_host, exercise, http, serve
from participant import files


def migrate(database):
    """Apply the released mapping's additive migration to the restored Cohesive database."""
    with (ROOT / "partial-release/migrate.sql").open("rb") as stream:
        subprocess.run(["docker", "exec", "-i", database, "psql", "-U", "postgres", "-d", "orders",
                        "-v", "ON_ERROR_STOP=1"], stdin=stream, check=True)


def prepare(roots, output, arm):
    """Carry each submitted source delta and database forward, then independently verify the intervention."""
    evidence = ROOT / "driver/evidence/partial-release-01" / arm
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    shutil.copytree(roots / arm, work)
    frozen = json.loads((evidence / "dispatch.json").read_text())
    if files(work) != frozen["source"]:
        raise ValueError("Starting sources differ from the participant's recorded manifest")
    patches = [evidence / "submission.patch"]
    if arm != "conventional":
        patches.append(ROOT / "partial-release/host.patch")
    for patch in patches:
        if patch.stat().st_size:
            subprocess.run(["git", "apply", str(patch)], cwd=work, check=True)
    archive = evidence / "database.dump"
    digest = json.loads((evidence / "checkpoint.json").read_text())["databaseSha256"]
    with compiled_host(work) as (host, build):
        if build.returncode:
            raise RuntimeError(build.stdout + build.stderr)
        # Grade on a disposable clone before making the snapshot to be handed to the next author.
        with carried_database(host, archive, digest) as db:
            if arm != "conventional":
                migrate(db)
                migrate(db)
            result = exercise(host, ["--migrate-only=true"] if arm == "conventional" else None)
            if result["failures"]:
                raise AssertionError(result)
        carried = output / "database.dump"
        with carried_database(host, archive, digest, carried) as db:
            if arm != "conventional":
                migrate(db)
            seed = dict(orders=[], inventory=[dict(sku="widget", available=7)],
                        reservations=[dict(id="res-legacy", orderId="legacy", sku="widget", quantity=3)])
            command(host, "sh", "-ec", 'printf "%s" "$1" >/tmp/lines.json', "sh", json.dumps(seed))
            command(host, "env", "FULFILLMENT_SETUP=1", "dotnet", DLL, "--seed", "/tmp/lines.json")
            with serve(host):
                if http(host, "release-quantity", 2)[0] != 200 or http(host, "ship", 1)[0] != 200:
                    raise AssertionError("Failed to partially ship the existing order")
            with serve(host):
                expected = dict(id="legacy", status="Packed", held=True, remaining=2, released=1)
                if http(host) != (200, expected):
                    raise AssertionError("Carried partial shipment failed the restart check")
                details = json.loads(command(host, "curl", "-fsS", "http://127.0.0.1:5088/orders/legacy/details").stdout)
                if details["reservations"] != [dict(id="res-legacy", sku="widget", quantity=3, availableStock=7)]:
                    raise AssertionError(details)
    report = dict(arm=arm, inputDatabaseSha256=digest, patches=[
        dict(name=p.name, sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in patches],
        releaseChecks=result["passed"], shipping=expected, details=details,
        databaseSha256=hashlib.sha256(carried.read_bytes()).hexdigest(), source=files(work))
    (output / "checkpoint.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roots", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("arm", choices=("conventional", "cohesive", "cohesive-mcp"))
    args = parser.parse_args()
    prepare(args.roots.resolve(), args.output.resolve(), args.arm)
