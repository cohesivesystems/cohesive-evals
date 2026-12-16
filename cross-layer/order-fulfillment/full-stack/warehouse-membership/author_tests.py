"""Run the three submitted membership test suites separately from independent grading."""
import argparse
from pathlib import Path

from author_database import POSTGRES_ENV, carried_database
from cohesive_evals.evidence import read_json
from grade_release import DLL, command, compiled_host
from warehouse_search import warehouse_search


def run(root, arm):
    """Build locked sources in a disconnected host and run each documented focused test command."""
    work = root / "submitted" / arm
    archive = root / "stage/evidence" / arm
    seed = read_json(archive / "checkpoint.json")
    with compiled_host(work, environment=POSTGRES_ENV, image=seed["authorImage"]) as (host, build):
        if build.returncode:
            print(build.stdout[-1800:])
            build.check_returncode()
        with carried_database(host, archive / "database.dump", seed["databaseSha256"]):
            if arm != "cohesive-mcp":
                result = command(host, "dotnet", "build", "tests/Fulfillment.Tests", "-p:RestoreLockedMode=true",
                                 check=False)
                if result.returncode:
                    print(result.stdout[-1800:])
                    result.check_returncode()
            if arm == "conventional":
                result = command(host, "dotnet", "run", "--project", "tests/Fulfillment.Tests", "--no-build",
                                 "--", "--partner-only", check=False)
            else:
                # Each run already has its own disposable copy of the original orders database.
                with warehouse_search(host, archive=archive / "search.tar.gz", digest=seed["searchSha256"]):
                    command(host, "dotnet", DLL, "--migrate-only")
                    result = command(host, "python3", "tests/verify-partner-membership.py", check=False)
            print(result.stdout[-800:], result.stderr[-1400:])
            result.check_returncode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("arm", choices=("conventional", "cohesive", "cohesive-mcp"))
    args = parser.parse_args()
    run(args.root.resolve(), args.arm)
