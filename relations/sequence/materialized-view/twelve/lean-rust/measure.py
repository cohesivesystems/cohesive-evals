"""Interleave resident Lean/Rust and both C# arms on the verified 100K schedule."""
import argparse
from contextlib import ExitStack
from itertools import permutations
import json
from pathlib import Path
import platform
import shutil
import sys

from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from current_scale import REVISION, pilot
from reference_scale import harness
from scale_cycles import BUILDS, CYCLES, response, worker
from typescript_compare import substitute

ARMS = ("leanrust", "conventional", "cohesive")
ORDERS = list(permutations(ARMS))
CYCLE = ["move", "vacated", "joined", "move", "restored", "middle", "busy"]
COUNTERS = ["calls", "rows", "planMs", "execMs", "walBytes"]


def sources():
    """Identify the frozen workload, implementation pins and every benchmark extension."""
    files = [HERE / name for name in ("gate.py", "release.py", "resident.rs", "Resident.cs",
             "measure.py", "csharp.py", "Search.lean", "report.json")]
    files += [ROOT / name for name in ("current_scale.py", "reference_scale.py", "indexed_sources.py",
              "scale_cycles.py", "ScaleCycles.cs", "Scale.cs", "RebuildCosts.cs", "child_latency.py",
              "compare.py", "qualify.py", "typescript_compare.py", "qualified.json", "references/Conventional.cs",
              "references/current/Cohesive.cs", "scorer/Schema.cs", "Contract.cs")]
    return {str(path.relative_to(ROOT)): sha(path) for path in files}


def stage(output, csharp, release, checked):
    """Stage the verified C# binaries and run the same C# clock and verifier over resident Rust."""
    folder = output / "leanrust"
    folder.mkdir()
    shutil.copytree(csharp / "conventional/scorer", folder / "scorer")
    for name in ("Contract.cs", "LoadSearch.csproj", "packages.lock.json"):
        shutil.copy(csharp / "conventional" / name, folder)
    (folder / "references").mkdir()
    shutil.copy(HERE / "Resident.cs", folder / "references/LeanRust.cs")
    harness(folder, False)
    program = folder / "scorer/Program.cs"
    # Only the destination table and process lifetime differ in the shared verifier.
    substitute(program, ("var view = new Search(", "await using var view = new Search("),
               ("on cohesive_root_documents for each", "on cohesive_paged_documents for each"),
               ("from cohesive_root_documents where", "from cohesive_paged_documents where"))
    pilot.build_locked(folder, "LeanRust")
    shutil.copy(release / "rust/target/release/examples/resident", folder)
    shutil.copy(checked / "candidate/view.cohesive", folder)
    for arm in ARMS[1:]:
        shutil.copytree(csharp / arm / "bin", output / arm / "bin")
    return {arm: sha(output / arm / "bin/Release/net10.0/LoadSearch.dll") for arm in ARMS}


def order(shape, step):
    """Balance the two data distributions and visit all six orders twice over twelve cycles."""
    return ORDERS[(step + (3 if shape == "skew" else 0)) % len(ORDERS)]


# Keep every existing default-collation index. Add an ordinal alternative for
# each text equality lookup whose declared key lacks C collation.
KEYS = {"shipments": "load_id", "tracking_events": "load_id", "dispatch_notes": "load_id",
        "carriers": "id", "customers": "id", "equipment": "id", "equipment_types": "id"}


def setup_indexes(session, database):
    """Inspect an owner batch before and after adding identical indexes to every arm."""
    def sql(statement):
        """Run only on the disposable fixture before the first reset of statement counters."""
        return capture("docker", "exec", session.container, "psql", "-XAtq", "-v", "ON_ERROR_STOP=1",
                       "-U", "postgres", "-d", database, "-c", statement)

    def plans():
        """Retain scan choices for an ordinal 50-key acquisition, outside the timed region."""
        keys = ",".join(f"'{n:06d}'" for n in range(1, 51))
        result = {}
        for table in ("shipments", "tracking_events", "dispatch_notes"):
            query = f"""EXPLAIN (FORMAT JSON)
                SELECT jsonb_build_object('id',id,'loadId',load_id,'name',name)
                FROM {table} WHERE load_id COLLATE "C" = ANY(ARRAY[{keys}]) LIMIT 101"""
            result[table] = json.loads(sql(query))[0]["Plan"]["Plans"][0]
        return result

    before = plans()
    sql("".join(f'CREATE INDEX {table}_ordinal ON {table}({column} COLLATE "C");'
                for table, column in KEYS.items()))
    return dict(collation=sql("select datcollate from pg_database where datname=current_database()"),
                before=before, after=plans())


def steps(session, port, output, statements, plans):
    """Run one worker at a time. Collect only after the fixture verified exact documents and writes."""
    runs = []
    with (output / "progress.jsonl").open("w") as log:
        for shape in ("flat", "skew"):
            with ExitStack() as stack:
                processes = {}
                for arm in ARMS:
                    session.condition = shape + arm
                    processes[arm] = stack.enter_context(worker(session, port, output / arm, shape + arm, True))
                    plans[shape + arm] = setup_indexes(session, shape + arm)
                for step in range(BUILDS + CYCLES):
                    counts = None
                    for arm in order(shape, step):
                        session.condition = f"{shape}-{step}-{arm}"
                        process = processes[arm]
                        print("run", file=process.stdin, flush=True)
                        samples = json.loads(response(process, session.condition))
                        if [s["mode"] for s in samples] != (["rebuild"] if step < BUILDS else CYCLE):
                            raise ValueError("Incomplete schedule")
                        roots = [s["roots"] for s in samples]
                        if counts is not None and roots != counts:
                            raise pilot.VerdictError("different affected counts", session.condition)
                        counts = roots
                        for sample in samples:
                            # GC counters in the bridge cannot measure Rust allocations.
                            sample.pop("allocated")
                            costs = sample.pop("costs")
                            sample["sql"] = [[statements.setdefault(c["query"], len(statements)),
                                              *(c[key] for key in COUNTERS)] for c in costs]
                        run = dict(shape=shape, step=step, arm=arm, samples=samples)
                        print(json.dumps(run), file=log, flush=True)
                        runs.append(run)
                        print(session.condition, round(sum(s["ms"] for s in samples), 2), flush=True)
                for process in processes.values():
                    if process.wait(timeout=30):
                        raise RuntimeError("Unsuccessful worker exit")
    return runs


def measure(csharp, release, checked, output):
    """Require compatible preflights and hash the exact executables before collecting counters."""
    cs, rust = [read_json(p / "report.json") for p in (csharp, checked)]
    if not cs["passed"] or not rust["passed"]:
        raise ValueError("Missing qualification")
    control, candidate = cs["conditions"], rust["conditions"]
    build = candidate["release"]
    if (control["revision"] != REVISION or not control["overlap"]
            or build["worker"] != sha(HERE / "resident.rs")
            or candidate["cases"] != read_json(HERE / "report.json")["conditions"]["cases"]):
        raise ValueError("Unexpected qualification")
    for name, digest in control["sources"].items():
        if sha(csharp / name.lower() / "references" / (name + ".cs")) != digest:
            raise ValueError("Changed C# binding")
    options = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on")
    with verification_run(output, "three", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        assemblies = stage(output, csharp, release, checked)
        if (sha(output / "leanrust/resident") != build["resident"]
                or sha(output / "leanrust/view.cohesive") != candidate["staged"]["artifact"]):
            raise ValueError("Changed Rust worker or artifact")
        statements, plans = {}, {}
        with pilot.mongo(session) as (port, image):
            for report in (cs, rust):
                if report["postgresImageId"] != session.image_id or report["conditions"]["mongoImageId"] != image:
                    raise ValueError("Changed database images")
            try:
                runs = steps(session, port, output, statements, plans)
            except RuntimeError as error:
                for log in output.glob("*.log"):
                    if "System.IO.InvalidDataException:" in log.read_text():
                        raise pilot.VerdictError("write set or document mismatch", log.read_text()) from error
                raise
        session.report(dict(csharp=control, leanrust=candidate, mongoImage=pilot.MONGO, mongoImageId=image,
                            platform=platform.platform(), cpu=capture("uname", "-m"), assemblies=assemblies,
                            indexes=KEYS, plans=plans, inputs=sources(), statements=list(statements), columns=["statement", *COUNTERS], runs=runs))
        # Keep the statement-indexed samples compact in the checked-in record.
        report = output / "report.json"
        report.write_text(json.dumps(read_json(report), separators=(",", ":")) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("csharp", "release", "checked", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    measure(args.csharp.resolve(), args.release.resolve(), args.checked.resolve(), args.output.resolve())
