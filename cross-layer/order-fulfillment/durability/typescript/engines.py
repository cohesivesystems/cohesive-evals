"""Kill a worker inside its second activity and require recovery without another start."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import socket

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3]))
sys.path.insert(0, str(HERE.parents[1] / "verification"))
from cohesive_evals.evidence import dump, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, host, run, wait
from verify import free_port


def ready(port):
    """Return whether the local Temporal service has opened its endpoint."""
    with socket.socket() as listener:
        return listener.connect_ex(("127.0.0.1", port)) == 0


def recover(engine, folder, env, output):
    """Require one first-activity effect before SIGKILL and one second effect on restart."""
    marker = output / f"{engine}.log"
    script = "temporal.mjs" if engine == "temporal" else "cluster.mjs"
    args = ["node", script, engine]
    with (output / f"{engine}-worker.log").open("w") as log:
        first = subprocess.run([*args, "start", marker], cwd=folder, env=env, timeout=120,
                               stdout=log, stderr=log)
        if first.returncode != -9 or marker.read_text().splitlines() != ["first"]:
            raise RuntimeError(f"{engine} missed the kill barrier, see worker log")
        resumed = run(*args, "restart", str(marker), cwd=folder, env=env, stderr=log,
                      stdout=subprocess.PIPE, text=True, timeout=120).stdout
    result = json.loads(resumed.splitlines()[-1])
    effects = marker.read_text().splitlines()
    if result["value"] != "done" or effects != ["first", "second"]:
        raise RuntimeError(f"{engine} did not resume cleanly: {effects}")
    return dict(**result, effects=effects, firstExit=first.returncode)


def main():
    """Run three local feasibility checks in fresh stores and retain a compact report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--temporal", default="temporal")
    args = parser.parse_args()
    output = args.output.resolve()
    with tempfile.TemporaryDirectory() as tmp, verification_run(output, "workflow-probe", ()) as db:
        folder = Path(tmp) / "engines"
        shutil.copytree(HERE / "engines", folder, ignore=shutil.ignore_patterns("node_modules"))
        run("npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund", cwd=folder)
        results = {}
        for engine in ("effect", "alchemy"):
            run("docker", "exec", db.container, "createdb", "-U", "postgres", engine)
            results[engine] = recover(engine, folder, dict(os.environ, PGPORT=db.port), output)
        port = free_port()
        server = [args.temporal, "server", "start-dev", "--ip", "127.0.0.1", "--port", str(port),
                  "--headless", "--db-filename", str(folder / "temporal.db")]
        with host(server, folder, output, os.environ) as process:
            wait(process, lambda: ready(port), "Temporal dev server")
            env = dict(os.environ, TEMPORAL_ADDRESS=f"127.0.0.1:{port}")
            results["temporal"] = recover("temporal", folder, env, output)
        dump(output / "engines.json", dict(engines=results, postgres=db.image_id, node=capture("node", "--version"),
             temporal=capture(args.temporal, "--version"), lock=sha(folder / "package-lock.json")))


if __name__ == "__main__":
    main()
