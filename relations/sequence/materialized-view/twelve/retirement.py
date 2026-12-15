"""Compare generation retirement on Linux with default worker settings and verified changes."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import shutil

from compiled_pages import REVISION as PARENT, qualify
from current_pair import enable_typed_pages, stage
from indexed_sources import adapter_project
from linux_spin import containers, worker
from scale_cycles import BUILDS, CYCLES
from spin_comparison import HERE, SPIN, capture, pilot, read_json, response, run, sha, substitute, verification_run

REVISION = "c666e9551dac4692c626f94e2c7cf4e21910b723"
ARMS = ("conventional", "cohesive", "compiled")


def counters(folder):
    """Capture process CPU around each operation, excluding verification and SQL stats."""
    substitute(folder / "scorer/Program.cs",
               ("async Task Measure(", "using var client = Process.GetCurrentProcess();\nasync Task Measure("),
               ("var timer = Stopwatch.StartNew();", """client.Refresh();
    var user = client.UserProcessorTime;
    var kernel = client.PrivilegedProcessorTime;
    var timer = Stopwatch.StartNew();"""),
               ("timer.Stop();", """timer.Stop();
    client.Refresh();
    var userMs = (client.UserProcessorTime - user).TotalMilliseconds;
    var kernelMs = (client.PrivilegedProcessorTime - kernel).TotalMilliseconds;"""),
               ("allocated, costs });", "allocated, userMs, kernelMs, costs });"))


def hosts(output, sdk, control):
    """Build both SDK revisions and the concurrent control from the same checked fixtures."""
    manifests = {}
    for arm, revision in zip(ARMS, (None, PARENT, REVISION), strict=True):
        root = output / ("build-" + arm)
        root.mkdir()
        adapter = None
        variant = "Conventional"
        if revision:
            variant = "Cohesive"
            adapter = adapter_project(root, sdk, revision)
            archive = root / "targets.tar"
            run("git", "archive", "-o", archive, revision, "eng/PackageReadme.targets", cwd=sdk)
            run("tar", "-xf", archive, "-C", root / revision)
        for timing in (False, True):
            folder = stage(root, adapter, variant, timing, not revision)
            reference = folder / "references" / (variant + ".cs")
            expected = control["inputs"]["references/current/Cohesive.cs"] if revision else control["conventional"]
            if sha(reference) != expected:
                raise ValueError("Changed source binding")
            if revision == REVISION:
                substitute(reference, (".UseSourceLookups()", ".UseSourceLookups(separateDocuments: true)"))
                program = folder / "scorer/Program.cs"
                source = program.read_text()
                if source.count("cohesive_root_documents") != (2 if timing else 1):
                    raise ValueError("Changed observation points")
                program.write_text(source.replace("cohesive_root_documents", "cohesive_root_source_documents"))
            if timing:
                counters(folder)
            run("dotnet", "build", "-c", "Release", "--no-restore", "-p:Variant=" + variant, cwd=folder)
            if revision:
                enable_typed_pages(folder, timing)
            target = output / (arm + ("" if timing else "checks"))
            target.mkdir()
            for path in (folder / "bin/Release/net10.0").iterdir():
                if path.suffix in (".dll", ".json"):
                    shutil.copy(path, target)
            settings = read_json(target / "LoadSearch.runtimeconfig.json")["runtimeOptions"]["configProperties"]
            if SPIN in settings:
                raise ValueError("Thread pool override")
            manifests[target.name] = {p.name: sha(p) for p in sorted(target.iterdir())}
    return manifests


def schedule(client, session, statements, reverse):
    """Rotate three isolated workers per shape, retaining the complete seven-operation cycles."""
    runs = []
    for index, shape in enumerate(("flat", "skew")):
        with ExitStack() as stack:
            workers = {}
            for arm in ARMS:
                session.condition = shape + arm
                workers[arm] = stack.enter_context(worker(client, session, "27017", session.output / arm,
                                                          shape + arm, True))
            for step in range(BUILDS + CYCLES):
                offset = step % 3
                order = ARMS[offset:] + ARMS[:offset]
                for arm in reversed(order) if bool(index) != reverse else order:
                    session.condition = f"{shape}-{arm}-{step}"
                    process = workers[arm]
                    print("run", file=process.stdin, flush=True)
                    samples = json.loads(response(process, session.condition))
                    if len(samples) != (1 if step < BUILDS else 7):
                        raise ValueError("Incomplete step")
                    for sample in samples:
                        for cost in sample["costs"]:
                            query = cost.pop("query")
                            if arm == "compiled":
                                query = query.replace("cohesive_root_source_documents", "cohesive_root_documents")
                            cost["statement"] = statements.index(query)
                    runs.append(dict(shape=shape, arm=arm, step=step, samples=samples))
                    print(session.condition, round(sum(s["ms"] for s in samples), 2), flush=True)
            for process in workers.values():
                if process.wait(timeout=30):
                    raise ValueError("Scorer exited unsuccessfully")
    return runs


def measure(output, sdk, reverse):
    """Require Linux qualification and image parity before timing either distribution."""
    prior = read_json(HERE / "linux-spin.json")
    baseline = prior["conditions"]
    control = read_json(HERE / "current-overlap.json")["conditions"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "retirement", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        manifests = hosts(output, sdk, control)
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed database image")
            env = capture("docker", "exec", client, "env")
            if "threadpool" in env.lower():
                raise ValueError("Unexpected thread pool configuration")
            cases = qualify(session, client, baseline)
            runs = schedule(client, session, control["statements"], reverse)
        paths = ("retirement.py", "compiled_pages.py", "linux_spin.py", "current_scale.py", "reference_scale.py",
                 "Scale.cs", "ScaleCycles.cs", "linux-spin.json", "current-overlap.json")
        session.report(dict(parent=PARENT, revision=REVISION, reverse=reverse, cases=cases,
                            linuxImageId=baseline["linuxImageId"], mongoImageId=image, hosts=manifests,
                            inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    measure(args.output.resolve(), args.sdk.resolve(), args.reverse)
