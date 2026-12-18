"""Run a submitted publication test project on its own restored warehouse, outside official grades."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tasks/publication-telemetry"))
from checkpoint import DOTNET, carried_database, command, compiled_host, read_json, sql
from grade_release import DLL


def replay(root, trial, *, pass_dll=None, work=None, project=None, extra_args=(), preparation="vacuum-analyze"):
    """Build the untouched submission and run the selected or sole test executable with explicit restore preparation for diagnostic comparisons."""
    statements = {"restore": None, "analyze": "ANALYZE;", "vacuum": "VACUUM;", "vacuum-analyze": "VACUUM ANALYZE;"}
    statement = statements[preparation]
    parent = root / "stages/cohesive-mcp/evidence/cohesive-mcp"
    prior = read_json(parent / "checkpoint.json")
    work = work or root / "runs" / f"gpt-6.2-sol-publication-telemetry-{trial}-cohesive-mcp" / "work"
    if trial == "control":
        work = root / "control"
    if project is None:
        project, = (work / "tests").rglob("*.csproj")
    with compiled_host(work, runtime=DOTNET) as (host, build):
        build.check_returncode()
        with carried_database(host, parent / "database.dump", prior["databaseSha256"]) as db:
            if statement:
                sql(db, statement)
            # The test launch contract uses the workspace root for relative application paths.
            compiled = command(host, "dotnet", "build", str(project.relative_to(work)), check=False, timeout=100)
            if compiled.returncode:
                return compiled
            executable = project.parent.relative_to(work) / "bin/Debug/net10.0" / (project.stem + ".dll")
            if pass_dll is None:
                pass_dll = trial in ("3", "4")
            args = ["/tmp/work/" + DLL] if pass_dll else []
            return command(host, "dotnet", str(executable), *args, *extra_args, check=False, timeout=100)


if __name__ == "__main__":
    result = replay(Path(sys.argv[1]), sys.argv[2])
    print(result.stdout, result.stderr)
    sys.exit(result.returncode)
