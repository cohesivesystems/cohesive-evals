"""Run one warehouse read-budget qualification in an isolated application, PostgreSQL and search cluster."""
import argparse
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
TASKS = HERE.parent
sys.path[:0] = [str(TASKS / name) for name in ("search-cutover", "driver", "ranked", "remainder", "historical")]
sys.path.insert(0, str(TASKS.parents[2]))

from author_database import IMAGE as POSTGRES_IMAGE, POSTGRES_ENV, carried_database
from grade_release import DOTNET, command, compiled_host
from incremental import exercise, seed
from qualify import WrongObservation, sql
from transfer import NODE, digest, read_json, record, sha
from warehouse_search import warehouse_search, IMAGE as SEARCH_IMAGE
from cohesive_evals.harness.sandbox import SDK


def qualify(work, parent, arm, mode):
    """Build on a verified import database, apply the candidate migration and run the live grade."""
    prior = read_json(parent / "checkpoint.json")
    cohesive = arm == "cohesive-mcp"
    runtime = DOTNET if cohesive else NODE
    options = {} if cohesive else dict(image=prior["image"], environment=dict(
        POSTGRES_ENV, HOME="/tmp", npm_config_offline="true"))
    with compiled_host(work, runtime=runtime, **options) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1600:])
        with carried_database(host, parent / "database.dump", prior["databaseSha256"]) as db:
            seed(db, cohesive)
            # Only the C# reference applies its inherited migrations on application startup.
            for _ in range(2):
                if not cohesive or mode == "candidate":
                    migration = command(host, *runtime.program, "--migrate", check=False)
                    if migration.returncode:
                        return dict(kind="migration", detail=migration.stderr[-1000:])
                if mode != "candidate":
                    sql(db, (HERE / "indexes.sql").read_text())
            if mode == "stale":
                if cohesive:
                    raise ValueError("This negative control targets the TypeScript reference")
                sql(db, "DROP TRIGGER pick_line_change ON picking_line")
            with warehouse_search(host):
                try:
                    return exercise(host, db, runtime, scan=mode == "scan")
                except WrongObservation as exc:
                    return exc.result
                except RuntimeError as exc:
                    if not str(exc).startswith("Host readiness failed"):
                        raise
                    log = command(host, "cat", "/tmp/web.log", check=False).stdout
                    return dict(kind="startup", detail=log[:1800])


def main():
    """Write a compact evidence record and preserve setup failures separately from behavioral grades."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=["cohesive-mcp", "alchemy", "alchemy-native"])
    parser.add_argument("work", type=Path)
    parser.add_argument("parent", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--mode", choices=["candidate", "reference", "scan", "stale"], default="candidate")
    args = parser.parse_args()
    parent = read_json(args.parent / "checkpoint.json")
    result = dict(arm=args.arm, source=digest(args.work), database=sha(args.parent / "database.dump"),
                  mode=args.mode, image=parent.get("image") or SDK, postgres=POSTGRES_IMAGE,
                  search=SEARCH_IMAGE, migration=sha(HERE / "indexes.sql") if args.mode != "candidate" else None)
    try:
        result.update(qualify(args.work, args.parent, args.arm, args.mode))
    except Exception as exc:
        record(args.output, dict(result, kind="setup", detail=str(exc)[-1500:]))
        raise
    record(args.output, result)
    print(args.arm, result["kind"], result.get("reads"), result.get("assertion"))


if __name__ == "__main__":
    main()
