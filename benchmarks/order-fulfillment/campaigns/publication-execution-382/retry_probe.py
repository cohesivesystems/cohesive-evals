"""Replay the #375 reference against a diagnostic copy of the HTTP relay, preserving official grades."""
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tasks/publication-telemetry"))
from checkpoint import record
import telemetry


def probe(root, disconnect):
    """Log arrival independently of response and optionally close the first W88 write before forwarding."""
    source = (telemetry.HERE / "collector.py").read_text()
    marker = "        if writing and fault(site):"
    if source.count(marker) != 1:
        raise ValueError("Unexpected gateway implementation")
    instrument = f"""
        if writing:
            with LOCK, Path("/tmp/arrivals").open("a") as stream:
                drop = {disconnect!r} and site == "W88" and not Path("/tmp/dropped").exists()
                print(site, "drop" if drop else "forward-or-fault", file=stream)
                if drop:
                    Path("/tmp/dropped").touch()
                    self.close_connection = True
                    return
"""
    arrivals = []
    exercise = telemetry.exercise

    def observe(host, db, node, *args):
        """Copy only site and disposition before the isolated relay is destroyed."""
        try:
            return exercise(host, db, node, *args)
        finally:
            script = "from pathlib import Path; p=Path('/tmp/arrivals'); print(p.read_text() if p.exists() else '')"
            output = subprocess.check_output(["docker", "exec", node, "python", "-c", script], text=True, timeout=5)
            arrivals.extend(output.strip().splitlines())

    with tempfile.TemporaryDirectory(dir=root) as temp:
        relay = Path(temp) / "collector.py"
        relay.write_text(source.replace(marker, instrument + marker))
        with patch.object(telemetry, "HERE", relay.parent), patch.object(telemetry, "exercise", observe):
            result = telemetry.grade(root, "cohesive-mcp", root / "control")
    return dict(disconnect=disconnect, arrivals=arrivals, grade=result)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    for drop in (False, True):
        outcome = probe(root, drop)
        record(Path(sys.argv[2]) / f"disconnect-{int(drop)}.json", outcome)
        print(drop, outcome["arrivals"], outcome["grade"].get("assertion"), flush=True)
