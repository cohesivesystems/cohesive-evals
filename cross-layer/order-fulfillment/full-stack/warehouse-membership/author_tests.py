"""Run the submitted membership test suites separately from independent grading."""
import argparse
from pathlib import Path

from author_database import CONNECTION, POSTGRES_ENV, carried_database
from cohesive_evals.evidence import read_json
from grade_release import DLL, command, compiled_host
from warehouse_search import warehouse_search


def partner_tests(host, work):
    """Run the submitted suite with its documented database isolation and migration settings."""
    names = ("verify-partner-membership.py", "verify-partner-access.py")
    suites = [name for name in names if (work / "tests" / name).is_file()]
    if len(suites) != 1:
        raise ValueError(f"Expected one partner membership suite, found {suites}")
    suite = suites[0]
    env = []
    if suite == "verify-partner-access.py":
        # The repeat refuses to edit staffing data unless this specific clone is selected.
        clone = "orders_partner_access_verify"
        command(host, "createdb", "--template", POSTGRES_ENV["PGDATABASE"], clone)
        env = ["env", f"PGDATABASE={clone}", f"ConnectionStrings__Orders={CONNECTION};Database={clone}",
               "WarehousePublication__Index=orders-partner-access-verify-pick-pages"]
    command(host, *env, "dotnet", DLL, "--migrate-only")
    return command(host, *env, "python3", f"tests/{suite}", check=False)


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
                with warehouse_search(host, archive=archive / "search.tar.gz", digest=seed["searchSha256"]):
                    result = partner_tests(host, work)
            print(result.stdout[-800:], result.stderr[-1400:])
            result.check_returncode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("arm", choices=("conventional", "cohesive", "cohesive-mcp"))
    args = parser.parse_args()
    run(args.root.resolve(), args.arm)
