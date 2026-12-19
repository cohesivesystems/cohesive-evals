"""Verify disjoint client and PostgreSQL cgroups during a sustained matrix trial."""

import os
import time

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


def verified(resources):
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
    return resources
