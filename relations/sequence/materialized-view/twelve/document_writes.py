"""Separate conflict checks, JSON parsing and row extraction on the verified skewed first build."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess

from linux_spin import containers, worker
from retirement import HERE, pilot, read_json, response, run, sha, verification_run


def replay(session, database):
    """Use a balanced six-order schedule and reject partial results or an unexpected arm."""
    arms = [form + "_" + write for form in ("record", "nested", "flat") for write in ("insert", "upsert")]
    order = [arms[(start + i) % 6] for start in range(6) for i in (0, 1, 5, 2, 4, 3)]
    calls = "\n".join(f"call pg_temp.replay('{arm}');" for arm in order)
    sql = (HERE / "document_writes.sql").read_text().replace("-- RUNS", calls)
    result = run("docker", "exec", "-i", session.container, "psql", "-XqAt", "-U", "postgres",
                 "-d", database, "-v", "ON_ERROR_STOP=1", text=True, stdout=subprocess.PIPE, input=sql)
    rows = json.loads(result.stdout)
    if [r["arm"] for r in rows] != order:
        raise ValueError("Incomplete replay schedule")
    return rows


def measure(output, clients):
    """Verify host manifests and all documents before measuring the isolated database replay."""
    prior = read_json(HERE / "client-costs.json")
    baseline = prior["conditions"]
    files = read_json(HERE / "page-collections.json")["conditions"]["hosts"]["compiled"].copy()
    files["LoadSearch.dll"] = baseline["hosts"]["compiled"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "docwrites", pilot.VerdictError, server_args=options) as session:
        session.condition = "setup"
        target = output / "compiled"
        target.mkdir()
        for name, digest in files.items():
            source = clients / "compiled" / name
            if sha(source) != digest:
                raise ValueError(f"Unexpected host input {name}")
            shutil.copy(source, target)
        database = "skewdocuments"
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed database image")
            session.condition = "skew"
            with worker(client, session, "27017", target, database, True) as process:
                print("run", file=process.stdin, flush=True)
                sample, = json.loads(response(process, database))
                if process.wait(timeout=30) or sample["mode"] != "rebuild" or sample["roots"] != 100000:
                    raise ValueError("Incomplete first publication")
        session.condition = "replay"
        rows = replay(session, database)
        paths = ("document_writes.py", "document_writes.sql", "client-costs.json", "page-collections.json",
                 "linux_spin.py")
        session.report(dict(revision=baseline["revision"], inputs={p: sha(HERE / p) for p in paths}, runs=rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("clients", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.clients.resolve())
