"""Exercise real stdio and a shipping-model edit in a disposable copy of the frozen MCP arm."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess

from mounts import configure
from arm_inputs import HERE, digest, tree


def smoke(workspaces, feed, output):
    """Record a passing report only after source restoration, successful tool shutdown and manifest checks."""
    expected = json.loads((workspaces / "participant-hashes.json").read_text())
    if any(tree(workspaces / name) != expected for name in ("cohesive", "cohesive-mcp")):
        raise ValueError("Participant inputs changed before admission")
    scratch = output / "cohesive-mcp"
    output.mkdir(parents=True, exist_ok=False)
    shutil.copytree(workspaces / "cohesive-mcp", scratch)
    configure(output, feed)
    subprocess.run(["dotnet", "build", "Development", "-p:RestoreLockedMode=true", "-m:1"], cwd=scratch, check=True, timeout=120)
    subprocess.run(["dotnet", "Development/bin/Debug/net10.0/Fulfillment.Development.dll", str(scratch)],
                   cwd=scratch, check=True, timeout=60)
    subprocess.run(["dotnet", "build", str(HERE / "Admission"), "-p:RestoreLockedMode=true", "-m:1"], check=True, timeout=120)
    run = subprocess.run(["dotnet", str(HERE / "Admission/bin/Debug/net10.0/Admission.dll"), str(scratch),
                          str(output / "host-only/cohesive-mcp.json")], capture_output=True, text=True, timeout=210)
    if run.returncode:
        raise RuntimeError(run.stderr)
    report = json.loads(run.stdout)
    restored = {path: digest(scratch / path) for path in expected}
    if restored != expected:
        raise ValueError("Smoke run modified participant inputs")
    (output / "admission.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("workspaces", "feed", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    smoke(args.workspaces.resolve(), args.feed.resolve(), args.output.resolve())
