"""Build and check trusted Load Lifecycle references against independent histories."""

import argparse
from contextlib import ExitStack, contextmanager
import json
import os
import platform
from pathlib import Path
import re
import select
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from cohesive_evals.errors import AdapterError
from cohesive_evals.evidence import sha
from cohesive_evals.evolution import index_graph, read, score
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture
from controls import mutate, WITNESSES
from histories import cases, generated, number, RESTART
from oracle import Oracle

GRAPH = read(HERE / "graph-v1.json")
ARMS = ("Conventional", "Cohesive", "conventional-ts", "alchemy")


class Mismatch(AssertionError):
    """A successfully observed discrepancy with its named history and operation."""

    def __init__(self, label, step, expected, actual):
        """Keep the expected and observed evidence distinct from process errors."""
        self.assertion = label
        self.step = step
        self.expected = expected
        self.actual = actual
        super().__init__(f"{label} step {step}: expected {expected}, observed {actual}")


def build(folder, arm, partial, sdk, fault=None):
    """Stage one isolated application and return its invocation and source hashes."""
    folder.mkdir()
    cs = arm in ("Conventional", "Cohesive")
    src = HERE / "references" / ("dotnet" if cs else "node")
    if cs:
        for name in ("Loads.csproj", "Program.cs"):
            shutil.copy(src / name, folder)
        model = src / f"{arm}.cs"
        target = folder / "Application.cs"
        commands = [["dotnet", "build", "-c", "Release", "-m:2", "-p:NuGetAudit=false"]]
        if arm == "Cohesive":
            commands[0].append(f"-p:SdkRoot={sdk}")
        launch = ["dotnet", "bin/Release/net10.0/Loads.dll"]
    else:
        packages = HERE.parent / "order-fulfillment/conditions/alchemy"
        for name in ("package.json", "package-lock.json", "tsconfig.json"):
            shutil.copy(packages / name, folder)
        (folder / "src").mkdir()
        shutil.copy(src / "server.ts", folder / "src")
        model = src / ("alchemy.ts" if arm == "alchemy" else "conventional.ts")
        target = folder / "src/application.ts"
        commands = [["npm", "ci", "--offline", "--ignore-scripts", "--no-audit", "--no-fund"],
                    ["node_modules/.bin/tsc"]]
        launch = ["node", "dist/server.js"]
    source = model.read_text()
    if not partial:
        source = re.sub(r"(?ms)^ *// BEGIN PARTIAL\n.*?^ *// END PARTIAL\n", "", source)
        if "RecordDelivery" in source:
            raise ValueError("Stage 2 operation leaked into the starter")
    if fault:
        source = mutate(source, fault)
    target.write_text(source)
    hashes = {str(p.relative_to(folder)): sha(p) for p in folder.rglob("*") if p.is_file()}
    for cmd in commands:
        result = subprocess.run(cmd, cwd=folder, capture_output=True, text=True, timeout=240)
        if result.returncode:
            raise AdapterError("build", (result.stdout + result.stderr)[-3000:])
    return launch, hashes


@contextmanager
def worker(folder, launch, env):
    """Keep one foreground application alive until reset or process kill."""
    process = subprocess.Popen(launch, cwd=folder, env=env, stdin=-1, stdout=-1, text=True)

    def receive():
        """Bound startup and each reply so dead processes never count as defects."""
        if not select.select([process.stdout], [], [], 20)[0]:
            raise AdapterError("infrastructure", "Reference deadline exceeded")
        line = process.stdout.readline()
        if not line:
            raise AdapterError("infrastructure", "Reference exited before response")
        return line.strip()

    def send(command):
        """Request one complete reply over the private local pipe."""
        print(json.dumps(command), file=process.stdin, flush=True)
        try:
            return json.loads(receive())
        except ValueError as error:
            raise AdapterError("protocol", "Invalid JSON response") from error

    try:
        if receive() != "ready":
            raise AdapterError("protocol", "Missing ready marker")
        yield send
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=10)
        process.stdin.close()
        process.stdout.close()


def canonical(snapshot):
    """Ignore array order across loads and retain repeated rows and per-load event order."""
    if not isinstance(snapshot, dict) or set(snapshot) != {"loads", "history", "search"}:
        raise AdapterError("protocol", "Missing observation collection")
    for rows in snapshot.values():
        if not isinstance(rows, list) or any(not isinstance(r, dict) or not isinstance(r.get("load"), str)
                                            for r in rows):
            raise AdapterError("protocol", "Malformed observation")
        rows.sort(key=lambda row: row["load"])
    return snapshot


def check(label, index, expected, actual):
    """Compare JSON with type fidelity, including numeric fields and missing values."""
    if json.dumps(expected, sort_keys=True) != json.dumps(actual, sort_keys=True):
        raise Mismatch(label, index, expected, actual)


def verify(folder, launch, env, partial, fault=None):
    """Reset between histories, discarding lost replies before cold application restart."""
    observed = {}
    schedules = list(cases(partial))
    if fault:
        schedules = [(key, history) for key, history in schedules if key == fault]
        if len(schedules) != 1:
            raise ValueError(f"Expected a unique probe for {fault}")
    elif partial:
        schedules.extend((f"seed-{i}", generated(i)) for i in range(12))
    with ExitStack() as stack:
        send = stack.enter_context(worker(folder, launch, env))
        for label, history in schedules:
            model = Oracle()
            steps = list(number(history))
            check(label, "reset", {"result": "OK"}, send({"op": "Reset"}))
            for i, request in enumerate(steps):
                if request == RESTART:
                    stack.close()
                    send = stack.enter_context(worker(folder, launch, env))
                else:
                    expected = model.apply(request)
                    reply = send(request)
                    if (label in ("recovery.dispatch", "interaction.recovery")
                            and steps[i+1:i+2] == [RESTART]):
                        continue
                    check(label, i, expected, reply)
                check(label, i, model.observe(), canonical(send({"op": "Observe"})))
            observed.setdefault(label, []).append(len(steps))
    if fault:
        raise Mismatch(fault, "survived", "defect detected", "passed")
    task = "partial-delivery" if partial else "baseline"
    outcomes = {key: "pass" for key in observed if not key.startswith("seed-")}
    if outcomes.keys() != index_graph(GRAPH)[task].keys():
        raise ValueError("Schedules do not match the obligation graph")
    return dict(task=task, status="observed", outcomes=outcomes, schedules=observed)


def database(session, db):
    """Provision a distinct database for a single application and its restarts."""
    capture("docker", "exec", session.container, "createdb", "-U", "postgres", db)
    return dict(os.environ, PGHOST="127.0.0.1", PGPORT=session.port, PGUSER="postgres",
                PGDATABASE=db, PGPASSWORD="fixture-only",
                LOAD_DB=f"Host=127.0.0.1;Port={session.port};Database={db};"
                        "Username=postgres;Password=fixture-only")


def controls(session, sdk):
    """Require every planted defect to diverge at its named operation and field twice."""
    results = {}
    for label, (index, field) in WITNESSES.items():
        name = "fault_" + label.replace(".", "_")
        session.condition = name
        folder = session.output / name
        launch, inputs = build(folder, "Conventional", True, sdk, label)
        witnesses = []
        for turn in range(2):
            session.condition = f"{name}_{turn}"
            env = database(session, session.condition)
            try:
                verify(folder, launch, env, True, label)
            except Mismatch as mismatch:
                if (mismatch.assertion != label or mismatch.step != index
                        or field not in mismatch.expected or field not in mismatch.actual
                        or mismatch.expected[field] == mismatch.actual[field]):
                    raise
                witnesses.append(dict(step=index, field=field, expected=mismatch.expected[field],
                                      actual=mismatch.actual[field]))
        if len(witnesses) != 2:
            raise ValueError(f"Missing evidence for {label}")
        results[label] = dict(inputs=inputs, witnesses=witnesses)
        print(label, "detected twice", flush=True)
    return results


def qualify(output, sdk, arms):
    """Build clean starters and finals, repeating each in two disposable databases."""
    if capture("git", "-C", str(sdk), "status", "--porcelain", "--untracked-files=no"):
        raise ValueError("Expected a clean SDK checkout")
    with verification_run(output, "loads", Mismatch) as session:
        results = {}
        for arm in arms:
            steps = [[], []]
            inputs = {}
            for partial in (False, True):
                name = arm.lower().replace("-", "_") + str(int(partial))
                folder = output / name
                session.condition = f"build-{name}"
                launch, inputs[name] = build(folder, arm, partial, sdk)
                for turn in range(2):
                    db = session.condition = f"{name}_{turn}"
                    env = database(session, db)
                    steps[turn].append(verify(folder, launch, env, partial))
                    print(db, "passed", flush=True)
            results[arm] = dict(inputs=inputs, runs=steps,
                                scores=[score(GRAPH, {"steps": path}) for path in steps])
        mutations = controls(session, sdk) if "Conventional" in arms else {}
        session.report(dict(arms=results, controls=mutations,
                            sdk=capture("git", "-C", str(sdk), "rev-parse", "HEAD"),
                            node=capture("node", "--version"), dotnet=capture("dotnet", "--version"),
                            evaluator={p.name: sha(p) for p in HERE.glob("*.py")},
                            python=platform.python_version(), scorer=sha(HERE.parents[1] / "cohesive_evals/evolution.py"),
                            graph=sha(HERE / "graph-v1.json"), contract=sha(HERE / "contract.md"),
                            obligations=sha(HERE / "obligations.md")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("--arm", choices=ARMS)
    args = parser.parse_args()
    qualify(args.output.resolve(), args.sdk.resolve(), [args.arm] if args.arm else ARMS)
