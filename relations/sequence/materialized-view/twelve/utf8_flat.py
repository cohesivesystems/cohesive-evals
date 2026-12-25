"""Compare string and UTF-8 adapters on flat workloads with CPU admission before each pair."""
import argparse
from pathlib import Path
import shutil

from skew_tail import HERE, capture, containers, pair, pilot, read_json, sha, stage, verification_run

VARIANTS = ("cohesive", "compiled")


def prepare(output, builds, clients, baseline):
    """Install the same counter host twice, substituting only the archived parent adapter."""
    stage(output, builds, clients, baseline["hosts"])
    parent = output / "cohesive"
    shutil.copytree(output / "compiled", parent)
    adapter = "Cohesive.Adapters.Postgres.dll"
    shutil.copy(clients / "cohesive" / adapter, parent)
    hosts = {}
    measured = sha(output / "compiled/LoadSearch.dll")
    for arm in VARIANTS:
        hosts[arm] = {path.name: sha(path) for path in sorted((output / arm).iterdir())}
        expected = baseline["hosts"][arm] | {"LoadSearch.dll": measured}
        if hosts[arm] != expected:
            raise ValueError(f"Unexpected runtime dependency in {arm}")
    return hosts


def measure(output, builds, clients):
    """Run opposing ABBA schedules on separate fixtures, retaining every load observation."""
    prior = read_json(HERE / "utf8-refresh.json")
    baseline = prior["conditions"]
    if not prior["passed"]:
        raise ValueError("Missing qualified SDK hosts")
    statements = read_json(HERE / "current-overlap.json")["conditions"]["statements"]
    # This workload uses the same array upsert and fresh insert for both adapters.
    statements[16] = baseline["writes"][0]
    if statements[16].split("\non conflict")[0] != baseline["writes"][1]:
        raise ValueError("Unrecognized fresh insert")
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "utf8flat", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        hosts = prepare(output, builds, clients, baseline)
        runs = []
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed database images")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Unexpected thread pool override")
            for batch in range(2):
                runs.extend(pair(session, client, batch, statements, shape="flat", variants=VARIANTS, gate_builds=True))
        paths = ("utf8_flat.py", "skew_tail.py", "client_costs.py", "linux_spin.py", "utf8-refresh.json",
                 "current-overlap.json", "retirement-allocations.json")
        session.report(dict(parent=baseline["parent"], revision=baseline["revision"], hosts=hosts,
                            linuxImageId=baseline["linuxImageId"], mongoImageId=image,
                            inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "builds", "clients"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.clients.resolve())
