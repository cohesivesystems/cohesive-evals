"""Time provider phases in disposable copies of the two qualified indexed workers."""
import argparse
import json
from pathlib import Path
import shutil
import sys

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.runtime import run

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import measure

# Each probe reports elapsed nanoseconds from its local start. Keep instrumentation
# outside the measured SDK archive and out of the three-arm benchmark.
PAGE = [("let generation = Generation { id, sources };", "admitted"),
        ("let ids = self.keys(&roots)?;", "root"),
        ("tx.commit().await.map_err(database)\n    }\n\n    /// Build", "writes_done"),
        ("let mut dependencies = Vec::new();", "start"),
        ("let rows = self.project", "hydration"),
        ("let write = sqlx", "projected"),
        ("Ok(write.rows_affected())", "persisted")]


def insert(file, markers):
    """Insert probes before the first named anchor and reject unexpected source drift."""
    text = file.read_text()
    for marker, phase in markers:
        if marker not in text:
            raise ValueError(f"Missing {phase} in {file}")
        code = ("let probe = std::time::Instant::now();" if phase == "start" else
                f'eprintln!("phase {phase} {{}}", probe.elapsed().as_nanos());')
        text = text.replace(marker, code + "\n" + marker, 1)
    file.write_text(text)


def instrument(rust, resident):
    """Bracket matching refresh stages and each worker's provider lifecycle."""
    host = rust / "src/host"
    worker = rust / "examples/resident.rs"
    if resident:
        insert(host / "postgres/rooted/session.rs", [
            ("self.readers.verify().await?;", "start"), ("// A cancelled future", "mongo_ready"),
            ("match change {", "pg_open"), ("self.connection = Some(db);", "refresh_done")])
        setup = [("let mut tx = db\n            .begin_with", "start")]
        insert(worker, [("session.apply_change", "start"), ('}\n            println!("ok");', "end")])
    else:
        insert(host / "mongo.rs", [
            ("let mut clients =", "start"), ("for client in clients", "refresh_done"),
            ("    result\n}", "closed"), ("let mut databases =", "start"),
            ("let names = db", "mongo_open"), ("Ok(readers)\n}", "mongo_ready")])
        setup = [("let impact = self.impact", "start"), ("return mongo::with_readers", "validated"),
                 ("let mut db = connect(url).await?;\n        let mut tx", "start"),
                 ("let mut tx = db.begin", "pg_open")]
        insert(worker, [("plan.apply_change", "start"), ('}\n        println!("ok");', "end")])
    insert(host / "postgres/rooted.rs", setup + PAGE)


def moves(log, resident):
    """Keep only single-root moves, whose refresh contains exactly one page."""
    samples = []
    t = {}
    for line in log.read_text().splitlines():
        if not line.startswith("phase "):
            continue
        _, label, ns = line.split()
        if label == "closed" and "validated" not in t:
            t.clear()
        elif label == "end":
            if measure.CYCLE[len(samples) % len(measure.CYCLE)] == "move":
                pg = t["pg_open"] - (t["mongo_ready"] if resident else 0)
                samples.append(dict(total=int(ns), mongo=t["mongo_ready"], postgres=pg,
                                    admission=t["admitted"] - (0 if resident else pg),
                                    root=t["root"] - t["admitted"], hydration=t["hydration"],
                                    projection=t["projected"] - t["hydration"],
                                    write=t["persisted"] - t["projected"],
                                    drain=None if resident else t["closed"] - t["refresh_done"]))
            else:
                samples.append(None)
            t.clear()
        else:
            t[label] = int(ns)
    if len(samples) != len(measure.CYCLE) * measure.CYCLES:
        raise ValueError("Incomplete phase trace")
    return [sample for sample in samples if sample]


def collect(root, output):
    """Run one isolated flat worker using the full fixture and the original verifier."""
    folder = output / "leanrust"
    options = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on")
    with measure.verification_run(output, "probe", measure.pilot.VerdictError, server_args=options) as session:
        shutil.copytree(root / "timed/leanrust", folder)
        shutil.copy(root / "probe/target/release/examples/resident", folder)
        with (measure.pilot.mongo(session) as (port, image),
              measure.worker(session, port, folder, "flatprofile", True) as process):
            measure.setup_indexes(session, "flatprofile")
            for step in range(measure.BUILDS + measure.CYCLES):
                print("run", file=process.stdin, flush=True)
                data = json.loads(measure.response(process, "diagnostic"))
                expected = ["rebuild"] if step < measure.BUILDS else measure.CYCLE
                if [s["mode"] for s in data] != expected:
                    raise ValueError("Wrong delivery order")
            if process.wait(timeout=30):
                raise RuntimeError("Probe failed")
        session.report(dict(mongo=image))


def summarize(root, output, resident):
    """Record per-move nanoseconds and pins separately from all clean client timings."""
    folder = output / "leanrust"
    source = read_json(root / "timed/report.json")
    profile = read_json(output / "report.json")
    data = source["conditions"]
    if (not source["passed"] or not profile["passed"]
            or source["postgresImageId"] != profile["postgresImageId"]
            or data["mongoImageId"] != profile["conditions"]["mongo"]
            or data["leanrust"]["staged"]["artifact"] != sha(folder / "view.cohesive")
            or data["assemblies"]["leanrust"] != sha(folder / "bin/Release/net10.0/LoadSearch.dll")):
        raise ValueError("Unmatched fixture or providers")
    return dict(sdk=data["leanrust"]["release"]["qualification"]["sdk"],
                probe=sha(folder / "resident"), artifact=sha(folder / "view.cohesive"),
                fixture=data["assemblies"]["leanrust"], verification=profile,
                movesNs=moves(output / "flatprofile.log", resident))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="completed indexed benchmark output")
    parser.add_argument("result", type=Path)
    parser.add_argument("--resident", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    rust = root / "probe"
    shutil.copytree(root / "release/rust", rust, ignore=shutil.ignore_patterns("target"))
    instrument(rust, args.resident)
    run("cargo", "build", "--locked", "--release", "--features", "mongodb",
        "--example", "resident", cwd=rust, timeout=900)
    output = root / "diagnostic"
    collect(root, output)
    dump(args.result, summarize(root, output, args.resident))
