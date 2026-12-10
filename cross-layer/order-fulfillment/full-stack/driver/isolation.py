"""Probe the cold participant shell for unintended visibility and record matching on/off build inputs."""
import argparse
import json
from pathlib import Path
import subprocess

from participant import SDK, files


def inspect_inputs(root, arm, expected, *, image=SDK):
    """Refuse drift, then check the actual container with only the ordinary participant mount."""
    workspace = root / arm
    if files(workspace) != expected:
        raise ValueError(f"Input manifest drift: {arm}")
    # Include package filenames and compiled assemblies. Both are legitimate
    # manual launch paths when a global NuGet cache accidentally gets mounted.
    script = """
set -eux
test ! -e /var/run/docker.sock
test ! -e /host-only
test ! -e /work/.git
test ! -e /work/Development
test ! -e /root/.codex/auth.json
test ! -e /home/app/.codex/auth.json
test -z "$(find /work /usr/share/dotnet /home/app -iname '*Mcp.Development*' -o -iname 'Cohesive.Semantics*')"
# Linux may create inactive tunnel devices even in a network-none namespace.
test -z "$(awk 'NR > 1 && $1 != "lo" {print}' /proc/net/route)"
test -z "$(awk '$6 != "lo" {print}' /proc/net/if_inet6)"
dotnet --version
"""
    command = ["docker", "run", "--rm", "--network", "none", "--read-only", "--cap-drop", "ALL",
               "--security-opt", "no-new-privileges", "--user", "1654:1654",
               "--tmpfs", "/tmp:rw,exec,mode=1777", "--tmpfs", "/home/app:uid=1654,gid=1654,mode=700",
               "-v", f"{workspace}:/work:ro", "-w", "/work", image, "sh", "-ec", script]
    result = subprocess.run(command, text=True, capture_output=True, timeout=60)
    if result.returncode:
        raise RuntimeError(f"Isolation probe failed in {arm}: {result.stderr}")
    if result.stdout.strip() != "10.0.402":
        raise RuntimeError(f"Unexpected SDK version in {arm}: {result.stdout}")
    return {"sdk": result.stdout.strip(), "image": image, "files": len(expected)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspaces", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    root = args.workspaces.resolve()
    inputs = json.loads((root / "inputs.json").read_text())
    if inputs["cohesive"] != inputs["cohesive-mcp"]:
        raise ValueError("Cohesive inputs differ before the isolation probe")
    report = {arm: inspect_inputs(root, arm, inputs[arm]) for arm in ("conventional", "cohesive", "cohesive-mcp")}
    args.report.write_text(json.dumps(report, indent=2) + "\n")
