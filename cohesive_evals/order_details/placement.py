"""Place the timed HTTP pair in one Linux container and verify its PostgreSQL route."""

import http.client
import json
import os
import uuid
from contextlib import closing, contextmanager

from cohesive_evals.evidence import sha
from cohesive_evals.runtime import capture, host, run, wait

IMAGE = "mcr.microsoft.com/dotnet/sdk@sha256:747cbade5bfd918a175ac32f8f1d931edec2c7d0d5397a3de72eaef1ac1f66d2"


def address(container, network):
    """Read a running container's IPv4 address on the trial's private bridge."""
    networks = capture(
        "docker", "inspect", "--format", "{{json .NetworkSettings.Networks}}", container
    )
    return json.loads(networks)[network]["IPAddress"]


class Linux:
    """Run Kestrel and its load client together with direct or forwarded DB traffic."""

    def __init__(self, name, route, ports):
        """Keep the container and network names local to this trial."""
        self.name = name
        self.route = route
        self.ports = ports
        self.databases = {}

    def url(self, label):
        """Use Linux loopback for all measured HTTP requests."""
        return f"http://127.0.0.1:{self.ports[label]}/"

    def install(self, dll, label):
        """Copy an entire build output, checking the entry point before execution."""
        path = f"/tmp/{label}"
        capture("docker", "cp", dll.parent, f"{self.name}:{path}")
        digest = capture("docker", "exec", self.name, "sha256sum", f"{path}/{dll.name}")
        if digest.split()[0] != sha(dll):
            raise ValueError("Changed executable")
        return path

    @contextmanager
    def application(self, folder, output, dll, env, container):
        """Publish only the untimed setup connection on host loopback."""
        label = folder.name
        self.databases[label] = container
        capture("docker", "network", "connect", self.name, container)
        _, port, rest = env["ConnectionStrings__Orders"].split(";", 2)
        peer = "host.docker.internal"
        if self.route == "direct":
            peer = address(container, self.name)
            port = "Port=5432"
        env["ConnectionStrings__Orders"] = f"Host={peer};{port};{rest}"
        work = self.install(dll, label)
        port = self.ports[label]
        command = ["docker", "exec", "-w", work]
        for key, value in env.items():
            command.extend(("-e", f"{key}={value}"))
        command.extend(
            (self.name, "dotnet", dll.name, "--urls", f"http://0.0.0.0:{port}")
        )
        published = capture("docker", "port", self.name, f"{port}/tcp")
        with host(command, folder, output, os.environ.copy()) as process:
            wait(
                process,
                lambda: "Now listening on:" in (output / "host.log").read_text(),
                "Linux Kestrel",
            )
            with closing(
                http.client.HTTPConnection(
                    "127.0.0.1", int(published.rsplit(":", 1)[1]), timeout=20
                )
            ) as conn:
                yield conn

    def measure(self, client, config, raw):
        """Run the same client DLL and bring only its samples back to the host."""
        work = self.install(client, "client")
        capture("docker", "cp", config, f"{self.name}:/tmp/input.json")
        run(
            "docker",
            "exec",
            self.name,
            "dotnet",
            f"{work}/{client.name}",
            "/tmp/input.json",
            "/tmp/samples.json",
            timeout=420,
        )
        capture("docker", "cp", f"{self.name}:/tmp/samples.json", raw)

    def evidence(self):
        """Count connections arriving from the runner itself after the timed batches."""
        peer = address(self.name, self.name)
        sql = f"""SELECT count(*), count(*) FILTER (WHERE client_addr = inet '{peer}')
                  FROM pg_stat_activity WHERE backend_type = 'client backend'
                  AND datname = 'postgres' AND pid <> pg_backend_pid()"""
        counts = {}
        for label, database in self.databases.items():
            row = capture(
                "docker", "exec", database, "psql", "-U", "postgres", "-Atc", sql
            )
            total, direct = map(int, row.split("|"))
            if not total or direct != (total if self.route == "direct" else 0):
                raise ValueError("Unexpected PostgreSQL connection route")
            counts[label] = {"total": total, "direct": direct}
        runtimes = capture("docker", "exec", self.name, "dotnet", "--list-runtimes")
        return {
            "route": self.route,
            "image": IMAGE,
            "connections": counts,
            "runtimes": runtimes.splitlines(),
        }


@contextmanager
def runner(route, labels):
    """Own one disposable network and runtime per trial, or use the ordinary host."""
    if route == "host":
        yield None
        return
    if route not in ("direct", "forwarded"):
        raise ValueError("Unknown database route")
    name = "details-" + uuid.uuid4().hex
    ports = {key: 8100 + i for i, key in enumerate(labels)}
    publish = [arg for port in ports.values() for arg in ("-p", f"127.0.0.1::{port}")]
    capture("docker", "network", "create", name)
    try:
        capture(
            "docker",
            "run",
            "-d",
            "--name",
            name,
            "--network",
            name,
            *publish,
            IMAGE,
            "sleep",
            "infinity",
        )
        try:
            yield Linux(name, route, ports)
        finally:
            capture("docker", "rm", "-f", name)
    finally:
        capture("docker", "network", "rm", name)


def check_route(route, placement, hosts, peers):
    """Reject swapped routes, mixed peers or missing connections in an archived trial."""
    if route == "host" and placement is None:
        return
    expected = {
        label: {"total": peers, "direct": peers if route == "direct" else 0}
        for label in hosts
    }
    if (
        route not in ("direct", "forwarded")
        or not placement
        or placement["route"] != route
        or placement["image"] != IMAGE
        or placement["connections"] != expected
    ):
        raise ValueError(f"Unexpected {route} database route")
