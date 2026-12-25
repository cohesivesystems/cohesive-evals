"""Provision the real warehouse source and keep the external writer outside the participant's filesystem."""
from contextlib import contextmanager
import gzip
import hashlib
import json
import secrets
import subprocess
import time
from participant import SDK

IMAGE = "mcr.microsoft.com/cosmosdb/linux/azure-cosmos-emulator@sha256:6ce44ed4ac69cf69a6cb7982d0536cfaa22696172168fc9fe9a722a189d38f99"


def write(node, *args, payload=None):
    """Invoke a bounded evaluator writer operation, retaining the native batch outcomes and line ETag."""
    result = subprocess.run(["docker", "exec", "-i", node, "dotnet", "/fixture/Fixture.dll", *map(str, args)],
                            text=True, input=payload, capture_output=True, timeout=120)
    if result.returncode:
        raise RuntimeError("Cosmos fixture failed: " + (result.stderr + result.stdout)[-2200:])
    return json.loads(result.stdout)


@contextmanager
def cosmos_emulator(host, image=IMAGE):
    """Run one isolated emulator on the host's loopback and fail if readiness expires."""
    if subprocess.check_output(["docker","inspect","-f","{{.HostConfig.NetworkMode}}",host],text=True).strip() != "none":
        raise ValueError("Cosmos fixture requires an isolated warehouse")
    cosmos = "warehouse-cosmos-" + secrets.token_hex(6)
    subprocess.run(["docker", "run", "-d", "--name", cosmos, "--network", "container:" + host,
                    "-e","PORT=59841","-e","PROTOCOL=https","-e","GATEWAY_PUBLIC_ENDPOINT=https://localhost:59841",
                    "-e","ENABLE_EXPLORER=false","-e","ENABLE_TELEMETRY=false",image], check=True,stdout=subprocess.DEVNULL)
    try:
        until = time.monotonic() + 90
        while subprocess.run(["docker","exec",cosmos,"curl","-sf","http://localhost:8080/ready"],capture_output=True).returncode:
            if time.monotonic() >= until:
                raise RuntimeError("Cosmos readiness deadline")
            time.sleep(.2)
        yield cosmos
    finally:
        subprocess.run(["docker","rm","-fv",cosmos],check=True,stdout=subprocess.DEVNULL)


@contextmanager
def warehouse_cosmos(host, tool, archive, digest):
    """Restore and compare every logical document on a private NoSQL source with a separate tooling container."""
    if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
        raise ValueError("Warehouse Cosmos archive hash differs from the checkpoint")
    runner = "cosmos-writer-" + secrets.token_hex(6)
    with cosmos_emulator(host):
        subprocess.run(["docker","run","-d","--name",runner,"--network","container:"+host,
                        "--read-only","--tmpfs","/tmp","-v",f"{tool}:/fixture:ro",SDK,"sleep","infinity"],
                       check=True,stdout=subprocess.DEVNULL)
        try:
            expected = json.loads(gzip.decompress(archive.read_bytes()))
            if write(runner, "seed", payload=json.dumps(expected)) != len(expected):
                raise RuntimeError("Incomplete Cosmos restore")
            snapshot = write(runner, "snapshot")
            if sorted(expected, key=lambda d:(d["partitionKey"], d["id"])) != sorted(snapshot, key=lambda d:(d["partitionKey"], d["id"])):
                raise RuntimeError("Restored Cosmos documents differ from the carried warehouse")
            yield runner
        finally:
            subprocess.run(["docker","rm","-fv",runner],check=True,stdout=subprocess.DEVNULL)
