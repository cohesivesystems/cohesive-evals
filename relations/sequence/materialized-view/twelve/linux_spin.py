"""Replay the untraced four-way comparison on Linux using a prior run's portable .NET hosts."""
import argparse
from contextlib import contextmanager
from functools import partial
import json
from pathlib import Path
import shutil
import subprocess

from spin_comparison import ARMS, HERE, SPIN, capture, pilot, replacements, response, sha, verification_run
from cohesive_evals.evidence import read_json

IMAGE = "mcr.microsoft.com/dotnet/sdk:10.0.402"


def copy_hosts(builds, output, baseline):
    """Copy only managed artifacts, checking provenance, reference hashes and paired settings."""
    previous = read_json(builds / "report.json")
    if not previous["passed"]:
        raise ValueError("Missing successful source run")
    for key in ("revision", "cases", "spinKey", "dotnet", "mongoImageId"):
        if previous["conditions"][key] != baseline[key]:
            raise ValueError(f"Changed source run {key}")
    control = read_json(HERE / "current-overlap.json")["conditions"]
    hosts = {arm: builds / arm for arm in ARMS}
    hosts["conventionalchecks"] = builds / "conventional-checks"
    hosts["cohesivechecks"] = builds / baseline["revision"] / "cohesive-checks"
    manifests = {}
    for name, folder in hosts.items():
        if not name.endswith("zero"):
            conventional = name.startswith("conventional")
            reference = "Conventional.cs" if conventional else "Cohesive.cs"
            expected = control["conventional"] if conventional else control["inputs"]["references/current/Cohesive.cs"]
            if sha(folder / "references" / reference) != expected:
                raise ValueError(f"Changed reference {name}")
        target = output / name
        target.mkdir()
        for path in (folder / "bin/Release/net10.0").iterdir():
            if path.suffix in (".dll", ".json"):
                shutil.copy(path, target)
        manifests[name] = {p.name: sha(p) for p in sorted(target.iterdir())}
    config = "LoadSearch.runtimeconfig.json"
    for arm in ARMS[:2]:
        zero = arm + "zero"
        changed = read_json(output / zero / config)
        if changed["runtimeOptions"]["configProperties"].pop(SPIN) != 0 or changed != read_json(output / arm / config):
            raise ValueError("Unexpected spin configuration")
        if manifests[arm] | {config: manifests[zero][config]} != manifests[zero]:
            raise ValueError("Different binaries within a pair")
    return manifests


@contextmanager
def containers(session, image):
    """Share fixture loopback inside Linux so the original connection strings work unchanged."""
    mongo = session.container + "-mongo"
    client = session.container + "-client"
    network = "container:" + session.container
    capture("docker", "run", "-d", "--network", network, "--name", mongo, pilot.MONGO, "--bind_ip", "127.0.0.1")
    try:
        capture("docker", "run", "-d", "--network", network, "--name", client,
                "-v", f"{session.output}:/hosts:ro", image, "sleep", "infinity")
        try:
            yield client, capture("docker", "inspect", mongo, "--format", "{{.Image}}")
        finally:
            capture("docker", "rm", "-f", client)
    finally:
        capture("docker", "rm", "-fv", mongo)


def command(client, session, host, database):
    """Create a fresh SQL database and return the Linux launcher on the shared loopback."""
    capture("docker", "exec", session.container, "createdb", "-U", "postgres", database)
    return ["docker", "exec", "-i", "-w", "/hosts/" + host, client,
            "dotnet", "LoadSearch.dll", "5432", "27017", database]


@contextmanager
def worker(client, session, port, folder, name, tiered):
    """Park a Linux process at the normal schedule barrier until a verified result arrives."""
    if port != "27017" or not tiered:
        raise ValueError("Unexpected worker configuration")
    with (session.output / (name + ".log")).open("w") as log:
        process = subprocess.Popen(command(client, session, folder.name, name), text=True,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log)
        try:
            if response(process, name) != "ready":
                raise ValueError("Missing initial barrier")
            yield process
        finally:
            if process.poll() is None:
                process.kill()
            process.wait()
            process.stdin.close()
            process.stdout.close()


def measure(output, builds, reverse):
    """Requalify both references inside Linux before running the same balanced schedule."""
    original = read_json(HERE / "spin-comparison.json")
    baseline = original["conditions"]
    if not original["passed"] or baseline["spinKey"] != SPIN:
        raise ValueError("Missing spin comparison")
    image = capture("docker", "image", "inspect", IMAGE, "--format", "{{.Id}}")
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "linuxspin", pilot.VerdictError, server_args=options) as session:
        session.condition = "setup"
        manifests = copy_hosts(builds, output, baseline)
        with containers(session, image) as (client, mongo):
            if session.image_id != original["postgresImageId"] or mongo != baseline["mongoImageId"]:
                raise ValueError("Database image mismatch")
            info = capture("docker", "exec", client, "dotnet", "--info")
            cpus = int(capture("docker", "exec", client, "nproc"))
            kernel = capture("docker", "exec", client, "uname", "-rm")
            cases = {}
            for arm in ARMS[:2]:
                for mode in ("reference", "drop-type", "drop-move"):
                    name = arm + "_" + mode.replace("-", "_")
                    session.condition = name
                    result = json.loads(capture(*command(client, session, arm + "checks", name), mode))
                    if result != baseline["cases"][name]:
                        raise pilot.VerdictError(name, str(result))
                    cases[name] = result
                    print(name, result, flush=True)
            statements = read_json(HERE / "current-overlap.json")["conditions"]["statements"]
            runs = replacements(session, "27017", output, statements, partial(worker, client), reverse=reverse)
            paths = ("linux_spin.py", "spin_comparison.py", "spin-comparison.json", "current-overlap.json")
            session.report(dict(revision=baseline["revision"], spinKey=SPIN, mongoImageId=mongo, linuxImageId=image,
                                kernel=kernel, cpus=cpus, reverse=reverse, dotnetInfo=info, manifests=manifests, cases=cases,
                                inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("builds", type=Path)
    parser.add_argument("--reverse", action="store_true", help="Reverse all four positions within each round")
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.reverse)
