"""Run the submitted membership test suites separately from independent grading."""
import argparse
from pathlib import Path

from author_database import CONNECTION, POSTGRES_ENV, carried_database
from cohesive_evals.evidence import read_json
from grade_release import DLL, command, compiled_host
from warehouse_search import warehouse_search


APPROVAL_DATABASES = {
    "verify-manual-partner-recovery.py": "orders_manual_recovery_verify",
    "verify-approved-partner-recovery.py": "orders_approval_regression",
    "verify-partner-approved-recovery.py": "orders_approval_regression",
    "verify-supervised-recovery.py": "orders_supervisor_regression",
    "verify-partner-recovery-approval.py": "orders_approval_verify",
    "verify-partner-approval.py": "orders_dual_recovery_verify",
}


def partner_tests(host, work, *, supervised=False, approval_database=None):
    """Run the submitted suite with its documented database isolation and migration settings."""
    # The regression scripts require specific clone names and derive the index from them.
    membership = {
        "verify-partner-membership.py": None,
        "verify-partner-access.py": "orders_partner_access_verify",
    }
    candidates = APPROVAL_DATABASES if supervised else membership
    suites = [name for name in candidates if (work / "tests" / name).is_file()]
    if len(suites) != 1:
        raise ValueError(f"Expected one partner suite, found {suites}")
    suite = suites[0]
    clone = approval_database or candidates[suite]
    env = []
    if clone:
        command(host, "createdb", "--template", POSTGRES_ENV["PGDATABASE"], clone)
        env = ["env", f"PGDATABASE={clone}", f"ConnectionStrings__Orders={CONNECTION};Database={clone}",
               f"WarehousePublication__Index={clone.replace('_', '-')}-pick-pages"]
    command(host, *env, "dotnet", DLL, "--migrate-only")
    return command(host, *env, "python3", f"tests/{suite}", check=False)


def run(root, arm, suite="membership", *, approval_database=None):
    """Build locked sources in a disconnected host and run each documented focused test command."""
    work = root / "submitted" / arm
    archive = root / "stage/evidence" / arm
    seed = read_json(archive / "checkpoint.json")
    with compiled_host(work, environment=POSTGRES_ENV, image=seed["authorImage"]) as (host, build):
        if build.returncode:
            print(build.stdout[-1800:])
            build.check_returncode()
        if arm != "cohesive-mcp" or suite == "offline":
            result = command(host, "dotnet", "build", "tests/Fulfillment.Tests", "-p:RestoreLockedMode=true",
                             check=False)
            if result.returncode:
                print(result.stdout[-1800:])
                result.check_returncode()
        if suite == "offline":
            result = command(host, "dotnet", "run", "--project", "tests/Fulfillment.Tests", "--no-build", check=False)
            print(result.stdout[-800:], result.stderr[-1400:])
            result.check_returncode()
            return
        with carried_database(host, archive / "database.dump", seed["databaseSha256"]):
            if arm == "conventional":
                result = command(host, "dotnet", "run", "--project", "tests/Fulfillment.Tests", "--no-build",
                                 "--", "--partner-only", check=False)
            else:
                with warehouse_search(host, archive=archive / "search.tar.gz", digest=seed["searchSha256"]):
                    result = partner_tests(host, work, supervised=suite == "supervised",
                                           approval_database=approval_database)
            print(result.stdout[-800:], result.stderr[-1400:])
            result.check_returncode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("arm", choices=("conventional", "cohesive", "cohesive-mcp"))
    parser.add_argument("--suite", choices=("membership", "offline", "supervised"), default="membership")
    # Independent submissions used the same script name but require different disposable clones.
    clones = set(APPROVAL_DATABASES.values()) | {"orders_partner_approval_verify"}
    parser.add_argument("--approval-database", choices=sorted(clones),
                        help="Disposable database required by the submitted approval suite")
    args = parser.parse_args()
    if args.approval_database and args.suite != "supervised":
        parser.error("--approval-database requires the supervised suite")
    if args.suite != "membership" and args.arm == "conventional":
        parser.error("The conventional membership test already includes two-person recovery")
    run(args.root.resolve(), args.arm, args.suite, approval_database=args.approval_database)
