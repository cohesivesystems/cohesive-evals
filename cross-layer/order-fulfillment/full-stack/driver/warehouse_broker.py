"""Give one private warehouse one retained Kafka topic and inspect it independently using the broker CLI."""
from contextlib import contextmanager
import json
import secrets
import subprocess
import time

IMAGE = "docker.redpanda.com/redpandadata/redpanda@sha256:f8473678d20fef8f432c25238334ede220cd65db0cff2c8d5481989a11669970"
TOPIC = "warehouse-reservations"
ADDRESS = "127.0.0.1:9092"


def rpk(node, *args, check=True, timeout=10):
    """Run the broker admin client in its namespace, returning both streams on independent deadlines."""
    return subprocess.run(["docker", "exec", node, "rpk", *args, "-X", "brokers=" + ADDRESS],
                          text=True, capture_output=True, timeout=timeout, check=check)


@contextmanager
def warehouse_broker(host, *, history=None):
    """Start a single isolated broker, create an empty topic and release its anonymous storage on exit."""
    network = subprocess.check_output(["docker", "inspect", "-f", "{{.HostConfig.NetworkMode}}", host], text=True).strip()
    if network != "none":
        raise ValueError("Broker requires an isolated warehouse namespace")
    node = "warehouse-kafka-" + secrets.token_hex(6)
    subprocess.run(["docker", "run", "-d", "--name", node, "--network", "container:" + host, IMAGE,
                    "redpanda", "start", "--mode", "dev-container", "--smp", "1", "--memory", "768M",
                    "--kafka-addr", ADDRESS, "--advertise-kafka-addr", ADDRESS], check=True, stdout=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            if rpk(node, "cluster", "info", check=False).returncode == 0:
                break
            time.sleep(.15)
        else:
            raise RuntimeError("Private broker readiness deadline")
        rpk(node, "topic", "create", TOPIC, "-p", "1", "-r", "1")
        if history is not None:
            restore_records(node, history)
        yield node
    finally:
        subprocess.run(["docker", "rm", "-fv", node], check=True, stdout=subprocess.DEVNULL)


def records(node):
    """Read the current finite log to its high watermark without advancing either product consumer group."""
    topic, = json.loads(rpk(node, "topic", "describe", TOPIC, "-p", "--format", "json").stdout)
    partition, = topic["partitions"]
    first = partition["log_start_offset"]
    count = partition["high_watermark"] - first
    if count == 0:
        return []
    stream = rpk(node, "topic", "consume", TOPIC, "-p", "0", "-o", str(first), "-n", str(count),
                 "--format", "json").stdout.strip()
    decoder = json.JSONDecoder()
    items = []
    while stream:
        item, end = decoder.raw_decode(stream)
        items.append(item)
        stream = stream[end:].lstrip()
    return items


def restore_records(node, history):
    """Restore the single retained partition and its group positions without advancing an application reader."""
    for record in history["records"]:
        subprocess.run(["docker", "exec", "-i", node, "rpk", "topic", "produce", TOPIC, "-k", record["key"],
                        "-X", "brokers=" + ADDRESS], input=record["value"] + "\n", text=True, check=True, capture_output=True)
    actual = [{k: r[k] for k in ("key", "value", "offset", "partition")} for r in records(node)]
    if actual != history["records"]:
        raise RuntimeError("Restored Kafka records differ in identity, partition, value or offset")
    for group, offset in history["groups"].items():
        # rpk reads the desired absolute cursor from stdin in the broker namespace.
        subprocess.run(["docker", "exec", "-i", node, "rpk", "group", "seek", group, "--to-file", "/dev/stdin",
                        "-X", "brokers=" + ADDRESS], input=f"{TOPIC} 0 {offset}\n", text=True, check=True, capture_output=True)
