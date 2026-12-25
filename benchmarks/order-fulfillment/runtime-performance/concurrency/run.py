"""Collect matched G0 command trials. Abort on setup, execution or reconciliation failure."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys

from audit import check

HERE = Path(__file__).resolve().parent
IMAGE = "postgres:17.10-alpine3.24"
SCENARIOS = [("solo", 1, 1), ("disjoint", 6, 6), ("pairs", 6, 3), ("hot", 6, 1)]
POLICIES = ("optimistic", "serialized")


def schedule():
    """Rotate scenario order and reverse each matched pair every round."""
    for i in range(6):
        for name, workers, keys in SCENARIOS[i % 4:] + SCENARIOS[:i % 4]:
            for policy in (POLICIES if i % 2 == 0 else POLICIES[::-1]):
                yield dict(round=i + 1, scenario=name, policy=policy, workers=workers,
                           keys=keys, warmup=60, count=240, max_attempts=256)


def version(*args):
    """Record environment metadata, failing if a required tool is unavailable."""
    return subprocess.check_output(args, text=True, timeout=15).strip()


def manifest(build):
    """Freeze the exact sources, deployed bytes, build and workload before timing."""
    paths = [build / "target/release/examples/reserve", build / "rust/Cargo.lock",
             build / "rust/examples/reserve.rs", build / "optimistic.cohesive",
             build / "serialized.cohesive", HERE / "Reserve.lean", HERE / "prepare.sh",
             HERE / "run.py", HERE / "audit.py"]
    if (build / "rust/examples/reserve.rs").read_bytes() != (HERE / "reserve.rs").read_bytes():
        raise ValueError("driver changed since preparation")
    return dict(runtime=(build / "revision").read_text().strip(), image=IMAGE,
                image_id=version("docker", "image", "inspect", IMAGE, "--format", "{{.Id}}"),
                platform=platform.platform(), cpu=platform.processor(), logical_cpus=os.cpu_count(),
                docker=version("docker", "info", "--format", "{{.ServerVersion}} {{.NCPU}} {{.MemTotal}}"),
                rust=version("rustc", "-V"), python=platform.python_version(),
                sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
                trials=list(schedule()))


def observe(build, trial, number, url, sql):
    """Run one fresh database and query persisted effects after the driver exits."""
    name = f"arm{number}"
    sql(f"CREATE DATABASE {name};")
    endpoint = url.replace("/postgres?", f"/{name}?")
    if endpoint == url:
        raise ValueError("unexpected temporary_postgres URL")
    exe = build / "target/release/examples/reserve"
    artifact = build / (trial["policy"] + ".cohesive")
    result = subprocess.run([exe, artifact], input=json.dumps(trial), text=True,
                            env=dict(os.environ, COHESIVE_POSTGRES_URL=endpoint),
                            stdout=subprocess.PIPE, check=True, timeout=90)
    data = json.loads(result.stdout)
    for table in ["receipts", "entities"]:
        query = f"\\connect {name}\nSELECT row_to_json(r) FROM cohesive.{table} r;"
        data[table] = [json.loads(line) for line in sql(query).splitlines()]
    return data


def collect(build, output):
    """Use the pinned SDK's isolated lifecycle helper. Keep failed runs out of summaries."""
    sys.path.insert(0, str(build / "lean/Tests"))
    from Live import temporary_postgres

    output.mkdir()
    plan = manifest(build)
    with temporary_postgres(IMAGE) as (url, sql):
        plan["postgres"] = sql("SELECT version(), current_setting('fsync'), "
                               "current_setting('synchronous_commit'), current_setting('default_transaction_isolation');")
        (output / "manifest.json").write_text(json.dumps(plan, indent=2) + "\n")
        with gzip.open(output / "observations.jsonl.gz", "wt") as stream:
            for index, trial in enumerate(plan["trials"]):
                print(index, trial["scenario"], trial["policy"], flush=True)
                data = observe(build, trial, index, url, sql)
                stream.write(json.dumps(data, separators=(",", ":")) + "\n")
                try:
                    check(trial, data)
                except (KeyError, TypeError, ValueError) as exc:
                    raise ValueError(f"behavioral failure in arm {index}: {exc}") from exc
    print("All command outcomes and stored effects reconciled.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    collect(args.build.resolve(), args.output)
