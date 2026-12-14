"""Compare old and current owners with a delayed move or delete using a trusted source-routes build."""
import argparse
import json
from pathlib import Path
import shutil

from child_latency import worker
from compare import HERE, compile_sdk, pilot
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture


def explain(session, port, build, statements):
    """Compare single-key SQL variants on the same skew fixture and verify every cursor."""
    session.condition = "skewplan"
    query, = [sql for sql in statements if sql.startswith("select distinct r.") and "facility_id" in sql]
    with worker(session, port, build / "direct", session.condition, True):
        command = ("docker", "exec", session.container, "psql", "-U", "postgres", "-d", session.condition,
                   "-XqAt", "-v", "ON_ERROR_STOP=1", "-c")
        variants = {}
        for cursor_side in ("root", "owner", "both"):
            for scalar in (False, True):
                sql = query
                if cursor_side == "owner":
                    # Keep the join to omit orphan stops. Seek on the ordered source index.
                    sql = sql.replace('r."id"', 'p."load_id"').replace('p."load_id"=p."load_id"', 'p."load_id"=r."id"')
                if cursor_side == "both":
                    sql = sql.replace('r."id">$1', 'r."id">$1 and p."load_id">$1')
                if scalar:
                    sql = sql.replace("=any($2)", "=$2")
                label = cursor_side + ("Scalar" if scalar else "Array")
                variants[label] = sql
        results = {}
        for label, sql in variants.items():
            scalar = label.endswith("Scalar")
            lookup = "'o0'::text" if scalar else "array['o0']"
            plans = {}
            for cursor in ("", "050000", "100000"):
                plan = capture(*command, f"prepare lookup(text,{'text' if scalar else 'text[]'},int) as {sql}; "
                               f"explain (analyze, buffers, format json) execute lookup('{cursor}',{lookup},50)")
                plans[cursor] = json.loads(plan)[0]
            results[label] = dict(sql=sql, plans=plans, rounds=[])
        for index in range(len(variants)):
            for label in list(variants)[index:] + list(variants)[:index]:
                lookup = "'o0'::text" if label.endswith("Scalar") else "array['o0']"
                script = (HERE / "SourcePages.sql").read_text()
                raw = capture(*command, script.replace("QUERY_TEXT", variants[label]).replace("LOOKUP_VALUE", lookup))
                result = json.loads(raw)
                if not result["matched"] or result["calls"] != 91:
                    raise pilot.VerdictError("ordered source pages", label)
                results[label]["rounds"].append(result)
        return results


def measure(output, build):
    """Replay early leaf delivery and verify convergence after the owner event in each binary."""
    report = read_json(build / "report.json")
    if not report["passed"] or any(sha(HERE / p) != digest for p, digest in report["conditions"]["inputs"].items()):
        raise ValueError("Expected a successful matching source-routes build")
    with verification_run(output, "delayed", pilot.VerdictError) as session, pilot.mongo(session) as (port, image):
        session.condition = "build"
        template = output / "template"
        shutil.copytree(build / "checks", template, ignore=shutil.ignore_patterns("bin", "obj"))
        program = template / "scorer/Program.cs"
        prefix, marker, _ = program.read_text().partition("void CheckPages(")
        if not marker:
            raise ValueError("Missing qualification boundary")
        program.write_text(prefix + (HERE / "DelayedOwner.cs").read_text())
        folder = output / "probe"
        compile_sdk(folder, template, build / "src/adapters/Cohesive.Adapters.Postgres/Cohesive.Adapters.Postgres.csproj")
        dll = Path("bin/Release/net10.0/Cohesive.Adapters.Postgres.dll")
        cases = {}
        for arm in ("cohesive", "direct"):
            shutil.copyfile(build / arm / dll, folder / dll)
            for mode in ("move", "delete"):
                database = arm + mode
                session.condition = database
                capture("docker", "exec", session.container, "createdb", "-U", "postgres", database)
                log = output / f"{database}.log"
                pilot.run_scorer(session, port, folder, database, log, mode)
                cases[database] = json.loads(log.read_text())
                print(database, cases[database], flush=True)
        plans = explain(session, port, build, report["conditions"]["statements"])
        session.report(dict(cases=cases, plans=plans, mongoImageId=image, build=sha(build / "report.json"),
                            inputs={p: sha(HERE / p) for p in ("DelayedOwner.cs", "delayed_owner.py", "SourcePages.sql")}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("build", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.build.resolve())
