"""Compare competing Load Search writers and transaction-local owner deduplication."""
import argparse
import json
from pathlib import Path
import shutil

from batch_moves import build
from linux_spin import containers, worker
from retirement import HERE, capture, pilot, read_json, response, run, sha, substitute, verification_run


def prepare(output, builds, startup):
    """Reuse the batch host and split its write checks from final document verification."""
    host = build(output, builds, startup)
    folder = output / "build"
    program = folder / "scorer/Program.cs"
    prefix, _ = program.read_text().split("const int n = 256;")
    program.write_text(prefix + (HERE / "WriterMoves.cs").read_text())
    substitute(program, ('throw new InvalidDataException("Unexpected write set");', '''throw new InvalidDataException("Unexpected write set");
    await VerifyDocuments(expected);
}

async Task VerifyDocuments(string[] expected)
{'''))
    run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", "-p:Variant=Cohesive", cwd=folder)
    file = output / "batch/LoadSearch.dll"
    shutil.copy(folder / "bin/Release/net10.0/LoadSearch.dll", file)
    host[file.name] = sha(file)
    return host


def schedule(session, client, shape, reverse):
    """Start fresh stores and mirror the order of all nine writer and delivery combinations."""
    name = shape + str(int(reverse))
    session.condition = name
    streams = []
    with worker(client, session, "27017", session.output / "batch", name, True) as process:
        print("run", file=process.stdin, flush=True)
        if response(process, name) != "on/on":
            raise pilot.VerdictError(name, "Missing durability or safety checks")
        order = [(writers, mode) for writers in (1, 2, 4) for mode in ("unique", "repeat", "fold")]
        for writers, mode in (order[::-1] if reverse else order):
            for direction in ("out", "back"):
                session.condition = f"{name}-{writers}-{mode}-{direction}"
                print(writers, mode, direction, file=process.stdin, flush=True)
                result = json.loads(response(process, session.condition))
                if len(result["groups"]) != 64:
                    raise pilot.VerdictError(session.condition, "Incomplete delivery")
                streams.append(dict(writers=writers, mode=mode, direction=direction, **result))
            print(name, writers, mode, flush=True)
        print("stop", file=process.stdin, flush=True)
        if process.wait(timeout=30):
            raise RuntimeError("Worker failed after verification")
    return dict(shape=shape, reverse=reverse, durability="on/on", streams=streams)


def measure(output, builds, startup):
    """Measure four matched schedules with pinned SDK binaries and default Linux workers."""
    prior = read_json(HERE / "optimized-pages.json")
    baseline = prior["conditions"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "writermoves", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        host = prepare(output, builds, startup)
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed fixture images")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Unexpected thread-pool override")
            runs = [schedule(session, client, shape, reverse)
                    for shape in ("flat", "skew") for reverse in (False, True)]
        paths = ("writer_moves.py", "WriterMoves.cs", "batch_moves.py", "BatchMoves.cs", "owner-start.json",
                 "optimized-pages.json", "retirement-allocations.json", "client_costs.py", "linux_spin.py")
        session.report(dict(host=host, inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "builds", "startup"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.startup.resolve())
