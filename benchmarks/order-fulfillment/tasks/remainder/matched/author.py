"""Run one metered, isolated author against a clean inherited order service."""
import argparse
import asyncio
from pathlib import Path
import shutil
import subprocess

from cohesive_evals.evidence import dump, sha
from cohesive_evals.harness.budget import CALIBRATION
from cohesive_evals.harness.codex import MODEL, SECONDS, controller, run
from cohesive_evals.harness.sandbox import files
from cohesive_evals.runtime import capture
from measure import ARMS, inputs
from sources import DRIVER, HERE
from author_database import CONNECTION, POSTGRES_ENV, carried_database
from freeze_session import freeze

IMAGE = "sha256:4747e9ae8b23ebb2fea10847d5732d16fc0877611afa3b3feb6caa65376f6b11"
REQUEST = DRIVER / "evidence/growth-05/remainder-task.md"
COMMON = """
Work only in /work. PostgreSQL contains the original checkpoint on loopback. Use psql with
the supplied PG environment variables. There is no external network. Supply migrate.sh
(run via sh migrate.sh) to apply the upgrade with the service stopped, and test.sh
(run via sh test.sh) to exercise your changes. Document the commands in SUBMISSION.md.
The independent grader starts from a clean restore, builds the app, runs the migration
twice and starts the built service. Keep generated files out of source.
"""
CS = """
Use the existing .NET 10 application and offline packages. Build with dotnet build
src/Fulfillment.Application -c Release. The grader runs dotnet src/Fulfillment.Application/bin/Release/net10.0/Fulfillment.Application.dll
--urls http://127.0.0.1:5088 with ConnectionStrings__Orders supplied.
"""
LEAN = """
Use the existing Lean SDK declarations in Examples/EvalOrder.lean and Shipping.lean.
The read-only SDK sources are under /sdk. Use build-model to check both modules and
export /tmp/model.cohesive. It also writes the program hash in /tmp/model.sha256.
The generic Rust host checks cohesive.deployment.pin->>'model' against that hash.
Keep the existing placement and partition. The grader builds with build-model and starts
cohesive-runtime serve /tmp/model.cohesive. COHESIVE_RESOURCE_primary and COHESIVE_ADDR
are supplied. Express the business logic and HTTP API in Lean. The host is fixed.
"""


def options(root, arm):
    """Mount only language tools and the admitted SDK, never the solution or grader."""
    env = dict(POSTGRES_ENV, DOTNET_CLI_HOME="/tmp/dotnet", NUGET_PACKAGES="/tmp/nuget",
               DOTNET_CLI_TELEMETRY_OPTOUT="1", ConnectionStrings__Orders=CONNECTION)
    mounts = []
    if arm == "lean-rust":
        env.update(COHESIVE_ADDR="127.0.0.1:5088",
                   COHESIVE_RESOURCE_primary="postgres://postgres:fixture-only@127.0.0.1:5432/orders?sslmode=disable",
                   PATH="/lean/bin:/usr/local/bin:/usr/bin:/bin", LEAN_PATH="/tmp/lib:/sdk/.lake/build/lib/lean")
        mounts = [(root / "toolchain", "/lean"), (root / "sdk", "/sdk"),
                  (root / "z3", "/usr/local/bin/z3"), (HERE / "build-model", "/usr/local/bin/build-model"),
                  (root / "lean-rust/runtime", "/usr/local/bin/cohesive-runtime")]
    return [item for k, v in env.items() for item in ("-e", f"{k}={v}")] + [
        item for path, target in mounts for item in ("-v", f"{path}:{target}:ro")]


def starter(root, arm):
    """Select the partial-release implementation only."""
    return (root if arm == "lean-rust" else root / "dotnet") / "starter" / arm


async def pilot(root, binary, arm, output):
    """Save the dispatch, freeze the completed source and meter with the common calibration rule."""
    source = starter(root, arm)
    _, _, archive, digest = inputs(root, arm)
    session = output / arm
    work = session / "work"
    session.mkdir(parents=True)
    shutil.copytree(source, work)
    for path in [work, *work.rglob("*")]:
        path.chmod(0o777 if path.is_dir() else 0o666)
    packet = CALIBRATION.prompt(REQUEST.read_text()) + COMMON + (LEAN if arm == "lean-rust" else CS)
    dump(session / "dispatch.json", dict(arm=arm, model=MODEL, effort="medium", seconds=SECONDS,
         tokens=CALIBRATION.limit, policy=CALIBRATION.name, source=files(source), packet=packet,
         controller=capture("codex", "--version"), image=IMAGE, execServer=sha(binary), database=digest))
    async with controller(work, binary, MODEL, None, writable=True, extra_args=options(root, arm),
                          image=IMAGE) as (app, container, thread, env, tools):
        with carried_database(container, archive, digest):
            result = await run(app, thread, env, packet, session, CALIBRATION, effort="medium")
            subprocess.run(["docker", "pause", container], check=True)
            try:
                dump(session / "session.json", dict(result, tools=tools))
                freeze(source, session, session / "frozen", source_only=True)
            finally:
                subprocess.run(["docker", "unpause", container], check=True)
    print(arm, result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("binary", type=Path)
    parser.add_argument("arm", choices=ARMS)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    asyncio.run(pilot(args.inputs.resolve(), args.binary.resolve(), args.arm, args.output.resolve()))
