"""Replay one frozen cutover failure and isolate the effect of the transient exception guard."""
import shutil
import sys
from pathlib import Path

from run import CS, SEARCH, TASKS, DOTNET, carried_database, command, compiled_host, read_json, record
from warehouse_replay import apply

sys.path.insert(0, str(TASKS / SEARCH))
import verify
from qualify import WrongObservation


def replay(root, repair):
    """Use the same live fixtures and retain the last application log on failure."""
    folder = root / ("repair" if repair else "replay")
    work = folder / "work"
    shutil.copytree(root / "trees" / SEARCH / CS / "work", work)
    apply(work, root / "frozen/3-search-cutover-cohesive-mcp/submission.patch")
    if repair:
        path = work / "src/Fulfillment.Application/WarehousePublication.cs"
        original = path.read_text()
        guard = "if (exception is not (InvalidOperationException"
        if original.count(guard) != 1:
            raise ValueError("Wrong submission")
        path.write_text(original.replace(guard, "if (exception is ElasticMaterializationTransportException { Retryable: true }) return true;\n        " + guard))
    parent = root / "stages" / SEARCH / CS / "evidence" / CS
    digest = read_json(parent / "checkpoint.json")["databaseSha256"]
    with compiled_host(work) as (host, build):
        build.check_returncode()
        with carried_database(host, parent / "database.dump", digest) as db, verify.warehouse_search(host):
            for _ in range(2):
                command(host, *DOTNET.program, "--migrate")
            try:
                result = verify.exercise(host, db)
            except WrongObservation as error:
                result = error.result
            finally:
                (folder / "host.log").write_text(command(host, "cat", "/tmp/web.log", check=False).stdout)
    print(result, flush=True)
    record(folder / "grade.json", result)


if __name__ == "__main__":
    replay(Path(sys.argv[1]), False)
    replay(Path(sys.argv[1]), True)
