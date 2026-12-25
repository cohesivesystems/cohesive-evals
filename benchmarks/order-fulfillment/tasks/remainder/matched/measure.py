"""Time three release services on separately restored PostgreSQL checkpoints without network egress."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.harness.sandbox import SDK, files
from cohesive_evals.runtimes import Runtime
from cohesive_evals.runtime import capture
from client import SIZE
from fixture import READ, check, setup
from sources import HERE, LOCK, PROJECT, REFERENCE, TASK
from author_database import IMAGE, carried_database
from grade_release import DOTNET, command, compiled_host, serve

ARMS = ("conventional", "cohesive", "lean-rust")
CLIENT = "sha256:9ef1a599f863231c3d91e941389bfdc4a2d6070557243d54df1a4e57015b960e"
DOTNET_RELEASE = Runtime((*DOTNET.build, "-c", "Release"),
                         ("dotnet", f"{PROJECT}/bin/Release/net10.0/Fulfillment.Application.dll"), DOTNET.listen)
RUST = Runtime(("test", "-x", "./runtime"), ("./runtime", "serve", "Candidate.cohesive"))
ENV = {"Logging__LogLevel__Default": "Warning", "COHESIVE_ADDR": "127.0.0.1:5088",
       "COHESIVE_RESOURCE_primary": "postgres://postgres:fixture-only@127.0.0.1:5432/orders?sslmode=disable"}


def sql(db, query):
    """Run trusted setup and physical checks via an independent PostgreSQL client."""
    return capture("docker", "exec", db, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-U", "postgres",
                   "-d", "orders", "-c", query)


def inputs(root, arm):
    """Bind each implementation to its archived dependencies, sources and carried database."""
    if arm == "lean-rust":
        work = root / arm
        evidence = TASK / arm / "evidence"
        record = read_json(evidence / "report.json")["conditions"]
        if sha(work / "Candidate.cohesive") != record["build"]["models"]["Candidate"]:
            raise ValueError("Candidate drift")
        digest = record["checkpoint"]["databaseSha256"]
        runtime = RUST
    else:
        work = root / "dotnet" / arm
        evidence = TASK / "evidence" / arm
        if files(work) != read_json(root / "dotnet" / (arm + ".json")):
            raise ValueError("Reference source changed")
        if sha(work / LOCK) != REFERENCE["arms"][arm]["packageLockSha256"]:
            raise ValueError("Unexpected lock")
        digest = REFERENCE["arms"][arm]["databaseSha256"]
        runtime = DOTNET_RELEASE
    return runtime, work, evidence / "database.dump", digest


def provision(host, db, arm, runtime):
    """Migrate and populate outside the measured interval."""
    if arm == "conventional":
        command(host, *runtime.program, "--migrate-only=true")
    else:
        script = TASK / ("lean-rust/upgrade.sql" if arm == "lean-rust" else "repairs/cohesive.sql")
        sql(db, script.read_text())
    sql(db, setup(arm))


def timed(host, db, arm, runtime):
    """Check every key independently before and after a timed batch."""
    provision(host, db, arm, runtime)
    return requests(host, db, arm, runtime)


def requests(host, db, arm, runtime, copies=2 * SIZE):
    """Exercise the same fixed request set while auditing all background orders too."""
    query = READ[arm]

    def audit(done):
        """Compare the same ordered field list for every fixture using a fresh connection."""
        check(arm, [json.loads(line) for line in sql(db, query).splitlines()], done, copies)

    audit(False)
    with serve(host, runtime=runtime):
        raw = capture("docker", "run", "--rm", "--read-only", "--cap-drop", "ALL",
                      "--security-opt", "no-new-privileges", "--user", "1654:1654",
                      "--network", "container:" + host, "-v", f"{HERE / 'client.py'}:/client.py:ro",
                      CLIENT, "python", "-B", "/client.py", timeout=180)
    audit(True)
    return json.loads(raw)


def measure(root, output):
    """Compile each service once. Rotate the order and restore before every measured launch."""
    output.mkdir(parents=True)
    manifest = dict(postgres=IMAGE, sdk=SDK, client=CLIENT, clientSha=sha(HERE / "client.py"), arms={})
    with ExitStack() as stack:
        hosts = {}
        for arm in ARMS:
            runtime, source, dump_path, digest = inputs(root, arm)
            host, build = stack.enter_context(compiled_host(source, environment=ENV, runtime=runtime))
            if build.returncode:
                raise RuntimeError(f"{arm} build failed: " + (build.stdout + build.stderr)[-1800:])
            if command(host, "test", "-x", "/usr/bin/curl", check=False).returncode:
                raise RuntimeError("Missing readiness client")
            binary = "runtime" if arm == "lean-rust" else runtime.program[1]
            binary_hash = command(host, "sha256sum", binary).stdout.split()[0]
            hosts[arm] = host, runtime, dump_path, digest
            manifest["arms"][arm] = dict(archive=digest, build=binary_hash, sources=files(source))
        dump(output / "manifest.json", manifest)
        for trial in range(len(ARMS)):
            for arm in ARMS[trial:] + ARMS[:trial]:
                print(trial, arm, flush=True)
                host, runtime, dump_path, digest = hosts[arm]
                with carried_database(host, dump_path, digest) as db:
                    batch = timed(host, db, arm, runtime)
                dump(output / f"{trial}-{arm}.json", batch)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    measure(args.inputs.resolve(), args.output.resolve())
