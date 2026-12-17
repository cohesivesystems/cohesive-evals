"""Re-run the qualified quantity upgrade and preserve its three live stores for telemetry authors."""
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "online-quantity"))
from grade_quantity import (DOTNET, NODE, POSTGRES_ENV, PREVIOUS, carried_database, command, compiled_host,
                            digest, exercise, read_json, record, seed, sha, sql, warehouse_search)
from transfer import files

ARMS = ["cohesive-mcp", "alchemy-native", "alchemy"]


def capture(root, old, campaign, arm):
    """Require a full pass before snapshotting the deployed sources, database and active indices."""
    evidence = root / "stages" / arm / "evidence" / arm
    evidence.mkdir(parents=True, exist_ok=True)
    work = old / arm
    tree = root / "trees" / arm / "work"
    parent = campaign / "stages/search-cutover" / arm / "evidence" / arm
    prior = read_json(parent / "checkpoint.json")
    pins = read_json(PREVIOUS / "results.json")["referencesAndControls"]["reference:" + arm]
    if digest(work) != pins["source"] or sha(parent / "database.dump") != pins["database"]:
        raise ValueError("Unexpected #359 parent")
    cs = arm == ARMS[0]
    runtime = DOTNET if cs else NODE
    options = {} if cs else dict(image=prior["image"], environment=dict(
        POSTGRES_ENV, HOME="/tmp", npm_config_offline="true"))
    archive, search = evidence / "database.dump", evidence / "search.tar.gz"
    result = {}
    with compiled_host(work, runtime=runtime, **options) as (host, build):
        build.check_returncode()
        with carried_database(host, parent / "database.dump", pins["database"], archive) as db:
            seed(db, cs)
            if not cs:
                command(host, *runtime.program, "--migrate")
            sql(db, (PREVIOUS / "indexes.sql").read_text())
            with warehouse_search(host, final_dump=search):
                result.update(exercise(host, db, work, runtime, result))
                if result["kind"] != "passed":
                    raise RuntimeError(result)
                shutil.copytree(work, tree)
                changed = (["src/Fulfillment.Application/" + name for name in ("Publication.cs", "Quantities.cs")]
                           if cs else ["src/catalog.ts", "src/quantities.ts"])
                for path in changed:
                    (tree / path).write_text(command(host, "cat", path).stdout)
    record(evidence / "checkpoint.json", dict(source=files(tree), image=prior.get("image"),
                                              databaseSha256=sha(archive), searchSha256=sha(search)))
    record(root / (arm + "-parent.json"), result)


if __name__ == "__main__":
    capture(*map(Path, sys.argv[1:4]), sys.argv[4])
