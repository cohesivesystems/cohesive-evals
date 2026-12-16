"""Replay one Alchemy warehouse change on a verified parent without an author session."""
import argparse
from contextlib import nullcontext
from pathlib import Path
import shutil
import subprocess
import sys

from author_database import POSTGRES_ENV, carried_database
from grade_release import command, compiled_host, serve
from participant import files
from transfer import MATCHED, NODE, continuation, digest, read_json, record, sha, sizes

TASKS = Path(__file__).resolve().parents[1]
HISTORY = "historical"
SEARCH = "search-cutover"


def substitute(text, old, new):
    """Require one known insertion point so a changed parent cannot silently skip the edit."""
    if text.count(old) != 1:
        raise ValueError(f"Expected one occurrence of {old!r}")
    return text.replace(old, new)


def task_packet(task):
    """Keep the same warehouse requirements and expose only available Node dependencies."""
    packet = (TASKS / task / "task.md").read_text()
    if task == SEARCH:
        packet = substitute(packet, "The SDK and an official Elasticsearch .NET client are available through the local feed.",
                            "Node 24 includes fetch. The locked packages are installed offline.")
    return packet


def stage(parent, output, arm, task, broken):
    """Validate the inherited tree before applying a reference or a single planted defect."""
    prior = read_json(parent / "checkpoint.json")
    expected = "ranked" if task == HISTORY else HISTORY
    if prior["arm"] != arm or prior.get("task", "ranked") != expected:
        raise ValueError("Wrong parent condition or depth")
    if task == HISTORY:
        audit = read_json(TASKS.parent / "campaigns/alchemy-qualification-338/results.json")[arm]
        if not prior.get("coldRestore") or digest(parent / "work") != audit["ranked"]["source"]:
            raise ValueError("Expected the verified ranked handoff")
    elif prior.get("kind") != "passed" or prior.get("mode") != "reference":
        raise ValueError("Import did not qualify")
    image = read_json(MATCHED)["images"][arm]
    if prior["image"] != image or files(parent / "work") != prior["source"]:
        raise ValueError("Source or image drift")
    if sha(parent / "database.dump") != prior["databaseSha256"]:
        raise ValueError("Parent database drift")
    output.mkdir(parents=True)
    work = output / "work"
    shutil.copytree(parent / "work", work)
    (output / "request.md").write_text(task_packet(task))
    ref = TASKS / task / "alchemy"
    source = work / "src"
    server = source / "server.ts"
    text = server.read_text()
    if task == HISTORY:
        module = (ref / "history.ts").read_text()
        if broken:
            module = substitute(module, "quantity FROM ticket", "quantity FROM ticket WHERE false")
        (source / "history.ts").write_text(module)
        text = 'import { installHistory, registerHistory } from "./history.js";\n' + text
        pool = "const db = new pg.Pool();"
        text = substitute(text, pool, pool + '\nif (process.argv[2] === "--migrate") await installHistory(db);')
        text = substitute(text, "registerCatalog(app, db);", "registerCatalog(app, db);\nawait registerHistory(app, db);")
    else:
        text = publish(source, text, ref, broken)
    server.write_text(text)
    return work, image, prior["databaseSha256"]


def publish(source, server, ref, broken):
    """Reuse each parent's ranked query for live reads and whole-document replacement."""
    module = (ref / "publication.ts").read_text()
    if broken:
        module = substitute(module, "JSON.stringify({ location, items })",
                            "JSON.stringify({ location, items: items.slice(0, 10) })")
    (source / "publication.ts").write_text(module)
    capture = (ref.parent / "repairs/capture.sql").read_text()
    (source.parent / "publish.sql").write_text(capture + """
CREATE OR REPLACE TRIGGER pick_order_change AFTER UPDATE OR DELETE ON orders
FOR EACH ROW EXECUTE FUNCTION enqueue_pick_change('id');
""")
    catalog = source / "catalog.ts"
    text = substitute(catalog.read_text(), "export function registerCatalog", "export async function registerCatalog")
    text = substitute(text, '  app.get<Path>("/locations/:id/pick-list", async req => {',
                      '  const page = await publication(app, db, async location => {')
    text = substitute(text, "[req.params.id]);\n    // String comparisons", "[location]);\n    // String comparisons")
    text = substitute(text, "    return rows.slice(0, 50);\n  });",
                      '    return rows.slice(0, 50);\n  });\n  app.get<Path>("/locations/:id/pick-list", req => page(req.params.id));')
    catalog.write_text('import { publication } from "./publication.js";\n' + text)
    server = 'import { installPublication } from "./publication.js";\n' + server
    server = substitute(server, "await installHistory(db);",
                        "{ await installHistory(db); await installPublication(db); }")
    return substitute(server, "registerCatalog(app, db);", "await registerCatalog(app, db);")


def restore_search(host, dump, search, docs):
    """Require the same document versions and active HTTP pages after both stores are replaced."""
    from checkpoint import pages
    from verify import app, check_page, equal, expected, warehouse_search

    checksum = sha(search)
    with carried_database(host, dump, sha(dump)), warehouse_search(host, archive=search, digest=checksum):
        with serve(host, runtime=NODE):
            equal("restore-documents-and-versions", docs, pages(host))
            for site in docs:
                check_page(host, site, expected(site, moved=True))
            equal("restore-active", (200, {"state": "Active"}), app(host, "/warehouse-publications"))
    return dict(searchSha256=checksum, restoredVersions={k: v["version"] for k, v in docs.items()})


def preserve(host, db):
    """Check the inherited order and independent stock after the new task's final restart."""
    from qualify import WrongObservation, get
    from rollback import scalar

    with serve(host, runtime=NODE):
        balance = get(host, "/orders/legacy/reservation-balance")
        if balance != (200, continuation.CANCELLED):
            raise WrongObservation("preserve-cancellation", (200, continuation.CANCELLED), balance)
        stock = scalar(db, "SELECT available FROM inventory WHERE sku='widget'")
        if stock != "9":
            raise WrongObservation("preserve-stock", "9", stock)


def qualify(parent, output, arm, task, mode):
    """Classify setup, compilation and observed behavior separately and freeze only a good parent."""
    # Both legacy task modules are named verify. Load only one task per process.
    sys.path.insert(0, str(TASKS / task))
    import verify
    from qualify import WrongObservation

    work, image, previous = stage(parent, output, arm, task, mode == "broken")
    result = dict(task=task, arm=arm, image=image, mode=mode, source=files(work), lines=sizes(work),
                  inputDatabaseSha256=previous, request=sha(output / "request.md"))
    save = mode == "reference"
    dump = output / "database.dump" if save else None
    with compiled_host(work, image=image, runtime=NODE,
                       environment=dict(POSTGRES_ENV, HOME="/tmp", npm_config_offline="true")) as (host, build):
        if build.returncode:
            return dict(result, kind="build", detail=(build.stdout + build.stderr)[-2400:])
        if save:
            # The raw starter's inherited integration tests own temporary PostgreSQL schemas.
            with carried_database(host, parent / "database.dump", previous):
                tests = command(host, "npm", "test", check=False)
            result["tests"] = tests.returncode
            if tests.returncode:
                return dict(result, kind="tests", detail=(tests.stdout + tests.stderr)[-2400:])
        search = output / "search.tar.gz" if save and task == SEARCH else None
        cluster = verify.warehouse_search(host, final_dump=search) if task == SEARCH else nullcontext()
        try:
            with carried_database(host, parent / "database.dump", previous, dump) as db, cluster:
                for _ in range(2):
                    migration = command(host, *NODE.program, "--migrate", check=False)
                    if migration.returncode:
                        return dict(result, kind="migration", detail=migration.stderr[-1600:])
                if mode == "fault":
                    if task == HISTORY:
                        import commit_fault as fault
                    else:
                        import replay_fault as fault
                    result["observation"] = fault.exercise(host, db, runtime=NODE)
                else:
                    result["observation"] = verify.exercise(host, db, runtime=NODE)
                if save:
                    preserve(host, db)
                    result["preserved"] = ["cancelled-balance", "widget-stock"]
                    if task == SEARCH:
                        sys.path.insert(0, str(TASKS / "reassignment"))
                        from checkpoint import pages

                        docs = pages(host)
            if save:
                result["databaseSha256"] = sha(dump)
                if task == SEARCH:
                    result.update(restore_search(host, dump, search, docs))
        except WrongObservation as error:
            return {**result, **error.result}
    return dict(result, kind="passed")


def detected(task, result):
    """Accept only the planted omission, never an unrelated failure of the same check."""
    if result.get("kind") != "behavioral":
        return False
    expected = result["expected"]
    observed = result["observed"]
    if task == HISTORY:
        return (result["assertion"] == "atomic-progress" and expected[0] > 0
                and observed == [expected[0], 0, 0])
    return (result["assertion"] == "picker-A"
            and any(len(page) > 10 and observed == [200, page[:10]] for page in expected))


def main():
    """Write one classified outcome and fail unless the reference passes or the intended defect fires."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=(HISTORY, SEARCH))
    parser.add_argument("arm", choices=("alchemy", "alchemy-native"))
    parser.add_argument("parent", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--mode", choices=("reference", "broken", "fault"), default="reference")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a fresh output directory")
    try:
        result = qualify(args.parent.resolve(), args.output.resolve(), args.arm, args.task, args.mode)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        result = dict(kind="setup", detail=str(error))
    args.output.mkdir(parents=True, exist_ok=True)
    record(args.output / "checkpoint.json", result)
    print(args.arm, args.task, args.mode, result["kind"], result.get("assertion", result.get("detail", "")))
    if args.mode == "broken":
        return 0 if detected(args.task, result) else 1
    return 0 if result["kind"] == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
