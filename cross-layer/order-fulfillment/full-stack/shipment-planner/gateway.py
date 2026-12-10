"""Run the isolated inference gateway for authoring and retain requests only in evaluator-owned evidence."""
from contextlib import contextmanager
from pathlib import Path
import secrets
import subprocess
import time

from reservation_partner import IMAGE

HERE = Path(__file__).resolve().parent


@contextmanager
def gateway(host, transcript=None):
    """Expose chat completions on the participant's loopback and clean up the provider on every exit."""
    name = "dispatch-planner-" + secrets.token_hex(6)
    subprocess.run(["docker", "run", "--rm", "-d", "--name", name, "--network", "container:" + host,
                    "--read-only", "--cap-drop", "ALL", "--tmpfs", "/tmp:mode=1777", "--user", "65534:65534",
                    "-v", f"{HERE/'provider.py'}:/provider.py:ro", IMAGE, "python", "-B", "/provider.py"],
                   check=True, capture_output=True)
    try:
        probe = "import socket; socket.create_connection(('127.0.0.1',8484),1).close()"
        for _ in range(50):
            if subprocess.run(["docker", "exec", name, "python", "-c", probe], capture_output=True).returncode == 0:
                break
            time.sleep(.1)
        else:
            raise RuntimeError("Product inference gateway did not become ready")
        yield name
        if transcript:
            output = subprocess.run(["docker", "exec", name, "sh", "-ec",
                                     "if test -f /tmp/calls.jsonl; then cat /tmp/calls.jsonl; fi"],
                                    capture_output=True, check=True)
            transcript.write_bytes(output.stdout)
    finally:
        subprocess.run(["docker", "stop", "-t", "1", name], check=True, capture_output=True)
