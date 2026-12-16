"""Repeat skewed single-change cycles on macOS with paired CPU admission and Linux pressure counters."""
import argparse
from contextlib import ExitStack
import ctypes
import json
from pathlib import Path
import shutil
import time

from client_costs import ARMS, stage, summarize
from linux_spin import containers, worker
from retirement import HERE, capture, pilot, read_json, response, run, sha, substitute, verification_run

BUILDS = 5
CYCLES = 52


def ticks():
    """Sum per-CPU Darwin ticks, releasing the Mach buffer after each fresh snapshot."""
    lib = ctypes.CDLL(None)
    cores = ctypes.c_uint()
    count = ctypes.c_uint()
    values = ctypes.POINTER(ctypes.c_uint)()
    if lib.host_processor_info(lib.mach_host_self(), 2, ctypes.byref(cores),
                               ctypes.byref(values), ctypes.byref(count)):
        raise RuntimeError("Missing per-CPU counters")
    try:
        if not cores.value or count.value != cores.value * 4:
            raise RuntimeError("Unexpected CPU tick layout")
        return [sum(values[i:count.value:4]) for i in range(4)]
    finally:
        task = ctypes.c_uint.in_dll(lib, "mach_task_self_")
        if lib.vm_deallocate(task, values, ctypes.c_size_t(count.value * 4)):
            raise RuntimeError("Failed to release CPU snapshot")


def idle(start, end):
    """Return percent idle between two wrapping Darwin CPU snapshots."""
    delta = [(b - a) % 2**32 for a, b in zip(start, end, strict=True)]
    return round(100 * delta[2] / sum(delta), 2)


def admit():
    """Wait for 70% idle before each pair, retaining missed windows for sensitivity analysis."""
    windows = []
    start = ticks()
    for _ in range(12):
        time.sleep(0.5)
        end = ticks()
        windows.append(idle(start, end))
        if windows[-1] >= 70:
            break
        start = end
    return windows


def pressure(client):
    """Snapshot cumulative Linux VM stall microseconds outside the timed workers."""
    text = capture("docker", "exec", client, "cat", "/proc/pressure/cpu", "/proc/pressure/io",
                   "/proc/pressure/memory")
    return [int(line.split("total=")[1]) for line in text.splitlines() if line.startswith("some ")]


def prepare(output, builds, clients, baseline):
    """Reuse the client counters and extend the skewed branch to the sustained schedule."""
    stage(output, builds, clients, baseline["hosts"])
    hashes = {}
    for arm, variant in zip(ARMS, ("Conventional", "Cohesive"), strict=True):
        folder = output / ("build-" + arm)
        substitute(folder / "scorer/Program.cs",
                   ('int builds = args[2].StartsWith("skew") ? 1 : 5;', f'int builds = {BUILDS};'),
                   ('int cycles = builds == 1 ? 0 : 52;', f'int cycles = {CYCLES};'))
        run("dotnet", "build", "-c", "Release", "--no-restore", "-p:Variant=" + variant, cwd=folder)
        target = output / arm / "LoadSearch.dll"
        shutil.copy(folder / "bin/Release/net10.0/LoadSearch.dll", target)
        hashes[arm] = sha(target)
    return hashes


def pair(session, client, batch, statements, cycles=CYCLES, *, shape="skew", variants=ARMS, gate_builds=False):
    """Alternate the leading worker in ABBA blocks and reverse every position in batch two."""
    rows = []
    arms = variants if batch == 0 else variants[::-1]
    with ExitStack() as stack:
        workers = {}
        for arm in arms:
            session.condition = f"{shape}{batch}{arm}"
            workers[arm] = stack.enter_context(worker(client, session, "27017", session.output / arm,
                                                      session.condition, True))
        for step in range(BUILDS + cycles):
            windows = admit() if gate_builds or step >= BUILDS else []
            start = pressure(client)
            clock = time.monotonic_ns()
            results = {}
            for arm in arms if step % 4 in (0, 3) else arms[::-1]:
                session.condition = f"{shape}{batch}{arm}-{step}"
                process = workers[arm]
                before = ticks()
                print("run", file=process.stdin, flush=True)
                samples = json.loads(response(process, session.condition))
                available = idle(before, ticks())
                for sample in samples:
                    summarize(sample, statements)
                results[arm] = dict(idle=available, samples=samples)
            end = pressure(client)
            elapsed = (time.monotonic_ns() - clock) / 1000
            cpu, io, memory = [b - a for a, b in zip(start, end, strict=True)]
            targets = [[(s["mode"], s["roots"]) for s in r["samples"]] for r in results.values()]
            if targets[0] != targets[1] or len(targets[0]) != (1 if step < BUILDS else 7):
                raise pilot.VerdictError(session.condition, "Different workload")
            rows.append(dict(batch=batch, step=step, windows=windows, results=results,
                             elapsedUs=elapsed, cpuUs=cpu, ioUs=io, memoryUs=memory))
            print(batch, step, windows[-1:], [(a, r["idle"], round(sum(s["ms"] for s in r["samples"])))
                                             for a, r in results.items()], flush=True)
        for process in workers.values():
            if process.wait(timeout=30):
                raise ValueError("Verifier failed")
    return rows


def measure(output, builds, clients):
    """Validate the full refresh binaries and images before collecting both mirrored batches."""
    prior = read_json(HERE / "full-refresh.json")
    baseline = prior["conditions"]
    statements = read_json(HERE / "current-overlap.json")["conditions"]["statements"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "skewtail", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        hosts = prepare(output, builds, clients, baseline)
        runs = []
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed database image")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Unexpected thread pool override")
            pressure(client)
            for batch in range(2):
                runs.extend(pair(session, client, batch, statements))
        paths = ("skew_tail.py", "client_costs.py", "full-refresh.json", "current-overlap.json",
                 "retirement-allocations.json", "linux_spin.py")
        session.report(dict(revision=baseline["revision"], hosts=hosts, runs=runs,
                            linuxImageId=baseline["linuxImageId"], mongoImageId=image,
                            inputs={p: sha(HERE / p) for p in paths}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "builds", "clients"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.clients.resolve())
