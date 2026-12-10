"""Start a private provider accessible from one application and keep its independent ledger outside that app."""
from contextlib import contextmanager
import json
from pathlib import Path
import secrets
import subprocess
import time

IMAGE = "python@sha256:9ef1a599f863231c3d91e941389bfdc4a2d6070557243d54df1a4e57015b960e"


def ledger(node):
    """Read committed provider-side facts through its private database rather than the candidate API."""
    script = ("import json,sqlite3; c=sqlite3.connect('/tmp/partner.sqlite'); "
              "print(json.dumps(c.execute('SELECT key,order_id,sku,quantity,reference FROM reservations ORDER BY rowid').fetchall()))")
    return json.loads(subprocess.check_output(["docker", "exec", node, "python", "-c", script], text=True))


@contextmanager
def vendor(host, output=None):
    """Offer only the vendor HTTP contract to the participant and optionally retain its final ledger."""
    name = "partner-" + secrets.token_hex(5)
    source = Path(__file__).resolve().parent.parent / "partner-reservation/provider.py"
    subprocess.run(["docker", "run", "--rm", "-d", "--name", name, "--network", "container:" + host,
                    "--read-only", "--cap-drop", "ALL", "--tmpfs", "/tmp:mode=1777", "--user", "65534:65534",
                    "-v", f"{source}:/vendor.py:ro", IMAGE, "python", "-B", "/vendor.py"], check=True, capture_output=True)
    try:
        for _ in range(80):
            result = subprocess.run(["docker", "exec", name, "python", "-c",
                                     "from urllib.request import urlopen; urlopen('http://127.0.0.1:8181/ready')"],
                                    capture_output=True, timeout=5)
            if result.returncode == 0:
                break
            time.sleep(.1)
        else:
            raise RuntimeError("Reservation provider did not become ready")
        yield name
        if output:
            output.write_text(json.dumps(ledger(name), indent=2) + "\n")
    finally:
        subprocess.run(["docker", "stop", "-t", "1", name], check=True, capture_output=True)


def fault(node, enabled):
    """Drop the first committed reply and hold the vendor unavailable until the evaluator releases it."""
    script = "from pathlib import Path; p=Path('/tmp/lose-reply'); " + ("p.touch()" if enabled else "p.unlink()")
    subprocess.run(["docker", "exec", node, "python", "-c", script], check=True)
