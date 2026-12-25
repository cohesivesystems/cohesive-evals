"""Replay submitted integration tests in isolation, separate from the unmodified external grader."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tasks/publication-telemetry"))
from checkpoint import DOTNET, carried_database, command, compiled_host, read_json, sql
from grade_release import DLL


def replay(root, trial, decompress=False):
    """Use clean application and store copies. Optionally diagnose the compressed-request test doubles."""
    parent = root / "stages/cohesive-mcp/evidence/cohesive-mcp"
    prior = read_json(parent / "checkpoint.json")
    work = root / "runs" / f"gpt-6.2-sol-publication-telemetry-{trial}-cohesive-mcp" / "work"
    project = "tests/Warehouse.Publication.Tests"
    with compiled_host(work, runtime=DOTNET) as (host, build):
        build.check_returncode()
        if decompress:
            builder, app = {1: ("doubles", "server"), 2: ("builder", "doubles")}[trial]
            pattern = f"/await using var {app} = {builder}.Build();/"
            command(host, "sed", "-i", "-e", pattern + f"i {builder}.Services.AddRequestDecompression();",
                    "-e", pattern + f"a {app}.UseRequestDecompression();", project + "/Program.cs")
        with carried_database(host, parent / "database.dump", prior["databaseSha256"]) as db:
            sql(db, "VACUUM ANALYZE;")
            args = ["--", "/tmp/work/" + DLL] if trial in (1, 2, 3) else []
            return command(host, "dotnet", "run", "--project", project, *args, check=False, timeout=100)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("trial", type=int, choices=range(1, 6))
    parser.add_argument("--decompress", action="store_true", help="Diagnostic only for trials 1 and 2")
    options = parser.parse_args()
    result = replay(options.root, options.trial, options.decompress)
    print(result.stdout, result.stderr)
    sys.exit(result.returncode)
