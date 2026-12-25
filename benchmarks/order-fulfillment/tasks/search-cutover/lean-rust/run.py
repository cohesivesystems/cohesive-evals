"""Run the existing warehouse cutover oracle against a generic standalone Lean/Rust host."""
import argparse
from contextlib import contextmanager
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import subprocess
import sys
import time
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run

HERE = Path(__file__).resolve().parent
TASKS = HERE.parents[1]
sys.path[:0] = [str(HERE.parents[4] / "benchmarks/lean-rust"), str(HERE.parent), str(TASKS / "driver")]
from common import SDK as BASE, select

SDK = "8f398663daf8393a5db6e8b49ee5b1845b16153a"
builder, _ = select("history", SDK)
from probe import Service, compile_models, export_model, migrate, ranked
import warehouse_search


def load_oracle():
    """Load the cutover grader explicitly since its predecessor also uses the name verify."""
    spec = spec_from_file_location("cutover", HERE.parent / "verify.py")
    oracle = module_from_spec(spec)
    with patch.dict(sys.modules, qualify=ranked):
        spec.loader.exec_module(oracle)
    return oracle


oracle = load_oracle()


@contextmanager
def cluster():
    """Expose the original pinned Elasticsearch image on a disposable loopback port."""
    node = capture("docker", "run", "-d", "--cpus", "2", "--memory", "2g", "--memory-swap", "2g",
                   "-p", "127.0.0.1::9200", "-e", "discovery.type=single-node",
                   "-e", "path.repo=/tmp/warehouse-backup", "-e", "xpack.security.enabled=false", "-e", "ES_JAVA_OPTS=-Xms1g -Xmx1g",
                   warehouse_search.IMAGE)
    try:
        port = capture("docker", "port", node, "9200/tcp").rsplit(":", 1)[1]
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            try:
                status, body = warehouse_search.request(node, "/_cluster/health")
            except ConnectionError:
                status = None
            if status == 200 and body.get("status") in ("yellow", "green"):
                break
            time.sleep(.5)
        else:
            raise RuntimeError("Elasticsearch startup deadline")
        yield node, port
    finally:
        capture("docker", "rm", "-fv", node)


def local_command(service, *args, **options):
    """Translate only the fixture's container address to the current standalone listener."""
    arguments = [s.replace("http://127.0.0.1:5088", service.url) for s in args]
    return subprocess.run(arguments, text=True, capture_output=True, timeout=15,
                          check=options.get("check", True))


def eventually(app, query):
    """Wait for a database witness with a bounded diagnostic on missing progress."""
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if app.sql(query) == "t":
            return
        time.sleep(.1)
    raise oracle.WrongObservation("publication-progress", query, "timeout")


def replay(app, node):
    """Abort after destination ACK, then prove restart repeats the page and settles the epoch."""
    path = "/warehouse-pick-pages/_doc/B"
    before = warehouse_search.request(node, path)[1]["_version"]
    app.sql("""
        CREATE SEQUENCE public.failed_page_commit;
        CREATE FUNCTION public.reject_page_commit() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            PERFORM nextval('public.failed_page_commit');
            RAISE EXCEPTION 'injected checkpoint failure';
        END $$;
        CREATE CONSTRAINT TRIGGER reject_page AFTER UPDATE ON cohesive.page_publication
          DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.reject_page_commit();
        UPDATE picking_stock SET units=1 WHERE location='B' AND sku='x';
    """)
    settled = "SELECT published=epoch FROM cohesive.page_publication CROSS JOIN cohesive.page_epoch"
    with app.serve():
        eventually(app, "SELECT is_called FROM public.failed_page_commit")
    oracle.equal("dirty-after-abort", "f", app.sql(settled))
    status, written = warehouse_search.request(node, path)
    oracle.equal("acknowledged-document", (200, {"location": "B", "items": []}), (status, written["_source"]))
    app.sql("DROP TRIGGER reject_page ON cohesive.page_publication")
    with app.serve():
        eventually(app, settled)
        status, after = warehouse_search.request(node, path)
        oracle.equal("replayed-document", (200, written["_source"]), (status, after["_source"]))
        oracle.check_page(app, "B", [])
        oracle.check_page(app, "H", oracle.expected("H"))
    versions = [before, written["_version"], after["_version"]]
    oracle.equal("ordered-attempts", True, versions[0] < versions[1] < versions[2])
    return dict(versions=versions, dirtyAfterAbort=True, settledAfterRestart=True, sameDocument=True)


def qualify(session, sdk, checkpoint, info, *, carry=False):
    """Migrate the verified predecessor twice, then use the unchanged HTTP and document assertions."""
    report = read_json(checkpoint / "report.json")["conditions"]
    dump = checkpoint / "completed.dump"
    if report["database"] != sha(dump) or report["history"]["sdk"] != BASE:
        raise ValueError("Historical checkpoint changed")
    app = Service(session, sdk, "orders", "History")
    run("docker", "cp", dump, session.container + ":/tmp/history.dump")
    app.pg("pg_restore", "--exit-on-error", "-d", app.name, "/tmp/history.dump")
    with app.serve():
        oracle.equal("no-control", 404, app.request("POST", "/warehouse-publications")[0])
    prior = app.pin()
    schema = sdk / "rust/src/host/postgres/cutover.sql"
    with cluster() as (node, port):
        template = Service(session, sdk, "page_pin", "Cutover")
        template.env["COHESIVE_RESOURCE_search"] = port
        template.sql((TASKS / "ranked/writer.sql").read_text())
        template.seed(dict(orders=[], inventory=[], reservations=[]))
        target = template.pin()
        oracle.equal("only-publication-added", prior, {k: v for k, v in target.items() if k != "pagePublication"})
        migrate(app, prior, target)
        for _ in range(2):
            app.sql(schema.read_text())
        app.model = template.model
        app.env["COHESIVE_RESOURCE_search"] = port
        session.condition = "online-cutover"
        with (patch.object(oracle, "serve", Service.serve),
              patch.object(oracle, "command", local_command),
              patch.object(oracle, "URL", "http://127.0.0.1:" + port),
              patch.object(oracle, "request", lambda host, path: warehouse_search.request(node, path))):
            result = oracle.exercise(app, session.container)
            # The fault below changes stock. Capture the quiescent oracle state first.
            retained = {}
            if carry:
                session.condition = "two-store-checkpoint"
                database = session.output / "database.dump"
                search = session.output / "search.tar.gz"
                app.pg("pg_dump", "-Fc", "-d", app.name, "-f", "/tmp/pages.dump")
                run("docker", "cp", session.container + ":/tmp/pages.dump", database)
                warehouse_search.save(node, search)
                retained["stores"] = dict(database=sha(database), search=sha(search),
                    versions={k: warehouse_search.request(node, "/warehouse-pick-pages/_doc/" + k)[1]["_version"]
                              for k in ("A", "B", "H")})
            session.condition = "acknowledged-then-aborted"
            fault = replay(app, node)
        return dict(build=info, predecessor=report["history"], checkpoint=sha(dump),
                    image=warehouse_search.IMAGE, entry=sha(HERE / "Cutover.lean"),
                    migration=sha(schema), grader=sha(HERE.parent / "verify.py"),
                    oracle=sha(HERE.parent / "cutover_pages.py"), artifact=sha(app.model),
                    previousStatus=404, observations=result, replay=fault, **retained)


def main():
    """Build or verify exact candidate inputs and retain one successful qualification."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--prepare", type=Path)
    parser.add_argument("--carry", action="store_true", help="retain both stores for reassignment")
    args = parser.parse_args()
    sdk = args.sdk.resolve()
    if args.prepare:
        builder.prepare(args.prepare.resolve(), sdk)
    compile_models(sdk)
    run("lake", "build", "Examples.Cutover", cwd=sdk / "lean", timeout=600)
    for entry in (TASKS / "historical/lean-rust/History.lean", HERE / "Cutover.lean"):
        export_model(sdk, entry)
    info = builder.checked(sdk)
    with verification_run(args.output.resolve(), "lean-cutover", oracle.WrongObservation) as session:
        evidence = qualify(session, sdk, args.checkpoint.resolve(), info, carry=args.carry)
        oracle.equal("stable-build", info, builder.checked(sdk))
        session.report(evidence)


if __name__ == "__main__":
    main()
