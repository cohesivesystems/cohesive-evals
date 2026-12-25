"""Start a private provider accessible from one application and keep its independent ledger outside that app."""
from contextlib import contextmanager
import json
from pathlib import Path
import secrets
import subprocess
import time
from typing import NamedTuple

IMAGE = "python@sha256:9ef1a599f863231c3d91e941389bfdc4a2d6070557243d54df1a4e57015b960e"


class Movement(NamedTuple):
    """One committed effect in processor ledger order."""

    operation: str
    key: str
    source: str
    reference: str


def ledger(node, *, payment=False, movements=False, attempts=False):
    """Read committed provider-side facts through its private database rather than the candidate API."""
    database, table = ("payment", "authorizations") if payment else ("partner", "reservations")
    if movements:
        database, table = "payment", "movements"
    if attempts:
        database, table = "payment", "attempts"
    script = (f"import json,sqlite3; c=sqlite3.connect('/tmp/{database}.sqlite'); "
              f"print(json.dumps(c.execute('SELECT * FROM {table} ORDER BY rowid').fetchall()))")
    return json.loads(subprocess.check_output(["docker", "exec", node, "python", "-c", script], text=True))


@contextmanager
def vendor(host, output=None, *, initial=None, payment=False, expiry=False, settlement=False):
    """Offer only the vendor HTTP contract to the participant and optionally retain its final ledger."""
    inherited = json.loads(initial.read_text()) if initial else []
    root = Path(__file__).resolve().parent.parent
    script = root / ("payment/processor.py" if payment else "partner-reservation/provider.py")
    if settlement:
        if not payment or not inherited:
            raise ValueError("Settlement requires the inherited payment ledger")
        script = root / "settlement/settlement_processor.py"
    if expiry:
        if payment:
            raise ValueError("Expiry applies only to the reservation provider")
        script = root / "expiry/provider_expiry.py"
    with external_service(host, script, 8282 if payment else 8181) as name:
        if expiry:
            # The base provider also answers /ready. Check replacement support before dispatch.
            subprocess.run([
                "docker", "exec", name, "python", "-c",
                "import sqlite3; sqlite3.connect('/tmp/partner.sqlite').execute("
                "'SELECT replacement FROM replacements LIMIT 0')",
            ], check=True, capture_output=True, timeout=10)
        if inherited:
            database, table, columns = ("payment", "authorizations", 6) if payment else ("partner", "reservations", 5)
            placeholders = ",".join("?" for _ in range(columns))
            script = (f"import sqlite3,json,sys; db=sqlite3.connect('/tmp/{database}.sqlite'); "
                      f"db.executemany('INSERT INTO {table} VALUES({placeholders})',json.load(sys.stdin)); db.commit()")
            subprocess.run(["docker","exec","-i",name,"python","-c",script],input=json.dumps(inherited),
                           text=True,check=True,timeout=10)
            if ledger(name,payment=payment) != inherited:
                raise RuntimeError("Provider ledger restore changed committed facts")
        yield name
        if output and settlement:
            output.with_name("movements.json").write_text(json.dumps(ledger(name, movements=True), indent=2) + "\n")
        if output:
            output.write_text(json.dumps(ledger(name,payment=payment), indent=2) + "\n")


@contextmanager
def external_service(host,script,port, *, modules=()):
    """Run an isolated HTTP fixture and wait for its internal readiness before handing over its container."""
    name = "fixture-" + secrets.token_hex(5)
    root = Path(__file__).resolve().parent.parent
    source = root / "partner-reservation/provider.py"
    entry = "/" + script.name
    mounts = ["-v", f"{source}:/provider.py:ro"]
    for module in modules:
        mounts.extend(["-v", f"{module}:/{module.name}:ro"])
    if script.name == "settlement_processor.py":
        mounts.extend(["-v", f"{root / 'payment/processor.py'}:/processor.py:ro"])
    if script != source:
        mounts.extend(["-v", f"{script}:{entry}:ro"])
    subprocess.run(["docker", "run", "--rm", "-d", "--name", name, "--network", "container:" + host,
                    "--read-only", "--cap-drop", "ALL", "--tmpfs", "/tmp:mode=1777", "--user", "65534:65534",
                    *mounts, IMAGE, "python", "-B", entry], check=True, capture_output=True)
    try:
        for _ in range(80):
            result = subprocess.run(["docker", "exec", name, "python", "-c",
                                     f"from urllib.request import urlopen; urlopen('http://127.0.0.1:{port}/ready')"],
                                    capture_output=True, timeout=5)
            if result.returncode == 0:
                break
            time.sleep(.1)
        else:
            raise RuntimeError("External HTTP fixture did not become ready")
        yield name
    finally:
        subprocess.run(["docker", "stop", "-t", "1", name], check=True, capture_output=True)


def fault(node, enabled):
    """Drop the first committed reply and hold the vendor unavailable until the evaluator releases it."""
    script = "from pathlib import Path; p=Path('/tmp/lose-reply'); " + ("p.touch()" if enabled else "p.unlink()")
    subprocess.run(["docker", "exec", node, "python", "-c", script], check=True)
