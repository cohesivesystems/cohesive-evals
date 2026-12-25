"""Verify disjoint client and PostgreSQL cgroups during a sustained matrix trial."""

import os
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from itertools import pairwise
from statistics import mean
from threading import Event

from cohesive_evals.runtime import capture

MEMORY = 3 * 1024**3
CLIENT = "2-9"
SERVER = "10-17"


def limits(cpus):
    """Pin a container to the given logical CPUs with a hard RAM limit and no swap."""
    return (f"--cpuset-cpus={cpus}", f"--memory={MEMORY}", f"--memory-swap={MEMORY}")


def counters(container):
    """Read effective cgroup v2 settings and cumulative pressure inside one fixture."""
    lines = capture(
        "docker",
        "exec",
        container,
        "sh",
        "-ec",
        "cd /sys/fs/cgroup && cat cpuset.cpus.effective memory.max memory.swap.max "
        "memory.peak cpu.stat memory.events",
    ).splitlines()
    return {
        "cpus": lines[0],
        "memory": int(lines[1]),
        "swap": int(lines[2]),
        "peak": int(lines[3]),
        **{key: int(value) for key, value in (line.split() for line in lines[4:])},
    }


def check_limits(snapshot):
    """Fail closed on shared CPUs, missing limits, throttling or OOM pressure."""
    for role, cpus in (("client", CLIENT), ("server", SERVER)):
        data = snapshot[role]
        if (data["cpus"], data["memory"], data["swap"]) != (cpus, MEMORY, 0):
            raise ValueError(f"Unexpected {role} cgroup settings")
        if data["nr_throttled"] or data["oom"] or data["oom_kill"]:
            raise ValueError(f"Resource pressure on {role}")


class Isolated:
    """Collect boundary snapshots and Docker start events without polling during timing."""

    client = limits(CLIENT)
    server = limits(SERVER)
    timeout = 1200

    @staticmethod
    def monitor():
        """Older trials only require guest resource snapshots."""
        return nullcontext({})

    @classmethod
    def wait_for_idle(cls):
        """Require five idle checks eight seconds apart before allocating either fixture."""
        deadline = time.monotonic() + cls.timeout
        quiet = 0
        while quiet < 5:
            if time.monotonic() > deadline:
                raise TimeoutError("Docker stayed busy before isolated trial")
            quiet = 0 if capture("docker", "ps", "-q") else quiet + 1
            time.sleep(8)

    @staticmethod
    def snapshot(client, server):
        """Count unrelated running containers without archiving their identities."""
        stamp = time.time_ns()
        active = set(capture("docker", "ps", "--format", "{{.Names}}").splitlines())
        snapshot = {
            "timeNs": stamp,
            "hostLoad": os.getloadavg(),
            "otherContainers": len(active - {client, server}),
            "client": counters(client),
            "server": counters(server),
        }
        check_limits(snapshot)
        return snapshot

    @classmethod
    def finish(cls, before, client, server):
        """Include short-lived neighboring workloads between the boundary samples."""
        after = cls.snapshot(client, server)
        starts = capture(
            "docker",
            "events",
            "--filter",
            "type=container",
            "--filter",
            "event=start",
            "--since",
            f"{before['timeNs'] / 1e9:.9f}",
            "--until",
            f"{time.time_ns() / 1e9:.9f}",
            "--format",
            "{{.TimeNano}}",
        )
        return {
            "before": before,
            "after": after,
            "otherStarts": len(starts.splitlines()),
        }


def verified(resources, *, quiet=False):
    """Check both boundaries and exclude trials with observed neighboring containers."""
    before, after = resources["before"], resources["after"]
    for sample in (before, after):
        check_limits(sample)
        if sample["otherContainers"]:
            raise ValueError("Other containers active during trial")
    if resources["otherStarts"] or after["timeNs"] <= before["timeNs"]:
        raise ValueError("Unexpected Docker activity or clock reversal")
    for role in ("client", "server"):
        if after[role]["usage_usec"] <= before[role]["usage_usec"]:
            raise ValueError("Missing fixture CPU usage")
    if quiet:
        check_host(resources)
    return resources


INTERVAL = 5
BASELINE = 13
WINDOW = 6
MAX_MEAN = 10
MAX_WINDOW = 15


def sample_host(guest):
    """Sum macOS process CPU percentages, excluding only the selected Podman VM."""
    rows = capture("ps", "-A", "-o", "pid=,%cpu=,comm=").splitlines()
    total = 0
    vm = None
    for line in rows:
        pid, cpu, command = line.split(maxsplit=2)
        # macOS ps reports one full core as 100.0%. Preserve tenths of a core percent.
        units = round(float(cpu) * 10)
        if int(pid) == guest:
            if os.path.basename(command) != "krunkit":
                raise ValueError("Expected the benchmark Podman VM process")
            vm = units
        else:
            total += units
    if vm is None:
        raise ValueError("Benchmark VM disappeared")
    return {"timeNs": time.time_ns(), "otherTenths": total, "guestTenths": vm}


def quiet_load(samples, cores):
    """Report mean and busiest six-sample window as percentages of physical capacity."""
    if type(cores) is not int or cores <= 0 or len(samples) < WINDOW:
        raise ValueError("Incomplete physical CPU observations")
    for point in samples:
        for field in ("otherTenths", "guestTenths", "timeNs"):
            if type(point[field]) is not int or point[field] < 0:
                raise ValueError("Invalid physical CPU observation")
    loads = [point["otherTenths"] / (10 * cores) for point in samples]
    peak = max(mean(loads[i - WINDOW : i]) for i in range(WINDOW, len(loads) + 1))
    return mean(loads), peak


def within_budget(samples, cores):
    """Use the same predeclared thresholds before and throughout a measured trial."""
    average, peak = quiet_load(samples, cores)
    return average <= MAX_MEAN and peak <= MAX_WINDOW


def check_host(resources):
    """Verify continuous sampling across the native run and exclude competing host activity."""
    host = resources["physicalHost"]
    baseline, during = host["baseline"], host["during"]
    start, stop = resources["before"]["timeNs"], resources["after"]["timeNs"]
    if (
        len(baseline) != BASELINE
        or len(during) < WINDOW
        or baseline[-1]["timeNs"] - baseline[0]["timeNs"] < 60_000_000_000
        or during[0]["timeNs"] > start
        or during[-1]["timeNs"] < stop
        or max(p["guestTenths"] for p in during) <= 0
    ):
        raise ValueError("Missing physical CPU coverage")
    for group in (baseline, during):
        for a, b in pairwise(group):
            if not 4_000_000_000 <= b["timeNs"] - a["timeNs"] <= 7_000_000_000:
                raise ValueError("Missing or misordered physical CPU samples")
        if not within_budget(group, host["cores"]):
            raise ValueError("Competing physical host activity")
    if baseline[-1] != during[0]:
        raise ValueError("Discontinuous host baseline")


class QuietHost(Isolated):
    """Measure competing physical CPU use alongside a dedicated Podman guest on macOS."""

    @classmethod
    @contextmanager
    def monitor(cls):
        """Wait for a quiet minute and retain anonymous CPU counters across one trial."""
        guest = int(os.environ["COHESIVE_BENCH_VM_PID"])
        cores = int(capture("sysctl", "-n", "hw.physicalcpu"))
        if cores != int(capture("sysctl", "-n", "hw.logicalcpu")):
            raise ValueError("Physical CPU accounting requires one thread per core")
        recent = deque(maxlen=BASELINE)
        deadline = time.monotonic() + cls.timeout
        while time.monotonic() < deadline:
            recent.append(sample_host(guest))
            if len(recent) == BASELINE and within_budget(list(recent), cores):
                break
            time.sleep(INTERVAL)
        else:
            raise TimeoutError("No quiet minute on the physical host")
        during = [recent[-1]]
        done = Event()

        def observe():
            """Keep the last full sampling interval so the archive brackets both snapshots."""
            while True:
                time.sleep(INTERVAL)
                ended = done.is_set()
                during.append(sample_host(guest))
                if ended:
                    return

        with ThreadPoolExecutor(max_workers=1) as pool:
            worker = pool.submit(observe)
            try:
                yield {
                    "physicalHost": {
                        "cores": cores,
                        "baseline": list(recent),
                        "during": during,
                    }
                }
            finally:
                done.set()
                worker.result()
